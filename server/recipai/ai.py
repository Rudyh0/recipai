"""Optionele AI-hulp: recepten uitlezen van pagina's zonder gestructureerde data, en vertalen.

Werkt met:
  - Anthropic (Claude):            RECIPAI_AI_PROVIDER=anthropic, RECIPAI_AI_KEY=...
  - Alles wat de OpenAI-API spreekt (OpenAI, Mistral, Groq, OpenRouter, Ollama op je eigen server, ...):
                                   RECIPAI_AI_PROVIDER=openai, RECIPAI_AI_URL=https://.../v1, RECIPAI_AI_KEY=...
Zonder instellingen staat dit uit en werkt RecipAI gewoon met JSON-LD, microdata en heuristiek.
"""

import json
import os
import re

from .fetch import fetch_json_api
from .model import sanitize_recipe

SCHEMA_HINT = """{
  "title": string,
  "description": string (one or two sentences, may be empty),
  "author": string, "yield_text": string (e.g. "4 servings"), "servings": number or null,
  "prep_min": number or null, "cook_min": number or null, "total_min": number or null,
  "ingredient_groups": [{"name": string (empty if no sub-heading), "items": [string, ...]}],
  "instruction_groups": [{"name": string (empty if no sub-heading), "steps": [string, ...]}],
  "notes": string (tips/notes from the recipe author, may be empty)
}"""


class AIError(Exception):
    pass


def config():
    provider = (os.environ.get("RECIPAI_AI_PROVIDER") or "").strip().lower()
    key = (os.environ.get("RECIPAI_AI_KEY") or "").strip()
    url = (os.environ.get("RECIPAI_AI_URL") or "").strip().rstrip("/")
    model = (os.environ.get("RECIPAI_AI_MODEL") or "").strip()
    if provider in ("", "uit", "off", "none", "nee"):
        return None
    if provider == "anthropic":
        if not key:
            return None
        return {"provider": "anthropic", "key": key, "url": url or "https://api.anthropic.com", "model": model or "claude-haiku-5-5"}
    if provider in ("openai", "ollama", "compatible"):
        if not url and not key:
            return None
        return {"provider": "openai", "key": key, "url": url or "https://api.openai.com/v1", "model": model or "gpt-4o-mini"}
    return None


def enabled():
    return config() is not None


def _chat(system, user, max_tokens=4096):
    cfg = config()
    if not cfg:
        raise AIError("ai_disabled")
    try:
        if cfg["provider"] == "anthropic":
            data = fetch_json_api(
                cfg["url"] + "/v1/messages",
                {"model": cfg["model"], "max_tokens": max_tokens, "system": system,
                 "messages": [{"role": "user", "content": user}]},
                {"x-api-key": cfg["key"], "anthropic-version": "2023-06-01"},
            )
            return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        headers = {"Authorization": "Bearer " + cfg["key"]} if cfg["key"] else {}
        data = fetch_json_api(
            cfg["url"] + "/chat/completions",
            {"model": cfg["model"], "max_tokens": max_tokens, "temperature": 0,
             "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            headers,
        )
        return data["choices"][0]["message"]["content"] or ""
    except AIError:
        raise
    except Exception as e:  # noqa: BLE001
        raise AIError(f"ai_failed: {e}") from e


def _json_from(text):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise AIError("ai_no_json")
    try:
        return json.loads(text[start:end + 1], strict=False)
    except ValueError as e:
        raise AIError("ai_bad_json") from e


def extract_with_ai(page_text, url="", title_hint=""):
    system = (
        "You extract cooking recipes from messy web page text. Reply with ONLY a JSON object, no prose. "
        "Keep the original language and the original quantities and units exactly as written; do not convert or translate. "
        "Leave out ads, stories, comments and navigation. If the text contains no recipe, reply {\"title\": \"\"}.\n"
        "Schema:\n" + SCHEMA_HINT
    )
    user = f"URL: {url}\nPage title: {title_hint}\n\nPage text:\n{page_text}"
    obj = _json_from(_chat(system, user))
    if not obj.get("title"):
        return None
    try:
        r = sanitize_recipe(obj)
    except ValueError:
        return None
    r["method"] = "ai"
    return r


LANG_NAMES = {"nl": "Dutch", "en": "English"}


def translate_recipe(recipe, lang):
    target = LANG_NAMES.get(lang, "English")
    keep = {k: recipe.get(k) for k in ("title", "description", "yield_text", "ingredient_groups", "instruction_groups", "notes")}
    system = (
        f"Translate this recipe JSON into natural, idiomatic {target} as used in home cooking. "
        "Keep the exact same JSON structure and keys, and the same number of items and steps. "
        "Keep all numbers, fractions and measurement units exactly as they are (do not convert units). "
        "Reply with ONLY the JSON object."
    )
    obj = _json_from(_chat(system, json.dumps(keep, ensure_ascii=False), max_tokens=6000))
    merged = dict(recipe)
    for k in keep:
        if k in obj:
            merged[k] = obj[k]
    out = sanitize_recipe(merged)
    out["translated_to"] = lang
    return out
