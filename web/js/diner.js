// Dinermodus: meerdere recepten bij elkaar (voorgerecht, hoofdgerecht, nagerecht en gangen die je zelf toevoegt),
// voor een aantal personen, met één slimme boodschappenlijst.
//
// Een gang vul je met een link (zoals altijd), een stuk tekst, een recept uit je eigen receptenboek, of een foto,
// PDF of Word-bestand. Met een account bewaart RecipAI het diner (ook wat je op de boodschappenlijst afvinkt);
// zonder account blijft het in deze pagina tot je het venster sluit.
import { h, api } from './dom.js';
import { icon } from './icons.js';
import { t, getLang, errorText, getAutoTranslate } from './i18n.js';
import { maakLijst, alsTekst } from './boodschappen.js';
import { zoekPaneel } from './zoeken.js';
import { fmtMinutes } from './render.js';

const STANDAARD_GANGEN = ['voorgerecht', 'hoofdgerecht', 'nagerecht'];
const AFDELING_VOLGORDE = ['groente', 'vlees', 'vis', 'zuivel', 'brood', 'voorraad', 'kruiden', 'sauzen', 'dranken', 'diepvries', 'overig'];

// Het diner waaraan je werkt (ook zonder account): blijft bewaard als je even een recept opent en terugkomt.
let concept = null;

export function leegDiner() {
  return {
    id: null, titel: '', personen: 4, afgevinkt: [], extra: [], notities: '',
    gangen: STANDAARD_GANGEN.map((g) => ({ naam: t(`diner.${g}`), recept: null, recept_id: null, bron: '' })),
  };
}

export function huidigConcept() { return concept; }
export function zetConcept(d) { concept = d; }

// Welke gang uit je receptenboek past bij deze naam (voor de filters bij het kiezen)?
function gangLabel(naam) {
  const n = (naam || '').toLowerCase();
  if (/voor|start|entr|amuse|appet/.test(n)) return 'voorgerecht';
  if (/soep|soup/.test(n)) return 'soep';
  if (/hoofd|main/.test(n)) return 'hoofdgerecht';
  if (/bij|side/.test(n)) return 'bijgerecht';
  if (/na|dessert|toet|sweet/.test(n)) return 'nagerecht';
  return null;
}

// ctx: { state, navigate, openModal, toast, openAuth, loadLibrary, renderSidebar, setTop, leesBestanden, openRecept, isMobile }
export function dinerPagina(ctx, startDiner) {
  const { state } = ctx;
  const d = startDiner;
  concept = d;
  let tab = 'menu';
  let bewaarTimer = null;
  let bezigMetBewaren = false;
  let opnieuwBewaren = false;
  const lang = getLang();

  const titel = h('input', { class: 'diner-titel', type: 'text', maxlength: '120', value: d.titel, placeholder: t('diner.titelPh'), 'aria-label': t('diner.titelPh') });
  titel.addEventListener('input', () => { d.titel = titel.value; planBewaren(); });
  const personenEl = h('span', { class: 'diner-personen-n' }, String(d.personen || 4));
  const stap = (delta) => {
    d.personen = Math.max(1, Math.min(100, (d.personen || 4) + delta));
    personenEl.textContent = String(d.personen);
    tekenGangen();
    tekenLijst();
    planBewaren();
  };
  const personen = h('div', { class: 'diner-personen', role: 'group', 'aria-label': t('diner.personen') },
    h('button', { type: 'button', class: 'icon-btn small', 'aria-label': '−', html: icon('minus'), onclick: () => stap(-1) }),
    h('span', null, personenEl, ' ', h('span', { class: 'muted' }, t('diner.personenKort'))),
    h('button', { type: 'button', class: 'icon-btn small', 'aria-label': '+', html: icon('plus'), onclick: () => stap(1) }));
  const status = h('span', { class: 'diner-status muted small' });

  const tabMenu = h('button', { type: 'button', role: 'tab', class: 'diner-tab on', onclick: () => kiesTab('menu') }, h('span', { html: icon('utensils') }), t('diner.menu'));
  const tellerLijst = h('span', { class: 'diner-tab-n' });
  const tabLijst = h('button', { type: 'button', role: 'tab', class: 'diner-tab', onclick: () => kiesTab('lijst') }, h('span', { html: icon('cart') }), t('diner.boodschappen'), tellerLijst);
  const gangenEl = h('div', { class: 'diner-gangen' });
  const lijstEl = h('div', { class: 'diner-lijst', hidden: true });
  const extraGang = h('button', { type: 'button', class: 'btn btn-outline diner-nieuwe-gang', onclick: nieuweGang }, h('span', { html: icon('plus') }), t('diner.gangToevoegen'));
  const menuEl = h('div', { class: 'diner-menu' }, gangenEl, extraGang);

  const el = h('div', { class: 'thread diner' },
    h('div', { class: 'diner-kop' }, titel, h('div', { class: 'diner-kop-rij' }, personen, status)),
    h('div', { class: 'diner-tabs', role: 'tablist' }, tabMenu, tabLijst),
    menuEl, lijstEl);

  function kiesTab(welke) {
    tab = welke;
    tabMenu.classList.toggle('on', welke === 'menu');
    tabLijst.classList.toggle('on', welke === 'lijst');
    menuEl.hidden = welke !== 'menu';
    lijstEl.hidden = welke !== 'lijst';
    if (welke === 'lijst') tekenLijst();
  }

  // ------------------------------------------------------------------ bewaren

  function zetStatus(tekst) { status.textContent = tekst || ''; }

  function dinerVoorServer() {
    return {
      titel: d.titel || t('diner.standaardTitel'), personen: d.personen, afgevinkt: d.afgevinkt, extra: d.extra, notities: d.notities,
      gangen: d.gangen.map((g) => ({ naam: g.naam, recept: g.recept, recept_id: g.recept_id, bron: g.bron })),
    };
  }

  function planBewaren() {
    if (!state.user) {
      zetStatus(d.gangen.some((g) => g.recept) ? t('diner.nietBewaard') : '');
      return;
    }
    if (!d.id && !d.gangen.some((g) => g.recept)) return; // pas bewaren als er iets in staat
    clearTimeout(bewaarTimer);
    bewaarTimer = setTimeout(bewaar, 700);
  }

  async function bewaar() {
    if (!state.user) return;
    if (bezigMetBewaren) { opnieuwBewaren = true; return; }
    bezigMetBewaren = true;
    zetStatus(t('diner.bewaren'));
    try {
      if (d.id) {
        await api('PUT', `diners/${d.id}`, { diner: dinerVoorServer() });
      } else {
        const res = await api('POST', 'diners', { diner: dinerVoorServer() });
        d.id = res.id;
        if (location.pathname === '/diner') history.replaceState(null, '', `/diner/${d.id}`);
      }
      zetStatus(t('diner.bewaard'));
      await ctx.loadLibrary();
      ctx.renderSidebar();
    } catch (e) {
      zetStatus(errorText(e.code));
    } finally {
      bezigMetBewaren = false;
      if (opnieuwBewaren) { opnieuwBewaren = false; bewaar(); }
    }
  }

  // ------------------------------------------------------------------ gangen

  function nieuweGang() {
    const g = { naam: '', recept: null, recept_id: null, bron: '', nieuw: true };
    d.gangen.push(g);
    tekenGangen();
    const inputs = gangenEl.querySelectorAll('.gang-naam');
    inputs[inputs.length - 1]?.focus();
  }

  function gangKaart(g, i) {
    const naam = h('input', { class: 'gang-naam', type: 'text', maxlength: '40', value: g.naam, placeholder: t('diner.gangNaamPh'), 'aria-label': t('diner.gangNaamPh') });
    naam.addEventListener('input', () => { g.naam = naam.value; planBewaren(); });
    naam.addEventListener('change', () => tekenLijst());
    const weg = h('button', { type: 'button', class: 'icon-btn small', title: t('diner.gangWeg'), 'aria-label': t('diner.gangWeg'), html: icon('x') });
    weg.addEventListener('click', () => {
      if (g.recept && !window.confirm(t('diner.gangWegVraag', { naam: g.naam || g.recept.title }))) return;
      d.gangen.splice(i, 1);
      if (!d.gangen.length) d.gangen.push({ naam: '', recept: null, recept_id: null, bron: '' });
      tekenGangen();
      tekenLijst();
      planBewaren();
    });
    const kop = h('div', { class: 'gang-kop' }, naam, weg);
    const kaart = h('section', { class: 'gang' + (g.recept ? ' vol' : '') }, kop);

    if (g.bezig) {
      kaart.append(h('div', { class: 'gang-bezig' }, h('span', { class: 'spinner' }), h('span', { class: 'shimmer' }, g.bezig)));
      return kaart;
    }
    if (g.recept) {
      const r = g.recept;
      const porties = Number(r.servings) || null;
      const tijd = r.total_min || ((r.prep_min || 0) + (r.cook_min || 0)) || null;
      const meta = [tijd ? fmtMinutes(tijd) : null, porties ? t('diner.portiesNaar', { van: porties, naar: d.personen }) : t('diner.portiesOnbekend')].filter(Boolean).join(' · ');
      const beeld = r.image ? h('img', { class: 'gang-foto', src: r.image, alt: '', loading: 'lazy', referrerpolicy: 'no-referrer', onerror: (e) => e.target.replaceWith(h('span', { class: 'gang-foto leeg', html: icon('utensils') })) })
        : h('span', { class: 'gang-foto leeg', html: icon('utensils') });
      const open = h('button', { type: 'button', class: 'gang-recept', onclick: () => ctx.openRecept(g, d) },
        beeld, h('span', { class: 'gang-tekst' }, h('span', { class: 'gang-titel' }, r.title), h('span', { class: 'muted small' }, meta)));
      const vervang = h('button', { type: 'button', class: 'btn btn-ghost btn-small', onclick: () => { g.recept = null; g.recept_id = null; g.bron = ''; tekenGangen(); tekenLijst(); planBewaren(); } }, t('diner.vervang'));
      kaart.append(open, h('div', { class: 'gang-acties' }, vervang));
      return kaart;
    }
    // Leeg: link of tekst, uit je receptenboek, of een foto/bestand
    const invoer = h('input', { class: 'gang-invoer', type: 'text', inputmode: 'url', autocomplete: 'off', spellcheck: 'false', placeholder: t('diner.invoerPh'), 'aria-label': t('diner.invoerPh') });
    const ok = h('button', { type: 'button', class: 'send small', 'aria-label': 'OK', html: icon('arrowUp') });
    const go = () => vulMetInvoer(g, invoer.value.trim());
    invoer.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); go(); } });
    invoer.addEventListener('paste', (e) => {
      // Een heel recept (meerdere regels) plakken: dat past niet in één regel, dus meteen uitlezen
      const tekst = e.clipboardData?.getData('text/plain') || '';
      if (tekst.includes('\n') && tekst.trim().length > 40 && !/^\s*(https?:\/\/|www\.)\S+\s*$/i.test(tekst)) {
        e.preventDefault();
        vulMetInvoer(g, tekst.trim(), { tekst: true });
        return;
      }
      setTimeout(() => { if (/^\s*(https?:\/\/|www\.)\S+\s*$/i.test(invoer.value)) go(); }, 0);
    });
    invoer.addEventListener('input', () => ok.classList.toggle('aan', !!invoer.value.trim()));
    ok.addEventListener('click', go);
    const boek = h('button', { type: 'button', class: 'btn btn-outline btn-small', onclick: () => kiesUitBoek(g) }, h('span', { html: icon('book') }), t('diner.uitBoek'));
    const bestand = h('input', { type: 'file', hidden: true, multiple: true, accept: 'image/*,.pdf,.docx,.doc,.odt,.rtf,.txt,.md,.html,.htm' });
    bestand.addEventListener('change', () => { const files = [...bestand.files]; bestand.value = ''; if (files.length) vulMetBestanden(g, files); });
    const foto = h('button', { type: 'button', class: 'btn btn-outline btn-small', onclick: () => bestand.click() }, h('span', { html: icon('camera') }), t('diner.fotoBestand'));
    if (g.fout) kaart.append(h('p', { class: 'form-error gang-fout' }, g.fout));
    kaart.append(h('div', { class: 'gang-invoerrij' }, h('span', { class: 'composer-icon', html: icon('link') }), invoer, ok),
      h('div', { class: 'gang-knoppen' }, boek, foto, bestand));
    return kaart;
  }

  function tekenGangen() {
    gangenEl.replaceChildren(...d.gangen.map(gangKaart));
    extraGang.hidden = d.gangen.length >= 12;
  }

  async function zetRecept(g, recipe, { recept_id = null, bron = '' } = {}) {
    let r = recipe;
    // In een andere taal? Dan meteen (snel) vertalen, zodat de boodschappenlijst in jouw taal is.
    if (r.lang && r.lang !== lang && state.status.translate && getAutoTranslate()) {
      g.bezig = t('recipe.translating');
      tekenGangen();
      try {
        const res = await api('POST', 'translate', { recipe: r, lang });
        r = { ...res.recipe, method: r.method };
      } catch { /* dan het origineel */ }
    }
    g.recept = r;
    g.recept_id = recept_id;
    g.bron = bron;
    g.bezig = null;
    g.fout = null;
    if (!d.titel && !titel.value && d.gangen.filter((x) => x.recept).length === 1) { /* titel blijft leeg tot je hem invult */ }
    tekenGangen();
    tekenLijst();
    planBewaren();
  }

  async function vulMetInvoer(g, waarde, { tekst = false } = {}) {
    if (!waarde) return;
    const isLink = !tekst && /^(https?:\/\/|www\.)\S+$/i.test(waarde);
    // Een paar woorden zonder link: dan zoek je in je eigen receptenboek
    if (!isLink && !tekst && waarde.length < 80 && state.user) { kiesUitBoek(g, waarde); return; }
    g.bezig = t(isLink ? 'diner.ophalen' : 'loading.find');
    g.fout = null;
    tekenGangen();
    try {
      const res = isLink ? await api('POST', 'import', { url: waarde, lang }) : await api('POST', 'import-text', { text: waarde });
      await zetRecept(g, res.recipe, { bron: isLink ? waarde : '' });
    } catch (e) {
      g.bezig = null;
      g.fout = errorText(e.code, e.extra || {});
      tekenGangen();
    }
  }

  async function vulMetBestanden(g, files) {
    g.bezig = t('bestand.bezig');
    g.fout = null;
    tekenGangen();
    try {
      const gelezen = await ctx.leesBestanden(files, { voortgang: (tekst) => { g.bezig = tekst; tekenGangen(); } });
      const recipe = gelezen?.recipe;
      if (!recipe) { g.bezig = null; tekenGangen(); return; }
      await zetRecept(g, recipe);
    } catch (e) {
      g.bezig = null;
      g.fout = errorText(e.code, e.extra || {});
      tekenGangen();
    }
  }

  function kiesUitBoek(g, zoek = '') {
    if (!state.user) { ctx.openAuth('login', { reason: t('diner.boekInloggen') }); return; }
    const label = gangLabel(g.naam);
    const recepten = [...state.library.recipes, ...(state.library.huishouden?.recepten || [])];
    const heeftLabel = label && recepten.some((r) => (r.labels?.gang || []).includes(label));
    const paneel = zoekPaneel(recepten, {
      knopTekst: t('diner.kies'),
      start: { q: zoek, gang: heeftLabel ? [label] : [] },
      kies: async (r) => {
        m.close();
        g.bezig = t('diner.ophalen');
        tekenGangen();
        try {
          const res = await api('GET', `recipes/${r.id}`);
          // Een recept van iemand uit je huishouden: als kopie in het diner (zijn recept kan veranderen of verdwijnen)
          await zetRecept(g, res.recipe, r.van ? {} : { recept_id: r.id });
        } catch (e) {
          g.bezig = null;
          g.fout = errorText(e.code);
          tekenGangen();
        }
      },
    });
    const m = ctx.openModal({ title: t('diner.kiesTitel', { gang: g.naam || t('diner.gang') }), body: paneel, className: 'modal-zoek' });
    if (!ctx.isMobile()) setTimeout(() => paneel.focusZoek(), 50);
  }

  // ------------------------------------------------------------------ boodschappenlijst

  const afgevinkt = () => new Set(d.afgevinkt);
  function vink(sleutel) {
    const s = afgevinkt();
    if (s.has(sleutel)) s.delete(sleutel); else s.add(sleutel);
    d.afgevinkt = [...s];
    planBewaren();
  }

  function lijstNu() {
    return maakLijst(d.gangen.filter((g) => g.recept).map((g) => ({ naam: g.naam || g.recept.title, recept: g.recept })),
      { personen: d.personen, system: state.system, lang });
  }

  function tekenLijst() {
    const lijst = lijstNu();
    const n = lijst.afdelingen.reduce((a, x) => a + x.items.length, 0) + d.extra.length;
    tellerLijst.textContent = n ? String(n) : '';
    if (tab !== 'lijst') return;
    const vinkjes = afgevinkt();
    const rij = (it, extra = false) => {
      const aan = vinkjes.has(it.sleutel);
      const knop = h('button', { type: 'button', class: 'bl-item' + (aan ? ' af' : ''), role: 'checkbox', 'aria-checked': String(aan) },
        h('span', { class: 'bl-vink', html: aan ? icon('check') : '' }),
        h('span', { class: 'bl-tekst' }, h('span', { class: 'bl-naam' }, it.naam),
          !extra && it.gangen?.length && d.gangen.filter((g) => g.recept).length > 1 ? h('span', { class: 'bl-gangen muted small' }, it.gangen.join(' · ')) : null),
        it.hoeveel ? h('span', { class: 'bl-hoeveel' }, it.hoeveel) : null);
      knop.addEventListener('click', () => { vink(it.sleutel); tekenLijst(); });
      if (it.regels?.length) knop.title = it.regels.map((x) => `${x.gang}: ${x.tekst}`).join('\n');
      if (extra) {
        const weg = h('button', { type: 'button', class: 'icon-btn small bl-weg', 'aria-label': t('diner.extraWeg'), html: icon('x') });
        weg.addEventListener('click', () => { d.extra = d.extra.filter((x) => x.sleutel !== it.sleutel); d.afgevinkt = d.afgevinkt.filter((x) => x !== it.sleutel); tekenLijst(); planBewaren(); });
        return h('div', { class: 'bl-rij' }, knop, weg);
      }
      return knop;
    };
    const blokken = [];
    if (!lijst.afdelingen.length && !lijst.inHuis.length && !d.extra.length) {
      blokken.push(h('p', { class: 'muted' }, t('diner.lijstLeeg')));
    }
    const onbekend = lijst.factoren.filter((f) => !f.bekend);
    if (onbekend.length && d.personen) {
      blokken.push(h('p', { class: 'muted small bl-noot' }, t('diner.portiesOnbekendLijst', { gangen: onbekend.map((f) => f.gang).join(', ') })));
    }
    const volgorde = [...lijst.afdelingen].sort((a, b) => AFDELING_VOLGORDE.indexOf(a.afdeling) - AFDELING_VOLGORDE.indexOf(b.afdeling));
    for (const a of volgorde) {
      blokken.push(h('section', { class: 'bl-afdeling' }, h('h3', null, t(`afdeling.${a.afdeling}`)), ...a.items.map((it) => rij(it))));
    }
    // Zelf toegevoegd
    const nieuw = h('input', { class: 'input bl-nieuw', type: 'text', maxlength: '160', placeholder: t('diner.extraPh'), 'aria-label': t('diner.extraPh') });
    nieuw.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' || !nieuw.value.trim()) return;
      d.extra.push({ naam: nieuw.value.trim(), sleutel: `extra:${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}` });
      tekenLijst();
      planBewaren();
      lijstEl.querySelector('.bl-nieuw')?.focus();
    });
    blokken.push(h('section', { class: 'bl-afdeling' }, h('h3', null, t('afdeling.extra')), ...d.extra.map((x) => rij(x, true)), nieuw));
    if (lijst.inHuis.length) {
      const inHuis = h('details', { class: 'bl-afdeling bl-inhuis' }, h('summary', null, h('h3', null, t('afdeling.inHuis'), h('span', { class: 'muted small' }, ` (${lijst.inHuis.length})`))),
        ...lijst.inHuis.map((it) => rij(it)));
      blokken.push(inHuis);
    }
    // Delen en kopiëren
    const tekst = () => alsTekst(lijst, {
      titel: `${d.titel || t('diner.standaardTitel')} · ${t('diner.voorPersonen', { n: d.personen })}`,
      afdelingNaam: (a) => t(`afdeling.${a}`), inHuisNaam: t('afdeling.inHuis'), afgevinkt: afgevinkt(), extra: d.extra,
    });
    const kopieer = h('button', { type: 'button', class: 'btn btn-outline' }, h('span', { html: icon('copy') }), t('diner.kopieer'));
    kopieer.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(tekst()); ctx.toast(t('diner.gekopieerd')); } catch { ctx.toast(t('diner.kopierenMislukt')); }
    });
    const knoppen = [kopieer];
    if (navigator.share) {
      knoppen.push(h('button', { type: 'button', class: 'btn btn-light', onclick: () => navigator.share({ title: d.titel || t('diner.standaardTitel'), text: tekst() }).catch(() => {}) },
        h('span', { html: icon('share') }), t('diner.deel')));
    }
    if (d.afgevinkt.length) {
      knoppen.push(h('button', { type: 'button', class: 'btn btn-ghost', onclick: () => { d.afgevinkt = []; tekenLijst(); planBewaren(); } }, t('diner.allesUit')));
    }
    blokken.push(h('div', { class: 'bl-knoppen' }, knoppen));
    lijstEl.replaceChildren(...blokken);
  }

  tekenGangen();
  tekenLijst();
  if (!state.user && d.gangen.some((g) => g.recept)) zetStatus(t('diner.nietBewaard'));
  el.toonLijst = () => kiesTab('lijst');
  el.bewaarNu = () => { clearTimeout(bewaarTimer); return bewaar(); };
  el.diner = d;
  return el;
}

// De schakelaar boven de invoerbalk: één recept, of een heel diner.
export function modusSchakelaar(modus, kies) {
  const knop = (m, ic, label) => h('button', { type: 'button', role: 'radio', 'aria-checked': String(modus === m), class: modus === m ? 'on' : '', onclick: () => { if (modus !== m) kies(m); } },
    h('span', { html: icon(ic) }), label);
  return h('div', { class: 'modus', role: 'radiogroup', 'aria-label': t('modus.label') },
    knop('recept', 'link', t('modus.recept')), knop('diner', 'utensils', t('modus.diner')));
}
