// Een tijd (voorbereiden, bereiden) invullen in uren en minuten. Opgeslagen wordt het aantal minuten.

import { h } from './dom.js';
import { t } from './i18n.js';

export const MAX_MIN = 60 * 24 * 14; // dezelfde grens als de server (twee weken)

const BREUK = { '½': 1 / 2, '¼': 1 / 4, '¾': 3 / 4, '⅓': 1 / 3, '⅔': 2 / 3 };
const UREN = 'u|uur|uren|h|hr|hrs|hour|hours';
const MINUTEN = 'm|min|mins|minuut|minuten|minute|minutes';
const KLOK = new RegExp(`^(\\d{1,4})\\s*(?::|${UREN})\\s*(\\d{1,4})\\s*(?:${MINUTEN})?$`);
const GETAL = new RegExp(`^(\\d{1,5}(?:[.,]\\d+)?)?\\s*([½¼¾⅓⅔])?\\s*(${UREN}|${MINUTEN})?$`);

// Eén vakje lezen. `perEenheid` is 60 voor het urenvakje en 1 voor het minutenvakje.
// "2", "1,5", "1.5", "1½" en "½" tellen in de eenheid van het vakje; "1:30", "1u30" en "1 uur 30 min" zijn
// uren en minuten; "90 min" of "2 uur" zeggen zelf wat ze zijn. Geeft minuten, null als het vakje leeg is,
// of NaN als er iets staat wat geen tijd is.
export function leesVakje(tekst, perEenheid) {
  const s = String(tekst ?? '').toLowerCase().replace(/\s+/g, ' ').trim();
  if (!s) return null;
  const klok = s.match(KLOK);
  if (klok) return Number(klok[1]) * 60 + Number(klok[2]);
  const m = s.match(GETAL);
  if (!m || (!m[1] && !m[2])) return NaN;
  const getal = (m[1] ? Number(m[1].replace(',', '.')) : 0) + (m[2] ? BREUK[m[2]] : 0);
  const per = m[3] ? (m[3].startsWith('m') ? 1 : 60) : perEenheid;
  return Math.round(getal * per);
}

// De twee vakjes samen, in minuten. Null als er geen tijd staat (leeg, nul of onleesbaar).
export function totaal(uren, minuten) {
  const a = leesVakje(uren, 60), b = leesVakje(minuten, 1);
  const som = (Number.isFinite(a) ? a : 0) + (Number.isFinite(b) ? b : 0);
  return som > 0 ? Math.min(som, MAX_MIN) : null;
}

// Minuten terug naar de twee vakjes: 90 → ['1', '30'], 120 → ['2', ''], 45 → ['', '45'].
export function splits(min) {
  if (!min || !(min > 0)) return ['', ''];
  const m = Math.min(Math.round(min), MAX_MIN), u = Math.floor(m / 60), r = m % 60;
  return [u ? String(u) : '', r ? String(r) : ''];
}

// De totale tijd na het bewerken. Zijn voorbereiden en bereiden niet veranderd, dan blijft de totale tijd zoals
// hij was (die kan ook wachten of rijzen bevatten); anders is het de som, of de oude als er niets meer staat.
export function totaleTijd(oud, prep, cook) {
  if (prep === (oud.prep_min || null) && cook === (oud.cook_min || null)) return oud.total_min || null;
  return prep || cook ? (prep || 0) + (cook || 0) : (oud.total_min || null);
}

// Het veld: [ 1 ] uur [ 30 ] min. `el.minuten()` geeft de tijd in minuten (of null).
// Na het invullen zet het veld de tijd netjes neer (90 minuten wordt 1 uur 30 min), zodat je ziet wat er
// begrepen is. Pijltjestoetsen: een uur of vijf minuten erbij of eraf.
export function duurVeld(minuten, { naam = '', klasse = 'ed-num' } = {}) {
  const [u0, m0] = splits(minuten);
  const vakje = (soort, invoer, waarde, wat) => h('input', {
    class: `${klasse} ${soort}`, type: 'text', inputmode: invoer, autocomplete: 'off', maxlength: '16',
    placeholder: '0', value: waarde, 'aria-label': naam ? `${naam}: ${wat}` : wat,
  });
  const uren = vakje('duur-u', 'decimal', u0, t('duur.uren'));
  const min = vakje('duur-m', 'numeric', m0, t('duur.minuten'));
  const el = h('span', { class: 'duur' },
    uren, h('span', { class: 'duur-eenheid', 'aria-hidden': 'true' }, t('duur.u')),
    min, h('span', { class: 'duur-eenheid', 'aria-hidden': 'true' }, t('duur.min')));

  const fout = (vak, ja) => {
    vak.classList.toggle('ongeldig', ja);
    if (ja) vak.setAttribute('aria-invalid', 'true'); else vak.removeAttribute('aria-invalid');
  };
  const zet = (m) => {
    const [u, r] = splits(m);
    uren.value = u;
    min.value = r;
  };
  const netjes = () => {
    const a = leesVakje(uren.value, 60), b = leesVakje(min.value, 1);
    fout(uren, Number.isNaN(a));
    fout(min, Number.isNaN(b));
    if (!Number.isNaN(a) && !Number.isNaN(b)) zet(totaal(uren.value, min.value));
  };
  for (const [vak, per, stap] of [[uren, 60, 60], [min, 1, 5]]) {
    vak.addEventListener('change', netjes);
    vak.addEventListener('input', () => {
      if (vak.classList.contains('ongeldig') && !Number.isNaN(leesVakje(vak.value, per))) fout(vak, false);
    });
    vak.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return;
      const a = leesVakje(uren.value, 60), b = leesVakje(min.value, 1);
      if (Number.isNaN(a) || Number.isNaN(b)) return;
      e.preventDefault();
      const nu = (a || 0) + (b || 0);
      zet(Math.max(0, Math.min(MAX_MIN, nu + (e.key === 'ArrowUp' ? stap : -stap))));
      vak.dispatchEvent(new Event('input', { bubbles: true }));
    });
  }
  el.minuten = () => totaal(uren.value, min.value);
  return el;
}
