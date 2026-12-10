// Een slimme boodschappenlijst voor een heel diner.
//
// Dezelfde ingrediënten uit verschillende recepten worden één regel, ook als ze net anders heten:
// "2 teentjes knoflook, fijngehakt", "3 knoflookteentjes" en "1 clove garlic, minced" zijn allemaal knoflook.
// Hoeveelheden tellen op als dat kan (gewicht bij gewicht, volume bij volume, stuks bij stuks; een eetlepel boter
// telt mee bij de grammen boter), en alles staat per afdeling van de winkel. Zout, peper en olie staan apart onder
// "waarschijnlijk in huis". Werkt in de browser en in Node (tests).
import { parseIngredient, parseNumber, densityFor, formatIngredient, formatFraction, UNITS } from './units.js';

// ----------------------------------------------------------------------------- hulpjes

export const norm = (s) => String(s || '').toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '')
  .replace(/[’‘`´]/g, "'").replace(/\s+/g, ' ').trim();

// Enkelvoud en meervoud op dezelfde sleutel ("tomaten" en "tomaat" -> "tomat"; "uien" en "ui" -> "ui"). De sleutel
// hoeft geen echt woord te zijn, alleen voor beide vormen gelijk.
const EN_ENKELVOUD = new Set(['citroen', 'limoen', 'teen', 'tijm', 'room']);
const ONVERANDERD = new Set(['couscous', 'asparagus', 'hummus', 'houmous', 'ananas', 'kaas', 'mais', 'muis', 'jus', 'cress',
  'molasses', 'swiss', 'grits', 'oats', 'quinoa', 'pasta', 'feta', 'kiwi', 'curry', 'sesam', 'harissa', 'swiss chard',
  'chives', 'bieslook', 'spinazie', 'tahin', 'tahini', 'rijst', 'rice', 'peterselie', 'selderij', 'brie', 'rum', 'ras', 'gin']);
export function stam(woord) {
  let w = norm(woord);
  if (w.length < 3 || ONVERANDERD.has(w) || EN_ENKELVOUD.has(w)) return w.replace(/(aa|ee|oo|uu)/g, (m) => m[0]);
  if (w === 'eieren' || w === 'eggs') return 'ei';
  if (w === 'egg') return 'ei';
  // Verkleinwoorden: tomaatjes -> tomaat, uitjes -> ui, sjalotjes -> sjalot, boontjes -> boon,
  // champignonnetjes -> champignon, radijsjes -> radijs, blaadje -> blad.
  if (w.length > 5) {
    let m;
    let kern = null;
    if ((m = w.match(/^(.+?)([bcdfgklmnprstvz])\2etjes?$/))) kern = m[1] + m[2];
    else if ((m = w.match(/^(.+?)tjes?$/))) {
      const voor = m[1];
      if (/(?:ui|ei|ij|ou|au|ie|oe|eu)$/.test(voor)) kern = voor; // uitje, eitje
      else if (/(?:aa|ee|oo|uu)$/.test(voor) || /[^aeiou][aeiou]$/.test(voor)) kern = voor + 't'; // tomaatje, sjalotje
      else kern = voor; // boontje, worteltje, garnaaltje
    } else if ((m = w.match(/^(.+?m)pjes?$/))) kern = m[1];
    else if ((m = w.match(/^(.+?[^aeiou])jes?$/))) kern = m[1];
    if (kern && kern.length >= 2) {
      if (/([bcdfgklmnprstvz])\1$/.test(kern)) kern = kern.slice(0, -1);
      return kern.replace(/(aa|ee|oo|uu)/g, (x) => x[0]);
    }
  }
  if (/(?:ijs|ais|ees|oos|aas|uis|us|is)$/.test(w) && !/(?:eggs|ies|oes)$/.test(w)) return w.replace(/(aa|ee|oo|uu)/g, (m) => m[0]); // radijs, mais, kaas
  if (w.endsWith("'s")) w = w.slice(0, -2);
  else if (/[^aeiou]ies$/.test(w)) w = w.slice(0, -3) + 'y';
  else if (/oes$/.test(w)) w = w.slice(0, -2);
  else if (/(?:lea|hal|loa|kni|shel|cal|wol)ves$/.test(w)) w = w.slice(0, -3) + 'f';
  else if (/(?:ss|sh|ch|x|z)es$/.test(w)) w = w.slice(0, -2);
  else if (/[^suie']s$/.test(w) && w.length > 3) w = w.slice(0, -1);
  else if (/[aeo]s$/.test(w) && w.length > 4) w = w.slice(0, -1); // courgettes, paprikas, tomatoes al gehad
  else if (/en$/.test(w) && w.length > 4 && !/(?:ee|ie|oe|ij)n$/.test(w.slice(0, -1) + 'n')) {
    w = w.slice(0, -2);
    if (/[^aeiou]v$/.test(w) || /[aeiou]v$/.test(w)) w = w.slice(0, -1) + 'f'; // olijven -> olijf, druiven -> druif
    else if (/z$/.test(w)) w = w.slice(0, -1) + 's'; // kazen -> kaas
    if (/([bcdfgklmnprstvz])\1$/.test(w)) w = w.slice(0, -1); // kippen -> kip, sjalotten -> sjalot
  } else if (/ien$/.test(w)) w = w.slice(0, -2); // uien -> ui, knieen
  return w.replace(/(aa|ee|oo|uu)/g, (m) => m[0]);
}
const stamZin = (s) => norm(s).split(/[\s-]+/).filter(Boolean).map(stam).join(' ');

// ----------------------------------------------------------------------------- telwoorden (teentje, blik, bos ...)

const TELWOORDEN = {
  teen: { a: ['teentjes', 'teentje', 'tenen', 'teen', 'cloves', 'clove'], nl: ['teentje', 'teentjes'], en: ['clove', 'cloves'] },
  blik: { a: ['blikjes', 'blikje', 'blikken', 'blik', 'cans', 'can', 'tins', 'tin'], nl: ['blik', 'blikken'], en: ['can', 'cans'] },
  pot: { a: ['potjes', 'potje', 'potten', 'pot', 'jars', 'jar'], nl: ['pot', 'potten'], en: ['jar', 'jars'] },
  pak: { a: ['pakjes', 'pakje', 'pakken', 'pak', 'packages', 'package', 'packets', 'packet', 'packs', 'pack', 'pkg'], nl: ['pak', 'pakken'], en: ['pack', 'packs'] },
  zak: { a: ['zakjes', 'zakje', 'zakken', 'zak', 'bags', 'bag', 'sachets', 'sachet', 'envelopes', 'envelope'], nl: ['zakje', 'zakjes'], en: ['bag', 'bags'] },
  bos: { a: ['bosjes', 'bosje', 'bossen', 'bos', 'bunches', 'bunch'], nl: ['bosje', 'bosjes'], en: ['bunch', 'bunches'] },
  takje: { a: ['takjes', 'takje', 'takken', 'tak', 'sprigs', 'sprig', 'twigs', 'twig'], nl: ['takje', 'takjes'], en: ['sprig', 'sprigs'] },
  plak: { a: ['plakjes', 'plakje', 'plakken', 'plak', 'slices', 'slice', 'schijfjes', 'schijfje', 'schijven', 'schijf', 'rashers', 'rasher'], nl: ['plak', 'plakken'], en: ['slice', 'slices'] },
  snufje: { a: ['snufjes', 'snufje', 'snuf', 'mespuntjes', 'mespuntje', 'mespunt', 'pinches', 'pinch'], nl: ['snufje', 'snufjes'], en: ['pinch', 'pinches'] },
  handje: { a: ['handjesvol', 'handjevol', 'handjes', 'handje', 'handvol', 'handfuls', 'handful'], nl: ['handje', 'handjes'], en: ['handful', 'handfuls'] },
  scheut: { a: ['scheutjes', 'scheutje', 'scheut', 'splashes', 'splash', 'dashes', 'dash', 'drizzle'], nl: ['scheutje', 'scheutjes'], en: ['dash', 'dashes'] },
  krop: { a: ['kroppen', 'kropjes', 'kropje', 'krop', 'heads', 'head'], nl: ['krop', 'kroppen'], en: ['head', 'heads'] },
  stengel: { a: ['stengels', 'stengel', 'stelen', 'steel', 'stalks', 'stalk', 'ribs', 'rib'], nl: ['stengel', 'stengels'], en: ['stalk', 'stalks'] },
  stokje: { a: ['stokjes', 'stokje', 'pijpjes', 'pijpje', 'sticks', 'stick'], nl: ['stokje', 'stokjes'], en: ['stick', 'sticks'] },
  blaadje: { a: ['blaadjes', 'blaadje', 'bladeren', 'blad', 'leaves', 'leaf'], nl: ['blaadje', 'blaadjes'], en: ['leaf', 'leaves'] },
  vel: { a: ['velletjes', 'velletje', 'vellen', 'vel', 'sheets', 'sheet'], nl: ['vel', 'vellen'], en: ['sheet', 'sheets'] },
  rol: { a: ['rollen', 'rol', 'rolls', 'roll'], nl: ['rol', 'rollen'], en: ['roll', 'rolls'] },
  bol: { a: ['bolletjes', 'bolletje', 'bollen', 'bol', 'balls', 'ball'], nl: ['bol', 'bollen'], en: ['ball', 'balls'] },
  blokje: { a: ['blokjes', 'blokje', 'tabletten', 'tablet', 'cubes', 'cube'], nl: ['blokje', 'blokjes'], en: ['cube', 'cubes'] },
  fles: { a: ['flessen', 'flesjes', 'flesje', 'fles', 'bottles', 'bottle'], nl: ['fles', 'flessen'], en: ['bottle', 'bottles'] },
  bakje: { a: ['bakjes', 'bakje', 'doosjes', 'doosje', 'containers', 'container', 'punnets', 'punnet', 'tubs', 'tub', 'cartons', 'carton'], nl: ['bakje', 'bakjes'], en: ['tub', 'tubs'] },
  stuk: { a: ['stukken', 'stukjes', 'stukje', 'stuks', 'stuk', 'pieces', 'piece', 'pcs', 'st.'], nl: ['', ''], en: ['', ''] },
};
const HELE_TELWOORDEN = new Set(['teen', 'blik', 'pot', 'pak', 'zak', 'bos', 'krop', 'fles', 'bakje', 'rol', 'vel', 'bol', 'blokje', 'stokje', 'stengel', 'plak']);
const TEL_ALIAS = [];
for (const [k, v] of Object.entries(TELWOORDEN)) for (const a of v.a) TEL_ALIAS.push([a, k]);
TEL_ALIAS.sort((x, y) => y[0].length - x[0].length);
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const TEL_VOOR = new RegExp(`^(${TEL_ALIAS.map(([a]) => esc(a)).join('|')})(?=$|[\\s,.(])\\.?\\s*(?:(?:of|van|de)\\s+)?`, 'i');
// achter een woord vast ("knoflookteentjes", "laurierblaadjes") of los erachter ("garlic cloves", "celery ribs")
const TEL_ACHTER_VAST = /^(.{3,}?)(teentjes|teentje|blaadjes|blaadje|takjes|takje|stengels|stengel|stokjes|stokje|pijpjes|pijpje|schijfjes|schijfje|plakjes|plakje)$/i;
const TEL_ACHTER_LOS = new Set(['cloves', 'clove', 'leaves', 'leaf', 'sprigs', 'sprig', 'stalks', 'stalk', 'ribs', 'rib', 'sticks', 'stick', 'slices', 'slice', 'rashers', 'rasher', 'heads', 'head', 'bunches', 'bunch']);
const telwoord = (a) => (TEL_ALIAS.find(([x]) => x === norm(a)) || [])[1] || null;

// ----------------------------------------------------------------------------- bekende ingrediënten
// [sleutel, afdeling, nl-naam, en-naam, ...hoe recepten het noemen (nl, en, en een paar andere talen)]
// De sleutel is de Nederlandse naam; varianten worden net zo genormaliseerd als de regels uit de recepten.
const A = { groente: 'groente', vlees: 'vlees', vis: 'vis', zuivel: 'zuivel', brood: 'brood', voorraad: 'voorraad',
  kruiden: 'kruiden', sauzen: 'sauzen', dranken: 'dranken', diepvries: 'diepvries', overig: 'overig' };
const BEKEND = [
  // groente en fruit
  ['ui', A.groente, 'Uien', 'Onions', 'ui', 'gele ui', 'witte ui', 'onion', 'yellow onion', 'white onion', 'brown onion', 'gesnipperde ui', 'cipolla', 'oignon', 'zwiebel', 'cebolla'],
  ['rode ui', A.groente, 'Rode uien', 'Red onions', 'rode ui', 'red onion', 'purple onion', 'cipolla rossa', 'oignon rouge'],
  ['sjalot', A.groente, 'Sjalotten', 'Shallots', 'sjalot', 'sjalotje', 'shallot', 'echalote', 'echalion'],
  ['lente-ui', A.groente, 'Lente-uitjes', 'Spring onions', 'lente-ui', 'lente ui', 'lenteui', 'lente-uitje', 'lente uitje', 'bosui', 'bosuitje', 'scallion', 'green onion', 'spring onion'],
  ['prei', A.groente, 'Prei', 'Leeks', 'prei', 'leek'],
  ['knoflook', A.groente, 'Knoflook', 'Garlic', 'knoflook', 'garlic', 'aglio', 'ail', 'knoblauch', 'ajo', 'knoflookteen'],
  ['gember', A.groente, 'Gember', 'Ginger', 'gember', 'verse gember', 'gemberwortel', 'ginger', 'fresh ginger', 'ginger root', 'gingembre'],
  ['rode peper', A.groente, 'Rode pepers', 'Red chillies', 'rode peper', 'spaanse peper', 'chilipeper', 'rode chilipeper', 'chili peper', 'chili', 'chilli', 'red chili', 'red chilli', 'chili pepper', 'red chile', 'fresno chile', 'peperoncino fresco'],
  ['jalapeno', A.groente, 'Jalapeños', 'Jalapeños', 'jalapeno', 'jalapeno pepper'],
  ['tomaat', A.groente, 'Tomaten', 'Tomatoes', 'tomaat', 'tomato', 'roma tomato', 'plum tomato', 'pomodoro', 'tomate', 'trostomaat', 'vleestomaat', 'beef tomato', 'pomodori'],
  ['cherrytomaat', A.groente, 'Cherrytomaten', 'Cherry tomatoes', 'cherrytomaat', 'cherry tomaat', 'kerstomaat', 'snoeptomaat', 'cherry tomato', 'grape tomato', 'pomodorino', 'datterini'],
  ['paprika', A.groente, 'Paprika\'s', 'Bell peppers', 'paprika', 'rode paprika', 'gele paprika', 'groene paprika', 'oranje paprika', 'bell pepper', 'red bell pepper', 'yellow bell pepper', 'green bell pepper', 'orange bell pepper', 'red pepper', 'yellow pepper', 'green pepper', 'peperone', 'poivron'],
  ['wortel', A.groente, 'Wortels', 'Carrots', 'wortel', 'winterpeen', 'peen', 'carrot', 'carota', 'carotte', 'karotte', 'mohre'],
  ['aardappel', A.groente, 'Aardappelen', 'Potatoes', 'aardappel', 'potato', 'patata', 'pomme de terre', 'kartoffel', 'russet potato', 'yukon gold potato'],
  ['zoete aardappel', A.groente, 'Zoete aardappelen', 'Sweet potatoes', 'zoete aardappel', 'bataat', 'sweet potato', 'yam'],
  ['courgette', A.groente, 'Courgettes', 'Courgettes', 'courgette', 'zucchini', 'zucchina'],
  ['aubergine', A.groente, 'Aubergines', 'Aubergines', 'aubergine', 'eggplant', 'melanzana'],
  ['champignon', A.groente, 'Champignons', 'Mushrooms', 'champignon', 'witte champignon', 'mushroom', 'button mushroom', 'white mushroom', 'funghi', 'fungo'],
  ['kastanjechampignon', A.groente, 'Kastanjechampignons', 'Chestnut mushrooms', 'kastanjechampignon', 'cremini mushroom', 'crimini mushroom', 'chestnut mushroom', 'baby bella mushroom'],
  ['spinazie', A.groente, 'Spinazie', 'Spinach', 'spinazie', 'jonge spinazie', 'spinach', 'baby spinach', 'spinaci', 'epinard'],
  ['rucola', A.groente, 'Rucola', 'Rocket', 'rucola', 'arugula', 'rocket', 'roquette'],
  ['sla', A.groente, 'Sla', 'Lettuce', 'sla', 'kropsla', 'ijsbergsla', 'romaine sla', 'lettuce', 'romaine', 'romaine lettuce', 'iceberg lettuce', 'little gem'],
  ['komkommer', A.groente, 'Komkommers', 'Cucumbers', 'komkommer', 'cucumber', 'english cucumber', 'cetriolo', 'concombre'],
  ['avocado', A.groente, 'Avocado\'s', 'Avocados', 'avocado', 'rijpe avocado', 'avocat'],
  ['broccoli', A.groente, 'Broccoli', 'Broccoli', 'broccoli', 'broccoliroosjes', 'broccoli floret'],
  ['bloemkool', A.groente, 'Bloemkool', 'Cauliflower', 'bloemkool', 'bloemkoolroosjes', 'cauliflower', 'cauliflower floret', 'cavolfiore'],
  ['sperziebonen', A.groente, 'Sperziebonen', 'Green beans', 'sperziebonen', 'sperzieboon', 'boontjes', 'green bean', 'string bean', 'haricots verts', 'haricot vert'],
  ['bleekselderij', A.groente, 'Bleekselderij', 'Celery', 'bleekselderij', 'selderij', 'celery', 'sedano', 'celeri', 'stangensellerie'],
  ['venkel', A.groente, 'Venkel', 'Fennel', 'venkel', 'venkelknol', 'fennel', 'fennel bulb', 'finocchio'],
  ['citroen', A.groente, 'Citroenen', 'Lemons', 'citroen', 'lemon', 'limone', 'citron', 'zitrone', 'limon'],
  ['limoen', A.groente, 'Limoenen', 'Limes', 'limoen', 'lime', 'limette'],
  ['sinaasappel', A.groente, 'Sinaasappels', 'Oranges', 'sinaasappel', 'orange', 'arancia'],
  ['appel', A.groente, 'Appels', 'Apples', 'appel', 'apple', 'mela', 'pomme', 'apfel', 'goudrenet', 'elstar', 'granny smith apple'],
  ['peer', A.groente, 'Peren', 'Pears', 'peer', 'pear', 'stoofpeer'],
  ['banaan', A.groente, 'Bananen', 'Bananas', 'banaan', 'banana'],
  ['aardbei', A.groente, 'Aardbeien', 'Strawberries', 'aardbei', 'strawberry', 'fragola'],
  ['framboos', A.groente, 'Frambozen', 'Raspberries', 'framboos', 'raspberry', 'lampone'],
  ['blauwe bes', A.groente, 'Blauwe bessen', 'Blueberries', 'blauwe bes', 'bosbes', 'blueberry', 'mirtillo'],
  ['peterselie', A.groente, 'Peterselie', 'Parsley', 'peterselie', 'platte peterselie', 'krulpeterselie', 'bladpeterselie', 'parsley', 'flat-leaf parsley', 'flat leaf parsley', 'italian parsley', 'curly parsley', 'prezzemolo', 'persil', 'petersilie', 'perejil'],
  ['koriander', A.groente, 'Koriander', 'Coriander', 'koriander', 'verse koriander', 'korianderblad', 'cilantro', 'fresh cilantro', 'coriander leaves', 'fresh coriander', 'coriandre'],
  ['basilicum', A.groente, 'Basilicum', 'Basil', 'basilicum', 'verse basilicum', 'basil', 'fresh basil', 'basilico', 'basilic', 'basilikum', 'albahaca'],
  ['munt', A.groente, 'Munt', 'Mint', 'munt', 'verse munt', 'muntblad', 'mint', 'fresh mint', 'menta', 'menthe', 'minze'],
  ['dille', A.groente, 'Dille', 'Dill', 'dille', 'dill', 'fresh dill', 'aneth'],
  ['bieslook', A.groente, 'Bieslook', 'Chives', 'bieslook', 'chives', 'chive', 'ciboulette', 'schnittlauch', 'erba cipollina'],
  ['rozemarijn', A.groente, 'Rozemarijn', 'Rosemary', 'rozemarijn', 'rosemary', 'rosmarino', 'romarin', 'rosmarin'],
  ['tijm', A.groente, 'Tijm', 'Thyme', 'tijm', 'thyme', 'timo', 'thym', 'thymian'],
  ['salie', A.groente, 'Salie', 'Sage', 'salie', 'sage', 'salvia', 'sauge', 'salbei'],
  ['pompoen', A.groente, 'Pompoen', 'Pumpkin', 'pompoen', 'flespompoen', 'butternut', 'butternut squash', 'pumpkin', 'zucca'],
  ['mais', A.groente, 'Maïs', 'Sweetcorn', 'mais', 'maiskolf', 'corn', 'sweetcorn', 'sweet corn', 'corn kernel', 'mais in blik'],
  ['doperwten', A.diepvries, 'Doperwten', 'Peas', 'doperwten', 'doperwt', 'erwten', 'erwt', 'peas', 'pea', 'frozen peas', 'piselli', 'petits pois'],
  // vlees en vis
  ['kipfilet', A.vlees, 'Kipfilet', 'Chicken breast', 'kipfilet', 'kippenborst', 'kipborstfilet', 'chicken breast', 'chicken breast fillet', 'petto di pollo', 'blanc de poulet', 'hahnchenbrust', 'hahnchenbrustfilet', 'pechuga de pollo'],
  ['kippendij', A.vlees, 'Kippendijen', 'Chicken thighs', 'kippendij', 'kipdij', 'kipdijfilet', 'kippendijfilet', 'chicken thigh', 'chicken thigh fillet', 'boneless chicken thigh', 'cosce di pollo'],
  ['kip', A.vlees, 'Kip', 'Chicken', 'kip', 'hele kip', 'chicken', 'whole chicken', 'pollo', 'poulet', 'huhn'],
  ['rundergehakt', A.vlees, 'Rundergehakt', 'Ground beef', 'rundergehakt', 'ground beef', 'minced beef', 'beef mince', 'lean ground beef', 'macinato di manzo', 'boeuf hache', 'rinderhack', 'hackfleisch vom rind'],
  ['gehakt', A.vlees, 'Gehakt', 'Mince', 'gehakt', 'half-om-half gehakt', 'half om half gehakt', 'gemengd gehakt', 'mixed mince', 'ground meat', 'minced meat', 'mince', 'macinato', 'hackfleisch', 'gemischtes hackfleisch'],
  ['varkensgehakt', A.vlees, 'Varkensgehakt', 'Ground pork', 'varkensgehakt', 'ground pork', 'pork mince', 'minced pork'],
  ['lamsgehakt', A.vlees, 'Lamsgehakt', 'Ground lamb', 'lamsgehakt', 'ground lamb', 'lamb mince', 'minced lamb'],
  ['spekjes', A.vlees, 'Spekjes', 'Bacon lardons', 'spekjes', 'spekblokjes', 'ontbijtspek', 'spek', 'bacon', 'streaky bacon', 'lardons', 'lardon', 'pancetta', 'guanciale'],
  ['chorizo', A.vlees, 'Chorizo', 'Chorizo', 'chorizo', 'chorizo sausage'],
  ['zalmfilet', A.vis, 'Zalmfilet', 'Salmon fillet', 'zalmfilet', 'zalm', 'salmon', 'salmon fillet', 'salmone', 'saumon', 'lachs', 'lachsfilet'],
  ['garnalen', A.vis, 'Garnalen', 'Prawns', 'garnalen', 'garnaal', 'gamba', 'gamba\'s', 'scampi', 'shrimp', 'prawn', 'king prawn', 'jumbo shrimp', 'gamberi', 'crevette'],
  // zuivel en eieren
  ['ei', A.zuivel, 'Eieren', 'Eggs', 'ei', 'eieren', 'egg', 'eggs', 'large egg', 'uovo', 'uova', 'oeuf', 'oeufs', 'huevo', 'huevos'],
  ['eidooier', A.zuivel, 'Eidooiers', 'Egg yolks', 'eidooier', 'eigeel', 'dooier', 'egg yolk', 'yolk', 'tuorlo', 'jaune d\'oeuf', 'eigelb'],
  ['eiwit', A.zuivel, 'Eiwitten', 'Egg whites', 'eiwit', 'egg white', 'albume', 'blanc d\'oeuf', 'eiweiss'],
  ['boter', A.zuivel, 'Boter', 'Butter', 'boter', 'roomboter', 'ongezouten roomboter', 'butter', 'unsalted butter', 'salted butter', 'burro', 'beurre', 'mantequilla', 'beurre doux'],
  ['melk', A.zuivel, 'Melk', 'Milk', 'melk', 'volle melk', 'halfvolle melk', 'milk', 'whole milk', 'latte', 'lait', 'milch', 'leche'],
  ['slagroom', A.zuivel, 'Slagroom', 'Whipping cream', 'slagroom', 'room', 'verse room', 'heavy cream', 'heavy whipping cream', 'whipping cream', 'double cream', 'cream', 'panna', 'panna fresca', 'creme liquide', 'sahne', 'schlagsahne', 'nata'],
  ['kookroom', A.zuivel, 'Kookroom', 'Cooking cream', 'kookroom', 'cooking cream', 'panna da cucina', 'kochsahne'],
  ['creme fraiche', A.zuivel, 'Crème fraîche', 'Crème fraîche', 'creme fraiche', 'creme fraiche epaisse'],
  ['zure room', A.zuivel, 'Zure room', 'Sour cream', 'zure room', 'sour cream', 'schmand', 'saure sahne'],
  ['yoghurt', A.zuivel, 'Yoghurt', 'Yoghurt', 'yoghurt', 'volle yoghurt', 'yogurt', 'plain yogurt', 'natural yogurt', 'yogourt', 'joghurt'],
  ['griekse yoghurt', A.zuivel, 'Griekse yoghurt', 'Greek yoghurt', 'griekse yoghurt', 'greek yogurt', 'greek yoghurt', 'yogurt greco'],
  ['parmezaan', A.zuivel, 'Parmezaanse kaas', 'Parmesan', 'parmezaan', 'parmezaanse kaas', 'parmesan', 'parmesan cheese', 'parmigiano', 'parmigiano reggiano', 'grana padano', 'parmesano'],
  ['pecorino', A.zuivel, 'Pecorino', 'Pecorino', 'pecorino', 'pecorino romano'],
  ['mozzarella', A.zuivel, 'Mozzarella', 'Mozzarella', 'mozzarella', 'buffelmozzarella', 'mozzarella di bufala', 'fresh mozzarella', 'mozzarella cheese'],
  ['feta', A.zuivel, 'Feta', 'Feta', 'feta', 'fetakaas', 'feta cheese'],
  ['ricotta', A.zuivel, 'Ricotta', 'Ricotta', 'ricotta', 'ricotta cheese'],
  ['mascarpone', A.zuivel, 'Mascarpone', 'Mascarpone', 'mascarpone'],
  ['roomkaas', A.zuivel, 'Roomkaas', 'Cream cheese', 'roomkaas', 'cream cheese', 'philadelphia', 'frischkase'],
  ['geraspte kaas', A.zuivel, 'Geraspte kaas', 'Grated cheese', 'geraspte kaas', 'kaas', 'goudse kaas', 'belegen kaas', 'jong belegen kaas', 'cheddar', 'cheddar cheese', 'shredded cheese', 'grated cheese', 'gruyere', 'emmentaler', 'emmental'],
  // brood
  ['bladerdeeg', A.diepvries, 'Bladerdeeg', 'Puff pastry', 'bladerdeeg', 'puff pastry', 'pasta sfoglia', 'pate feuilletee', 'blatterteig'],
  ['stokbrood', A.brood, 'Stokbrood', 'Baguette', 'stokbrood', 'baguette', 'french bread'],
  ['tortilla', A.brood, 'Tortilla\'s (wraps)', 'Tortillas', 'tortilla', 'wrap', 'flour tortilla', 'tortillawrap', 'tortilla wrap'],
  ['pitabrood', A.brood, 'Pitabroodjes', 'Pitta breads', 'pitabrood', 'pitabroodje', 'pita', 'pita bread', 'pitta'],
  // voorraadkast
  ['bloem', A.voorraad, 'Bloem', 'Flour', 'bloem', 'tarwebloem', 'patentbloem', 'flour', 'all-purpose flour', 'all purpose flour', 'plain flour', 'ap flour', 'farina', 'farine', 'mehl', 'harina', 'weizenmehl', 'farina 00'],
  ['zelfrijzend bakmeel', A.voorraad, 'Zelfrijzend bakmeel', 'Self-raising flour', 'zelfrijzend bakmeel', 'zelfrijzende bloem', 'self-raising flour', 'self raising flour', 'self-rising flour'],
  ['suiker', A.voorraad, 'Suiker', 'Sugar', 'suiker', 'kristalsuiker', 'fijne kristalsuiker', 'witte suiker', 'sugar', 'granulated sugar', 'white sugar', 'caster sugar', 'superfine sugar', 'zucchero', 'sucre', 'zucker', 'azucar'],
  ['bruine suiker', A.voorraad, 'Bruine suiker', 'Brown sugar', 'bruine suiker', 'basterdsuiker', 'lichtbruine basterdsuiker', 'donkerbruine basterdsuiker', 'brown sugar', 'light brown sugar', 'dark brown sugar', 'muscovado', 'muscovado sugar'],
  ['poedersuiker', A.voorraad, 'Poedersuiker', 'Icing sugar', 'poedersuiker', 'powdered sugar', 'icing sugar', 'confectioners sugar', 'confectioners\' sugar', 'zucchero a velo', 'puderzucker'],
  ['bakpoeder', A.voorraad, 'Bakpoeder', 'Baking powder', 'bakpoeder', 'baking powder', 'lievito', 'levure chimique', 'backpulver'],
  ['zuiveringszout', A.voorraad, 'Zuiveringszout', 'Baking soda', 'zuiveringszout', 'baking soda', 'bicarbonate of soda', 'natriumbicarbonaat', 'bicarbonaat', 'natron'],
  ['gist', A.voorraad, 'Gist', 'Yeast', 'gist', 'gedroogde gist', 'instant gist', 'yeast', 'instant yeast', 'active dry yeast', 'dry yeast', 'lievito di birra', 'levure', 'hefe', 'trockenhefe'],
  ['vanille-extract', A.voorraad, 'Vanille-extract', 'Vanilla extract', 'vanille-extract', 'vanille extract', 'vanilla extract', 'vanilla', 'pure vanilla extract', 'vanillearoma'],
  ['vanillesuiker', A.voorraad, 'Vanillesuiker', 'Vanilla sugar', 'vanillesuiker', 'vanilla sugar', 'vanillezucker'],
  ['maizena', A.voorraad, 'Maïzena', 'Cornflour', 'maizena', 'maiszetmeel', 'cornstarch', 'corn starch', 'cornflour', 'amido di mais', 'speisestarke'],
  ['cacaopoeder', A.voorraad, 'Cacaopoeder', 'Cocoa powder', 'cacaopoeder', 'cacao', 'cocoa', 'cocoa powder', 'unsweetened cocoa powder', 'cacao amaro', 'kakao'],
  ['pure chocolade', A.voorraad, 'Pure chocolade', 'Dark chocolate', 'pure chocolade', 'dark chocolate', 'bittersweet chocolate', 'semisweet chocolate', 'cioccolato fondente', 'chocolat noir'],
  ['rijst', A.voorraad, 'Rijst', 'Rice', 'rijst', 'witte rijst', 'langkorrelige rijst', 'rice', 'white rice', 'long grain rice', 'riso', 'riz', 'reis', 'arroz', 'basmatirijst', 'basmati rice', 'jasmine rice', 'pandanrijst'],
  ['risottorijst', A.voorraad, 'Risottorijst', 'Risotto rice', 'risottorijst', 'arborio', 'arborio rice', 'carnaroli', 'carnaroli rice', 'risotto rice'],
  ['spaghetti', A.voorraad, 'Spaghetti', 'Spaghetti', 'spaghetti', 'spaghettini'],
  ['penne', A.voorraad, 'Penne', 'Penne', 'penne', 'penne rigate'],
  ['couscous', A.voorraad, 'Couscous', 'Couscous', 'couscous'],
  ['paneermeel', A.voorraad, 'Paneermeel', 'Breadcrumbs', 'paneermeel', 'breadcrumbs', 'bread crumbs', 'dry breadcrumbs', 'pangrattato', 'semmelbrosel'],
  ['panko', A.voorraad, 'Panko', 'Panko', 'panko', 'panko breadcrumbs', 'panko bread crumbs'],
  ['tomatenpuree', A.voorraad, 'Tomatenpuree', 'Tomato paste', 'tomatenpuree', 'tomato paste', 'tomato puree', 'concentrato di pomodoro', 'tomatenmark'],
  ['tomatenblokjes', A.voorraad, 'Tomatenblokjes (blik)', 'Chopped tomatoes (tin)', 'tomatenblokjes', 'tomatenstukjes', 'gehakte tomaten', 'tomaten in blik', 'gepelde tomaten', 'diced tomatoes', 'chopped tomatoes', 'canned tomatoes', 'crushed tomatoes', 'whole peeled tomatoes', 'peeled tomatoes', 'san marzano tomatoes', 'pelati', 'pomodori pelati', 'polpa di pomodoro'],
  ['passata', A.voorraad, 'Passata', 'Passata', 'passata', 'tomatenpassata', 'gezeefde tomaten', 'tomato passata', 'tomato sauce', 'tomatensaus'],
  ['kokosmelk', A.voorraad, 'Kokosmelk', 'Coconut milk', 'kokosmelk', 'coconut milk', 'full-fat coconut milk', 'light coconut milk'],
  ['kikkererwten', A.voorraad, 'Kikkererwten', 'Chickpeas', 'kikkererwten', 'kikkererwt', 'chickpeas', 'chickpea', 'garbanzo beans', 'ceci', 'pois chiches', 'kichererbsen', 'garbanzos'],
  ['kidneybonen', A.voorraad, 'Kidneybonen', 'Kidney beans', 'kidneybonen', 'kidney bonen', 'kidney beans', 'red kidney beans'],
  ['linzen', A.voorraad, 'Linzen', 'Lentils', 'linzen', 'lentils', 'lenticchie', 'lentilles'],
  ['kippenbouillon', A.voorraad, 'Kippenbouillon', 'Chicken stock', 'kippenbouillon', 'kippenbouillonblokje', 'kippenfond', 'chicken broth', 'chicken stock', 'low sodium chicken broth', 'brodo di pollo', 'bouillon de volaille', 'huhnerbruhe'],
  ['groentebouillon', A.voorraad, 'Groentebouillon', 'Vegetable stock', 'groentebouillon', 'groentebouillonblokje', 'groentefond', 'vegetable broth', 'vegetable stock', 'brodo vegetale', 'gemusebruhe'],
  ['runderbouillon', A.voorraad, 'Runderbouillon', 'Beef stock', 'runderbouillon', 'runderfond', 'beef broth', 'beef stock'],
  ['bouillon', A.voorraad, 'Bouillon', 'Stock', 'bouillon', 'bouillonblokje', 'stock', 'broth', 'stock cube', 'brodo', 'bruhe'],
  ['honing', A.voorraad, 'Honing', 'Honey', 'honing', 'honey', 'miele', 'miel', 'honig'],
  ['pijnboompitten', A.voorraad, 'Pijnboompitten', 'Pine nuts', 'pijnboompitten', 'pine nuts', 'pinoli', 'pignons'],
  ['amandelen', A.voorraad, 'Amandelen', 'Almonds', 'amandelen', 'amandel', 'almonds', 'almond', 'mandorle'],
  ['walnoten', A.voorraad, 'Walnoten', 'Walnuts', 'walnoten', 'walnoot', 'walnuts', 'walnut', 'noci'],
  // kruiden en specerijen
  ['zout', A.kruiden, 'Zout', 'Salt', 'zout', 'zeezout', 'grof zeezout', 'fijn zout', 'keukenzout', 'salt', 'sea salt', 'kosher salt', 'table salt', 'flaky salt', 'flaky sea salt', 'sale', 'sel', 'salz', 'sal', 'fleur de sel'],
  ['peper', A.kruiden, 'Peper', 'Black pepper', 'peper', 'zwarte peper', 'versgemalen zwarte peper', 'versgemalen peper', 'pepper', 'black pepper', 'ground black pepper', 'freshly ground black pepper', 'pepe', 'pepe nero', 'poivre', 'poivre noir', 'pfeffer', 'pimienta', 'peper uit de molen'],
  ['paprikapoeder', A.kruiden, 'Paprikapoeder', 'Paprika', 'paprikapoeder', 'gerookt paprikapoeder', 'paprika powder', 'smoked paprika', 'sweet paprika', 'pimenton', 'paprika edelsuss', 'paprika dolce'],
  ['kaneel', A.kruiden, 'Kaneel', 'Cinnamon', 'kaneel', 'kaneelpoeder', 'gemalen kaneel', 'cinnamon', 'ground cinnamon', 'cannella', 'cannelle', 'zimt', 'canela'],
  ['komijn', A.kruiden, 'Komijn', 'Cumin', 'komijn', 'komijnpoeder', 'gemalen komijn', 'djinten', 'cumin', 'ground cumin', 'cumino', 'kreuzkummel', 'comino', 'komijnzaad', 'cumin seed'],
  ['korianderpoeder', A.kruiden, 'Korianderpoeder', 'Ground coriander', 'korianderpoeder', 'gemalen koriander', 'ketoembar', 'ground coriander', 'coriander powder'],
  ['kurkuma', A.kruiden, 'Kurkuma', 'Turmeric', 'kurkuma', 'koenjit', 'geelwortel', 'turmeric', 'ground turmeric', 'curcuma'],
  ['oregano', A.kruiden, 'Oregano', 'Oregano', 'oregano', 'gedroogde oregano', 'dried oregano', 'origano'],
  ['chilivlokken', A.kruiden, 'Chilivlokken', 'Chilli flakes', 'chilivlokken', 'chilivlokjes', 'gedroogde chilivlokken', 'red pepper flakes', 'crushed red pepper', 'chili flakes', 'chilli flakes', 'peperoncino', 'peperoncino secco'],
  ['chilipoeder', A.kruiden, 'Chilipoeder', 'Chilli powder', 'chilipoeder', 'chili powder', 'chilli powder', 'cayennepeper', 'cayenne', 'cayenne pepper'],
  ['nootmuskaat', A.kruiden, 'Nootmuskaat', 'Nutmeg', 'nootmuskaat', 'nutmeg', 'ground nutmeg', 'noce moscata', 'muscade'],
  ['laurier', A.kruiden, 'Laurier', 'Bay leaves', 'laurier', 'laurierblad', 'laurierblaadje', 'bay leaf', 'bay', 'alloro', 'laurier sauce'],
  ['kerriepoeder', A.kruiden, 'Kerriepoeder', 'Curry powder', 'kerriepoeder', 'kerrie', 'curry powder', 'currypoeder'],
  ['garam masala', A.kruiden, 'Garam masala', 'Garam masala', 'garam masala'],
  ['italiaanse kruiden', A.kruiden, 'Italiaanse kruiden', 'Italian seasoning', 'italiaanse kruiden', 'italian seasoning', 'italian herbs', 'dried italian herbs'],
  // olie, azijn en sauzen
  ['olijfolie', A.sauzen, 'Olijfolie', 'Olive oil', 'olijfolie', 'extra vierge olijfolie', 'olive oil', 'extra virgin olive oil', 'evoo', 'olio', 'olio d\'oliva', 'olio extravergine di oliva', 'olio evo', 'huile d\'olive', 'olivenol', 'aceite de oliva'],
  ['olie', A.sauzen, 'Olie (neutraal)', 'Neutral oil', 'olie', 'slaolie', 'zonnebloemolie', 'plantaardige olie', 'neutrale olie', 'arachideolie', 'koolzaadolie', 'raapzaadolie', 'vegetable oil', 'canola oil', 'sunflower oil', 'neutral oil', 'rapeseed oil', 'peanut oil', 'oil', 'cooking oil', 'olio di semi', 'huile', 'speiseol', 'pflanzenol'],
  ['sojasaus', A.sauzen, 'Sojasaus', 'Soy sauce', 'sojasaus', 'ketjap asin', 'soy sauce', 'soya sauce', 'light soy sauce', 'low sodium soy sauce', 'tamari', 'shoyu'],
  ['ketjap manis', A.sauzen, 'Ketjap manis', 'Kecap manis', 'ketjap manis', 'ketjap', 'kecap manis', 'sweet soy sauce'],
  ['witte wijnazijn', A.sauzen, 'Witte wijnazijn', 'White wine vinegar', 'witte wijnazijn', 'white wine vinegar'],
  ['rode wijnazijn', A.sauzen, 'Rode wijnazijn', 'Red wine vinegar', 'rode wijnazijn', 'red wine vinegar'],
  ['balsamicoazijn', A.sauzen, 'Balsamicoazijn', 'Balsamic vinegar', 'balsamicoazijn', 'balsamico', 'balsamic vinegar', 'balsamic', 'aceto balsamico'],
  ['mosterd', A.sauzen, 'Mosterd', 'Mustard', 'mosterd', 'dijonmosterd', 'dijon mosterd', 'mustard', 'dijon mustard', 'dijon', 'moutarde', 'senf'],
  ['mayonaise', A.sauzen, 'Mayonaise', 'Mayonnaise', 'mayonaise', 'mayo', 'mayonnaise'],
  // dranken
  ['witte wijn', A.dranken, 'Witte wijn', 'White wine', 'witte wijn', 'droge witte wijn', 'white wine', 'dry white wine', 'vino bianco', 'vin blanc', 'weisswein'],
  ['rode wijn', A.dranken, 'Rode wijn', 'Red wine', 'rode wijn', 'droge rode wijn', 'red wine', 'dry red wine', 'vino rosso', 'vin rouge', 'rotwein'],
  ['water', A.overig, 'Water', 'Water', 'water', 'warm water', 'koud water', 'lauw water', 'kokend water', 'ijswater', 'cold water', 'warm water', 'boiling water', 'ice water', 'lukewarm water', 'acqua', 'eau', 'wasser', 'agua', 'heet water', 'hot water'],
  ['ijsblokjes', A.diepvries, 'IJsblokjes', 'Ice cubes', 'ijsblokjes', 'ijsblokje', 'ice', 'ice cubes', 'ice cube'],
];
// Wat de meeste mensen in huis hebben: apart onderaan, en water helemaal niet.
const IN_HUIS = new Set(['zout', 'peper', 'olie', 'olijfolie']);
// Keukengerei dat sommige sites tussen de ingrediënten zetten
const GEREI = /^(?:bakvorm|springvorm|cakevorm|taartvorm|ovenschaal|ovenschotel|airfryer|keukenmachine|staafmixer|mixer|blender|foodprocessor|braadpan|koekenpan|wok|pan|bakplaat|oven|thermometer|deegroller|garde|vergiet|zeef|spuitzak|muffinvorm|bundtvorm|ramekins?|baking (?:dish|pan|sheet|tin)|cake (?:pan|tin)|food processor|stand mixer|hand mixer|skillet|dutch oven|sheet pan|loaf pan|pie dish)\b/i;
const NIET_KOPEN = new Set(['water', 'ijsblokjes']);

const BEKEND_OP_STAM = new Map();
for (const e of BEKEND) for (const v of [e[0], ...e.slice(4)]) BEKEND_OP_STAM.set(stamZin(v), e);
// Afgeleid van iets anders: sap, rasp en schil van citrus horen bij de vrucht.
const AFGELEID = [
  [/^(citroen|lemon|limoen|lime|sinaasappel|orange)\s*(sap|juice|rasp|zest|schil|peel|rind)$|^(sap|juice|zest|rasp|schil) (?:van|of) (?:een |de |a |the |1 )?(citroen|lemon|limoen|lime|sinaasappel|orange)s?$/,
    (m) => { const vrucht = m[1] || m[4]; const deel = m[2] || m[3]; return { vrucht, deel: /sap|juice/.test(deel) ? 'sap' : 'rasp' }; }],
];

// ----------------------------------------------------------------------------- een regel ontleden

// Bereiding en maat zeggen niets over wát je moet kopen.
const BEREIDING = new RegExp('\\b(?:' + [
  // nl
  'fijn ?gehakte?', 'grof ?gehakte?', 'gehakte(?= \\w)', 'fijn ?gesneden', 'gesneden', 'gesnipperde?', 'gesnipperd', 'geraspte?', 'geperste?', 'uitgeperste?',
  'gepelde?(?! tomaten)', 'ontpitte?', 'ontvelde?', 'gewassen', 'schoongemaakte?', 'versgemalen', 'vers gemalen', 'gemalen', 'verse', 'vers', 'gedroogde?',
  'zachte', 'koude?', 'lauwe?', 'gesmolten', 'ongezouten', 'gezouten', 'biologische?', 'grote?', 'kleine?', 'middelgrote?', 'flinke?', 'ruime?', 'dunne?',
  'dikke?', 'fijne(?! kristalsuiker)', 'extra vierge', 'in blokjes', 'in reepjes', 'in ringen', 'in ringetjes', 'in plakjes', 'in plakken', 'in partjes', 'in stukjes', 'in stukken',
  'in de lengte', 'gehalveerde?', 'gehalveerd', 'gekookte?', 'geroosterde?', 'afgespoelde?', 'uitgelekte?', 'op kamertemperatuur', 'van de slager', 'kant-en-klare?',
  'ca\\.', 'ongeveer', 'circa',
  // en
  'finely', 'coarsely', 'roughly', 'thinly', 'freshly', 'chopped', 'minced', 'diced', 'sliced', 'grated', 'shredded', 'crushed(?! (?:red pepper|tomatoes))', 'peeled(?! tomatoes)',
  'seeded', 'deseeded', 'pitted', 'trimmed', 'rinsed', 'drained', 'halved', 'quartered', 'cubed', 'julienned', 'melted', 'softened', 'beaten', 'lightly',
  'at room temperature', 'room temperature', 'cold', 'large', 'medium', 'small', 'extra[- ]large', 'jumbo(?! shrimp)', 'fresh', 'dried', 'packed', 'firmly', 'loosely',
  'heaping', 'heaped', 'level', 'organic', 'boneless', 'skinless', 'skin-on', 'bone-in', 'good[- ]quality', 'store-bought', 'homemade',
  'low[- ]sodium', 'reduced[- ]sodium', 'kosher(?= salt)', 'sea(?= salt)', 'extra[- ]virgin', 'about', 'approximately', 'approx\\.?',
].join('|') + ')(?=$|[\\s,.;)])', 'gi');
const NA_DE_NAAM = /(?:^|\s)(?:naar smaak|naar keuze|om te bakken|om in te bakken|voor erbij|om te serveren|voor het serveren|ter garnering|voor de garnering|om te garneren|optioneel|eventueel|evt\.?|indien nodig|to taste|for serving|to serve|for garnish|for garnishing|for frying|for the pan|optional|as needed|if needed|plus (?:more|extra)|divided|or more|of meer|or to taste)\b.*$/i;

function naamUitRest(rest) {
  let s = ` ${rest} `;
  s = s.replace(/\([^)]*\)/g, ' ').replace(/\[[^\]]*\]/g, ' ');
  s = s.split(/\s*[,;:]\s+|\s*;\s*|\s+-\s+|\s+–\s+/)[0];
  s = s.replace(NA_DE_NAAM, ' ');
  s = s.replace(BEREIDING, ' ');
  s = s.replace(/^\s*(?:of|van|de|het|een|a|an|the)\s+/i, ' ');
  s = s.replace(/\s+\d+(?:[.,]\d+)?\s*(?:g|gr|gram|ml|cl|l|kg|oz)\.?\s*$/i, ' ');
  s = s.replace(/\b(?:en|and|&|of|or)\s*$/i, ' ');
  return s.replace(/\s+/g, ' ').replace(/^[\s.,*•-]+|[\s.,*•-]+$/g, '').trim();
}

// "1 (14 oz) can diced tomatoes", "1 blik (400 g) tomatenblokjes", "2 blikjes tomatenpuree à 70 g"
const HAAK_MAAT = /^\(\s*(?:ca\.?\s*|about\s+|ongeveer\s+)?(\d+(?:[.,]\d+)?)\s*[- ]?\s*(ounces?|oz\.?|grams?|gram|gr\.?|g|ml|milliliters?|cl|l|liters?|lbs?\.?|pounds?|kg|cm)\.?\s*\)\s*/i;
const A_MAAT = /\s+(?:à|a|van|of)\s+(?:ca\.?\s*)?(\d+(?:[.,]\d+)?)\s*(g|gram|gr|ml|cl|l|oz|kg)\b\.?/i;
const MAAT_UNIT = (u) => {
  const x = u.toLowerCase().replace(/\.$/, '');
  if (/^(?:ounces?|oz)$/.test(x)) return 'oz';
  if (/^(?:grams?|gram|gr|g)$/.test(x)) return 'g';
  if (/^(?:ml|milliliters?)$/.test(x)) return 'ml';
  if (x === 'cl') return 'cl';
  if (/^(?:l|liters?)$/.test(x)) return 'l';
  if (/^(?:lbs?|pounds?)$/.test(x)) return 'lb';
  if (x === 'kg') return 'kg';
  if (x === 'cm') return 'cm';
  return null;
};

// Telwoorden aan het begin: "een handje", "twee uien", "a pinch", "half blik"
const TELWOORD_GETAL = { een: '1', 'één': '1', 'eén': '1', twee: '2', drie: '3', vier: '4', vijf: '5', zes: '6', zeven: '7', acht: '8',
  tien: '10', twaalf: '12', half: '½', halve: '½', anderhalf: '1½', anderhalve: '1½', one: '1', two: '2', three: '3', four: '4', five: '5',
  six: '6', eight: '8', ten: '10', twelve: '12', a: '1', an: '1', 'a half': '½', dozen: '12', 'a dozen': '12', 'een dozijn': '12' };
const TELWOORD_RE = new RegExp(`^(${Object.keys(TELWOORD_GETAL).sort((x, y) => y.length - x.length).map(esc).join('|')})\\s+(?=\\S)`, 'i');

// Eén ingrediëntregel -> een of meer onderdelen { naam, sleutel, entry, maat: {soort, q}, deel }
export function ontleed(regel) {
  let tekst = String(regel || '').replace(/^\s*(?:[-•*▪·]|\d{1,2}[.)])\s+/, '').trim();
  const tw = tekst.match(TELWOORD_RE);
  // "a"/"an"/"een" alleen vóór een telwoord of maat ("a pinch of salt", "een handje"), niet in "a few"
  if (tw && (!/^(?:a|an|een|één|eén)$/i.test(tw[1]) || TEL_VOOR.test(tekst.slice(tw[0].length)) || /^(?:cup|tablespoon|teaspoon|eetlepel|theelepel|kopje|ounce|pound|liter|kilo)/i.test(tekst.slice(tw[0].length)))) {
    tekst = TELWOORD_GETAL[tw[1].toLowerCase()] + ' ' + tekst.slice(tw[0].length);
  }
  if (!tekst || /:\s*$/.test(tekst) && !/\d/.test(tekst)) return [];
  const citrus = tekst.match(/^(?:(?:het|de|the)\s+)?(?:(?:fijn\s*)?geraspte\s+|finely grated\s+|grated\s+)?(?:sap|juice|rasp|zest|schil|peel|rind)\b[^()]*?\b(?:van|of)\s+(?:(\d+(?:[.,]\d+)?|½|een|a|an|1\/2)\s+)?(?:(?:biologische|onbespoten|organic|unwaxed|grote|large|kleine|small|halve|half)\s+)*(citroen(?:en)?|lemons?|limoen(?:en)?|limes?|sinaasappel(?:s|en)?|oranges?)\b/i);
  if (citrus) {
    const n = citrus[1] ? (parseNumber(citrus[1]) ?? (/½|1\/2/.test(citrus[1]) ? 0.5 : 1)) : 1;
    const h = herken(citrus[2]);
    return [{ ...h, maat: { soort: 'stuks', q: n }, naSmaak: false }];
  }
  const p = parseIngredient(tekst);
  let q = p.qty2 ?? p.qty;
  let unit = p.unit;
  let rest = p.rest;
  let tel = null;
  let maat = null; // { soort: 'g'|'ml'|'cm'|'stuks'|<telwoord>, q }
  const naSmaak = NA_DE_NAAM.test(` ${rest}`) && /naar smaak|to taste/i.test(rest);

  if (q != null && !unit) {
    // "1 (14 oz) can tomatoes": de maat tussen haakjes geldt per blik
    const hm = rest.match(HAAK_MAAT);
    let perStuk = null;
    if (hm) { perStuk = { q: parseNumber(hm[1]), unit: MAAT_UNIT(hm[2]) }; rest = rest.slice(hm[0].length); }
    const tm = rest.match(TEL_VOOR);
    if (tm) {
      tel = telwoord(tm[1]);
      rest = rest.slice(tm[0].length);
      const hm2 = rest.match(HAAK_MAAT);
      if (hm2) { perStuk = { q: parseNumber(hm2[1]), unit: MAAT_UNIT(hm2[2]) }; rest = rest.slice(hm2[0].length); }
      const am = rest.match(A_MAAT);
      if (am) {
        rest = rest.replace(A_MAAT, ' ');
        if (!perStuk) perStuk = { q: parseNumber(am[1]), unit: MAAT_UNIT(am[2]) };
      }
    }
    // Haakjes ná de naam: "1 stuk gember (3 cm)", "1 blik tomatenblokjes (400 g)"
    if (!perStuk) {
      const achter = rest.match(/\(\s*(?:ca\.?\s*|about\s+|ongeveer\s+)?(\d+(?:[.,]\d+)?)\s*[- ]?\s*(ounces?|oz\.?|grams?|gram|gr\.?|g|ml|cl|l|kg|cm)\.?\s*\)/i);
      if (achter && ['blik', 'pot', 'pak', 'zak', 'bakje', 'fles', 'stuk'].includes(tel)) perStuk = { q: parseNumber(achter[1]), unit: MAAT_UNIT(achter[2]) };
    }
    if (perStuk && perStuk.unit && perStuk.q && ['blik', 'pot', 'pak', 'zak', 'bakje', 'fles', 'stuk', null].includes(tel)) {
      const u = UNITS[perStuk.unit];
      maat = { soort: u.kind === 'mass' ? 'g' : u.kind === 'len' ? 'cm' : 'ml', q: q * perStuk.q * u.f };
      tel = null;
    }
  }
  if (q != null && unit) {
    const u = UNITS[unit];
    // "2 tbsp (30 g) butter": de grammen tussen haakjes zijn het preciest
    const hm = rest.match(HAAK_MAAT);
    if (hm && u.kind !== 'mass' && MAAT_UNIT(hm[2]) && UNITS[MAAT_UNIT(hm[2])].kind === 'mass') {
      const u2 = UNITS[MAAT_UNIT(hm[2])];
      maat = { soort: 'g', q: parseNumber(hm[1]) * u2.f * ((p.qty2 ?? p.qty) / p.qty) };
      rest = rest.slice(hm[0].length);
    } else {
      maat = { soort: u.kind === 'mass' ? 'g' : u.kind === 'vol' ? 'ml' : 'cm', q: q * u.f, lepel: unit === 'tbsp' || unit === 'tsp' };
    }
  }

  let naam = naamUitRest(rest);
  // "knoflookteentjes", "laurierblaadjes"; "garlic cloves", "celery ribs"
  if (!tel && !unit && !maat) {
    const woorden = naam.split(' ');
    const laatste = woorden[woorden.length - 1] || '';
    const vast = laatste.match(TEL_ACHTER_VAST);
    if (vast && woorden.length === 1) { naam = vast[1]; tel = telwoord(vast[2]); }
    else if (woorden.length > 1 && TEL_ACHTER_LOS.has(norm(laatste))) { naam = woorden.slice(0, -1).join(' '); tel = telwoord(laatste); }
    else if (vast && woorden.length > 1) { woorden[woorden.length - 1] = vast[1]; naam = woorden.join(' '); tel = telwoord(vast[2]); }
  }
  if (q != null && !maat) maat = tel && tel !== 'stuk' ? { soort: tel, q } : { soort: 'stuks', q };
  if (!naam) return [];

  // "zout en peper", "salt and pepper": twee dingen (alleen als het allebei bekende dingen zijn en er geen maat staat)
  if (q == null) {
    const delen = naam.split(/\s+(?:en|and|&|of|or|\/)\s+|\s*\/\s*/);
    if (delen.length === 2 && delen.some((d) => herken(d).entry) && delen.every((d) => d.split(' ').length <= 3)) {
      return delen.map((d) => ({ ...herken(d), maat: null, naSmaak }));
    }
  }
  const h = herken(naam, maat);
  return [{ ...h, maat, naSmaak }];
}

// Welk ingrediënt is het? Geeft { naam (zoals in het recept), sleutel, entry (of null), deel ('sap'/'rasp') }
function herken(naam, maat) {
  const n = norm(naam);
  const af = AFGELEID.map(([re, f]) => { const m = n.match(re); return m ? f(m) : null; }).find(Boolean);
  if (af) {
    const e = BEKEND_OP_STAM.get(stamZin(af.vrucht));
    if (e) return { naam, sleutel: e[0], entry: e, deel: af.deel };
  }
  let s = stamZin(n);
  let e = BEKEND_OP_STAM.get(s);
  // "paprika" in een theelepel is paprikapoeder; een hele paprika is groente
  if (e && e[0] === 'paprika' && maat && (['ml'].includes(maat.soort) || (maat.soort === 'g' && maat.q < 20))) {
    e = BEKEND_OP_STAM.get(stamZin('paprikapoeder'));
  }
  // "kipfilet in reepjes" is al opgeschoond; probeer anders de laatste twee of het laatste woord ("Italiaanse tomaten")
  if (!e) {
    const w = s.split(' ');
    for (let i = 1; i < w.length && !e; i++) {
      const staart = w.slice(i).join(' ');
      const kandidaat = BEKEND_OP_STAM.get(staart);
      // Alleen als wat ervoor staat geen soort aanduidt (rode/zoete/gerookte ...): dat is een ander product
      if (kandidaat && !/(?:^| )(?:rod|rood|red|gel|geel|yellow|gron|groen|green|zwart|black|wit|white|zoet|sweet|gerookt|smoked|bruin|brown|zur|zuur|sour|griek|greek|halfvol|vol|light|licht|donker|dark|vegan|vega|vegetarisch|plantaardig|gezouten|salted|roze|pink|paars|purple|oranj|orange)(?:e|te|se)?$/.test(w.slice(0, i).join(' '))) {
        e = kandidaat;
      }
    }
  }
  if (e) return { naam, sleutel: e[0], entry: e, deel: null };
  return { naam, sleutel: s, entry: null, deel: null };
}

// ----------------------------------------------------------------------------- afdeling van de winkel

const AFDELINGEN = ['groente', 'vlees', 'vis', 'zuivel', 'brood', 'voorraad', 'kruiden', 'sauzen', 'dranken', 'diepvries', 'overig'];
const AFDELING_RE = [
  ['vis', /\b(?:\w*vis|fish|zalm\w*|salmon|tonijn|tuna|kabeljauw|cod|garnal\w*|shrimp|prawns?|mossel\w*|mussels|inktvis|squid|ansjovis|anchov\w*|makreel|mackerel|forel|trout|scampi|kreeft|lobster|krab|crab|sardine\w*|zeebaars|sea bass|heilbot|halibut|schol|tilapia|pangasius|haring|herring|oesters?|oysters?|sint-jakobsschelp\w*|scallops?|calamari|octopus|zeeduivel|monkfish|dorade|sea bream|tong|sole|kabeljauwfilet|witvis|white fish)\b/],
  ['vlees', /\b(?:kip\w*|kippen\w*|chicken|rund\w*|beef|varken\w*|pork|lams?\w*|lamb|\w*gehakt|mince|ground (?:beef|pork|lamb|turkey|meat)|worst\w*|\w*worst|sausages?|spek\w*|bacon|ham|chorizo|salami|prosciutto|pancetta|guanciale|kalkoen\w*|turkey|eend\w*|duck|biefstuk|steak|entrecote|ossenhaas|varkenshaas|\w*vlees|meat|veal|kalfs?\w*|spareribs|ribs|schnitzel|filet|merguez|shoarma|gyros|lardons?|braadworst|rookworst|slavinken?|hamburgers?|drumsticks?|kipdij\w*|sucade|riblappen|hachee)\b/],
  ['zuivel', /\b(?:melk|milk|room|cream|boter|butter|kaas|cheese|yoghurt|yogh?urt|kwark|quark|ei|eieren|eggs?|creme|crème|mascarpone|ricotta|feta|mozzarella|burrata|parmezaan|parmesan|pecorino|gorgonzola|brie|camembert|halloumi|cheddar|gruyere|emmentaler|karnemelk|buttermilk|vla|custard|skyr|labneh|ghee)\b/],
  ['groente', /\b(?:\w*sla|lettuce|\w*kool|cabbage|broccoli|spinazie|spinach|andijvie|witlof|chicory|boerenkool|kale|asperge\w*|asparagus|bieten?|beets?|beetroot|radijs\w*|radish\w*|selderij|celery|knolselderij|celeriac|pastinaak|parsnip|raap|turnip|koolrabi|rabarber|rhubarb|peulen|peultjes|snow peas|sugar snap|tuinbonen|edamame|taug[eé]|bean sprouts|paksoi|bok choy|champignons?|paddenstoel\w*|mushrooms?|shiitake|oesterzwam\w*|pompoen|squash|courgette|zucchini|aubergine|eggplant|komkommer|cucumber|paprika|peppers?|tomaat|tomaten|tomato\w*|ui|uien|onions?|sjalot\w*|shallots?|prei|leeks?|knoflook|garlic|gember|ginger|wortel\w*|carrots?|aardappel\w*|potato\w*|mais|corn|avocado\w*|citroen\w*|lemons?|limoen\w*|limes?|sinaasappel\w*|oranges?|mandarijn\w*|grapefruit|appel\w*|apples?|peer|peren|pears?|banan\w*|bananas?|aardbei\w*|strawberr\w*|framboz\w*|raspberr\w*|bessen|berries|blueberr\w*|druiven|grapes|kers\w*|cherr\w*|perzik\w*|peach\w*|nectarine\w*|abrikoz\w*|apricots?|pruimen|plums?|mango\w*|ananas|pineapple|meloen|melon|watermeloen|watermelon|kiwi\w*|granaatappel\w*|pomegranate|vijgen|figs?|dadels?|dates?|rozijn\w*|raisins?|kruiden|herbs|peterselie|parsley|koriander|cilantro|basilicum|basil|munt|mint|dille|dill|bieslook|chives|rozemarijn|rosemary|tijm|thyme|salie|sage|dragon|tarragon|kervel|chervil|citroengras|lemongrass|venkel|fennel|artisjok\w*|artichoke\w*|olijven|olives|kappertjes|capers|zoete aardappel\w*|sweet potato\w*|groente\w*|vegetables?|veggies|rucola|arugula|waterkers|watercress|veldsla|spruitjes|sprouts)\b/],
  ['brood', /\b(?:\w*brood\w*|bread|baguette|ciabatta|focaccia|pita|naan|tortilla\w*|wraps?|croissants?|brioche|bolletjes|buns?|rolls|bagels?|toast|beschuit|crackers?|crostini)\b/],
  ['diepvries', /\b(?:diepvries\w*|frozen|bevroren|ijs|ice cream|roomijs|bladerdeeg|filodeeg|puff pastry|phyllo|filo|doperwten|peas)\b/],
  ['kruiden', /\b(?:zout|salt|peper|pepper|kaneel|cinnamon|komijn|cumin|kurkuma|turmeric|paprikapoeder|paprika powder|smoked paprika|nootmuskaat|nutmeg|kruidnagel\w*|cloves|kardemom|cardamom|steranijs|star anise|anijs|anise|laurier\w*|bay leaves|oregano|chilivlok\w*|chili flakes|cayenne\w*|kerrie\w*|curry powder|garam masala|ras el hanout|za'?atar|sumak|sumac|piment|allspice|vanille\w*|vanilla|saffraan|saffron|mosterdzaad|mustard seeds?|venkelzaad|fennel seeds?|korianderzaad|coriander seeds?|karwijzaad|caraway|sesamzaad|sesame seeds?|maanzaad|poppy seeds?|specerij\w*|spices?|seasoning|kruidenmix|bouillonpoeder|gedroogde \w+|dried \w+|ground \w+)\b/],
  ['sauzen', /\b(?:\w*olie|oil|\w*azijn|vinegar|\w*saus|sauce|ketjap|kecap|mosterd|mustard|mayonaise|mayo\w*|ketchup|sambal|sriracha|harissa|pesto|tahin[ia]?|pindakaas|peanut butter|siroop|syrup|honing|honey|jam|chutney|miso|gochujang|vissaus|fish sauce|oestersaus|oyster sauce|hoisin|worcestershire|tabasco|dressing)\b/],
  ['dranken', /\b(?:\w*wijn|wine|bier|beer|cider|port|sherry|marsala|cognac|brandy|rum|wodka|vodka|gin|whisky|whiskey|likeur|liqueur|amaretto|prosecco|champagne|vermout|vermouth|frisdrank|soda|sap|juice|koffie|coffee|espresso|thee|tea|tonic|spa)\b/],
  ['voorraad', /\b(?:pasta|spaghetti\w*|penne|macaroni|tagliatelle|fusilli|farfalle|lasagne\w*|lasagna|noedels|noodles|mie|rijst\w*|rice|risotto\w*|couscous|bulgur|quinoa|polenta|griesmeel|semolina|bloem|flour|\w*meel|suiker|sugar|bakpoeder|baking (?:powder|soda)|gist|yeast|cacao\w*|cocoa|chocolade\w*|chocolate|havermout|oats|muesli|granola|noten|nuts|amandel\w*|almonds?|walno\w*|walnuts?|hazelno\w*|hazelnuts?|cashew\w*|pinda\w*|peanuts?|pistache\w*|pistachios?|pecan\w*|pijnboompitten|pine nuts|zaden|seeds|kokos\w*|coconut|bouillon\w*|stock|broth|fond|blik\w*|canned|tomatenpuree|tomato paste|passata|bonen|beans|linzen|lentils|kikkererwten|chickpeas|maizena|cornstarch|gelatine|paneermeel|breadcrumbs|panko|koekjes|biscuits|cookies|lange vingers|ladyfingers|savoiardi|crackers?|chips|tortillachips|rozijnen|cranberries|dadels|abrikozen \(gedroogd\)|kokosmelk|coconut milk|tonijn in blik)\b/],
];
function afdeling(sleutel, entry, naam) {
  if (entry) return entry[1];
  const n = norm(naam);
  for (const [a, re] of AFDELING_RE) if (re.test(n) || re.test(sleutel)) return a;
  return 'overig';
}

// ----------------------------------------------------------------------------- de lijst maken

function telLabel(soort, q, lang) {
  const tw = TELWOORDEN[soort];
  if (!tw) return '';
  const paar = tw[lang] || tw.en;
  return q > 1.001 ? paar[1] : paar[0];
}

function toonGetal(q) {
  const f = formatFraction(q);
  return Math.abs(parseNumber(f.replace(' ', ' ')) - q) < 0.03 ? f : String(Math.round(q * 10) / 10).replace('.', ',');
}

// Vloeibaar: dat koop je per liter of fles, dus dat blijft in milliliters (of lepels).
const VLOEIBAAR = /olie|oil|melk|milk|room|cream|bouillon|stock|broth|wijn|wine|azijn|vinegar|saus|sauce|ketjap|kecap|honing|honey|siroop|syrup|sap\b|juice|water|kokosmelk|passata|bier|beer|likeur|liqueur|extract|amaretto|rum|cognac|koffie|coffee|yoghurt|yogurt|karnemelk|buttermilk/i;

// Hoeveelheden van één ingrediënt bij elkaar: { g, ml, cm, stuks, <telwoord>: q, lepel: alleen lepels? }
function telOp(bak, maat, entryOfNaam, sleutel = '') {
  if (!maat || !maat.q) return;
  let { soort, q } = maat;
  // Een eetlepel boter of een kopje bloem telt mee als gewicht: zo koop je het (vanaf een eetlepel; een theelepel
  // bakpoeder blijft een theelepel). Vloeibare dingen blijven in milliliters.
  if (soort === 'ml' && !VLOEIBAAR.test(`${sleutel} ${entryOfNaam}`)) {
    const d = densityFor(entryOfNaam);
    if (d && (bak.g || q >= 14.5)) { soort = 'g'; q = (q / 240) * d; }
  }
  if (soort === 'ml') bak.lepel = (bak.lepel ?? true) && !!maat.lepel;
  bak[soort] = (bak[soort] || 0) + q;
}

// Hoeveel er nodig is, als tekst: "450 g + 2", "5 teentjes + 1 el"
export function toonHoeveelheid(bak, { system = 'metric', lang = 'nl', naam = '' } = {}) {
  const stukken = [];
  // Achteraf toch grammen? Dan gaat het volume (als het een vaste stof is) er ook bij.
  if (bak.g && bak.ml) {
    const d = densityFor(naam);
    if (d) { bak = { ...bak, g: bak.g + (bak.ml / 240) * d, ml: 0 }; }
  }
  if (bak.g) {
    const f = formatIngredient(`${Math.round(bak.g * 10) / 10} g ${naam}`, { system, lang });
    stukken.push(`${f.qty} ${f.unit}`.trim());
  }
  if (bak.ml) {
    if (system !== 'us' && bak.lepel && bak.ml < 60) {
      const el = bak.ml / 15;
      stukken.push(el >= 0.99 ? `${toonGetal(el)} ${lang === 'nl' ? 'el' : 'tbsp'}` : `${toonGetal(bak.ml / 5)} ${lang === 'nl' ? 'tl' : 'tsp'}`);
    } else {
      const f = formatIngredient(`${Math.round(bak.ml * 10) / 10} ml ${naam}`, { system, lang });
      stukken.push(`${f.qty} ${f.unit}`.trim());
    }
  }
  // Stuks, blikken, bossen en teentjes koop (en gebruik) je heel: naar boven afronden. Een snufje of scheutje niet.
  const heel = (q) => Math.max(1, Math.ceil(q - 0.05));
  if (bak.stuks) stukken.push(String(heel(bak.stuks)));
  for (const soort of Object.keys(TELWOORDEN)) {
    if (soort === 'stuk' || !bak[soort]) continue;
    const q = HELE_TELWOORDEN.has(soort) ? heel(bak[soort]) : bak[soort];
    stukken.push(`${HELE_TELWOORDEN.has(soort) ? q : toonGetal(q)} ${telLabel(soort, q, lang)}`);
  }
  if (bak.cm) {
    const f = formatIngredient(`${Math.round(bak.cm * 10) / 10} cm ${naam}`, { system, lang });
    stukken.push(`${f.qty} ${f.unit}`.trim());
  }
  return stukken.join(' + ');
}

const hoofdletter = (s) => s.charAt(0).toUpperCase() + s.slice(1);

// gangen: [{ naam: 'Hoofdgerecht', recept: {...}, porties: 4 }]; personen: voor hoeveel mensen (of null: zoals in
// het recept). Geeft { afdelingen: [{ afdeling, items }], inHuis: [items], factoren: [{gang, factor, bekend}] }
export function maakLijst(gangen, { personen = null, system = 'metric', lang = 'nl' } = {}) {
  const items = new Map();
  const factoren = [];
  for (const g of gangen || []) {
    const r = g.recept;
    if (!r) continue;
    const porties = Number(g.porties || r.servings) || null;
    const factor = personen && porties ? personen / porties : 1;
    factoren.push({ gang: g.naam, factor, bekend: !!porties });
    for (const groep of r.ingredient_groups || []) {
      for (const regel of groep.items || []) {
        for (const deel of ontleed(regel)) {
          if (NIET_KOPEN.has(deel.sleutel) || GEREI.test(norm(deel.naam))) continue;
          const maat = deel.maat ? { ...deel.maat, q: deel.maat.q * factor } : null;
          const sleutel = deel.sleutel + (deel.deel ? `:${deel.deel}` : '');
          let it = items.get(deel.sleutel);
          if (!it) {
            it = { sleutel: deel.sleutel, entry: deel.entry, namen: new Map(), bak: {}, delen: {}, gangen: [], regels: [], naSmaak: false };
            items.set(deel.sleutel, it);
          }
          it.namen.set(deel.naam, (it.namen.get(deel.naam) || 0) + 1);
          if (deel.deel) {
            it.delen[deel.deel] = it.delen[deel.deel] || {};
            telOp(it.delen[deel.deel], maat, deel.naam, deel.sleutel);
          } else {
            telOp(it.bak, maat, deel.entry ? deel.entry[3] : deel.naam, deel.sleutel);
          }
          if (!maat && deel.naSmaak) it.naSmaak = true;
          if (!it.gangen.includes(g.naam)) it.gangen.push(g.naam);
          it.regels.push({ gang: g.naam, tekst: regel });
          void sleutel;
        }
      }
    }
  }
  const uit = new Map(AFDELINGEN.map((a) => [a, []]));
  const inHuis = [];
  for (const it of items.values()) {
    const naamVoorMaat = it.entry ? it.entry[3] : [...it.namen.keys()][0];
    let naam;
    if (it.entry) naam = lang === 'nl' ? it.entry[2] : it.entry[3];
    else naam = hoofdletter([...it.namen.entries()].sort((a, b) => b[1] - a[1] || a[0].length - b[0].length)[0][0]);
    let hoeveel = toonHoeveelheid(it.bak, { system, lang, naam: naamVoorMaat });
    for (const [deel, bak] of Object.entries(it.delen)) {
      const h = toonHoeveelheid(bak, { system, lang, naam: '' });
      const label = deel === 'sap' ? (lang === 'nl' ? 'sap' : 'juice') : (lang === 'nl' ? 'rasp' : 'zest');
      // Sap: zeg erbij hoeveel vruchten dat ongeveer zijn (een citroen geeft zo'n 45 ml).
      const perVrucht = { citroen: 45, limoen: 30, sinaasappel: 80 }[it.sleutel];
      const vruchten = deel === 'sap' && perVrucht && bak.ml && !bak.g ? Math.max(1, Math.ceil(bak.ml / perVrucht - 0.15)) : 0;
      const stuk = h ? `${h} ${label}` : label;
      hoeveel = [hoeveel, vruchten ? `± ${vruchten} (${stuk})` : stuk].filter(Boolean).join(' + ');
    }
    if (!hoeveel && it.naSmaak) hoeveel = lang === 'nl' ? 'naar smaak' : 'to taste';
    const item = { sleutel: it.sleutel, naam, hoeveel, gangen: it.gangen, regels: it.regels, afdeling: afdeling(it.sleutel, it.entry, naam) };
    if (IN_HUIS.has(it.sleutel)) inHuis.push(item);
    else uit.get(item.afdeling).push(item);
  }
  const afdelingen = [];
  for (const [afd, lijst] of uit) {
    if (!lijst.length) continue;
    lijst.sort((a, b) => a.naam.localeCompare(b.naam, lang));
    afdelingen.push({ afdeling: afd, items: lijst });
  }
  return { afdelingen, inHuis, factoren };
}

// Als platte tekst, om te kopiëren of te delen (Notities, WhatsApp).
export function alsTekst(lijst, { titel = '', afdelingNaam = (a) => a, inHuisNaam = 'In huis', afgevinkt = new Set(), extra = [] } = {}) {
  const regels = [];
  if (titel) regels.push(titel, '');
  const regel = (it) => `${afgevinkt.has(it.sleutel) ? '☑' : '☐'} ${it.naam}${it.hoeveel ? ` — ${it.hoeveel}` : ''}`;
  for (const a of lijst.afdelingen) {
    regels.push(afdelingNaam(a.afdeling));
    for (const it of a.items) regels.push(regel(it));
    regels.push('');
  }
  if (extra.length) {
    regels.push(afdelingNaam('extra'));
    for (const x of extra) regels.push(`${afgevinkt.has(x.sleutel) ? '☑' : '☐'} ${x.naam}`);
    regels.push('');
  }
  if (lijst.inHuis.length) {
    regels.push(inHuisNaam);
    for (const it of lijst.inHuis) regels.push(regel(it));
  }
  return regels.join('\n').trim();
}
