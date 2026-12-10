// node --test tests/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ontleed, maakLijst, alsTekst, stam } from '../web/js/boodschappen.js';

const recept = (items, servings = 4) => ({ title: 't', servings, ingredient_groups: [{ name: '', items }] });
const lijstVan = (gangen, o = {}) => {
  const l = maakLijst(gangen.map((items, i) => ({ naam: `Gang ${i + 1}`, recept: Array.isArray(items) ? recept(items) : items })), { lang: 'nl', ...o });
  const alles = new Map();
  for (const a of l.afdelingen) for (const it of a.items) alles.set(it.sleutel, it);
  for (const it of l.inHuis) alles.set(it.sleutel, { ...it, inHuis: true });
  return { l, alles };
};

test('enkelvoud, meervoud en verkleinwoord vallen samen', () => {
  for (const [a, b] of [['tomaten', 'tomaat'], ['tomaatjes', 'tomaat'], ['uien', 'ui'], ['uitjes', 'ui'], ['sjalotjes', 'sjalot'],
    ['kippen', 'kip'], ['olijven', 'olijf'], ['citroenen', 'citroen'], ['aardappelen', 'aardappel'], ['wortelen', 'wortel'],
    ["paprika's", 'paprika'], ['potatoes', 'potato'], ['berries', 'berry'], ['eggs', 'egg'], ['eieren', 'ei'], ['radijsjes', 'radijs'],
    ['champignonnetjes', 'champignon'], ['garnaaltjes', 'garnalen'], ['olives', 'olive']]) {
    assert.equal(stam(a), stam(b), `${a} / ${b}`);
  }
  assert.notEqual(stam('kaas'), stam('ka'));
});

test('regels lezen: telwoorden, blikken en citrus', () => {
  const een = (r) => ontleed(r)[0];
  assert.deepEqual([een('3 knoflookteentjes').sleutel, een('3 knoflookteentjes').maat], ['knoflook', { soort: 'teen', q: 3 }]);
  assert.equal(een('4 garlic cloves, peeled').maat.soort, 'teen');
  assert.equal(een('1 clove garlic, minced').sleutel, 'knoflook');
  assert.deepEqual(een('1 blik (400 g) tomatenblokjes').maat, { soort: 'g', q: 400 });
  assert.equal(een('1 blik (400 g) tomatenblokjes').sleutel, 'tomatenblokjes');
  assert.equal(Math.round(een('1 (14.5 oz) can diced tomatoes').maat.q), 411);
  assert.deepEqual([een('2 blikjes tomatenpuree à 70 g').sleutel, een('2 blikjes tomatenpuree à 70 g').maat.q], ['tomatenpuree', 140]);
  assert.deepEqual(een('1 stuk gember (3 cm)').maat, { soort: 'cm', q: 3 });
  assert.deepEqual([een('sap van 1 citroen').sleutel, een('sap van 1 citroen').maat.q], ['citroen', 1]);
  assert.deepEqual([een('juice of 2 limes').sleutel, een('juice of 2 limes').maat.q], ['limoen', 2]);
  assert.equal(een('2 el citroensap').deel, 'sap');
  assert.equal(een('een handje basilicum').maat.soort, 'handje');
  assert.equal(een('a pinch of salt').sleutel, 'zout');
  assert.equal(een('1 tsp paprika').sleutel, 'paprikapoeder');
  assert.equal(een('1 red bell pepper').sleutel, 'paprika');
  assert.equal(een('2 rode paprika\'s').sleutel, 'paprika');
  assert.equal(een('1 large yellow onion, diced').sleutel, 'ui');
  assert.equal(een('1 red onion').sleutel, 'rode ui');
  assert.equal(een('2 zoete aardappelen').sleutel, 'zoete aardappel');
  assert.equal(een('1 kg kruimige aardappelen').sleutel, 'aardappel');
  assert.equal(een('1 lb boneless skinless chicken breasts').sleutel, 'kipfilet');
  assert.equal(een('500 g kippendijen').sleutel, 'kippendij');
  assert.deepEqual(ontleed('zout en peper').map((x) => x.sleutel), ['zout', 'peper']);
  assert.deepEqual(ontleed('Salt and freshly ground black pepper, to taste').map((x) => x.sleutel), ['zout', 'peper']);
  assert.deepEqual(ontleed('Voor de saus:'), []);
});

test('een diner: dezelfde dingen worden één regel en tellen op', () => {
  const { alles } = lijstVan([
    ['2 teentjes knoflook, fijngehakt', '2 uien', '50 g boter', '1 blik (400 g) tomatenblokjes', '2 eieren', 'zout en peper', '500 ml water'],
    ['3 cloves garlic, minced', '1 large onion', '2 el roomboter', '400 g gepelde tomaten', '3 large eggs', '1 rode ui', 'Salt to taste'],
  ]);
  assert.equal(alles.get('knoflook').hoeveel, '5 teentjes');
  assert.equal(alles.get('ui').hoeveel, '3');
  assert.equal(alles.get('rode ui').hoeveel, '1');
  assert.equal(alles.get('boter').hoeveel, '78 g'); // 50 g + 2 el (28 g)
  assert.equal(alles.get('tomatenblokjes').hoeveel, '800 g');
  assert.equal(alles.get('ei').hoeveel, '5');
  assert.deepEqual(alles.get('knoflook').gangen, ['Gang 1', 'Gang 2']);
  assert.equal(alles.get('zout').inHuis, true);
  assert.equal(alles.get('zout').hoeveel, 'naar smaak');
  assert.equal(alles.has('water'), false);
  assert.equal(alles.get('ei').naam, 'Eieren');
  assert.equal(alles.get('boter').afdeling, 'zuivel');
});

test('voor hoeveel personen: alles naar verhouding', () => {
  const { l, alles } = lijstVan([recept(['400 g spaghetti', '1 ui'], 4), recept(['100 g suiker'], 2)], { personen: 6 });
  assert.equal(alles.get('spaghetti').hoeveel, '600 g');
  assert.equal(alles.get('ui').hoeveel, '2'); // anderhalve ui: je koopt er twee
  assert.equal(alles.get('suiker').hoeveel, '300 g');
  assert.deepEqual(l.factoren.map((f) => f.factor), [1.5, 3]);
  const zonder = maakLijst([{ naam: 'x', recept: { title: 'x', ingredient_groups: [{ name: '', items: ['2 uien'] }] } }], { personen: 8 });
  assert.equal(zonder.factoren[0].bekend, false);
  assert.equal(zonder.afdelingen[0].items[0].hoeveel, '2');
});

test('gewicht voor wat je per gewicht koopt, milliliters voor wat vloeibaar is', () => {
  const { alles } = lijstVan([['2 el boter', '2 tbsp olive oil', '1 cup milk', '1 tl bakpoeder', '2 el bloem', '⅔ ei']]);
  assert.equal(alles.get('boter').hoeveel, '28 g');
  assert.equal(alles.get('olijfolie').hoeveel, '2 el');
  assert.equal(alles.get('melk').hoeveel, '240 ml');
  assert.equal(alles.get('bakpoeder').hoeveel, '1 tl');
  assert.equal(alles.get('bloem').hoeveel, '16 g');
  assert.equal(alles.get('ei').hoeveel, '1');
});

test('citroensap: hoeveel citroenen ongeveer', () => {
  const { alles } = lijstVan([['¼ cup fresh lemon juice', '1 citroen']]);
  assert.equal(alles.get('citroen').hoeveel, '1 + ± 2 (60 ml sap)');
});

test('Engels en Amerikaanse maten', () => {
  const l = maakLijst([{ naam: 'Main', recept: recept(['1 1/2 lbs chicken breasts', '1/2 cup flour', '4 tbsp butter', '1 tl zout']) }], { lang: 'en', system: 'us' });
  const alles = new Map(l.afdelingen.flatMap((a) => a.items).concat(l.inHuis).map((x) => [x.sleutel, x]));
  assert.equal(alles.get('kipfilet').naam, 'Chicken breast');
  assert.equal(alles.get('kipfilet').hoeveel, '1 ½ lb');
  assert.equal(alles.get('bloem').hoeveel, '½ cup');
  assert.equal(alles.get('boter').hoeveel, '¼ cup');
});

test('als tekst om te delen', () => {
  const l = maakLijst([{ naam: 'Hoofd', recept: recept(['2 uien', 'zout']) }], { lang: 'nl' });
  const tekst = alsTekst(l, { titel: 'Diner', afdelingNaam: (a) => ({ groente: 'Groente en fruit' }[a] || a), inHuisNaam: 'In huis', afgevinkt: new Set(['ui']) });
  assert.equal(tekst, 'Diner\n\nGroente en fruit\n☑ Uien — 2\n\nIn huis\n☐ Zout');
});
