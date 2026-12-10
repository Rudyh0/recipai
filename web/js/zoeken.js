// Zoeken in je eigen receptenboek: op naam of ingrediënt, en met filters voor tijd, gang, soort, keuken en dieet.
// Alles gebeurt in de browser, op de bibliotheek die de app toch al heeft (met tijd, labels en een zoektekst).
import { h } from './dom.js';
import { icon } from './icons.js';
import { t } from './i18n.js';

const GROEPEN = ['gang', 'soort', 'keuken', 'dieet'];
const GANG_VOLGORDE = ['voorgerecht', 'soep', 'hoofdgerecht', 'bijgerecht', 'nagerecht', 'ontbijt', 'lunch', 'snack', 'drankje'];
const TIJDEN = [15, 30, 45, 60];

export function norm(s) {
  return (s || '').toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '');
}

// Hoe een label heet in de taal van de app (de labels zelf zijn Nederlandse sleutels).
export function labelNaam(waarde) {
  const k = `label.${waarde}`;
  const v = t(k);
  if (v !== k) return v;
  return waarde.charAt(0).toUpperCase() + waarde.slice(1);
}

export function past(r, st) {
  if (st.tijd && !(r.tijd && r.tijd <= st.tijd)) return false;
  for (const g of GROEPEN) {
    if (st[g].size && !(r.labels?.[g] || []).some((x) => st[g].has(x))) return false;
  }
  const woorden = norm(st.q).split(/\s+/).filter(Boolean);
  if (woorden.length) {
    const tekst = r.zoek || norm(r.title);
    if (!woorden.every((w) => tekst.includes(w))) return false;
  }
  return true;
}

function metaRegel(r) {
  const stukken = [];
  if (r.tijd) stukken.push(r.tijd >= 60 ? `${Math.floor(r.tijd / 60)} u${r.tijd % 60 ? ` ${r.tijd % 60} min` : ''}` : `${r.tijd} min`);
  for (const g of ['keuken', 'soort', 'gang']) for (const x of (r.labels?.[g] || []).slice(0, 2)) stukken.push(labelNaam(x));
  return [...new Set(stukken)].join(' · ');
}

// recepten: de bibliotheek (state.library.recipes). kies(r): wat er gebeurt als je op een recept klikt.
// start: { q, gang: [...], soort: [...], ... } om mee te beginnen (bijvoorbeeld alleen voorgerechten).
export function zoekPaneel(recepten, { kies, knopTekst, start = {} } = {}) {
  const st = { q: start.q || '', tijd: start.tijd || null, gang: new Set(start.gang || []), soort: new Set(start.soort || []),
    keuken: new Set(start.keuken || []), dieet: new Set(start.dieet || []) };
  const input = h('input', { type: 'search', class: 'input zoek-input', value: st.q, placeholder: t('zoek.placeholder'), 'aria-label': t('zoek.placeholder') });
  const teller = h('p', { class: 'muted small zoek-teller' });
  const lijst = h('div', { class: 'zoek-resultaten' });

  const chip = (tekst, aan, klik) => h('button', { type: 'button', class: `chip${aan ? ' on' : ''}`, 'aria-pressed': String(aan), onclick: klik }, tekst);
  const filters = h('div', { class: 'zoek-filters' });

  function aanwezig(groep) {
    const tel = new Map();
    for (const r of recepten) for (const x of r.labels?.[groep] || []) tel.set(x, (tel.get(x) || 0) + 1);
    let waarden = [...tel.keys()];
    if (groep === 'gang') waarden.sort((a, b) => GANG_VOLGORDE.indexOf(a) - GANG_VOLGORDE.indexOf(b));
    else waarden.sort((a, b) => tel.get(b) - tel.get(a) || a.localeCompare(b));
    return waarden;
  }

  function tekenFilters() {
    const rijen = [];
    const heeftTijd = recepten.some((r) => r.tijd);
    if (heeftTijd) {
      rijen.push(h('div', { class: 'zoek-rij' }, h('span', { class: 'zoek-rij-naam' }, t('zoek.tijd')),
        h('div', { class: 'chips' }, TIJDEN.map((m) => chip(m === 60 ? t('zoek.uur') : t('zoek.max', { n: m }), st.tijd === m,
          () => { st.tijd = st.tijd === m ? null : m; tekenFilters(); toon(); })))));
    }
    for (const g of GROEPEN) {
      const waarden = aanwezig(g);
      if (!waarden.length) continue;
      rijen.push(h('div', { class: 'zoek-rij' }, h('span', { class: 'zoek-rij-naam' }, t(`zoek.${g}`)),
        h('div', { class: 'chips' }, waarden.map((w) => chip(labelNaam(w), st[g].has(w), () => {
          if (st[g].has(w)) st[g].delete(w); else st[g].add(w);
          tekenFilters();
          toon();
        })))));
    }
    filters.replaceChildren(...rijen);
  }

  function toon() {
    const hits = recepten.filter((r) => past(r, st));
    teller.textContent = recepten.length ? t('zoek.aantal', { n: hits.length }) : '';
    if (!recepten.length) {
      lijst.replaceChildren(h('p', { class: 'muted' }, t('zoek.leeg')));
      return;
    }
    if (!hits.length) {
      lijst.replaceChildren(h('p', { class: 'muted' }, t('zoek.geen')));
      return;
    }
    lijst.replaceChildren(...hits.slice(0, 200).map((r) => {
      const beeld = r.image ? h('img', { class: 'zoek-foto', src: r.image, alt: '', loading: 'lazy', referrerpolicy: 'no-referrer',
        onerror: (e) => { e.target.replaceWith(h('span', { class: 'zoek-foto leeg', html: icon('book') })); } })
        : h('span', { class: 'zoek-foto leeg', html: icon('book') });
      const item = h('button', { type: 'button', class: 'zoek-item', onclick: () => kies?.(r) },
        beeld, h('span', { class: 'zoek-tekst' }, h('span', { class: 'zoek-titel' }, r.title),
          h('span', { class: 'muted small' }, [r.van ? t('huis.vanKort', { naam: r.van.naam }) : '', metaRegel(r)].filter(Boolean).join(' · '))),
        knopTekst ? h('span', { class: 'zoek-kies' }, knopTekst) : null);
      return item;
    }));
  }

  input.addEventListener('input', () => { st.q = input.value; toon(); });
  tekenFilters();
  toon();
  const el = h('div', { class: 'zoek-paneel' }, input, filters, teller, lijst);
  el.focusZoek = () => input.focus();
  return el;
}

