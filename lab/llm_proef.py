"""Lokale taalmodellen als receptvertaler vergelijken, op een gewone processor (CTranslate2, int8).

  python3 lab/llm_proef.py HF_ID [--uit rapport.md] [--modus geheel,regel]

Zet het model om naar CTranslate2 int8, vertaalt de recepten uit lab/llm_zinnen.json naar het Nederlands
en schrijft per regel bron en vertaling weg, met de snelheid. Draait in de workflow 'Lab - taalmodellen'.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

TAALNAAM = {"en": "Engels", "de": "Duits", "fr": "Frans", "es": "Spaans", "it": "Italiaans", "nl": "Nederlands"}

INSTRUCTIE = (
    "Je bent een ervaren Nederlandse kookboekredacteur. Vertaal het recept hieronder uit het {taal} naar natuurlijk, "
    "vloeiend Nederlands, zoals het in een goed Nederlands kookboek zou staan. Vertaal de betekenis, niet woord voor "
    "woord: gebruik de gangbare Nederlandse keukentermen (bijvoorbeeld 'skinless' = zonder vel, 'lightly beaten egg' = "
    "losgeklopt ei, 'ground beef' = rundergehakt, 'shape into logs' = vorm er langwerpige rolletjes van). "
    "Houd alle getallen, hoeveelheden, maten en temperaturen precies gelijk. Elke regel begint met een nummer tussen "
    "haken; geef elke regel terug met hetzelfde nummer en alleen de vertaling, zonder uitleg."
)

REGEL = (
    "Vertaal deze regel uit het recept '{titel}' uit het {taal} naar natuurlijk Nederlands, zoals in een goed "
    "Nederlands kookboek. Vertaal de betekenis, niet woord voor woord, en houd getallen en maten gelijk. "
    "Geef alleen de vertaling.\n\n{regel}"
)


def zet_om(hf_id, doel):
    if os.path.exists(os.path.join(doel, "model.bin")):
        return
    subprocess.run(["ct2-transformers-converter", "--model", hf_id, "--output_dir", doel, "--quantization", "int8",
                    "--low_cpu_mem_usage", "--force"], check=True)


def eind_tokens(tok):
    kandidaten = [tok.eos_token, "<|im_end|>", "<end_of_turn>", "<|eot_id|>", "<|end|>", "</s>"]
    vocab = tok.get_vocab()
    return [t for t in dict.fromkeys(kandidaten) if t and t in vocab]


def chat(tok, tekst):
    try:
        ids = tok.apply_chat_template([{"role": "user", "content": tekst}], add_generation_prompt=True, tokenize=True)
        if hasattr(ids, "keys"):
            ids = ids["input_ids"]
        if ids and isinstance(ids[0], list):
            ids = ids[0]
    except Exception:  # noqa: BLE001  (model zonder chatsjabloon)
        ids = tok.encode(tekst + "\n\n")
    return tok.convert_ids_to_tokens(ids)


TAAL_EN = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "nl": "Dutch"}


def vertaal_gemmax(gen, tok, recept, eind):
    """GemmaX2 is getraind op een vaste vertaalvraag per zin (geen chat)."""
    regels = regels_van(recept)
    bron = TAAL_EN[recept["taal"]]
    prompts = [tok.convert_ids_to_tokens(tok.encode(f"Translate this from {bron} to Dutch:\n{bron}: {t}\nDutch:")) for _, t in regels]
    t0 = time.time()
    res = gen.generate_batch(prompts, max_length=300, sampling_topk=1, repetition_penalty=1.05,
                             include_prompt_in_result=False, end_token=eind, max_batch_size=8)
    duur = time.time() - t0
    out = [tok.decode(r.sequences_ids[0], skip_special_tokens=True).strip().split("\n")[0] for r in res]
    return out, duur, sum(len(r.sequences_ids[0]) for r in res), sum(map(len, prompts))


def regels_van(recept):
    uit = [("titel", recept["titel"])]
    uit += [("ingr", x) for x in recept["ingr"]]
    uit += [("stap", x) for x in recept["stap"]]
    return uit


def vertaal_geheel(gen, tok, recept, eind):
    regels = regels_van(recept)
    tekst = INSTRUCTIE.format(taal=TAALNAAM[recept["taal"]]) + "\n\n" + "\n".join(f"[{i + 1}] {t}" for i, (_, t) in enumerate(regels))
    prompt = chat(tok, tekst)
    t0 = time.time()
    res = gen.generate_batch([prompt], max_length=1600, sampling_topk=1, repetition_penalty=1.05,
                             include_prompt_in_result=False, end_token=eind)
    ids = res[0].sequences_ids[0]
    duur = time.time() - t0
    uit = tok.decode(ids, skip_special_tokens=True)
    per = {}
    for ln in uit.splitlines():
        m = re.match(r"^\s*\[?(\d{1,3})[\].)]\s*(.*)$", ln)
        if m:
            per[int(m.group(1))] = m.group(2).strip()
    return [per.get(i + 1, "∅") for i in range(len(regels))], duur, len(ids), len(prompt)


def vertaal_regels(gen, tok, recept, eind):
    regels = regels_van(recept)
    prompts = [chat(tok, REGEL.format(titel=recept["titel"], taal=TAALNAAM[recept["taal"]], regel=t)) for _, t in regels]
    t0 = time.time()
    res = gen.generate_batch(prompts, max_length=300, sampling_topk=1, repetition_penalty=1.05,
                             include_prompt_in_result=False, end_token=eind, max_batch_size=8)
    duur = time.time() - t0
    out = [tok.decode(r.sequences_ids[0], skip_special_tokens=True).strip().split("\n")[0] for r in res]
    return out, duur, sum(len(r.sequences_ids[0]) for r in res), sum(map(len, prompts))


def proef_madlad(hf_id, doel, recepten, rapport):
    import ctranslate2
    import sentencepiece as spm
    from huggingface_hub import hf_hub_download
    zet_om(hf_id, doel)
    sp = spm.SentencePieceProcessor(model_file=hf_hub_download(hf_id, "spiece.model"))
    tr = ctranslate2.Translator(doel, device="cpu", compute_type="int8", intra_threads=os.cpu_count())
    for r in recepten:
        regels = regels_van(r)
        t0 = time.time()
        res = tr.translate_batch([sp.encode("<2nl> " + t, out_type=str) for _, t in regels], beam_size=4, max_batch_size=16)
        duur = time.time() - t0
        uit = [sp.decode(x.hypotheses[0]) for x in res]
        schrijf(rapport, r, "zinnen", regels, uit, duur, sum(len(x.hypotheses[0]) for x in res), 0)


def schrijf(rapport, recept, modus, regels, uit, duur, n_uit, n_in):
    rapport.append(f"\n### {recept['titel']} ({recept['taal']}) — {modus}: {duur:.1f} s, {n_uit} tokens uit"
                   + (f" ({n_uit / max(duur, 0.01):.1f}/s)" if n_uit else "") + (f", {n_in} tokens in" if n_in else "") + "\n")
    for (soort, bron), v in zip(regels, uit):
        rapport.append(f"- `{soort}` {bron}\n  → **{v}**")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hf_id")
    ap.add_argument("--uit", default="rapport.md")
    ap.add_argument("--modus", default="geheel,regel")
    ap.add_argument("--map", default="/tmp/ct2")
    a = ap.parse_args()
    recepten = json.load(open(os.path.join(os.path.dirname(__file__), "llm_zinnen.json"), encoding="utf-8"))["recepten"]
    doel = os.path.join(a.map, a.hf_id.replace("/", "--"))
    rapport = [f"## {a.hf_id}\n", f"Processor: {os.cpu_count()} kernen\n"]
    t_start = time.time()
    try:
        if "madlad" in a.hf_id.lower():
            proef_madlad(a.hf_id, doel, recepten, rapport)
        else:
            import ctranslate2
            from transformers import AutoTokenizer
            tok = AutoTokenizer.from_pretrained(a.hf_id)
            zet_om(a.hf_id, doel)
            tok.save_pretrained(doel)
            grootte = sum(os.path.getsize(os.path.join(doel, f)) for f in os.listdir(doel)) / 1e9
            rapport.append(f"Omgezet: {grootte:.2f} GB op schijf (int8)\n")
            gen = ctranslate2.Generator(doel, device="cpu", compute_type="int8", intra_threads=os.cpu_count())
            eind = eind_tokens(tok)
            for r in recepten:
                for modus in (["zin"] if "gemmax" in a.hf_id.lower() else a.modus.split(",")):
                    f = {"geheel": vertaal_geheel, "regel": vertaal_regels, "zin": vertaal_gemmax}[modus]
                    uit, duur, n_uit, n_in = f(gen, tok, r, eind)
                    schrijf(rapport, r, modus, regels_van(r), uit, duur, n_uit, n_in)
    except Exception as e:  # noqa: BLE001
        rapport.append(f"\n**MISLUKT:** {type(e).__name__}: {e}\n")
    rapport.append(f"\nTotaal {time.time() - t_start:.0f} s\n")
    open(a.uit, "w", encoding="utf-8").write("\n".join(rapport))
    print("\n".join(rapport))
    shutil.rmtree(os.path.expanduser("~/.cache/huggingface"), ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
