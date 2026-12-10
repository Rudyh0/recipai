// De dobbelsteen: een willekeurig gerecht van een soort (voorgerecht, hoofdgerecht, nagerecht, snack, bakken), uit je
// eigen recepten en die van anderen op deze server. Van een ander zie je niet van wie het is; bewaren maakt een kopie.

import { h } from './dom.js';
import { t } from './i18n.js';
import { icon } from './icons.js';

export const SOORTEN = ['voorgerecht', 'hoofdgerecht', 'nagerecht', 'snack', 'bakken'];
export const ICOON = { voorgerecht: 'kom', hoofdgerecht: 'utensils', nagerecht: 'ijsje', snack: 'popcorn', bakken: 'garde' };

// Per soort de gerechten die je net zag: die komen pas terug als je alles een keer gehad hebt.
const recent = {};
const MAX_RECENT = 40;

export function onthoud(soort, sleutel) {
  const lijst = (recent[soort] = (recent[soort] || []).filter((k) => k !== sleutel));
  lijst.push(sleutel);
  if (lijst.length > MAX_RECENT) lijst.splice(0, lijst.length - MAX_RECENT);
}

export function vraagPad(soort) {
  const niet = recent[soort] || [];
  return `dobbelsteen?soort=${encodeURIComponent(soort)}${niet.length ? `&niet=${niet.join(',')}` : ''}`;
}

// De knop naast de verzendknop: kies een soort, dan gooit hij.
export function dobbelsteenKnop(ctx) {
  const knop = h('button', {
    type: 'button', class: 'composer-dobbel', 'aria-label': t('dobbel.knop'), title: t('dobbel.knop'), 'aria-haspopup': 'menu',
    'data-i18n-title': 'dobbel.knop', html: icon('dobbelsteen'),
  });
  knop.addEventListener('click', () => {
    if (!ctx.state.user) {
      ctx.openAuth('login', { reason: t('dobbel.login'), onSuccess: () => knop.click() });
      return;
    }
    ctx.openMenu(knop, [
      { kop: t('dobbel.kop') },
      ...SOORTEN.map((s) => ({ icon: ICOON[s], label: t(`dobbel.${s}`), onclick: () => ctx.gooi(s) })),
    ], { up: ctx.omhoog() });
  });
  return knop;
}

// Boven een gegooid recept: wat je gooide, van wie (jij of iemand anders, zonder naam) en nog een keer.
export function dobbelBalk(cur, { opnieuw, kies }) {
  const { soort, eigen } = cur.dobbel;
  const uitleg = eigen ? t('dobbel.eigen') : (cur.id ? t('dobbel.bewaard') : t('dobbel.ander'));
  const andere = h('button', { type: 'button', class: 'btn btn-ghost small dobbel-ander', 'aria-label': t('dobbel.andereSoort'), title: t('dobbel.andereSoort'), html: icon('chevronDown') });
  andere.addEventListener('click', () => kies(andere));
  return h('div', { class: 'dobbel-balk no-print' },
    h('span', { class: 'dobbel-steen', html: icon('dobbelsteen') }),
    h('span', { class: 'dobbel-tekst' }, h('b', null, t(`dobbel.${soort}`)), h('span', { class: 'muted' }, ` · ${uitleg}`)),
    h('span', { class: 'dobbel-knoppen' },
      h('button', { type: 'button', class: 'btn btn-outline small', onclick: opnieuw }, h('span', { html: icon('dobbelsteen') }), t('dobbel.nogEens')),
      andere));
}

// Wachten op de worp
export function rolt() {
  return h('div', { class: 'thinking dobbel-wacht' },
    h('div', { class: 'assistant-mark dobbel-rolt', html: icon('dobbelsteen') }), h('div', { class: 'shimmer' }, t('dobbel.gooien')));
}

// Nog niets van deze soort
export function leeg(soort, kies) {
  return h('div', { class: 'assistant-msg' }, h('div', { class: 'assistant-mark', html: icon('dobbelsteen') }),
    h('div', null,
      h('p', null, t('dobbel.leeg', { soort: t(`dobbel.${soort}`) })),
      h('div', { class: 'error-actions dobbel-soorten' }, ...SOORTEN.filter((s) => s !== soort).map((s) =>
        h('button', { type: 'button', class: 'btn btn-outline small', onclick: () => kies(s) }, h('span', { html: icon(ICOON[s]) }), t(`dobbel.${s}`))))));
}
