// Maten lezen, omrekenen en netjes tonen.
// Werkt in de browser en in Node (voor de tests).

const FRAC_CHARS = { '½': 0.5, '⅓': 1 / 3, '⅔': 2 / 3, '¼': 0.25, '¾': 0.75, '⅕': 0.2, '⅖': 0.4, '⅗': 0.6, '⅘': 0.8, '⅙': 1 / 6, '⅚': 5 / 6, '⅛': 0.125, '⅜': 0.375, '⅝': 0.625, '⅞': 0.875 };
const FC = Object.keys(FRAC_CHARS).join('');
const NUM = `(?:\\d+\\s+\\d+\\s*\\/\\s*\\d+|\\d+\\s*[${FC}]|\\d+\\s*\\/\\s*\\d+|[${FC}]|\\d+(?:[.,]\\d+)?)`;

// Eenheden. f = factor naar de basis (ml, g of cm). sys = welk stelsel.
export const UNITS = {
  cup:    { kind: 'vol', f: 240, sys: 'us', frac: true, a: ['cups', 'cup', 'c.', 'c', 'kopjes', 'kopje', 'bekers', 'beker', 'Tassen', 'Tasse', 'tasses', 'tasse', 'tazas', 'taza', 'tazze', 'tazza', 'xícaras', 'xícara', 'szklanki', 'szklanka', 'szklanek', 'hrnek', 'hrnky'], nl: ['cup', 'cups'], en: ['cup', 'cups'] },
  tbsp:   { kind: 'vol', f: 15, sys: 'both', frac: true, a: ['tablespoons', 'tablespoon', 'tbsps', 'tbsp.', 'tbsp', 'tbs.', 'tbs', 'tbl.', 'tbl', 'T', 'Tb', 'eetlepels', 'eetlepel', 'eetl.', 'eetl', 'el.', 'el', 'EL', 'Essl.', 'EL.', 'Esslöffel', 'cucharadas', 'cucharada', 'cucchiai', 'cucchiaio', 'colheres de sopa', 'colher de sopa', 'cuillères à soupe', 'cuillère à soupe', 'c. à soupe', 'c.à.s.', 'c.à.s', 'c. à s.', 'c. à s', 'cuil. à soupe', 'càs', 'c.a.s.', 'c.a.s', 'łyżki', 'łyżka', 'łyżek', 'evőkanál', 'ek', 'lžíce', 'lžic'], nl: ['el', 'el'], en: ['tbsp', 'tbsp'] },
  tsp:    { kind: 'vol', f: 5, sys: 'both', frac: true, a: ['teaspoons', 'teaspoon', 'tsps', 'tsp.', 'tsp', 't', 'theelepels', 'theelepel', 'theel.', 'theel', 'tl.', 'tl', 'TL', 'Teel.', 'Teelöffel', 'cucharaditas', 'cucharadita', 'cucchiaini', 'cucchiaino', 'colheres de chá', 'colher de chá', 'cuillères à café', 'cuillère à café', 'c. à café', 'c.à.c.', 'c.à.c', 'c. à c.', 'c. à c', 'cuil. à café', 'càc', 'c.a.c.', 'c.a.c', 'łyżeczki', 'łyżeczka', 'łyżeczek', 'kávéskanál', 'kk', 'lžička', 'lžičky'], nl: ['tl', 'tl'], en: ['tsp', 'tsp'] },
  floz:   { kind: 'vol', f: 29.5735, sys: 'us', a: ['fluid ounces', 'fluid ounce', 'fl. oz.', 'fl. oz', 'fl.oz.', 'fl.oz', 'fl oz'], nl: ['fl oz', 'fl oz'], en: ['fl oz', 'fl oz'] },
  pint:   { kind: 'vol', f: 473.176, sys: 'us', frac: true, a: ['pints', 'pint', 'pt.', 'pt'], nl: ['pint', 'pints'], en: ['pint', 'pints'] },
  quart:  { kind: 'vol', f: 946.353, sys: 'us', frac: true, a: ['quarts', 'quart', 'qt.', 'qt'], nl: ['quart', 'quarts'], en: ['quart', 'quarts'] },
  gallon: { kind: 'vol', f: 3785.41, sys: 'us', frac: true, a: ['gallons', 'gallon', 'gal.', 'gal'], nl: ['gallon', 'gallons'], en: ['gallon', 'gallons'] },
  oz:     { kind: 'mass', f: 28.35, sys: 'us', a: ['ounces', 'ounce', 'oz.', 'oz'], nl: ['oz', 'oz'], en: ['oz', 'oz'] },
  lb:     { kind: 'mass', f: 453.592, sys: 'us', frac: true, a: ['pounds', 'pound', 'lbs.', 'lbs', 'lb.', 'lb'], nl: ['lb', 'lb'], en: ['lb', 'lb'] },
  stick:  { kind: 'mass', f: 113.4, sys: 'us', frac: true, a: ['sticks', 'stick'], nl: ['stick', 'sticks'], en: ['stick', 'sticks'] },
  inch:   { kind: 'len', f: 2.54, sys: 'us', frac: true, a: ['inches', 'inch', 'in.'], nl: ['inch', 'inch'], en: ['inch', 'inches'] },
  ml:     { kind: 'vol', f: 1, sys: 'metric', a: ['milliliters', 'milliliter', 'millilitres', 'millilitre', 'ml.', 'ml', 'mL'], nl: ['ml', 'ml'], en: ['ml', 'ml'] },
  cl:     { kind: 'vol', f: 10, sys: 'metric', a: ['centiliters', 'centiliter', 'cl.', 'cl'], nl: ['cl', 'cl'], en: ['cl', 'cl'] },
  dl:     { kind: 'vol', f: 100, sys: 'metric', a: ['deciliters', 'deciliter', 'dl.', 'dl'], nl: ['dl', 'dl'], en: ['dl', 'dl'] },
  l:      { kind: 'vol', f: 1000, sys: 'metric', a: ['liters', 'liter', 'litres', 'litre', 'ltr.', 'ltr', 'l.', 'l', 'L'], nl: ['l', 'l'], en: ['l', 'l'] },
  mg:     { kind: 'mass', f: 0.001, sys: 'metric', a: ['milligrams', 'milligram', 'mg.', 'mg'], nl: ['mg', 'mg'], en: ['mg', 'mg'] },
  g:      { kind: 'mass', f: 1, sys: 'metric', a: ['grammes', 'gramme', 'grams', 'gram', 'gr.', 'gr', 'g.', 'g'], nl: ['g', 'g'], en: ['g', 'g'] },
  dkg:    { kind: 'mass', f: 10, sys: 'metric', a: ['dkg', 'dag'], nl: ['dkg', 'dkg'], en: ['dkg', 'dkg'] },
  kg:     { kind: 'mass', f: 1000, sys: 'metric', a: ["kilo's", 'kilograms', 'kilogram', 'kilos', 'kilo', 'kg.', 'kg'], nl: ['kg', 'kg'], en: ['kg', 'kg'] },
  cm:     { kind: 'len', f: 1, sys: 'metric', a: ['centimeters', 'centimeter', 'centimetres', 'centimetre', 'cm.', 'cm'], nl: ['cm', 'cm'], en: ['cm', 'cm'] },
  mm:     { kind: 'len', f: 0.1, sys: 'metric', a: ['millimeters', 'millimeter', 'mm.', 'mm'], nl: ['mm', 'mm'], en: ['mm', 'mm'] },
};

// Aliassen waar hoofdletters ertoe doen (T = eetlepel, t = theelepel).
const CASE_SENSITIVE = new Set(['T', 'Tb', 't', 'EL', 'TL', 'L', 'mL', 'EL.', 'Essl.', 'Teel.']);
// In lopende tekst (bereiding) slaan we korte, dubbelzinnige afkortingen over.
const TEXT_UNSAFE = new Set(['c', 'c.', 'T', 't', 'Tb', 'l', 'l.', 'L', 'in.', 'g.', 'gr', 'gr.', 'el', 'el.', 'tl', 'tl.', 'pt', 'pt.', 'qt', 'qt.', 'gal', 'gal.', 'stick', 'sticks']);

const ALIASES = [];
for (const [key, u] of Object.entries(UNITS)) for (const a of u.a) ALIASES.push([a, key]);
ALIASES.sort((x, y) => y[0].length - x[0].length);

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const ALIAS_ALT = ALIASES.map(([a]) => esc(a)).join('|');
// Na een eenheid moet een spatie, leesteken of het einde komen (dus "g" in "garlic" telt niet).
const UNIT_END = `(?=$|[\\s,;:)\\]/.!?-])`;
const RANGE_SEP = `\\s*(?:-|–|—|to|tot|à|or|of)\\s*`;
const LINE_RE = new RegExp(`^\\s*(?:(about|approx\\.?|ca\\.?|circa|ongeveer|±|~)\\s*)?(${NUM})(?:${RANGE_SEP}(${NUM}))?\\s*(?:(${ALIAS_ALT})${UNIT_END})?\\s*(.*)$`, 'i');

function lookupUnit(token) {
  if (!token) return null;
  for (const [a, key] of ALIASES) {
    if (CASE_SENSITIVE.has(a) ? a === token : a.toLowerCase() === token.toLowerCase()) return key;
  }
  return null;
}

export function parseNumber(s) {
  if (s == null) return null;
  s = String(s).trim();
  let m;
  if ((m = s.match(/^(\d+)\s+(\d+)\s*\/\s*(\d+)$/))) return +m[1] + +m[2] / +m[3];
  if ((m = s.match(new RegExp(`^(\\d+)\\s*([${FC}])$`)))) return +m[1] + FRAC_CHARS[m[2]];
  if ((m = s.match(/^(\d+)\s*\/\s*(\d+)$/))) return +m[2] ? +m[1] / +m[2] : null;
  if (FRAC_CHARS[s] != null) return FRAC_CHARS[s];
  if (/^\d+(?:[.,]\d+)?$/.test(s)) return parseFloat(s.replace(',', '.'));
  return null;
}

// "2 1/4 cups (281g) all-purpose flour" -> { qty: 2.25, unit: 'cup', rest: '(281g) all-purpose flour' }
export function parseIngredient(line) {
  const raw = String(line || '').trim();
  const m = raw.match(LINE_RE);
  if (!m) return { raw, qty: null, qty2: null, unit: null, rest: raw, approx: '' };
  const qty = parseNumber(m[2]);
  const qty2 = m[3] ? parseNumber(m[3]) : null;
  let unit = m[4] ? lookupUnit(m[4]) : null;
  let rest = (m[5] || '').replace(/^\.\s*/, '').trim();
  if (m[4] && !unit) rest = (m[4] + ' ' + rest).trim();
  // "1 stick" is alleen een maat bij boter; een kaneelstokje blijft een kaneelstokje.
  if (unit === 'stick' && !/butter|boter|margarine/i.test(rest)) { rest = (m[4] + ' ' + rest).trim(); unit = null; }
  // "1 t" zonder iets erna is geen theelepel.
  if (qty == null) return { raw, qty: null, qty2: null, unit: null, rest: raw, approx: '' };
  return { raw, qty, qty2, unit, rest, approx: m[1] || '' };
}

// ----------------------------------------------------------------------------- dichtheden (gram per US cup)

const DENSITY = [
  [/almond (?:flour|meal)|amandelmeel/i, 96],
  [/coconut flour|kokosmeel/i, 112],
  [/bread flour|broodmeel/i, 127],
  [/whole[- ]wheat|volkoren/i, 120],
  [/corn ?starch|corn ?flour|maizena|maïzena|maïszetmeel|maiszetmeel/i, 128],
  [/powdered sugar|icing sugar|confectioners|poedersuiker/i, 120],
  [/brown sugar|bruine suiker|basterdsuiker|rietsuiker|muscovado/i, 213],
  [/\bsugar|suiker|zucker|sucre|azúcar|azucar|zucchero|açúcar/i, 200],
  [/peanut butter|pindakaas/i, 258],
  [/\bbutter|roomboter|\bboter\b|margarine|beurre|mantequilla|\bburro\b|manteiga/i, 227],
  [/shortening/i, 205],
  [/cream cheese|roomkaas|philadelphia/i, 230],
  [/parmesan|parmezaan|pecorino/i, 100],
  [/cheese|\bkaas/i, 113],
  [/cocoa|cacao/i, 85],
  [/chocolate|chocolade/i, 170],
  [/honey|honing/i, 340],
  [/maple|ahorn/i, 320],
  [/molasses|melasse/i, 337],
  [/\bjam\b|jelly|preserves/i, 320],
  [/rolled oats|\boats\b|havermout|haver/i, 90],
  [/quinoa/i, 170],
  [/couscous/i, 175],
  [/\brice\b|rijst/i, 185],
  [/panko/i, 50],
  [/bread ?crumbs|paneermeel/i, 108],
  [/almonds|amandelen/i, 143],
  [/walnut|pecan|nuts|noten|cashew|hazelnut|hazelno/i, 120],
  [/raisins|rozijnen|cranberries|dried fruit/i, 150],
  [/coconut|kokos/i, 85],
  [/yogh?urt|kwark/i, 245],
  [/sour cream|zure room|crème fraîche|creme fraiche/i, 240],
  [/blueberr|bosbes|raspberr|framboz|berries|bessen/i, 148],
  [/\bsalt\b|\bzout\b/i, 273],
  [/flour|bloem|\bmeel\b|tarwemeel|zelfrijzend|patentbloem|\bmehl\b|farine|harina|farina|farinha/i, 125],
];
const SOLID = /butter|boter|margarine|cream cheese|roomkaas|sour cream|zure room|cr[eè]me fra[iî]che|ice cream|kwark|yogh?urt|peanut|pindakaas|creamer/i;
const LIQUID = /water|milk|melk|cream|room|broth|stock|bouillon|fond|\boil\b|olie|juice|sap|wine|wijn|vinegar|azijn|beer|bier|sauce|saus|syrup|siroop|buttermilk|karnemelk/i;

export function densityFor(name) {
  if (!name || (LIQUID.test(name) && !SOLID.test(name))) return null;
  for (const [re, d] of DENSITY) if (re.test(name)) return d;
  return null;
}

// ----------------------------------------------------------------------------- getallen tonen

const COARSE = [[0, ''], [1 / 4, '¼'], [1 / 3, '⅓'], [1 / 2, '½'], [2 / 3, '⅔'], [3 / 4, '¾'], [1, '']];
const FRACS = [[0, ''], [1 / 8, '⅛'], [1 / 4, '¼'], [1 / 3, '⅓'], [3 / 8, '⅜'], [1 / 2, '½'], [5 / 8, '⅝'], [2 / 3, '⅔'], [3 / 4, '¾'], [7 / 8, '⅞'], [1, '']];

export function formatFraction(v, coarse = false) {
  if (v <= 0) return '0';
  if (v < 0.1) return formatDecimal(v, 'en', 2);
  let whole = Math.floor(v);
  const rest = v - whole;
  let best = FRACS[0], diff = Infinity;
  for (const f of (coarse && v >= 0.24 ? COARSE : FRACS)) { const d = Math.abs(rest - f[0]); if (d < diff) { diff = d; best = f; } }
  if (best[0] === 1) { whole += 1; best = FRACS[0]; }
  if (!whole) return best[1] || '0';
  return best[1] ? `${whole} ${best[1]}` : String(whole);
}

export function formatDecimal(v, lang, maxDec = 1) {
  const p = Math.pow(10, maxDec);
  const r = Math.round(v * p) / p;
  let s = String(r);
  if (lang === 'nl') s = s.replace('.', ',');
  return s;
}

function nice(v) {
  // Afronden zoals een kok dat zou doen.
  if (v < 1) return Math.round(v * 10) / 10;
  if (v < 10) return Math.round(v * 2) / 2;
  if (v < 50) return Math.round(v);
  if (v < 250) return Math.round(v / 5) * 5;
  if (v < 1000) return Math.round(v / 10) * 10;
  return Math.round(v / 50) * 50;
}

function plainRound(v) {
  if (v < 10) return Math.round(v * 10) / 10;
  if (v < 100) return Math.round(v * 2) / 2;
  return Math.round(v);
}

// ----------------------------------------------------------------------------- omrekenen

function toMetric(q, unit, name) {
  const u = UNITS[unit];
  if (!u || u.sys !== 'us') return null;
  if (u.kind === 'len') return { q: q * u.f, unit: 'cm', nice: 'cm' };
  if (u.kind === 'mass') {
    return { q: q * u.f, unit: 'g', nice: true };
  }
  // volume
  const ml = q * u.f;
  if (unit === 'cup' || unit === 'pint' || unit === 'quart') {
    const d = densityFor(name);
    if (d) {
      return { q: (ml / UNITS.cup.f) * d, unit: 'g', nice: true };
    }
  }
  return { q: ml, unit: 'ml', nice: true };
}

function cupsOrSpoons(cups) {
  if (cups >= 0.24) return cups > 16 ? { q: cups / 4, unit: 'quart' } : { q: cups, unit: 'cup' };
  const tbsp = cups * 16;
  if (tbsp >= 0.95) return { q: tbsp, unit: 'tbsp' };
  return { q: tbsp * 3, unit: 'tsp' };
}

function toUS(q, unit, name) {
  const u = UNITS[unit];
  if (!u || u.sys !== 'metric') return null;
  if (u.kind === 'len') {
    const inch = (q * u.f) / 2.54;
    return { q: inch, unit: 'inch' };
  }
  if (u.kind === 'mass') {
    const g = q * u.f;
    const d = densityFor(name);
    if (d && g >= 5) return cupsOrSpoons(g / d);
    if (g < 10) return null; // een paar gram gist of zout: laat maar in gram staan
    const oz = g / UNITS.oz.f;
    if (oz >= 16) return { q: g / UNITS.lb.f, unit: 'lb' };
    return { q: oz, unit: 'oz', dec: oz < 3 ? 1 : 0 };
  }
  const ml = q * u.f;
  return cupsOrSpoons(ml / UNITS.cup.f);
}

function convert(q, unit, target, name) {
  return target === 'us' ? toUS(q, unit, name) : toMetric(q, unit, name);
}

function unitLabel(unit, q, lang) {
  const u = UNITS[unit];
  if (!u) return '';
  const pair = u[lang] || u.en;
  return q > 1.001 ? pair[1] : pair[0];
}

function formatQty(q, unit, opts, conv) {
  const u = UNITS[unit];
  if (conv && conv.dec != null) return formatDecimal(q, opts.lang, conv.dec);
  if (u && u.frac) return formatFraction(q, !['tsp', 'tbsp'].includes(unit));
  if (!unit) {
    // Stuks (eieren, uien): breuken als het mooi uitkomt.
    const f = formatFraction(q);
    return Math.abs(parseNumber(f) - q) < 0.02 ? f : formatDecimal(q, opts.lang, 1);
  }
  return formatDecimal(q, opts.lang, q < 10 ? 1 : 0);
}

const PAREN_RE = new RegExp(`^\\(\\s*(?:about\\s+|ca\\.?\\s*|ongeveer\\s+)?(${NUM})\\s*(${ALIAS_ALT})${UNIT_END}\\.?\\s*\\)\\s*`, 'i');

// Eén ingrediëntregel tonen. opts: { system: 'metric'|'us', factor: 1, lang: 'nl'|'en' }
// Geeft { qty: '2 ½', unit: 'cups', rest: 'bloem', converted: true, original: '...' }
export function formatIngredient(line, opts) {
  const o = { system: 'metric', factor: 1, lang: 'nl', ...opts };
  const p = parseIngredient(line);
  if (p.qty == null) {
    return { qty: '', unit: '', rest: convertText(p.rest, o), converted: false, original: p.raw };
  }
  let { qty, qty2, unit, rest } = p;
  qty *= o.factor;
  if (qty2 != null) qty2 *= o.factor;
  let converted = false;

  // Staat de juiste maat er al tussen haakjes? "2 cups (250 g) flour" -> 250 g flour
  const pm = rest.match(PAREN_RE);
  if (unit && pm) {
    const pu = lookupUnit(pm[2]);
    const pq = parseNumber(pm[1]);
    const want = o.system === 'us' ? 'us' : 'metric';
    if (pu && pq != null && UNITS[unit].sys !== 'both' && UNITS[unit].sys !== want && UNITS[pu].sys === want) {
      const ratio = qty2 != null ? qty2 / qty : null;
      qty = pq * o.factor;
      qty2 = ratio ? qty * ratio : null;
      unit = pu;
      rest = rest.slice(pm[0].length);
      converted = true;
    }
  }

  let conv = null;
  if (unit && !converted) {
    conv = convert(qty, unit, o.system, rest);
    if (conv) {
      const c2 = qty2 != null ? convert(qty2, unit, o.system, rest) : null;
      qty = conv.q;
      qty2 = c2 ? c2.q : null;
      unit = conv.unit;
      converted = true;
      if (conv.nice) {
        qty = nice(qty);
        if (qty2 != null) qty2 = nice(qty2);
      }
      // "(2 sticks)" of "(14 oz)" direct na de hoofdmaat is nu overbodig.
      if (pm) rest = rest.slice(pm[0].length);
    }
  }
  if (!converted && o.factor !== 1 && unit && !UNITS[unit].frac) {
    qty = plainRound(qty);
    if (qty2 != null) qty2 = plainRound(qty2);
  }
  if (unit === 'dkg') { qty *= 10; qty2 = qty2 != null ? qty2 * 10 : null; unit = 'g'; }  // Hongaarse decagram
  // 1500 g -> 1,5 kg ; 1250 ml -> 1,25 l
  if (unit === 'g' && qty >= 1000) { qty /= 1000; qty2 = qty2 != null ? qty2 / 1000 : null; unit = 'kg'; }
  if (unit === 'ml' && qty >= 1000) { qty /= 1000; qty2 = qty2 != null ? qty2 / 1000 : null; unit = 'l'; }

  const fmt = (v) => formatQty(v, unit, o, conv);
  let qtyText = fmt(qty);
  if (qty2 != null) qtyText += '–' + fmt(qty2);
  if (unit === 'kg' || unit === 'l') {
    qtyText = formatDecimal(qty, o.lang, 2) + (qty2 != null ? '–' + formatDecimal(qty2, o.lang, 2) : '');
  }
  const approx = p.approx ? (o.lang === 'nl' ? 'ca. ' : 'about ') : '';
  return {
    qty: approx + qtyText,
    unit: unit ? unitLabel(unit, qty2 ?? qty, o.lang) : '',
    rest: convertText(rest, o),
    converted,
    original: p.raw,
  };
}

// ----------------------------------------------------------------------------- lopende tekst

const TEXT_QTY_RE = new RegExp(`(^|[\\s(])(${NUM})(?:${RANGE_SEP}(${NUM}))?[\\s-]?(${ALIAS_ALT})${UNIT_END}`, 'gi');

function round10(v) { return Math.round(v / 10) * 10; }

export function convertTemps(text, system) {
  if (system === 'us') {
    return text
      .replace(/(\d{2,3})(?:\s*(?:-|–|tot|to)\s*(\d{2,3}))?\s*(?:[°º](?!\s*F)\s*C?|graden(?:\s+Celsius)?|degrees\s+C(?:elsius)?\b|C\b)/g, (m, a, b) => {
        const f = (v) => { const x = v * 9 / 5 + 32; return x > 250 ? Math.round(x / 25) * 25 : Math.round(x / 5) * 5; };
        return `${f(+a)}${b ? '–' + f(+b) : ''} °F`;
      })
      .replace(/(\d+(?:–\d+)? °F)\s*\(\s*\d{2,3}\s*[°º]?\s*F\s*\)/g, '$1');
  }
  return text
    .replace(/(\d{2,3})(?:\s*(?:-|–|to|tot)\s*(\d{2,3}))?\s*(?:°|º|degrees?|graden)?\s*(?:F|Fahrenheit)\b/g, (m, a, b) => {
      const c = (v) => { const x = (v - 32) * 5 / 9; return x >= 100 ? round10(x) : Math.round(x); };
      return `${c(+a)}${b ? '–' + c(+b) : ''} °C`;
    })
    .replace(/(\d{3})\s*degrees\b(?!\s*C)/g, (m, a) => `${round10((+a - 32) * 5 / 9)} °C`)
    .replace(/(\d+(?:–\d+)? °C)\s*\(\s*\d{2,3}\s*[°º]?\s*C\s*\)/g, '$1');
}

function convertLengths(text, system, lang) {
  if (system === 'us') {
    return text.replace(/(\d+(?:[.,]\d+)?)(?:\s*[x×]\s*(\d+(?:[.,]\d+)?))?\s*(?:-\s*)?cm\b/g, (m, a, b) => {
      const f = (v) => { const x = parseFloat(v.replace(',', '.')) / 2.54; return formatFraction(x < 3 ? x : Math.round(x * 2) / 2); };
      return b ? `${f(a)} × ${f(b)} inch` : `${f(a)} inch`;
    });
  }
  return text.replace(/(\d+(?:[.,]\d+)?)(?:\s*[x×]\s*(\d+(?:[.,]\d+)?))?(?:\s*|-)(?:inch(?:es)?\b|in\.(?=\s)|["″”](?=\s|$|[,.)]))/g, (m, a, b) => {
    const f = (v) => { const x = parseFloat(v.replace(',', '.')) * 2.54; return x < 3 ? formatDecimal(x, lang, 1) : String(Math.round(x)); };
    return b ? `${f(a)} × ${f(b)} cm` : `${f(a)} cm`;
  });
}

// Bereidingstekst: temperaturen, maten en afmetingen omrekenen.
export function convertText(text, opts) {
  const o = { system: 'metric', lang: 'nl', ...opts };
  if (!text) return text;
  let s = convertTemps(text, o.system);
  s = convertLengths(s, o.system, o.lang);
  s = s.replace(TEXT_QTY_RE, (m, pre, a, b, u) => {
    if (TEXT_UNSAFE.has(u) || TEXT_UNSAFE.has(u.toLowerCase())) return m;
    const unit = lookupUnit(u);
    if (!unit || UNITS[unit].kind === 'len') return m;
    const q = parseNumber(a);
    if (q == null) return m;
    const conv = convert(q, unit, o.system, '');
    if (!conv) return m;
    let v = conv.nice ? nice(conv.q) : conv.q;
    let v2 = null;
    if (b != null) { const c2 = convert(parseNumber(b), unit, o.system, ''); if (c2) v2 = c2.nice ? nice(c2.q) : c2.q; }
    let unit2 = conv.unit;
    if (unit2 === 'g' && v >= 1000) { v /= 1000; v2 = v2 != null ? v2 / 1000 : null; unit2 = 'kg'; }
    if (unit2 === 'ml' && v >= 1000) { v /= 1000; v2 = v2 != null ? v2 / 1000 : null; unit2 = 'l'; }
    const fmt = (x) => formatQty(x, unit2, o, conv);
    return `${pre}${fmt(v)}${v2 != null ? '–' + fmt(v2) : ''} ${unitLabel(unit2, v2 ?? v, o.lang)}`;
  });
  return s;
}

// Welk stelsel gebruikt een recept vooral? (voor het "omgerekend"-labeltje)
export function detectSystem(lines) {
  let us = 0, metric = 0;
  for (const l of lines) {
    const p = parseIngredient(l);
    if (p.unit) {
      const s = UNITS[p.unit].sys;
      if (s === 'us') us++;
      else if (s === 'metric') metric++;
    }
  }
  if (!us && !metric) return null;
  return us > metric ? 'us' : 'metric';
}
