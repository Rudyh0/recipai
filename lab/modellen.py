"""Vertaalmodellen voor RecipAI klaarmaken (draait in GitHub Actions, zie .github/workflows/lab-modellen.yml).

  python lab/modellen.py lijst                      welke OPUS-MT-modellen zijn er (naar nl en en)?
  python lab/modellen.py bouw "id1,id2,..." --uit dist
                                                    omzetten naar CTranslate2 int8, testen en inpakken

De modellen zijn OPUS-MT (Universiteit van Helsinki, licentie CC-BY 4.0). Na het omzetten draaien ze
helemaal op de eigen server van RecipAI: er gaat geen tekst naar een andere partij.
"""

import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import time

TALEN = "nl en de fr es it pt sv da no nb fi pl cs sk hu ro ru uk el tr ja zh ko ar he id vi th hr sl sr bg lt lv et is ca gl".split()

TESTZINNEN = {
    "en": ["Preheat the oven to 350°F and line a baking sheet with parchment paper.",
           "Whisk the flour, baking soda and salt together in a large bowl.",
           "2 cups all-purpose flour", "1 cup packed light brown sugar", "3 cloves garlic, minced",
           "Fold in the chocolate chips; the dough will be very soft.",
           "Bake for 11-12 minutes, until the edges are golden brown.",
           "Season with salt and pepper to taste and serve immediately."],
    "nl": ["Verwarm de oven voor op 180 °C.", "Snijd de ui en de knoflook fijn.", "250 g bloem", "Bak de pannenkoeken goudbruin."],
    "de": ["Den Backofen auf 180 Grad vorheizen.", "Die Zwiebel schälen und fein würfeln.", "200 g Mehl", "Alles gut verrühren und 20 Minuten backen."],
    "fr": ["Préchauffez le four à 180 °C.", "Épluchez et émincez l'oignon.", "200 g de farine", "Mélangez bien et laissez cuire 20 minutes."],
    "es": ["Precalienta el horno a 180 °C.", "Pela y pica la cebolla.", "200 g de harina", "Mezcla bien y hornea durante 20 minutos."],
    "it": ["Preriscaldate il forno a 180 °C.", "Sbucciate e tritate la cipolla.", "200 g di farina", "Mescolate bene e cuocete per 20 minuti."],
}


def lijst():
    from huggingface_hub import list_models
    namen = sorted(m.id for m in list_models(author="Helsinki-NLP", search="opus-mt", limit=None))
    print(f"{len(namen)} modellen van Helsinki-NLP")
    rx = re.compile(r"opus-mt-(?:tc-big-|tc-base-)?([a-zA-Z_]+)-([a-zA-Z_]+)$")
    keep = []
    for n in namen:
        m = rx.search(n)
        if not m:
            continue
        src, tgt = m.group(1), m.group(2)
        if tgt in ("nl", "en", "gmw", "gem") or src in ("nl",) or (src in ("en",) and tgt in ("nl", "gmw", "gem")):
            if src in TALEN or src in ("mul", "gem", "gmw", "roa", "ROMANCE", "sla", "zle", "zls", "zlw", "itc", "fiu", "urj", "grk", "sem", "trk", "jpn", "zho", "kor", "cmn", "deu", "fra", "spa", "ita", "por", "pol", "ces", "slk", "hun", "rus", "ukr", "ell", "tur", "swe", "dan", "nor", "fin", "nld", "eng") or "tc-big" in n:
                keep.append(n)
    for n in keep:
        print("MODEL", n)


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _naam(hf_id):
    m = re.search(r"opus-mt-(?:(tc-big|tc-base)-)?([A-Za-z_]+)-([A-Za-z_]+)$", hf_id)
    soort = (m.group(1) or "base").replace("tc-", "")
    return f"{m.group(2)}-{m.group(3)}" + ("" if soort == "base" else f"-{soort}"), m.group(2), m.group(3)


def bouw(ids, uit):
    import ctranslate2
    import sentencepiece as spm
    from ctranslate2.converters import TransformersConverter
    from huggingface_hub import hf_hub_download, list_repo_files

    os.makedirs(uit, exist_ok=True)
    manifest = {"gemaakt": time.strftime("%Y-%m-%d"), "modellen": []}
    oud = os.path.join(uit, "manifest.json")
    if os.path.exists(oud):  # aanvullen op een eerdere bouw (die in de release staat)
        manifest["modellen"] = json.load(open(oud))["modellen"]
    for hf_id in [x.strip() for x in ids.split(",") if x.strip()]:
        naam, src, tgt = _naam(hf_id)
        doel = os.path.join(uit, naam)
        print(f"\n===== {hf_id} -> {naam}", flush=True)
        try:
            files = list_repo_files(hf_id)
            extra = [f for f in ("source.spm", "target.spm", "README.md") if f in files]
            TransformersConverter(hf_id, copy_files=extra).convert(doel, quantization="int8", force=True)
        except Exception as e:  # noqa: BLE001
            print(f"OVERGESLAGEN {hf_id}: {e}", flush=True)
            shutil.rmtree(doel, ignore_errors=True)
            continue
        # Modellen met meerdere doeltalen willen een doeltaal-token voorop (bijv. >>nld<<)
        doeltokens = []
        readme = os.path.join(doel, "README.md")
        if os.path.exists(readme):
            txt = open(readme, encoding="utf-8", errors="replace").read()
            if tgt not in ("en", "nl"):
                doeltokens = sorted(set(re.findall(r">>(\w{3})<<", txt)))
            os.remove(readme)
        prefix = ">>nld<<" if "nld" in doeltokens else ""
        meta = {"hf_id": hf_id, "bron": src, "doel": tgt, "doeltokens": doeltokens, "prefix": prefix,
                "licentie": "CC-BY-4.0 (OPUS-MT, University of Helsinki)"}
        json.dump(meta, open(os.path.join(doel, "recipai.json"), "w"), indent=1)

        # Proeven
        tr = ctranslate2.Translator(doel, device="cpu", compute_type="int8")
        sp_s = spm.SentencePieceProcessor(model_file=os.path.join(doel, "source.spm"))
        sp_t = spm.SentencePieceProcessor(model_file=os.path.join(doel, "target.spm"))
        zinnen = TESTZINNEN.get(src, TESTZINNEN["en"])[:6]
        t0 = time.time()
        toks = [([prefix] if prefix else []) + sp_s.encode(z, out_type=str) + ["</s>"] for z in zinnen]
        res = tr.translate_batch(toks, beam_size=4, max_decoding_length=200)
        dur = time.time() - t0
        for z, r in zip(zinnen, res):
            print(f"  {z}\n    -> {sp_t.decode(r.hypotheses[0])}", flush=True)
        print(f"  ({dur:.2f} s voor {len(zinnen)} zinnen)", flush=True)

        tgz = os.path.join(uit, f"{naam}.tar.gz")
        with tarfile.open(tgz, "w:gz") as t:
            t.add(doel, arcname=naam)
        size = os.path.getsize(tgz)
        manifest["modellen"] = [m for m in manifest["modellen"] if m["naam"] != naam]
        manifest["modellen"].append({"naam": naam, "bron": src, "doel": tgt, "hf_id": hf_id, "doeltokens": doeltokens,
                                     "bestand": f"{naam}.tar.gz", "grootte": size, "sha256": _sha(tgz)})
        print(f"  ingepakt: {size / 1e6:.1f} MB", flush=True)
        shutil.rmtree(doel)
    json.dump(manifest, open(os.path.join(uit, "manifest.json"), "w"), indent=1)
    print("\nMANIFEST", json.dumps(manifest))


if __name__ == "__main__":
    if sys.argv[1] == "lijst":
        lijst()
    else:
        bouw(sys.argv[2], sys.argv[sys.argv.index("--uit") + 1] if "--uit" in sys.argv else "dist")
