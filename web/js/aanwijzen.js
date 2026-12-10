// De OCR een handje helpen: op de foto zelf aanwijzen waar de titel, de ingrediënten, de bereiding (en eventueel
// porties, tijden, een omschrijving of een tip) staan. De server leest dan precies die stukken, en die komen in
// het recept dat je aan het nakijken bent; de rest blijft zoals het was.

import { h } from './dom.js';
import { t } from './i18n.js';
import { icon } from './icons.js';
import { totaleTijd } from './duur.js';

export const ROLLEN = ['titel', 'ingredienten', 'bereiding', 'porties', 'bereidingstijd', 'kooktijd', 'omschrijving', 'tip'];
const GELEID = ['titel', 'ingredienten', 'bereiding']; // na een kader door naar de volgende die nog leeg is
const MIN_B = 0.012; // kleiner (als deel van de foto) is een tik, geen kader
const MIN_H = 0.006;

// ---------------------------------------------------------------------------- zonder scherm (ook voor de tests)

// Een kader netjes binnen de foto: { x, y, b, h } als deel van de foto.
export function binnenFoto(k) {
  const x = Math.min(Math.max(k.x, 0), 1);
  const y = Math.min(Math.max(k.y, 0), 1);
  return { ...k, x, y, b: Math.min(Math.max(k.b, 0), 1 - x), h: Math.min(Math.max(k.h, 0), 1 - y) };
}

// Wat er naar de server gaat: [{ foto, rol, x, y, b, h }], in de volgorde waarin je de kaders tekende.
export function gebiedenVan(fotos) {
  const alle = [];
  fotos.forEach((f, foto) => (f.kaders || []).forEach((k) => alle.push({ foto, rol: k.rol, x: k.x, y: k.y, b: k.b, h: k.h, n: k.n })));
  return alle.sort((a, b) => a.n - b.n).map((k) => binnenFoto({ foto: k.foto, rol: k.rol, x: k.x, y: k.y, b: k.b, h: k.h }));
}

const VELDEN = ['title', 'ingredient_groups', 'instruction_groups', 'servings', 'prep_min', 'cook_min', 'total_min', 'description', 'notes'];

// Het recept dat je aan het nakijken bent, met wat er uit de aangewezen kaders kwam.
export function samenvoegen(huidig, deel) {
  const r = { ...huidig };
  for (const k of VELDEN) {
    const v = deel?.[k];
    if (v == null || v === '' || (Array.isArray(v) && !v.length)) continue;
    r[k] = v;
  }
  if (deel && deel.total_min == null && ('prep_min' in deel || 'cook_min' in deel)) {
    r.total_min = totaleTijd(huidig, r.prep_min ?? null, r.cook_min ?? null);
  }
  return r;
}

// Welke regels gemarkeerd blijven: van wat opnieuw gelezen is de nieuwe twijfel, van de rest de oude (alleen als je
// dat deel nog niet had veranderd, anders kloppen de plekken niet meer).
export function markeringen(oudeTwijfel, nieuweTwijfel, delen, voor, nu) {
  const zelfde = (k) => JSON.stringify(voor?.[k] ?? null) === JSON.stringify(nu?.[k] ?? null);
  const deel = { titel: ['titel', 'title'], ingr: ['ingredienten', 'ingredient_groups'], stap: ['bereiding', 'instruction_groups'] };
  const oud = (oudeTwijfel || []).filter((m) => {
    const [rol, veld] = deel[m.waar] || [];
    return rol && !delen.includes(rol) && zelfde(veld);
  });
  const nieuw = (nieuweTwijfel || []).filter((m) => (deel[m.waar] || [])[0] && delen.includes(deel[m.waar][0]));
  return [...oud, ...nieuw];
}

// ---------------------------------------------------------------------------- het scherm

/**
 * Volledig scherm met de foto('s) waarop je kaders trekt. fotos: [{ url, naam, kaders }] (de kaders blijven bewaard
 * voor een volgende keer). Geeft een Promise met de gebieden voor de server, of null als je annuleert.
 */
export function aanwijzen(fotos) {
  return new Promise((klaar) => {
    let actief = 'titel';
    let foto = Math.max(0, fotos.findIndex((f) => f.url));
    let gekozen = null; // aangeklikt kader: een rol kiezen verandert dan dat kader
    let zoom = 1;
    let teller = Math.max(0, ...fotos.flatMap((f) => (f.kaders || []).map((k) => k.n || 0))) + 1;
    fotos.forEach((f) => { f.kaders = f.kaders || []; });
    const vorigeFocus = document.activeElement;

    const hint = h('p', { class: 'aanwijs-hint', 'aria-live': 'polite' });
    const rollen = h('div', { class: 'aanwijs-rollen', role: 'radiogroup', 'aria-label': t('aanwijzen.rollen') });
    const img = h('img', { class: 'aanwijs-img', alt: t('bestand.origineel'), draggable: 'false' });
    const laag = h('div', { class: 'aanwijs-laag' });
    const beeld = h('div', { class: 'aanwijs-beeld' }, img, laag);
    const midden = h('div', { class: 'aanwijs-midden' }, beeld);
    const duimen = h('div', { class: 'aanwijs-fotos' });
    const lees = h('button', { type: 'button', class: 'btn btn-light aanwijs-lees', onclick: () => sluit(gebiedenVan(fotos)) },
      h('span', { html: icon('check') }), t('aanwijzen.lees'));
    const zoomKnop = (richting) => h('button', {
      type: 'button', class: 'aanwijs-zoom', 'aria-label': t(richting > 0 ? 'aanwijzen.groter' : 'aanwijzen.kleiner'),
      onclick: () => { zoom = Math.min(4, Math.max(1, zoom + richting)); tekenFoto(); },
    }, richting > 0 ? '+' : '−');
    const scherm = h('div', { class: 'aanwijs', role: 'dialog', 'aria-modal': 'true', 'aria-label': t('aanwijzen.titel') },
      h('div', { class: 'aanwijs-kop' },
        h('div', { class: 'aanwijs-kop-tekst' }, h('h2', null, t('aanwijzen.titel')), hint),
        h('div', { class: 'aanwijs-zooms' }, zoomKnop(-1), zoomKnop(1)),
        h('button', { type: 'button', class: 'aanwijs-sluit', 'aria-label': t('aanwijzen.annuleer'), html: icon('x'), onclick: () => sluit(null) })),
      rollen, midden, duimen,
      h('div', { class: 'aanwijs-voet' },
        h('button', { type: 'button', class: 'btn btn-ghost', onclick: () => sluit(null) }, t('aanwijzen.annuleer')),
        h('span', { class: 'aanwijs-telling' }),
        lees));

    function sluit(uit) {
      document.removeEventListener('keydown', toets, true);
      scherm.remove();
      document.body.classList.remove('aanwijs-open');
      vorigeFocus?.focus?.();
      klaar(uit && uit.length ? uit : null);
    }
    function toets(e) {
      if (e.key === 'Escape') { e.preventDefault(); if (gekozen) { gekozen = null; tekenKaders(); } else sluit(null); }
      else if ((e.key === 'Delete' || e.key === 'Backspace') && gekozen && !/input|textarea/i.test(e.target.tagName)) {
        e.preventDefault();
        weg(gekozen);
      }
    }

    const alleKaders = () => fotos.flatMap((f) => f.kaders);
    const aantal = (rol) => alleKaders().filter((k) => k.rol === rol).length;

    function tekenRollen() {
      rollen.replaceChildren(...ROLLEN.map((rol) => h('button', {
        type: 'button', role: 'radio', class: `aanwijs-rol rol-${rol}`, 'aria-checked': String(rol === actief), dataset: { rol },
        onclick: () => {
          if (gekozen) { gekozen.rol = rol; gekozen = null; } // een gekozen kader krijgt deze rol
          actief = rol;
          teken();
        },
      }, h('span', { class: 'aanwijs-stip', 'aria-hidden': 'true' }), t(`aanwijzen.rol.${rol}`),
      aantal(rol) ? h('span', { class: 'aanwijs-aantal' }, String(aantal(rol))) : null)));
      const nog = GELEID.filter((r) => !aantal(r));
      hint.textContent = gekozen ? t('aanwijzen.hintGekozen')
        : !alleKaders().length ? t('aanwijzen.hintBegin', { rol: t(`aanwijzen.rol.${actief}`).toLowerCase() })
          : nog.length ? t('aanwijzen.hintVolgende', { rol: t(`aanwijzen.rol.${actief}`).toLowerCase() })
            : t('aanwijzen.hintKlaar');
      lees.disabled = !alleKaders().length;
      scherm.querySelector('.aanwijs-telling').textContent = alleKaders().length ? t('aanwijzen.telling', { n: alleKaders().length }) : '';
    }

    function tekenKaders() {
      const f = fotos[foto];
      const per = {};
      laag.replaceChildren(...f.kaders.map((k) => {
        per[k.rol] = (per[k.rol] || 0) + 1;
        const nummer = aantal(k.rol) > 1 ? ` ${per[k.rol]}` : '';
        const el = h('div', {
          class: `aanwijs-kader rol-${k.rol}${k === gekozen ? ' gekozen' : ''}`,
          style: { left: `${k.x * 100}%`, top: `${k.y * 100}%`, width: `${k.b * 100}%`, height: `${k.h * 100}%` },
        },
        h('span', { class: 'aanwijs-label' }, t(`aanwijzen.rol.${k.rol}`) + nummer),
        h('button', { type: 'button', class: 'aanwijs-weg', 'aria-label': t('aanwijzen.weg'), html: icon('x'),
          onpointerdown: (e) => e.stopPropagation(), onclick: (e) => { e.stopPropagation(); weg(k); } }),
        ...['lb', 'ro'].map((hoek) => h('span', { class: `aanwijs-greep ${hoek}`, dataset: { hoek } })));
        el._kader = k;
        return el;
      }));
    }

    function tekenFoto() {
      const f = fotos[foto];
      if (img.getAttribute('src') !== f.url) img.src = f.url;
      beeld.style.width = zoom > 1 ? `${zoom * 100}%` : '';
      midden.classList.toggle('ingezoomd', zoom > 1);
      duimen.replaceChildren(...(fotos.length > 1 ? fotos.map((x, i) => h('button', {
        type: 'button', class: `aanwijs-duim${i === foto ? ' actief' : ''}`, 'aria-label': t('aanwijzen.foto', { n: i + 1 }),
        'aria-pressed': String(i === foto), onclick: () => { foto = i; gekozen = null; teken(); },
      }, h('img', { src: x.url, alt: '' }), x.kaders.length ? h('span', { class: 'aanwijs-aantal' }, String(x.kaders.length)) : null)) : []));
      tekenKaders();
    }

    function teken() { tekenRollen(); tekenFoto(); }

    function weg(k) {
      for (const f of fotos) f.kaders = f.kaders.filter((x) => x !== k);
      if (gekozen === k) gekozen = null;
      teken();
    }

    // Tekenen, verschuiven en groter of kleiner maken, met muis, pen of vinger (twee vingers: zoomen en schuiven).
    const plek = (e) => {
      const r = laag.getBoundingClientRect();
      return { x: Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1), y: Math.min(Math.max((e.clientY - r.top) / r.height, 0), 1) };
    };
    let bezig = null;
    laag.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || bezig) return;
      const p = plek(e);
      const kaderEl = e.target.closest('.aanwijs-kader');
      const greep = e.target.closest('.aanwijs-greep');
      if (kaderEl) {
        const k = kaderEl._kader;
        gekozen = k;
        if (greep) {
          const hoek = greep.dataset.hoek;
          const vast = { x: hoek[0] === 'l' ? k.x + k.b : k.x, y: hoek[1] === 'b' ? k.y + k.h : k.y };
          bezig = { soort: 'maat', k, vast };
        } else {
          bezig = { soort: 'schuif', k, dx: p.x - k.x, dy: p.y - k.y, start: p, bewogen: false };
        }
      } else {
        gekozen = null;
        const k = { rol: actief, x: p.x, y: p.y, b: 0, h: 0, n: teller++ };
        fotos[foto].kaders.push(k);
        bezig = { soort: 'nieuw', k, vast: p };
      }
      laag.setPointerCapture(e.pointerId);
      e.preventDefault();
      tekenKaders();
    });
    laag.addEventListener('pointermove', (e) => {
      if (!bezig) return;
      const p = plek(e);
      const { k } = bezig;
      if (bezig.soort === 'schuif') {
        if (Math.abs(p.x - bezig.start.x) + Math.abs(p.y - bezig.start.y) > 0.004) bezig.bewogen = true;
        k.x = Math.min(Math.max(p.x - bezig.dx, 0), 1 - k.b);
        k.y = Math.min(Math.max(p.y - bezig.dy, 0), 1 - k.h);
      } else {
        k.x = Math.min(p.x, bezig.vast.x);
        k.y = Math.min(p.y, bezig.vast.y);
        k.b = Math.abs(p.x - bezig.vast.x);
        k.h = Math.abs(p.y - bezig.vast.y);
      }
      tekenKaders();
    });
    const stop = () => {
      if (!bezig) return;
      const { k, soort } = bezig;
      bezig = null;
      if ((soort === 'nieuw' || soort === 'maat') && (k.b < MIN_B || k.h < MIN_H)) {
        // te klein: een tik, geen kader (en een te klein gemaakt kader krijgt zijn minimum)
        if (soort === 'nieuw') { weg(k); return; }
        k.b = Math.max(k.b, MIN_B);
        k.h = Math.max(k.h, MIN_H);
        Object.assign(k, binnenFoto(k));
      }
      if (soort === 'nieuw') {
        gekozen = null;
        // geleid: na de titel de ingrediënten, dan de bereiding
        if (GELEID.includes(actief)) actief = GELEID.find((r) => !aantal(r)) || actief;
      }
      teken();
    };
    laag.addEventListener('pointerup', stop);
    laag.addEventListener('pointercancel', stop);
    laag.addEventListener('lostpointercapture', stop);

    document.addEventListener('keydown', toets, true);
    document.body.classList.add('aanwijs-open');
    document.body.append(scherm);
    teken();
    lees.focus();
    // Kaders die er al waren: dan meteen klaar om aan te passen; anders begint het bij de titel
    if (alleKaders().length) actief = GELEID.find((r) => !aantal(r)) || 'titel';
    teken();
  });
}
