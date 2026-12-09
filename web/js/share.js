// Deelpagina: /r/<code>. Meteen het recept, en onderaan een knop naar RecipAI.

import { h } from './dom.js';
import { icon, LOGO } from './icons.js';
import { t, getLang, setLang, getSystem, setSystem, applyTheme } from './i18n.js';
import { RecipeView } from './render.js';

applyTheme();
// Wie RecipAI nog nooit gebruikte: taal van de browser volgen.
let stored = null;
try { stored = localStorage.getItem('recipai.lang'); } catch { /* */ }
if (!stored && !/^nl\b/i.test(navigator.language || '')) setLang('en');
else setLang(getLang());

const root = document.getElementById('share-root');
const dataEl = document.getElementById('recipe-data');
let recipe = null;
try { recipe = JSON.parse(dataEl?.textContent || 'null'); } catch { recipe = null; }

const top = h('header', { class: 'share-top' },
  h('a', { href: '/', class: 'share-brand' }, h('span', { html: LOGO }), 'RecipAI'),
  h('a', { href: '/', class: 'btn btn-light' }, t('share.cta.try')));

if (!recipe) {
  root.replaceChildren(top, h('main', { class: 'share-main' },
    h('div', { class: 'share-empty' }, h('p', null, t('share.notFound')), h('a', { href: '/', class: 'btn btn-light' }, t('share.goHome')))));
} else {
  const view = new RecipeView(recipe, {
    system: getSystem(),
    lang: getLang(),
    onSystem: (s) => setSystem(s),
    extraTools: [h('button', { type: 'button', class: 'tool-btn', onclick: () => window.print() }, h('span', { html: icon('print') }), h('span', { class: 'label' }, t('recipe.print')))],
  });
  const cta = h('section', { class: 'share-cta no-print' },
    h('div', { class: 'cta-mark', html: LOGO }),
    h('h2', null, t('share.cta.title')),
    h('p', null, t('share.cta.text')),
    h('div', { class: 'cta-actions' },
      h('a', { href: '/', class: 'btn btn-light big' }, h('span', { html: icon('link') }), t('share.cta.try')),
      h('a', { href: '/?aanmelden=1', class: 'btn btn-outline big' }, t('share.cta.signup'))));
  root.replaceChildren(top, h('main', { class: 'share-main' }, view.el, cta));
}
