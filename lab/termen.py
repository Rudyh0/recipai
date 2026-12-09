"""Terminologietest voor de vertaler: echte Engelse receptzinnen met typische keukentermen.

Per term staat welke Nederlandse vertalingen goed zijn. Zo meten we of de vertaler keukentaal spreekt
("toss" is "hussel/schep om", niet "gooi"; "brush" is "bestrijk", niet "borstel").

  python lab/termen.py <map met recipe-scrapers testdata of corpus> [aantal per term]
"""

import glob
import json
import os
import random
import re
import sys

# term (regex in het Engels) -> goede Nederlandse vertalingen (regex)
TERMEN = {
    r"\bwhisk(?:ing)?\b(?! attachment)": r"klop|klopt|klop|garde|roer|meng|kloppen",
    r"\btoss(?:ing)?\b": r"hussel|schep\w* .*om|omschepp|meng|husselen|omscheppen|schud|bedek",
    r"\bbrush(?:ing)?\b(?! off)": r"bestrijk|bestrijken|insmer|smeer|kwast|besmeer",
    r"\bdrizzle\b": r"besprenkel|sprenkel|druppel|scheutje|giet .*over|beetje",
    r"\b(?:lightly |well-|generously )?floured\b": r"bloem|bebloemd|bestoven",
    r"\bfold (?:in|through)\b": r"spatel|schep|voorzichtig|vouw .*door|meng",
    r"\bsimmer(?:ing)?\b": r"sudder|zacht|pruttel|zachtjes|laag vuur|stoven",
    r"\bsaut[ée](?:ed|ing)?\b": r"fruit|bak|sauteer|smoor|sauté",
    r"\bset aside\b": r"apart|opzij|zet .* weg|aan de kant",
    r"\bpreheat(?:ed)?\b": r"voor|voorverwarm",
    r"\bknead(?:ing)?\b": r"kneed|kneden",
    r"\bgrease[ds]?\b(?! ?proof)": r"vet|invet|ingevet",
    r"\bline (?:a|the|two|2|an)\b": r"bekleed|beleg|leg .*bakpapier|bedek",
    r"\bseason(?: well)? (?:with|to)\b": r"op smaak|kruid|breng .* smaak",
    r"\bgarnish\b": r"garneer|garnering|versier",
    r"\bminced\b": r"fijngehakt|fijn gehakt|geperst|fijngesneden|fijn gesneden",
    r"\bdiced\b": r"blokjes|dobbelsteen",
    r"\bsear\b": r"schroei|aanbrad|braad .*aan|bruin|dichtschroeien|bak .*aan",
    r"\bbroil(?:er)?\b": r"grill|gril",
    r"\bsift(?:ed)?\b": r"zeef|gezeefd|zeven",
    r"\bskillet\b": r"koekenpan|pan",
    r"\bsaucepan\b": r"steelpan|pan",
    r"\bbaking sheet\b": r"bakplaat|bakblik",
    r"\bparchment(?: paper)?\b": r"bakpapier",
    r"\bheavy (?:whipping )?cream\b": r"slagroom|room",
    r"\bbaking soda\b": r"zuiveringszout|baking soda|natriumbicarbonaat",
    r"\ball[- ]purpose flour\b": r"\bbloem\b",
    r"\bkosher salt\b": r"zout",
    r"\b(?:scallions?|green onions?)\b": r"lente-?ui",
    r"\bcilantro\b": r"koriander",
    r"\bzucchini\b": r"courgette",
    r"\beggplant\b": r"aubergine",
    r"\bbell peppers?\b": r"paprika",
    r"\bcorn ?starch\b": r"maizena|maïzena|maiszetmeel|maïszetmeel",
    r"\b(?:confectioners'?|powdered) sugar\b": r"poedersuiker",
    r"\brefrigerate\b": r"koelkast|koel",
    r"\broom temperature\b": r"kamertemperatuur",
    r"\bgolden brown\b": r"goudbruin",
    r"\bstir(?:ring)?\b": r"roer|roeren|meng",
    r"\bcream (?:the )?butter\b": r"klop|romig|room",
    r"\bbeat(?: in)?\b": r"klop|kloppen|mix|meng",
    r"\bdrain(?:ed)?\b": r"giet .*af|afgieten|laat .*uitlekken|uitgelekt|afgegoten|afgieten|uitlekken",
    r"\bchop(?:ped)?\b": r"hak|gehakt|snij|gesneden|snipper",
}


def verzamel(map_, per_term, seed=5):
    zinnen = []
    for f in sorted(glob.glob(os.path.join(map_, "*", "*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except ValueError:
            continue
        if not (d.get("language") or "en").lower().startswith("en"):
            continue
        for s in d.get("instructions_list") or []:
            if 25 < len(s) < 260:
                zinnen.append(s)
    rng = random.Random(seed)
    rng.shuffle(zinnen)
    gekozen, tel = [], {t: 0 for t in TERMEN}
    for z in zinnen:
        hits = [t for t in TERMEN if re.search(t, z, re.I)]
        if any(tel[t] < per_term for t in hits):
            gekozen.append(z)
            for t in hits:
                tel[t] += 1
    return gekozen


def score(zinnen, vertalingen):
    goed = fout = 0
    per_term = {}
    fouten = []
    for z, v in zip(zinnen, vertalingen):
        for t, ok in TERMEN.items():
            if re.search(t, z, re.I):
                hit = bool(re.search(ok, v, re.I))
                per_term.setdefault(t, [0, 0])[0 if hit else 1] += 1
                if hit:
                    goed += 1
                else:
                    fout += 1
                    fouten.append((t, z, v))
    return goed / max(1, goed + fout), per_term, fouten


if __name__ == "__main__":
    print(len(verzamel(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 6)))
