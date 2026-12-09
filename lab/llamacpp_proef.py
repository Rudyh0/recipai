"""Lokale taalmodellen via llama.cpp (llama-server) als receptvertaler vergelijken, precies zoals RecipAI vertaalt.

  python3 lab/llamacpp_proef.py --naam "gemma-3-12b Q4_K_M" --poort 8090 --uit rapport.md

Verwacht een draaiende llama-server op 127.0.0.1:<poort>, en (voor de snelle laag) ctranslate2 en de OPUS-MT-modellen
in RECIPAI_MODELLEN. Per recept uit lab/llm_zinnen.json: de snelle vertaling, wat het taalmodel gaf, en wat de
gebruiker uiteindelijk ziet (✓ = vertaling van het taalmodel, ✗ = afgekeurd, de snelle vertaling blijft).
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
from recipai import taalmodel  # noqa: E402
from recipai import translate  # noqa: E402


def als_recept(r):
    return {"title": r["titel"], "lang": r["taal"], "description": "", "notes": "",
            "ingredient_groups": [{"name": "", "items": list(r["ingr"])}],
            "instruction_groups": [{"name": "", "steps": list(r["stap"])}]}


def regels(rec):
    return [rec["title"]] + rec["ingredient_groups"][0]["items"] + rec["instruction_groups"][0]["steps"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--naam", required=True)
    ap.add_argument("--poort", type=int, default=8090)
    ap.add_argument("--uit", default="rapport.md")
    a = ap.parse_args()
    os.environ["RECIPAI_TAALMODEL_URL"] = f"http://127.0.0.1:{a.poort}"
    os.environ["RECIPAI_TAALMODEL_NAAM"] = a.naam
    recepten = json.load(open(os.path.join(os.path.dirname(__file__), "llm_zinnen.json"), encoding="utf-8"))["recepten"]
    rapport = [f"## {a.naam}\n", f"Processor: {os.cpu_count()} kernen. Snelle laag: {translate.provider() or 'niet beschikbaar'}\n"]
    totaal_t, n_goed, n_alles = 0.0, 0, 0
    for r in recepten:
        rec = als_recept(r)
        try:
            snel = translate.translate_recipe(rec, "nl")
        except translate.TranslateError as e:
            snel = None
            rapport.append(f"\n(snelle laag mislukt: {e})\n")
        taalmodel.vertaal.ruw = []
        t0 = time.time()
        try:
            beste = translate.translate_recipe(rec, "nl", kwaliteit="beste")
        except translate.TranslateError as e:
            rapport.append(f"\n**MISLUKT bij {r['titel']}:** {e}\n")
            continue
        duur = time.time() - t0
        totaal_t += duur
        ruw = {x["bron"]: x for x in taalmodel.vertaal.ruw}
        goed = sum(1 for x in taalmodel.vertaal.ruw if x["uit"] is not None)
        n_goed += goed
        n_alles += len(taalmodel.vertaal.ruw)
        rapport.append(f"\n### {r['titel']} ({r['taal']}) — {duur:.1f} s, {goed}/{len(taalmodel.vertaal.ruw)} regels van het taalmodel\n")
        for i, (bron, eind) in enumerate(zip(regels(rec), regels(beste))):
            rest = translate.split_prefix(bron)[1].strip() if 0 < i <= len(r["ingr"]) else bron
            x = ruw.get(rest) or ruw.get(bron) or {}
            teken = "✓" if x.get("uit") else "✗"
            rapport.append(f"- {bron}")
            if snel:
                rapport.append(f"  - snel: {regels(snel)[i]}")
            if x and not x.get("uit"):
                rapport.append(f"  - model (afgekeurd): {x.get('model')}")
            rapport.append(f"  - {teken} **{eind}**")
    rapport.append(f"\nTotaal {totaal_t:.0f} s; {n_goed} van {n_alles} regels van het taalmodel goedgekeurd.\n")
    open(a.uit, "w", encoding="utf-8").write("\n".join(rapport))
    print("\n".join(rapport))


if __name__ == "__main__":
    main()
