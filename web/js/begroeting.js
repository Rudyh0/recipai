// De kop boven de invoerbalk: elke keer een andere, een paar passen bij het moment van de dag.

import { getLang } from './i18n.js';

const ALTIJD = {
  nl: [
    'Wat gaan we vandaag koken?',
    'Chef, waar mag ik je mee helpen?',
    'Simpele maaltijd of een culinair hoogstandje?',
    'Wat gaat het worden: pasta, pizza of toch iets Grieks?',
    'Waar heb je zin in?',
    'Wat schaft de pot vandaag?',
    'Snel iets op tafel of lekker uitgebreid?',
    'Zoet, hartig of allebei?',
    'Comfortfood of eens iets nieuws?',
    'Welk gerecht mag het worden, chef?',
    'Iets met wat er nog in de koelkast ligt?',
    'Stamppot, sushi of shakshuka?',
    'Vega, vis of vlees vandaag?',
    'Ovenschotel of uit de wok?',
    'Soep, salade of iets uit de oven?',
    'Taart bakken of brood kneden?',
    'Welk recept wil je bewaren?',
    'Heb je een link of een foto voor me?',
    'Welk kookboek gaan we vandaag digitaliseren?',
    'Iets voor doordeweeks of voor het weekend?',
    'Klaar om de keuken in te duiken?',
    'Curry, risotto of een goede stoofpot?',
    'Welk recept ga je vandaag proberen?',
    'Tapas, mezze of een flinke pan pasta?',
  ],
  en: [
    'What are we cooking today?',
    'Chef, how can I help?',
    'A simple meal or a culinary masterpiece?',
    'What will it be: pasta, pizza or something Greek?',
    'What are you in the mood for?',
    'Something quick or something special?',
    'Sweet, savoury or both?',
    'Comfort food or something new?',
    'Which dish will it be, chef?',
    'Something with what is left in the fridge?',
    'Stew, sushi or shakshuka?',
    'Veggie, fish or meat today?',
    'From the oven or from the wok?',
    'Soup, salad or a bake?',
    'Baking a cake or kneading bread?',
    'Which recipe would you like to keep?',
    'Got a link or a photo for me?',
    'Which cookbook are we digitising today?',
    'Something for a weeknight or for the weekend?',
    'Ready to get cooking?',
    'Curry, risotto or a hearty stew?',
    'Which recipe are you trying today?',
    'Tapas, mezze or a big pot of pasta?',
  ],
};

const DAGDEEL = {
  nl: {
    ochtend: ['Goedemorgen, chef! Wat gaan we vandaag maken?', 'Ontbijt, lunch of alvast het avondeten plannen?'],
    middag: ['Al een idee voor vanavond?', 'Wat wordt het avondeten?'],
    avond: ['Wat staat er vanavond op tafel?', 'Nog op zoek naar iets voor vanavond?'],
    nacht: ['Nachtelijke trek? Ik help je graag.', 'Alvast plannen voor morgen?'],
  },
  en: {
    ochtend: ['Good morning, chef! What are we making today?', 'Breakfast, lunch or planning dinner already?'],
    middag: ['Any ideas for tonight yet?', 'What is for dinner?'],
    avond: ['What is on the table tonight?', 'Still looking for something for tonight?'],
    nacht: ['Late-night cravings? Happy to help.', 'Planning ahead for tomorrow?'],
  },
};

export function dagdeel(uur) {
  if (uur >= 6 && uur < 11) return 'ochtend';
  if (uur >= 11 && uur < 16) return 'middag';
  if (uur >= 16 && uur < 22) return 'avond';
  return 'nacht';
}

// Alle koppen die nu passen (de vaste en die van dit moment van de dag).
export function begroetingen(lang = 'nl', uur = new Date().getHours()) {
  const l = ALTIJD[lang] ? lang : 'nl';
  return [...ALTIJD[l], ...DAGDEEL[l][dagdeel(uur)]];
}

let vorige = null;

// Een willekeurige kop, nooit twee keer achter elkaar dezelfde.
export function begroeting(lang = getLang(), uur = new Date().getHours(), kans = Math.random) {
  const lijst = begroetingen(lang, uur).filter((x) => x !== vorige);
  vorige = lijst[Math.floor(kans() * lijst.length) % lijst.length];
  return vorige;
}
