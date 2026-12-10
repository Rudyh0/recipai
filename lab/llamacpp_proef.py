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


def chrf(hyps, refs):
    """chrF (sacrebleu) over alle regels samen; een ontbrekende vertaling telt als leeg."""
    from sacrebleu.metrics import CHRF
    return CHRF().corpus_score([h or "" for h in hyps], [list(refs)]).score


def geheugen_llama():
    """Geheugen van llama-server in MB: VmHWM (het hoogste tot nu toe, inclusief het ingelezen modelbestand), en nu
    RssAnon (eigen geheugen: KV-cache, rekenbuffers, eventueel herschikte gewichten) en RssFile (het modelbestand
    zelf, dat het systeem zo nodig weer kan vrijgeven). Of {} als llama-server niet te vinden is."""
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            cmd = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")[0]
            if os.path.basename(cmd) != b"llama-server":
                continue
            uit = {}
            for ln in open(f"/proc/{pid}/status"):
                k = ln.split(":")[0]
                if k in ("VmHWM", "RssAnon", "RssFile"):
                    uit[k] = int(ln.split()[1]) // 1024
            return uit
        except OSError:
            continue
    return {}


def piek_geheugen():
    """Het hoogste geheugengebruik (MB) van llama-server tot nu toe (VmHWM), of None."""
    return geheugen_llama().get("VmHWM")


def regels(rec):
    return [rec["title"]] + rec["ingredient_groups"][0]["items"] + rec["instruction_groups"][0]["steps"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--naam", required=True)
    ap.add_argument("--poort", type=int, default=8090)
    ap.add_argument("--uit", default="rapport.md")
    ap.add_argument("--json", default=None, help="samenvatting als JSON (voor de vergelijking van alle modellen)")
    ap.add_argument("--model-pad", default=None, help="het GGUF-bestand (voor de grootte in de samenvatting)")
    a = ap.parse_args()
    referenties = json.load(open(os.path.join(os.path.dirname(__file__), "referenties.json"), encoding="utf-8"))["recepten"]
    alle_snel, alle_eind, alle_ref = [], [], []
    os.environ["RECIPAI_TAALMODEL_URL"] = f"http://127.0.0.1:{a.poort}"
    os.environ["RECIPAI_TAALMODEL_NAAM"] = a.naam
    recepten = json.load(open(os.path.join(os.path.dirname(__file__), "llm_zinnen.json"), encoding="utf-8"))["recepten"]
    rapport = [f"## {a.naam}\n", f"Processor: {os.cpu_count()} kernen. Snelle laag: {translate.provider() or 'niet beschikbaar'}\n"]
    totaal_t, n_goed, n_alles, mislukt = 0.0, 0, 0, 0
    for nr, r in enumerate(recepten):
        rec = als_recept(r)
        try:
            snel = translate.translate_recipe(rec, "nl")
        except translate.TranslateError as e:
            snel = None
            rapport.append(f"\n(snelle laag mislukt: {e})\n")
        taalmodel.vertaal.ruw = []
        taalmodel.vertaal.antwoorden = []
        t0 = time.time()
        try:
            beste = translate.translate_recipe(rec, "nl", kwaliteit="beste")
        except translate.TranslateError as e:
            rapport.append(f"\n**MISLUKT bij {r['titel']}:** {e}\n")
            mislukt += 1
            if snel:  # de gebruiker houdt dan de snelle vertaling
                alle_snel += regels(snel)
                alle_eind += regels(snel)
                alle_ref += referenties[nr]
            continue
        duur = time.time() - t0
        totaal_t += duur
        ruw = {x["bron"]: x for x in taalmodel.vertaal.ruw}
        goed = sum(1 for x in taalmodel.vertaal.ruw if x["uit"] is not None)
        n_goed += goed
        n_alles += len(taalmodel.vertaal.ruw)
        ref = referenties[nr]
        eind_regels = regels(beste)
        snel_regels = regels(snel) if snel else [""] * len(ref)
        alle_eind += eind_regels
        alle_snel += snel_regels
        alle_ref += ref
        chrf_r = chrf(eind_regels, ref)
        rapport.append(f"\n### {r['titel']} ({r['taal']}) — {duur:.1f} s, {goed}/{len(taalmodel.vertaal.ruw)} regels van het taalmodel,"
                       f" chrF {chrf_r:.1f}\n")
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
            rapport.append(f"  - referentie: {ref[i]}")
        if goed < len(taalmodel.vertaal.ruw):
            # niet alles kwam door: het ruwe antwoord erbij, om te zien wat het model terugstuurde
            for tekst in taalmodel.vertaal.antwoorden:
                rapport.append("\n<details><summary>Ruw antwoord van het model</summary>\n\n~~~~\n" + tekst + "\n~~~~\n</details>\n")
    c_snel, c_eind = chrf(alle_snel, alle_ref), chrf(alle_eind, alle_ref)
    mem = geheugen_llama()
    geheugen = mem.get("VmHWM")
    grootte = round(os.path.getsize(a.model_pad) / 1e9, 2) if a.model_pad and os.path.exists(a.model_pad) else None
    rapport.append(f"\nTotaal {totaal_t:.0f} s; {n_goed} van {n_alles} regels van het taalmodel goedgekeurd"
                   f"{f'; {mislukt} recepten mislukt' if mislukt else ''}.\n")
    rapport.append(f"chrF tegen de referentie: snelle vertaling {c_snel:.1f}, met dit taalmodel {c_eind:.1f}.\n")
    rapport.append(f"Geheugen van llama-server op zijn hoogst: {geheugen} MB (nu eigen geheugen {mem.get('RssAnon')} MB, "
                   f"modelbestand {mem.get('RssFile')} MB); model {grootte} GB; stijl {taalmodel.stijl()}.\n")
    if a.json:
        json.dump({"naam": a.naam, "stijl": taalmodel.stijl(), "tijd_s": round(totaal_t), "goed": n_goed, "alles": n_alles,
                   "mislukt": mislukt, "chrf_snel": round(c_snel, 2), "chrf_eind": round(c_eind, 2),
                   "geheugen_mb": geheugen, "anon_mb": mem.get("RssAnon"), "bestand_mb": mem.get("RssFile"),
                   "model_gb": grootte, "kernen": os.cpu_count()},
                  open(a.json, "w", encoding="utf-8"))
    open(a.uit, "w", encoding="utf-8").write("\n".join(rapport))
    print("\n".join(rapport))


if __name__ == "__main__":
    main()
