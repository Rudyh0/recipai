"""Lokale taalmodellen via llama.cpp (llama-server) als receptvertaler vergelijken.

  python3 lab/llamacpp_proef.py --naam "Qwen3-8B Q4_K_M" --poort 8090 --uit rapport.md

Verwacht een draaiende llama-server op 127.0.0.1:<poort>. Vertaalt de recepten uit lab/llm_zinnen.json in één keer per
recept (genummerde regels), met de vertaalinstructie die RecipAI ook gebruikt, en meet de snelheid.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
from recipai.taalmodel import SYSTEEM, maak_vraag, lees_antwoord  # noqa: E402


def vraag_server(poort, berichten, max_tokens=2048):
    body = {"messages": berichten, "temperature": 0, "top_p": 1, "max_tokens": max_tokens, "cache_prompt": True,
            "repeat_penalty": 1.05, "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(f"http://127.0.0.1:{poort}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--naam", required=True)
    ap.add_argument("--poort", type=int, default=8090)
    ap.add_argument("--uit", default="rapport.md")
    a = ap.parse_args()
    recepten = json.load(open(os.path.join(os.path.dirname(__file__), "llm_zinnen.json"), encoding="utf-8"))["recepten"]
    rapport = [f"## {a.naam}\n", f"Processor: {os.cpu_count()} kernen\n"]
    totaal_t, totaal_n = 0.0, 0
    for r in recepten:
        items = [("titel", r["titel"])] + [("ingr", x) for x in r["ingr"]] + [("stap", x) for x in r["stap"]]
        berichten = [{"role": "system", "content": SYSTEEM}, {"role": "user", "content": maak_vraag(items, r["taal"], "nl")}]
        t0 = time.time()
        try:
            d = vraag_server(a.poort, berichten)
        except Exception as e:  # noqa: BLE001
            rapport.append(f"\n**MISLUKT bij {r['titel']}:** {e}\n")
            continue
        duur = time.time() - t0
        tekst = d["choices"][0]["message"]["content"]
        tim = d.get("timings", {})
        n = d.get("usage", {}).get("completion_tokens", 0)
        totaal_t += duur
        totaal_n += n
        uit = lees_antwoord(tekst, len(items))
        rapport.append(f"\n### {r['titel']} ({r['taal']}) — {duur:.1f} s, {n} tokens uit"
                       f" ({tim.get('predicted_per_second', 0):.1f}/s), prompt {tim.get('prompt_n', '?')} tokens"
                       f" ({tim.get('prompt_per_second', 0):.0f}/s)\n")
        for (soort, bron), v in zip(items, uit):
            rapport.append(f"- `{soort}` {bron}\n  → **{v if v is not None else '∅'}**")
        if any(v is None for v in uit):
            rapport.append("\n<details><summary>ruw antwoord</summary>\n\n```\n" + tekst[:3000] + "\n```\n</details>\n")
    rapport.append(f"\nTotaal {totaal_t:.0f} s, {totaal_n} tokens ({totaal_n / max(totaal_t, 1):.1f}/s gemiddeld)\n")
    open(a.uit, "w", encoding="utf-8").write("\n".join(rapport))
    print("\n".join(rapport))


if __name__ == "__main__":
    main()
