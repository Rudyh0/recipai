// RecipAI: de app.

import { h, api, ApiError, hostOf, safeUrl } from './dom.js';
import { icon, LOGO } from './icons.js';
import { t, errorText, getLang, setLang, applyI18n, getSystem, setSystem, getTheme, setTheme, applyTheme, getAutoTranslate, setAutoTranslate } from './i18n.js';
import { RecipeView, unitSwitch } from './render.js';
import { LiveEditor } from './editor.js';
import { zoekPaneel } from './zoeken.js';
import { dinerPagina, modusSchakelaar, leegDiner, huidigConcept, zetConcept } from './diner.js';
import { duurVeld, totaleTijd } from './duur.js';
import { aanwijzen, samenvoegen, markeringen } from './aanwijzen.js';
import { begroeting } from './begroeting.js';
import { huishoudenSectie, uitnodigingKaarten, huishoudenPagina, doeMeePagina } from './huishouden.js';
import { bewaakVersie } from './versie.js';
import { SOORTEN as DOBBEL_SOORTEN, ICOON as DOBBEL_ICOON, dobbelsteenKnop, dobbelBalk, rolt, leeg as dobbelLeeg, onthoud, vraagPad } from './dobbelsteen.js';

const $ = (s, r = document) => r.querySelector(s);

const state = {
  user: null,
  status: { ai: false, registration: true },
  library: { folders: [], recipes: [], diners: [] },
  current: null, // { recipe, id, folder_id, share_token, url, original }
  view: 'home',
  system: getSystem(),
  search: null,
  openFolders: new Set(JSON.parse(localStorage.getItem('recipai.openFolders') || '[]')),
};
let importSeq = 0;
let recipeView = null;

function saveOpenFolders() {
  try { localStorage.setItem('recipai.openFolders', JSON.stringify([...state.openFolders])); } catch { /* */ }
}

// ============================================================================ opstarten

async function init() {
  applyTheme();
  setLang(getLang());
  buildShell();
  const [status, me] = await Promise.all([
    api('GET', 'status').catch(() => ({})),
    api('GET', 'me').catch(() => ({ user: null })),
  ]);
  state.status = { ai: !!status.ai, translate: !!status.translate, translate_beste: !!status.translate_beste,
    registration: status.registration !== false, ocr: !!status.ocr };
  if (me.user) adoptUser(me.user);
  if (state.user) await loadLibrary();
  renderSidebar();
  route();
  bewaakVersie({ veilig: veiligOmTeVerversen, meld: meldNieuweVersie });
}

// Mag de app zichzelf nu verversen (nieuwe versie)? Niet als je iets onaf hebt: een bewerking, een open venster of
// menu, iets getypt, een recept dat nog niet bewaard is, of een formulier.
function veiligOmTeVerversen() {
  if (liveEditor || document.querySelector('.overlay, .aanwijs, .menu')) return false;
  if (composerInput?.value.trim()) return false;
  if (state.view === 'loading') return false;
  if (state.view === 'recipe' && state.current && !state.current.id) return false;
  return !/^\/(create|diner|huishouden)/.test(location.pathname);
}

function meldNieuweVersie() {
  const knop = h('button', { type: 'button', class: 'btn btn-light small', onclick: () => location.reload() }, t('versie.vernieuw'));
  document.body.append(h('div', { class: 'nieuwe-versie', role: 'status' }, h('span', null, t('versie.nieuw')), knop));
}

function adoptUser(u) {
  state.user = u;
  if (u.lang && u.lang !== getLang()) { setLang(u.lang); applyI18n(); }
  if (u.units) { state.system = u.units; setSystem(u.units); composerSwitch?.setSystem(u.units); }
  if (u.theme) setTheme(u.theme);
}

async function loadLibrary() {
  try {
    state.library = await api('GET', 'library');
  } catch (e) {
    if (e.status === 401) { state.user = null; state.library = { folders: [], recipes: [], diners: [], huishouden: null, uitnodigingen: [] }; }
  }
}

// ============================================================================ raamwerk

let composer, composerInput, composerSwitch, homeEl;

function buildShell() {
  const app = $('#app');
  app.replaceChildren();
  const sidebar = h('aside', { class: 'sidebar', id: 'sidebar' },
    h('div', { class: 'sb-top' },
      h('a', { href: '/', class: 'sb-logo', 'data-link': '', 'aria-label': 'RecipAI', html: LOGO }),
      h('button', { class: 'icon-btn', id: 'sb-close', 'data-i18n-title': 'nav.close', html: icon('sidebar'), onclick: () => toggleSidebar(false) })),
    h('nav', { class: 'sb-nav' },
      h('a', { href: '/', class: 'sb-item', 'data-link': '' }, h('span', { html: icon('newRecipe') }), h('span', { 'data-i18n': 'nav.new' })),
      h('button', { class: 'sb-item', id: 'nav-search', onclick: openSearch }, h('span', { html: icon('search') }), h('span', { 'data-i18n': 'nav.search' })),
      h('a', { href: '/diner', class: 'sb-item', id: 'nav-diner', 'data-link': '' }, h('span', { html: icon('utensils') }), h('span', { 'data-i18n': 'nav.diner' })),
      h('a', { href: '/create', class: 'sb-item', 'data-link': '' }, h('span', { html: icon('pencilBook') }), h('span', { 'data-i18n': 'nav.create' }))),
    h('div', { class: 'sb-search', id: 'sb-search', hidden: true },
      h('span', { html: icon('search') }),
      h('input', { type: 'search', id: 'sb-search-input', 'data-i18n-ph': 'nav.searchPlaceholder', oninput: (e) => { state.search = e.target.value; renderLibrary(); }, onkeydown: (e) => { if (e.key === 'Escape') closeSearch(); } }),
      h('button', { class: 'icon-btn small', html: icon('x'), 'data-i18n-title': 'common.close', onclick: closeSearch })),
    h('div', { class: 'sb-scroll', id: 'sb-library' }),
    h('div', { class: 'sb-bottom', id: 'sb-account' }));

  const main = h('main', { class: 'main' },
    h('header', { class: 'topbar' },
      h('div', { class: 'top-left' },
        h('button', { class: 'icon-btn', id: 'sb-open', 'data-i18n-title': 'nav.open', html: icon('sidebar'), onclick: () => toggleSidebar(true) }),
        h('a', { href: '/', class: 'icon-btn top-new', 'data-link': '', 'data-i18n-title': 'nav.new', html: icon('newRecipe') }),
        h('a', { href: '/', class: 'brand', 'data-link': '' }, 'RecipAI')),
      h('div', { class: 'top-actions', id: 'top-actions' })),
    h('div', { class: 'content', id: 'content' }),
    h('div', { class: 'dock', id: 'dock' }));

  app.append(sidebar, h('div', { class: 'sb-backdrop', onclick: () => toggleSidebar(false) }), main);

  // De invoerbalk (verhuist tussen het midden van de startpagina en onderaan)
  composerInput = h('input', {
    type: 'text', inputmode: 'url', autocomplete: 'off', spellcheck: 'false', 'data-i18n-ph': 'home.placeholder', placeholder: t('home.placeholder'), 'aria-label': t('home.placeholder'),
    onpaste: () => setTimeout(() => { if (/^\s*(https?:\/\/|www\.)\S+\s*$/i.test(composerInput.value)) submitComposer(); }, 0),
  });
  composerSwitch = unitSwitch(state.system, (s) => changeSystem(s));
  const send = h('button', { type: 'submit', class: 'send', 'aria-label': 'OK', html: icon('arrowUp') });
  const plus = h('button', { type: 'button', class: 'composer-plus', 'aria-label': t('bestand.toevoegen'), title: t('bestand.toevoegen'), html: icon('plus') });
  plus.addEventListener('click', () => openMenu(plus, [
    { icon: 'camera', label: t('bestand.foto'), onclick: () => kiesBestanden('image/*') },
    { icon: 'file', label: t('bestand.document'), onclick: () => kiesBestanden('.pdf,.docx,.doc,.odt,.rtf,.txt,.md,.html,.htm,application/pdf') },
    { icon: 'paste', label: t('home.paste'), onclick: openPaste },
  ], { up: composer.classList.contains('docked') }));
  const dobbel = dobbelsteenKnop({
    state, openAuth, openMenu, gooi: (soort) => navigate(`/dobbelsteen/${soort}`), omhoog: () => composer.classList.contains('docked'),
  });
  composer = h('form', { class: 'composer', onsubmit: (e) => { e.preventDefault(); submitComposer(); } },
    plus, composerInput, composerSwitch, dobbel, send);
  composerInput.addEventListener('input', () => composer.classList.toggle('has-text', !!composerInput.value.trim()));

  const collapsed = localStorage.getItem('recipai.sidebar') === 'closed';
  document.body.classList.toggle('sb-collapsed', collapsed);
  applyI18n();
}

function isMobile() { return window.matchMedia('(max-width: 820px)').matches; }

function toggleSidebar(open) {
  if (isMobile()) {
    document.body.classList.toggle('sb-mobile-open', open);
  } else {
    document.body.classList.toggle('sb-collapsed', !open);
    try { localStorage.setItem('recipai.sidebar', open ? 'open' : 'closed'); } catch { /* */ }
  }
}

function closeMobileSidebar() { document.body.classList.remove('sb-mobile-open'); }

function placeComposer(where) {
  composer.classList.toggle('docked', where === 'dock');
  if (where === 'dock') $('#dock').replaceChildren(composer);
  else if (where === 'none') { composer.remove(); $('#dock').replaceChildren(); }
  else $('#dock').replaceChildren();
}

function submitComposer() {
  const v = composerInput.value.trim();
  if (!v) { composerInput.focus(); return; }
  navigate('/import?url=' + encodeURIComponent(v));
}

async function changeSystem(s) {
  state.system = s;
  setSystem(s);
  composerSwitch.setSystem(s);
  if (recipeView && recipeView.system !== s) recipeView.setSystem(s);
  if (state.user) api('PATCH', 'me', { units: s }).catch(() => {});
}

function setTop(...nodes) { $('#top-actions').replaceChildren(...nodes.flat().filter(Boolean)); }

function guestTopButtons() {
  if (state.user) return [];
  return [
    h('button', { class: 'btn btn-light', onclick: () => openAuth('login') }, t('auth.login')),
    state.status.registration ? h('button', { class: 'btn btn-outline hide-sm', onclick: () => openAuth('signup') }, t('auth.signupFree')) : null,
  ];
}

// ============================================================================ routes

function navigate(path, replace = false) {
  if (state.view === 'edit' && liveEditor?.dirty && !window.confirm(t('live.discard'))) return;
  liveEditor = null;
  if (replace) history.replaceState(null, '', path);
  else history.pushState(null, '', path);
  route();
}

function route() {
  closeMobileSidebar();
  closeMenus();
  const path = location.pathname;
  const q = new URLSearchParams(location.search);
  let m;
  if ((path === '/import' || path === '/') && (q.get('url') || q.get('text'))) return doImport(q.get('url') || q.get('text'));
  if (path === '/import' && q.get('pagina')) return doImportPagina(q.get('pagina'));
  if (path === '/import' && q.get('fout')) {
    const code = q.get('fout');
    history.replaceState(null, '', '/');
    return viewError(new ApiError(/^[a-z_]{2,30}$/.test(code) ? code : 'generic', 422, {}), null);
  }
  if (path === '/ontvang') return viewOntvang();
  if (path === '/zoeken') return viewZoeken();
  if (path === '/huishouden') return viewHuishouden();
  if ((m = path.match(/^\/huishouden\/doe-mee\/([A-Za-z0-9_-]{4,64})$/))) return viewDoeMee(m[1]);
  if ((m = path.match(/^\/dobbelsteen\/([a-z]+)$/)) && DOBBEL_SOORTEN.includes(m[1])) return viewDobbelsteen(m[1]);
  if (path === '/diner') return viewDiner(null, q.get('gang'));
  if ((m = path.match(/^\/diner\/([A-Za-z0-9]+)$/))) return viewDiner(m[1], q.get('gang'));
  if ((m = path.match(/^\/recipe\/([A-Za-z0-9]+)$/))) return openSaved(m[1]);
  if (path === '/create') return viewEditor(null);
  if ((m = path.match(/^\/edit\/([A-Za-z0-9]+)$/))) return openSaved(m[1], true);
  if (path === '/edit') {
    history.replaceState(null, '', '/');
    if (state.current) return showRecipe({ ...state.current, bewerken: true });
    return viewHome();
  }
  if (path === '/' && q.has('aanmelden')) {
    history.replaceState(null, '', '/');
    viewHome();
    if (!state.user) openAuth(state.status.registration ? 'signup' : 'login');
    return undefined;
  }
  if (path !== '/') history.replaceState(null, '', '/');
  return viewHome();
}

document.addEventListener('click', (e) => {
  const a = e.target.closest('a[data-link]');
  if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
  e.preventDefault();
  navigate(a.getAttribute('href'));
});
window.addEventListener('popstate', route);

function rerender() {
  applyI18n();
  applyI18n(composer);
  composerSwitch.replaceWith(composerSwitch = unitSwitch(state.system, (s) => changeSystem(s)));
  renderSidebar();
  if (state.view === 'recipe' && state.current) showRecipe(state.current, true);
  else route();
}

// ============================================================================ startpagina

function viewHome() {
  state.view = 'home';
  state.current = null;
  recipeView = null;
  markActive();
  composerInput.value = '';
  composer.classList.remove('has-text');
  homeEl = h('div', { class: 'home' },
    h('h1', { class: 'home-title' }, begroeting()),
    modusSchakelaar('recept', () => navigate('/diner')),
    composer,
    h('p', { class: 'home-hint' }, t('home.hint'), ' ',
      h('button', { class: 'link-btn', onclick: openPaste }, h('span', { html: icon('paste') }), t('home.paste'))));
  placeComposer('hero');
  $('#content').replaceChildren(homeEl);
  $('#content').className = 'content center';
  setTop(guestTopButtons());
  document.title = 'RecipAI';
  if (!isMobile()) setTimeout(() => composerInput.focus(), 30);
}

// ============================================================================ dobbelsteen

// Een willekeurig gerecht van deze soort: uit je eigen recepten, of (zonder naam) van iemand anders op deze server.
let dobbelVolgnummer = 0;
async function viewDobbelsteen(soort) {
  if (!state.user) {
    history.replaceState(null, '', '/');
    viewHome();
    openAuth('login', { reason: t('dobbel.login'), onSuccess: () => navigate(`/dobbelsteen/${soort}`, true) });
    return;
  }
  const nr = ++dobbelVolgnummer;
  state.view = 'loading';
  state.current = null;
  recipeView = null;
  markActive();
  setTop();
  document.title = `${t(`dobbel.${soort}`)} · RecipAI`;
  $('#content').className = 'content';
  $('#content').replaceChildren(h('div', { class: 'thread' }, rolt()));
  placeComposer('none');
  try {
    const d = await api('GET', vraagPad(soort));
    if (nr !== dobbelVolgnummer || !location.pathname.startsWith('/dobbelsteen/')) return;
    if (d.leeg) {
      $('#content').replaceChildren(h('div', { class: 'thread' }, dobbelLeeg(soort, (s) => navigate(`/dobbelsteen/${s}`, true))));
      placeComposer('dock');
      return;
    }
    onthoud(soort, d.sleutel);
    showRecipe({ recipe: d.recept, id: d.id || null, dobbel: { soort, eigen: !!d.id } });
  } catch (e) {
    if (nr === dobbelVolgnummer) viewError(e, null);
  }
}

// ============================================================================ recept uitlezen

function userBubble(text) {
  return h('div', { class: 'bubble-row' }, h('div', { class: 'bubble' }, text));
}

function doImport(url, fresh = false) {
  return runImport(url, () => api('POST', 'import', { url, lang: getLang(), fresh }), url);
}

// Een pagina die je eigen browser doorstuurde (bladwijzer of het deelmenu van de iPhone), voor sites die RecipAI
// niet binnenlaten. De code werkt maar één keer.
function doImportPagina(code) {
  history.replaceState(null, '', '/');
  return runImport(t('import.fromBrowser'), () => api('POST', 'import-pagina', { pagina: code }), null);
}

// Reserveroute als de receptsite geen formulieren naar buiten toestaat: de bladwijzer opent dit venster
// en stuurt de pagina met een bericht.
function viewOntvang() {
  history.replaceState(null, '', '/');
  let klaar = false;
  const ontvang = (e) => {
    const d = e.data;
    if (klaar || !d || d.type !== 'recipai-pagina' || typeof d.html !== 'string') return;
    klaar = true;
    window.removeEventListener('message', ontvang);
    try { e.source?.postMessage('recipai-ok', e.origin); } catch { /* venster al dicht */ }
    const url = typeof d.url === 'string' ? d.url : '';
    runImport(url || t('import.fromBrowser'), () => api('POST', 'import-html', { url, html: d.html }), null);
  };
  window.addEventListener('message', ontvang);
  setTimeout(() => {
    if (klaar) return;
    window.removeEventListener('message', ontvang);
    viewError(new ApiError('page_expired', 410, {}), null);
  }, 20000);
  viewHome();
}

async function runImport(label, call, url) {
  const seq = ++importSeq;
  state.view = 'loading';
  state.current = null;
  recipeView = null;
  markActive();
  composerInput.value = '';
  composer.classList.remove('has-text');
  placeComposer('dock');
  const steps = ['loading.fetch', 'loading.find', 'loading.tidy'].map((k) => h('li', null, h('span', { class: 'dot' }), t(k)));
  steps[0].classList.add('active');
  const loader = h('div', { class: 'thinking' },
    h('div', { class: 'assistant-mark', html: LOGO }),
    h('div', null, h('div', { class: 'shimmer' }, t('loading.title')), h('ul', { class: 'think-steps' }, steps)));
  $('#content').className = 'content';
  $('#content').replaceChildren(h('div', { class: 'thread' }, userBubble(label), loader));
  setTop(guestTopButtons());
  const timers = [
    setTimeout(() => { steps[0].classList.replace('active', 'done'); steps[1].classList.add('active'); }, 900),
    setTimeout(() => { steps[1].classList.replace('active', 'done'); steps[2].classList.add('active'); }, 2600),
    setTimeout(() => { loader.querySelector('.shimmer').textContent = t('loading.slow'); }, 7000),
  ];
  try {
    const res = await call();
    if (seq !== importSeq) return;
    showRecipe({ recipe: res.recipe, id: null, url: url || res.recipe.source_url || null });
  } catch (e) {
    if (seq !== importSeq) return;
    viewError(e, url);
  } finally {
    timers.forEach(clearTimeout);
  }
}

function viewError(e, url) {
  state.view = 'error';
  const code = e instanceof ApiError ? e.code : 'generic';
  const msg = errorText(code, e.extra || {});
  const buttons = h('div', { class: 'error-actions' });
  if (url && !['invalid_url', 'blocked_host'].includes(code)) {
    buttons.append(h('button', { class: 'btn btn-outline', onclick: () => doImport(url, true) }, t('error.retry')));
  }
  // Het archief heeft een kopie maar weert de server even: die kopie kun je zelf openen en doorsturen.
  const archiefUrl = e.extra?.archief_url;
  if (archiefUrl && /^https:\/\/web\.archive\.org\//.test(archiefUrl)) {
    buttons.append(h('a', { class: 'btn btn-outline', href: archiefUrl, target: '_blank', rel: 'noopener noreferrer' },
      h('span', { html: icon('clock') }), t('error.openArchive')));
  }
  // De site laat RecipAI niet toe (ook niet via de browser en het archief): je eigen browser kan het wel doorsturen.
  if (['blocked_by_site', 'no_recipe', 'timeout', 'unreachable', 'page_expired', 'not_found'].includes(code)) {
    buttons.append(h('button', { class: 'btn btn-light', onclick: () => openDoorsturen(url) },
      h('span', { html: icon(isIOS() ? 'share' : 'link') }), t(isIOS() ? 'forward.btnIos' : 'forward.btn')));
  }
  buttons.append(h('button', { class: 'btn btn-outline', onclick: openPaste }, h('span', { html: icon('paste') }), t('error.paste')));
  $('#content').className = 'content';
  $('#content').replaceChildren(h('div', { class: 'thread' },
    url ? userBubble(url) : null,
    h('div', { class: 'assistant-msg' }, h('div', { class: 'assistant-mark', html: LOGO }),
      h('div', null, h('p', { class: 'err-title' }, t('error.title')), h('p', null, msg), buttons))));
  placeComposer('dock');
}

// ============================================================================ recept tonen

function showRecipe(cur, keepScroll = false) {
  state.view = 'recipe';
  state.current = cur;
  const r = cur.recipe;
  document.title = `${r.title} · RecipAI`;
  markActive();
  if (cur.bewerken) return showLiveEditor(cur);
  const extra = [];
  const foreign = r.lang && r.lang !== getLang();
  if (state.status.translate && (foreign || cur.original)) {
    const back = !!cur.original;
    extra.push(h('button', {
      type: 'button', class: 'tool-btn tool-translate', onclick: (e) => translateCurrent(e.currentTarget),
    }, h('span', { html: icon('translate') }), h('span', { class: 'label' }, back ? t('recipe.translateBack') : t('recipe.translate'))));
  }
  extra.push(h('button', { type: 'button', class: 'tool-btn tool-edit', onclick: () => showRecipe({ ...cur, bewerken: true, verfijnen: false }, true) },
    h('span', { html: icon('edit') }), h('span', { class: 'label' }, t('live.edit'))));
  const scroll = $('#content').scrollTop;
  recipeView = new RecipeView(r, {
    system: state.system, lang: getLang(), onSystem: (s) => changeSystem(s), extraTools: extra, verfijnen: !!cur.verfijnen, servings: cur.servings,
    vanAnder: !!cur.van || (!!cur.dobbel && !cur.dobbel.eigen && !cur.id),
    onShowOriginal: cur.original ? () => showRecipe({ ...cur, recipe: cur.original, original: null, noAuto: true }, true) : null,
  });
  const thread = h('div', { class: 'thread recipe-thread' });
  if (cur.diner) {
    const { d, g } = cur.diner;
    thread.append(h('a', { class: 'diner-terug no-print', href: dinerPad(d), 'data-link': '' },
      h('span', { class: 'terug-pijl', html: icon('chevronRight') }), h('span', null, t('diner.terug', { titel: d.titel || t('diner.standaardTitel') })),
      g.naam ? h('span', { class: 'muted' }, ` · ${g.naam}`) : null));
  } else if (cur.url && !cur.id) thread.append(userBubble(cur.url));
  if (cur.van) {
    thread.append(h('div', { class: 'huis-van no-print' }, h('span', { html: icon('users') }),
      h('span', null, t('huis.receptVan', { naam: cur.van.naam })), h('span', { class: 'muted' }, ` · ${t('huis.bewerkUitleg')}`)));
  }
  if (cur.dobbel) {
    thread.append(dobbelBalk(cur, {
      opnieuw: () => navigate(`/dobbelsteen/${cur.dobbel.soort}`, true),
      kies: (anker) => openMenu(anker, [{ kop: t('dobbel.kop') }, ...DOBBEL_SOORTEN.map((s) => ({
        icon: DOBBEL_ICOON[s], label: t(`dobbel.${s}`), onclick: () => navigate(`/dobbelsteen/${s}`, true),
      }))]),
    }));
  }
  thread.append(recipeView.el);
  $('#content').className = 'content';
  $('#content').replaceChildren(thread);
  if (keepScroll) $('#content').scrollTop = scroll;
  else $('#content').scrollTop = 0;
  // Bij een opgeslagen recept (of een gerecht uit een diner) geen invoerbalk onderin: rustiger bij het koken.
  placeComposer(cur.id || cur.diner ? 'none' : 'dock');
  renderRecipeActions();
  // Recept in een andere taal? Meteen vertalen (de maten blijven zoals ze zijn).
  if (foreign && !cur.original && !cur.noAuto && state.status.translate && getAutoTranslate()) {
    const btn = recipeView.el.querySelector('.tool-translate');
    if (btn) translateCurrent(btn, true);
  }
}

function renderRecipeActions() {
  const cur = state.current;
  if (!cur) return;
  if (cur.van) return renderHuisActions(cur);
  const saved = !!cur.id;
  const shareBtn = h('button', { class: 'btn btn-ghost', onclick: shareCurrent }, h('span', { html: icon('share') }), h('span', { class: 'hide-sm' }, t('recipe.share')));
  const saveBtn = saved
    ? h('button', { class: 'btn btn-ghost saved', onclick: () => moveDialog(cur.id) }, h('span', { html: icon('bookmarkFilled') }), h('span', { class: 'hide-sm' }, t('recipe.saved')))
    : h('button', { class: 'btn btn-light', onclick: saveCurrent }, h('span', { html: icon('bookmark') }), t('recipe.save'));
  const more = h('button', { class: 'icon-btn', 'aria-label': t('recipe.more'), title: t('recipe.more'), html: icon('more') });
  more.addEventListener('click', () => {
    const items = [
      { icon: 'edit', label: t('recipe.edit'), onclick: () => showRecipe({ ...cur, bewerken: true, verfijnen: false }, true) },
      saved ? { icon: 'move', label: t('recipe.move'), onclick: () => moveDialog(cur.id) } : null,
      cur.diner ? null : { icon: 'utensils', label: t('diner.toevoegen'), onclick: () => aanDinerToevoegen(cur) },
      { icon: 'print', label: t('recipe.print'), onclick: () => window.print() },
      safeUrl(cur.recipe.source_url) ? { icon: 'external', label: t('recipe.original'), onclick: () => window.open(cur.recipe.source_url, '_blank', 'noopener,noreferrer') } : null,
      saved ? { sep: true } : null,
      saved ? { icon: 'trash', label: t('recipe.delete'), danger: true, onclick: () => deleteRecipe(cur.id, cur.recipe.title) } : null,
    ];
    openMenu(more, items);
  });
  setTop(shareBtn, saveBtn, more);
}

// Een recept van iemand uit je huishouden: lezen, een kopie bewaren, of bewerken (dat bewaart ook een kopie).
function renderHuisActions(cur) {
  const shareBtn = h('button', { class: 'btn btn-ghost', onclick: shareCurrent }, h('span', { html: icon('share') }), h('span', { class: 'hide-sm' }, t('recipe.share')));
  const kopieBtn = h('button', { class: 'btn btn-light', onclick: () => bewaarKopie(cur, cur.recipe) }, h('span', { html: icon('bookmark') }), t('huis.bewaarKopie'));
  const more = h('button', { class: 'icon-btn', 'aria-label': t('recipe.more'), title: t('recipe.more'), html: icon('more') });
  more.addEventListener('click', () => openMenu(more, [
    { icon: 'edit', label: t('recipe.edit'), onclick: () => showRecipe({ ...cur, bewerken: true, verfijnen: false }, true) },
    { icon: 'utensils', label: t('diner.toevoegen'), onclick: () => aanDinerToevoegen(cur) },
    { icon: 'print', label: t('recipe.print'), onclick: () => window.print() },
    safeUrl(cur.recipe.source_url) ? { icon: 'external', label: t('recipe.original'), onclick: () => window.open(cur.recipe.source_url, '_blank', 'noopener,noreferrer') } : null,
  ]));
  setTop(shareBtn, kopieBtn, more);
}

async function bewaarKopie(cur, recipe) {
  try {
    const res = await api('POST', 'recipes', { recipe });
    liveEditor = null;
    await loadLibrary();
    renderSidebar();
    navigate(`/recipe/${res.id}`, true);
    toast(t('huis.kopieBewaard'), { label: t('recipe.move'), onclick: () => moveDialog(res.id) });
    return true;
  } catch (e) {
    toast(errorText(e.code));
    return false;
  }
}

async function translateCurrent(btn, auto = false) {
  const cur = state.current;
  if (cur.original) {
    showRecipe({ ...cur, recipe: cur.original, original: null, noAuto: true }, true);
    return;
  }
  btn.disabled = true;
  btn.classList.add('busy');
  btn.querySelector('.label').textContent = t('recipe.translating');
  try {
    const res = await api('POST', 'translate', { recipe: cur.recipe, lang: getLang() });
    if (state.current !== cur) return; // intussen een ander recept geopend
    // Eerst de snelle vertaling; staat het taalmodel aan, dan komt de verfijnde vertaling er zo overheen.
    const next = { ...cur, recipe: { ...res.recipe, method: cur.recipe.method }, original: cur.recipe,
      verfijnen: !!state.status.translate_beste && !res.beste };
    showRecipe(next, true);
    if (next.verfijnen) verfijn(next);
  } catch (e) {
    if (state.current !== cur) return;
    if (!auto) toast(errorText(e.code));
    cur.noAuto = true;
    btn.disabled = false;
    btn.classList.remove('busy');
    btn.querySelector('.label').textContent = t('recipe.translate');
  }
}

// ============================================================================ live bewerken

let liveEditor = null;

function showLiveEditor(cur) {
  state.view = 'edit';
  recipeView = null;
  const scroll = $('#content').scrollTop;
  liveEditor = new LiveEditor(cur.recipe, { system: state.system, lang: getLang() });
  // Van een ander (huishouden, of zonder naam uit de dobbelsteen): bewaren maakt een kopie, het origineel blijft
  const vanAnder = !!cur.van || (!!cur.dobbel && !cur.dobbel.eigen && !cur.id);
  const status = h('span', { class: 'ed-status muted' },
    cur.van ? t('huis.bewerkKopie', { naam: cur.van.naam }) : vanAnder ? t('dobbel.bewerkKopie') : t(cur.id ? 'live.hintSaved' : 'live.hintNew'));
  const cancel = h('button', { type: 'button', class: 'btn btn-ghost' }, t('editor.cancel'));
  const save = h('button', { type: 'button', class: 'btn btn-light' }, h('span', { html: icon('check') }), vanAnder ? t('huis.bewaarKopie') : t(cur.id ? 'editor.save' : 'live.apply'));
  cancel.addEventListener('click', () => {
    if (liveEditor?.dirty && !window.confirm(t('live.discard'))) return;
    liveEditor = null;
    showRecipe({ ...cur, bewerken: false }, true);
  });
  save.addEventListener('click', async () => {
    const recipe = liveEditor.recipe();
    if (!recipe.ingredient_groups.length && !recipe.instruction_groups.length) { toast(t('live.empty')); return; }
    save.disabled = true;
    if (vanAnder && !cur.diner) {
      // Het recept van de ander blijft zoals het is; jij krijgt een kopie in je eigen recepten
      if (!(await bewaarKopie(cur, recipe))) save.disabled = false;
      return;
    }
    try {
      if (cur.id && !cur.van) {
        const d = await api('PATCH', `recipes/${cur.id}`, { recipe });
        liveEditor = null;
        if (cur.diner) { cur.diner.g.recept = d.recipe; cur.diner.d.vuil = true; }
        showRecipe({ ...cur, recipe: d.recipe, bewerken: false, verfijnen: false }, true);
        await loadLibrary();
        renderSidebar();
        toast(t('live.saved'));
      } else {
        liveEditor = null;
        if (cur.diner) { cur.diner.g.recept = recipe; cur.diner.d.vuil = true; }
        showRecipe({ ...cur, recipe, bewerken: false, verfijnen: false }, true);
        toast(t('live.applied'));
      }
    } catch (e) {
      save.disabled = false;
      toast(errorText(e.code));
    }
  });
  const bar = h('div', { class: 'ed-bar no-print' }, h('span', { html: icon('edit') }), status, h('span', { class: 'ed-bar-spacer' }), cancel, save);
  const thread = h('div', { class: 'thread recipe-thread' }, bar, liveEditor.el);
  $('#content').className = 'content';
  $('#content').replaceChildren(thread);
  $('#content').scrollTop = scroll;
  placeComposer('none');
  setTop();
}

window.addEventListener('beforeunload', (e) => {
  if (state.view === 'edit' && liveEditor?.dirty) { e.preventDefault(); e.returnValue = ''; }
});

// De verfijnde vertaling van het taalmodel ophalen (duurt op een gewone processor een halve tot een paar minuten).
async function verfijn(cur) {
  const klaar = async (recipe) => {
    if (state.current !== cur) return;
    const next = { ...cur, recipe: recipe ? { ...recipe, method: cur.recipe.method } : cur.recipe, verfijnen: false };
    if (recipe && cur.id && state.user && !cur.van) {
      // Intussen al opgeslagen: dan krijgt de opgeslagen versie ook de verfijnde vertaling.
      try {
        const d = await api('PATCH', `recipes/${cur.id}`, { recipe: next.recipe });
        next.recipe = d.recipe;
        await loadLibrary();
        renderSidebar();
      } catch { /* dan blijft de snelle vertaling bewaard */ }
      if (state.current !== cur) return;
    }
    showRecipe(next, true);
  };
  try {
    let res = await api('POST', 'translate', { recipe: cur.original, lang: getLang(), kwaliteit: 'beste' });
    const start = Date.now();
    while (res.job && Date.now() - start < 20 * 60 * 1000) {
      await new Promise((ok) => { setTimeout(ok, 3000); });
      if (state.current !== cur) return; // weggeklikt of aan het bewerken: de server maakt hem af en bewaart hem
      res = await api('GET', `translate/${res.job}`);
    }
    await klaar(res.recipe || null);
  } catch {
    await klaar(null);
  }
}

async function openSaved(id, bewerken = false) {
  if (!state.user) {
    viewHome();
    openAuth('login', { onSuccess: () => navigate(`/recipe/${id}`, true) });
    return;
  }
  if (state.current?.id === id && state.view === 'recipe') return showRecipe(state.current, true);
  state.view = 'loading';
  $('#content').className = 'content';
  $('#content').replaceChildren(h('div', { class: 'thread' }, h('div', { class: 'thinking' }, h('div', { class: 'assistant-mark', html: LOGO }), h('div', { class: 'shimmer' }, '…'))));
  placeComposer('none');
  try {
    const d = await api('GET', `recipes/${id}`);
    if (bewerken) history.replaceState(null, '', `/recipe/${d.id}`);
    showRecipe({ recipe: d.recipe, id: d.id, folder_id: d.folder_id, share_token: d.share_token, bewerken, van: d.van || null });
  } catch (e) {
    if (e.status === 404) {
      $('#content').replaceChildren(h('div', { class: 'thread' }, h('div', { class: 'assistant-msg' }, h('div', { class: 'assistant-mark', html: LOGO }), h('p', null, t('error.notFoundRecipe')))));
      placeComposer('dock');
    } else viewError(e, null);
  }
}

async function saveCurrent() {
  const cur = state.current;
  if (!cur) return;
  if (!state.user) {
    openAuth('login', { reason: t('auth.saveFirst'), onSuccess: saveCurrent });
    return;
  }
  try {
    const res = await api('POST', 'recipes', { recipe: cur.recipe });
    cur.id = res.id;
    if (cur.diner) {
      cur.diner.g.recept_id = res.id;
      cur.diner.d.vuil = true;
    } else history.replaceState(null, '', `/recipe/${res.id}`);
    await loadLibrary();
    renderSidebar();
    showRecipe(cur, true);
    toast(t('toast.saved'), { label: t('recipe.move'), onclick: () => moveDialog(res.id) });
  } catch (e) {
    toast(errorText(e.code));
  }
}

async function shareCurrent() {
  const cur = state.current;
  if (!cur) return;
  try {
    let res;
    if (cur.id && state.user && !cur.van) {
      res = await api('POST', `recipes/${cur.id}/share`);
      cur.share_token = res.token;
      const lr = state.library.recipes.find((x) => x.id === cur.id);
      if (lr) lr.shared = 1;
    } else {
      res = await api('POST', 'share', { recipe: cur.recipe });
    }
    openShareModal(res.url, cur.id && state.user && !cur.van ? cur.id : null, cur.recipe.title);
  } catch (e) {
    toast(errorText(e.code));
  }
}

async function shareSaved(id) {
  try {
    const res = await api('POST', `recipes/${id}/share`);
    const r = state.library.recipes.find((x) => x.id === id);
    openShareModal(res.url, id, r?.title || '');
  } catch (e) { toast(errorText(e.code)); }
}

function deleteRecipe(id, title) {
  confirmDialog({
    title: t('confirm.deleteRecipe'),
    text: t('confirm.deleteRecipeText', { name: title }),
    confirm: t('confirm.delete'),
    danger: true,
    onConfirm: async () => {
      try {
        await api('DELETE', `recipes/${id}`);
        await loadLibrary();
        renderSidebar();
        toast(t('toast.deleted'));
        if (state.current?.id === id) navigate('/');
      } catch (e) { toast(errorText(e.code)); }
    },
  });
}

// ============================================================================ zijbalk

function openSearch() {
  if (!state.user) { openAuth('login'); return; }
  closeMobileSidebar();
  navigate('/zoeken');
}

// Zoeken in je eigen receptenboek: op naam of ingrediënt, tijd, gang, soort, keuken en dieet.
function viewZoeken() {
  if (!state.user) { history.replaceState(null, '', '/'); viewHome(); openAuth('login'); return; }
  state.view = 'zoeken';
  state.current = null;
  recipeView = null;
  markActive();
  const paneel = zoekPaneel(alleRecepten(), { kies: (r) => navigate(`/recipe/${r.id}`) });
  $('#content').className = 'content';
  $('#content').replaceChildren(h('div', { class: 'thread zoek-pagina' }, h('h1', { class: 'page-title' }, t('zoek.title')), paneel));
  placeComposer('none');
  setTop();
  document.title = `${t('zoek.title')} · RecipAI`;
  if (!isMobile()) setTimeout(() => paneel.focusZoek(), 30);
}

// Eigen recepten en die van je huishouden (om in te zoeken en een gang van een diner te kiezen)
function alleRecepten() {
  return [...(state.library?.recipes || []), ...(state.library?.huishouden?.recepten || [])];
}

function huisCtx() {
  return { state, api, navigate, toast, openAuth, confirmDialog, renderSidebar, opnieuw: route, herlaad: async () => { await loadLibrary(); renderSidebar(); } };
}

function viewHuishouden() {
  if (!state.user) { history.replaceState(null, '', '/'); viewHome(); openAuth('login', { onSuccess: () => navigate('/huishouden', true) }); return; }
  state.view = 'huishouden';
  state.current = null;
  recipeView = null;
  markActive();
  $('#content').className = 'content';
  $('#content').replaceChildren(huishoudenPagina(huisCtx()));
  placeComposer('none');
  setTop();
  document.title = `${t('huis.titel')} · RecipAI`;
}

function viewDoeMee(token) {
  state.view = 'huishouden';
  state.current = null;
  recipeView = null;
  $('#content').className = 'content';
  $('#content').replaceChildren(doeMeePagina(huisCtx(), token));
  placeComposer('none');
  if (!state.user) setTop(guestTopButtons()); else setTop();
  document.title = `${t('huis.titel')} · RecipAI`;
}

function closeSearch() {
  $('#sb-search').hidden = true;
  state.search = null;
  renderLibrary();
}

function renderSidebar() {
  renderLibrary();
  renderAccount();
}

function markActive() {
  document.querySelectorAll('.sb-recipe.active').forEach((x) => x.classList.remove('active'));
  if (state.current?.id) document.querySelectorAll(`.sb-recipe[data-id="${state.current.id}"]`).forEach((x) => x.classList.add('active'));
  const dm = location.pathname.match(/^\/diner\/([A-Za-z0-9]+)/);
  if (dm) document.querySelectorAll(`.sb-diner[data-diner="${dm[1]}"]`).forEach((x) => x.classList.add('active'));
}

function recipeItem(r) {
  const a = h('a', { href: `/recipe/${r.id}`, class: 'sb-recipe', 'data-link': '', draggable: 'true', dataset: { id: r.id } },
    h('span', { class: 'sb-label' }, r.title));
  const more = h('button', { class: 'sb-more', 'aria-label': t('recipe.more'), html: icon('more') });
  more.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    openMenu(more, [
      { icon: 'share', label: t('recipe.share'), onclick: () => shareSaved(r.id) },
      { icon: 'edit', label: t('recipe.rename'), onclick: () => inlineRename(a, r.title, async (name) => { await api('PATCH', `recipes/${r.id}`, { title: name }); if (state.current?.id === r.id) state.current.recipe.title = name; }) },
      { icon: 'move', label: t('recipe.move'), onclick: () => moveDialog(r.id) },
      { sep: true },
      { icon: 'trash', label: t('recipe.delete'), danger: true, onclick: () => deleteRecipe(r.id, r.title) },
    ]);
  });
  a.append(more);
  a.addEventListener('dragstart', (e) => {
    e.dataTransfer.setData('text/x-recipai', r.id);
    e.dataTransfer.effectAllowed = 'move';
    a.classList.add('dragging');
    document.body.classList.add('is-dragging');
  });
  a.addEventListener('dragend', () => { a.classList.remove('dragging'); document.body.classList.remove('is-dragging'); });
  if (state.current?.id === r.id) a.classList.add('active');
  return a;
}

function dropTarget(el, folderId) {
  let depth = 0;
  el.addEventListener('dragenter', (e) => { if (e.dataTransfer.types.includes('text/x-recipai')) { depth++; el.classList.add('drop-over'); } });
  el.addEventListener('dragleave', () => { depth = Math.max(0, depth - 1); if (!depth) el.classList.remove('drop-over'); });
  el.addEventListener('dragover', (e) => { if (e.dataTransfer.types.includes('text/x-recipai')) { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; } });
  el.addEventListener('drop', (e) => {
    e.preventDefault();
    depth = 0;
    el.classList.remove('drop-over');
    const id = e.dataTransfer.getData('text/x-recipai');
    if (id) moveRecipe(id, folderId);
  });
}

async function moveRecipe(id, folderId) {
  const r = state.library.recipes.find((x) => x.id === id);
  if (!r || (r.folder_id || null) === (folderId || null)) return;
  const prev = r.folder_id;
  r.folder_id = folderId || null; // meteen tonen, daarna opslaan
  if (folderId) state.openFolders.add(folderId);
  saveOpenFolders();
  renderLibrary();
  try {
    await api('PATCH', `recipes/${id}`, { folder_id: folderId || null });
    if (state.current?.id === id) state.current.folder_id = folderId || null;
    const f = state.library.folders.find((x) => x.id === folderId);
    toast(f ? t('folder.movedTo', { name: f.name }) : t('folder.movedOut'));
  } catch (e) {
    r.folder_id = prev;
    renderLibrary();
    toast(errorText(e.code));
  }
}

function renderLibrary() {
  const root = $('#sb-library');
  if (!state.user) {
    root.replaceChildren();
    return;
  }
  const { folders, recipes } = state.library;

  if (state.search != null) {
    const q = state.search.trim().toLowerCase();
    const hits = recipes.filter((r) => !q || r.title.toLowerCase().includes(q));
    const huis = (state.library.huishouden?.recepten || []).filter((r) => !q || r.title.toLowerCase().includes(q));
    root.replaceChildren(h('div', { class: 'sb-section' },
      hits.length || huis.length ? [...hits.map(recipeItem), ...huis.map((r) => h('a', { href: `/recipe/${r.id}`, class: 'sb-recipe sb-huis-recept', 'data-link': '', dataset: { id: r.id } },
        h('span', { class: 'sb-label' }, r.title), h('span', { class: 'sb-van' }, r.van.naam)))] : h('p', { class: 'sb-empty' }, t('nav.noResults'))));
    return;
  }

  const folderSec = h('div', { class: 'sb-section' });
  const head = h('div', { class: 'sb-head' }, h('span', null, t('nav.folders')),
    h('button', { class: 'icon-btn small', title: t('nav.newFolder'), 'aria-label': t('nav.newFolder'), html: icon('folderPlus'), onclick: () => newFolderInline(folderSec) }));
  folderSec.append(head);
  for (const f of folders) {
    const items = recipes.filter((r) => r.folder_id === f.id);
    const open = state.openFolders.has(f.id);
    const row = h('div', { class: 'sb-folder' + (open ? ' open' : ''), role: 'button', tabindex: '0', 'aria-expanded': String(open), dataset: { id: f.id } },
      h('span', { class: 'f-ic', html: icon(open ? 'folderOpen' : 'folder') }),
      h('span', { class: 'sb-label' }, f.name),
      h('span', { class: 'count' }, items.length ? String(items.length) : ''));
    const more = h('button', { class: 'sb-more', 'aria-label': t('recipe.more'), html: icon('more') });
    more.addEventListener('click', (e) => {
      e.stopPropagation();
      openMenu(more, [
        { icon: 'edit', label: t('folder.rename'), onclick: () => inlineRename(row, f.name, async (name) => { await api('PATCH', `folders/${f.id}`, { name }); }) },
        { sep: true },
        { icon: 'trash', label: t('folder.delete'), danger: true, onclick: () => deleteFolder(f) },
      ]);
    });
    row.append(more);
    const toggle = () => {
      if (state.openFolders.has(f.id)) state.openFolders.delete(f.id); else state.openFolders.add(f.id);
      saveOpenFolders();
      renderLibrary();
    };
    row.addEventListener('click', toggle);
    row.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
    const wrap = h('div', { class: 'sb-folder-wrap' }, row);
    if (open) {
      wrap.append(h('div', { class: 'sb-children' }, items.length ? items.map(recipeItem) : h('p', { class: 'sb-empty small' }, t('nav.emptyFolder'))));
    }
    dropTarget(wrap, f.id);
    folderSec.append(wrap);
  }

  let dinerSec = null;
  const diners = state.library.diners || [];
  if (diners.length) {
    dinerSec = h('div', { class: 'sb-section sb-diners' }, h('div', { class: 'sb-head' }, h('span', null, t('nav.diners'))));
    for (const x of diners) {
      const a = h('a', { href: `/diner/${x.id}`, class: 'sb-recipe sb-diner', 'data-link': '', dataset: { diner: x.id } },
        h('span', { class: 'f-ic', html: icon('utensils') }), h('span', { class: 'sb-label' }, x.titel));
      const more = h('button', { class: 'sb-more', 'aria-label': t('recipe.more'), html: icon('more') });
      more.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        openMenu(more, [{ icon: 'trash', label: t('diner.weg'), danger: true, onclick: () => verwijderDiner(x.id, x.titel) }]);
      });
      a.append(more);
      if (location.pathname === `/diner/${x.id}`) a.classList.add('active');
      dinerSec.append(a);
    }
  }
  const loose = recipes.filter((r) => !r.folder_id);
  const recSec = h('div', { class: 'sb-section sb-loose' },
    h('div', { class: 'sb-head' }, h('span', null, t('nav.recipes'))),
    loose.length ? loose.map(recipeItem) : (recipes.length ? null : h('p', { class: 'sb-empty' }, t('nav.empty'))));
  dropTarget(recSec, null);
  root.replaceChildren(...[uitnodigingKaarten(huisCtx()), dinerSec, folderSec, recSec, huishoudenSectie(huisCtx())].filter(Boolean));
}

function newFolderInline(sec) {
  if (sec.querySelector('.sb-new-folder')) return;
  const input = h('input', { type: 'text', maxlength: '60', placeholder: t('folder.name') });
  const row = h('div', { class: 'sb-folder sb-new-folder' }, h('span', { class: 'f-ic', html: icon('folder') }), input);
  sec.querySelector('.sb-head').after(row);
  input.focus();
  let done = false;
  const finish = async (ok) => {
    if (done) return;
    done = true;
    const name = input.value.trim();
    if (ok && name) {
      try {
        const res = await api('POST', 'folders', { name });
        state.openFolders.add(res.folder.id);
        saveOpenFolders();
        await loadLibrary();
      } catch (e) { toast(errorText(e.code)); }
    }
    renderLibrary();
  };
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') finish(true); if (e.key === 'Escape') finish(false); });
  input.addEventListener('blur', () => finish(true));
}

function inlineRename(el, current, save) {
  const label = el.querySelector('.sb-label');
  const input = h('input', { type: 'text', value: current, maxlength: '200', class: 'sb-rename' });
  label.replaceWith(input);
  el.classList.add('renaming');
  input.focus();
  input.select();
  input.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); });
  let done = false;
  const finish = async (ok) => {
    if (done) return;
    done = true;
    const name = input.value.trim();
    if (ok && name && name !== current) {
      try { await save(name); } catch (e) { toast(errorText(e.code)); }
      await loadLibrary();
      if (state.view === 'recipe' && state.current?.id) document.title = `${state.current.recipe.title} · RecipAI`;
      if (state.view === 'recipe' && state.current) showRecipe(state.current, true);
    }
    renderLibrary();
  };
  input.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); finish(true); } if (e.key === 'Escape') finish(false); });
  input.addEventListener('blur', () => finish(true));
}

function deleteFolder(f) {
  const count = state.library.recipes.filter((r) => r.folder_id === f.id).length;
  const doDelete = async (withRecipes) => {
    try {
      await api('DELETE', `folders/${f.id}${withRecipes ? '?recepten=1' : ''}`);
      await loadLibrary();
      renderLibrary();
      if (withRecipes && state.current?.id && !state.library.recipes.some((r) => r.id === state.current.id)) navigate('/');
    } catch (e) { toast(errorText(e.code)); }
  };
  if (!count) { doDelete(false); return; }
  const m = openModal({
    title: t('folder.delete'),
    body: h('p', { class: 'muted' }, t('folder.deleteText', { name: f.name })),
    actions: [
      h('button', { class: 'btn btn-ghost', onclick: () => m.close() }, t('confirm.cancel')),
      h('button', { class: 'btn btn-outline', onclick: () => { m.close(); doDelete(false); } }, t('folder.keepRecipes')),
      h('button', { class: 'btn btn-danger', onclick: () => { m.close(); doDelete(true); } }, t('folder.deleteAll')),
    ],
  });
}

function moveDialog(id) {
  if (!state.user) return;
  const r = state.library.recipes.find((x) => x.id === id);
  const current = r?.folder_id || null;
  const list = h('div', { class: 'pick-list' });
  const opt = (fid, name, ic) => h('button', {
    class: 'pick' + ((fid || null) === current ? ' selected' : ''),
    onclick: () => { m.close(); moveRecipe(id, fid); },
  }, h('span', { html: icon(ic) }), h('span', null, name), (fid || null) === current ? h('span', { class: 'pick-check', html: icon('check') }) : null);
  list.append(opt(null, t('folder.none'), 'bookmark'));
  for (const f of state.library.folders) list.append(opt(f.id, f.name, 'folder'));
  const newBtn = h('button', { class: 'pick pick-new' }, h('span', { html: icon('folderPlus') }), t('nav.newFolder'));
  newBtn.addEventListener('click', () => {
    const input = h('input', { type: 'text', class: 'input', maxlength: '60', placeholder: t('folder.name') });
    const go = async () => {
      const name = input.value.trim();
      if (!name) return;
      try {
        const res = await api('POST', 'folders', { name });
        await loadLibrary();
        m.close();
        moveRecipe(id, res.folder.id);
      } catch (e) { toast(errorText(e.code)); }
    };
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
    newBtn.replaceWith(h('div', { class: 'pick-new-row' }, input, h('button', { class: 'btn btn-light', onclick: go }, t('settings.save'))));
    input.focus();
  });
  list.append(newBtn);
  const m = openModal({ title: t('recipe.move'), body: list, small: true });
}

function renderAccount() {
  const root = $('#sb-account');
  if (state.user) {
    const u = state.user;
    const btn = h('button', { class: 'account-btn' },
      h('span', { class: 'avatar' }, (u.name || u.email).trim().charAt(0).toUpperCase()),
      h('span', { class: 'account-text' }, h('span', { class: 'account-name' }, u.name || u.email), h('span', { class: 'account-mail' }, u.email)));
    btn.addEventListener('click', () => openMenu(btn, [
      { icon: 'settings', label: t('settings.title'), onclick: openSettings },
      { icon: 'users', label: t('huis.titel'), onclick: () => navigate('/huishouden') },
      { sep: true },
      { icon: 'logout', label: t('auth.logout'), onclick: logout },
    ], { up: true }));
    root.replaceChildren(btn);
  } else {
    root.replaceChildren(
      h('div', { class: 'guest-card' },
        h('p', { class: 'guest-title' }, t('guest.title')),
        h('p', { class: 'guest-text' }, t('guest.text')),
        h('div', { class: 'guest-actions' },
          h('button', { class: 'btn btn-light full', onclick: () => openAuth('login') }, t('auth.login')),
          state.status.registration ? h('button', { class: 'btn btn-outline full', onclick: () => openAuth('signup') }, t('auth.signup')) : null)),
      h('button', { class: 'sb-item', onclick: openSettings }, h('span', { html: icon('settings') }), h('span', null, t('settings.title'))));
  }
}

async function logout() {
  await api('POST', 'logout').catch(() => {});
  state.user = null;
  state.library = { folders: [], recipes: [], diners: [], huishouden: null, uitnodigingen: [] };
  renderSidebar();
  navigate('/');
}

// ============================================================================ popups, menu's, meldingen

function openModal({ title, body, actions, small, onClose, className }) {
  const root = $('#modal-root');
  const prevFocus = document.activeElement;
  const close = () => {
    overlay.classList.add('closing');
    setTimeout(() => overlay.remove(), 140);
    document.removeEventListener('keydown', onKey);
    onClose?.();
    prevFocus?.focus?.();
  };
  const onKey = (e) => { if (e.key === 'Escape') close(); };
  const card = h('div', { class: `modal ${small ? 'small' : ''} ${className || ''}`, role: 'dialog', 'aria-modal': 'true' },
    h('button', { class: 'icon-btn modal-x', 'aria-label': t('common.close'), html: icon('x'), onclick: () => close() }),
    title ? h('h2', { class: 'modal-title' }, title) : null,
    body,
    actions ? h('div', { class: 'modal-actions' }, actions) : null);
  const overlay = h('div', { class: 'overlay', onmousedown: (e) => { if (e.target === overlay) close(); } }, card);
  root.append(overlay);
  document.addEventListener('keydown', onKey);
  setTimeout(() => (card.querySelector('input,textarea,button:not(.modal-x)') || card).focus(), 30);
  return { close, card };
}

function confirmDialog({ title, text, confirm, danger, onConfirm }) {
  const m = openModal({
    title,
    small: true,
    body: h('p', { class: 'muted' }, text),
    actions: [
      h('button', { class: 'btn btn-ghost', onclick: () => m.close() }, t('confirm.cancel')),
      h('button', { class: danger ? 'btn btn-danger' : 'btn btn-light', onclick: () => { m.close(); onConfirm(); } }, confirm),
    ],
  });
}

let openMenuEl = null;
function closeMenus() { openMenuEl?.remove(); openMenuEl = null; }
document.addEventListener('mousedown', (e) => { if (openMenuEl && !openMenuEl.contains(e.target)) closeMenus(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMenus(); });
window.addEventListener('resize', closeMenus);

function openMenu(anchor, items, { up } = {}) {
  if (openMenuEl && openMenuEl._anchor === anchor) { closeMenus(); return; }
  closeMenus();
  const menu = h('div', { class: 'menu', role: 'menu' });
  for (const it of items) {
    if (!it) continue;
    if (it.sep) { menu.append(h('div', { class: 'menu-sep' })); continue; }
    if (it.kop) { menu.append(h('div', { class: 'menu-kop', role: 'presentation' }, it.kop)); continue; }
    menu.append(h('button', { class: 'menu-item' + (it.danger ? ' danger' : ''), role: 'menuitem', onclick: (e) => { e.preventDefault(); e.stopPropagation(); closeMenus(); it.onclick(); } },
      h('span', { html: icon(it.icon) }), it.label));
  }
  menu._anchor = anchor;
  document.body.append(menu);
  const r = anchor.getBoundingClientRect();
  const mw = menu.offsetWidth, mh = menu.offsetHeight;
  let left = Math.min(r.left, window.innerWidth - mw - 8);
  if (r.right > window.innerWidth / 2 && !up) left = Math.max(8, r.right - mw);
  let top = up ? r.top - mh - 6 : r.bottom + 6;
  if (top + mh > window.innerHeight - 8) top = r.top - mh - 6;
  menu.style.left = `${Math.max(8, left)}px`;
  menu.style.top = `${Math.max(8, top)}px`;
  openMenuEl = menu;
  menu.querySelector('button')?.focus();
}

function toast(text, action) {
  const root = $('#toast-root');
  const el = h('div', { class: 'toast', role: 'status' }, h('span', null, text));
  if (action) el.append(h('button', { class: 'toast-action', onclick: () => { el.remove(); action.onclick(); } }, action.label));
  root.append(el);
  setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 300); }, action ? 5000 : 3200);
}

// ============================================================================ inloggen

function openAuth(mode = 'login', { reason, onSuccess } = {}) {
  if (mode === 'signup' && !state.status.registration) mode = 'login';
  const err = h('p', { class: 'form-error', hidden: true });
  const email = h('input', { class: 'input', type: 'email', autocomplete: 'email', placeholder: t('auth.email'), required: true });
  const pw = h('input', { class: 'input', type: 'password', placeholder: t('auth.password'), required: true });
  const name = h('input', { class: 'input', type: 'text', autocomplete: 'name', placeholder: t('auth.name'), maxlength: '60' });
  const title = h('h2', { class: 'modal-title center' });
  const sub = h('p', { class: 'auth-sub' });
  const submit = h('button', { class: 'btn btn-light full big', type: 'submit' }, t('auth.continue'));
  const switchLine = h('p', { class: 'auth-switch' });
  const nameWrap = h('div', null, name);
  const form = h('form', { class: 'auth-form' }, nameWrap, email, pw, err, submit);

  function setMode(m) {
    mode = m;
    title.textContent = m === 'login' ? t('auth.welcome') : t('auth.create');
    sub.textContent = reason || (m === 'login' ? t('guest.text') : t('app.tagline'));
    nameWrap.hidden = m === 'login';
    pw.autocomplete = m === 'login' ? 'current-password' : 'new-password';
    pw.placeholder = m === 'login' ? t('auth.password') : `${t('auth.password')} (${t('auth.passwordHint').toLowerCase()})`;
    err.hidden = true;
    switchLine.replaceChildren();
    if (m === 'login' && state.status.registration) {
      switchLine.append(t('auth.noAccount') + ' ', h('button', { type: 'button', class: 'link-btn accent', onclick: () => setMode('signup') }, t('auth.signup')));
    } else if (m === 'signup') {
      switchLine.append(t('auth.haveAccount') + ' ', h('button', { type: 'button', class: 'link-btn accent', onclick: () => setMode('login') }, t('auth.login')));
    }
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    err.hidden = true;
    submit.disabled = true;
    try {
      const body = { email: email.value.trim(), password: pw.value };
      const res = mode === 'login'
        ? await api('POST', 'login', body)
        : await api('POST', 'register', { ...body, name: name.value.trim(), lang: getLang(), units: state.system });
      m.close();
      adoptUser(res.user);
      await loadLibrary();
      rerenderAfterLogin();
      onSuccess?.();
    } catch (ex) {
      if (!(ex instanceof ApiError)) console.error(ex);
      err.textContent = errorText(ex.code);
      err.hidden = false;
      submit.disabled = false;
    }
  });

  const body = h('div', { class: 'auth' }, h('div', { class: 'auth-logo', html: LOGO }), title, sub, form, switchLine);
  const m = openModal({ body, small: true, className: 'auth-modal' });
  setMode(mode);
  setTimeout(() => (mode === 'signup' ? name : email).focus(), 40);
}

function rerenderAfterLogin() {
  applyI18n();
  renderSidebar();
  if (state.view === 'recipe' && state.current) renderRecipeActions();
  else if (state.view === 'home') setTop(guestTopButtons());
}

// ============================================================================ tekst plakken

function openPaste() {
  const ta = h('textarea', { class: 'input textarea', rows: '12', placeholder: t('paste.placeholder') });
  const err = h('p', { class: 'form-error', hidden: true });
  const go = h('button', { class: 'btn btn-light' }, h('span', { html: icon('sparkle') }), t('paste.go'));
  go.addEventListener('click', async () => {
    err.hidden = true;
    go.disabled = true;
    try {
      const res = await api('POST', 'import-text', { text: ta.value });
      m.close();
      history.pushState(null, '', '/');
      showRecipe({ recipe: res.recipe, id: null, url: null });
    } catch (e) {
      err.textContent = errorText(e.code, e.extra);
      err.hidden = false;
      go.disabled = false;
    }
  });
  const m = openModal({
    title: t('paste.title'),
    body: h('div', null, h('p', { class: 'muted' }, t('paste.text')), ta, err),
    actions: [h('button', { class: 'btn btn-ghost', onclick: () => m.close() }, t('confirm.cancel')), go],
  });
}

// ============================================================================ delen

function openShareModal(url, savedId, title) {
  const input = h('input', { class: 'input share-url', type: 'text', value: url, readonly: true, onclick: (e) => e.target.select() });
  const copy = h('button', { class: 'btn btn-light' }, h('span', { html: icon('copy') }), t('share.copy'));
  copy.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(url); } catch { input.select(); document.execCommand('copy'); }
    copy.replaceChildren(h('span', { html: icon('check') }), t('share.copied'));
    setTimeout(() => copy.replaceChildren(h('span', { html: icon('copy') }), t('share.copy')), 2000);
  });
  const actions = [];
  if (savedId) {
    actions.push(h('button', {
      class: 'btn btn-ghost danger-text',
      onclick: async () => {
        await api('DELETE', `recipes/${savedId}/share`).catch(() => {});
        if (state.current?.id === savedId) state.current.share_token = null;
        m.close();
        toast(t('share.stopped'));
      },
    }, t('share.stop')));
  }
  if (navigator.share) {
    actions.push(h('button', { class: 'btn btn-outline', onclick: () => navigator.share({ title, url }).catch(() => {}) }, h('span', { html: icon('share') }), t('share.native')));
  }
  actions.push(copy);
  const m = openModal({
    title: t('share.title'),
    body: h('div', null, h('p', { class: 'muted' }, t('share.text')), h('div', { class: 'share-row' }, h('span', { html: icon('link') }), input)),
    actions,
  });
}

// ============================================================================ zelf een recept maken / bewerken

function groupsToText(groups, key) {
  const out = [];
  for (const g of groups || []) {
    if (g.name) { if (out.length) out.push(''); out.push(`${g.name}:`); }
    out.push(...g[key]);
  }
  return out.join('\n');
}

function textToGroups(text, key) {
  const groups = [{ name: '', [key]: [] }];
  for (const raw of text.split('\n')) {
    const line = raw.replace(/^\s*(?:[-•*▪]|\d{1,2}[.)])\s+/, '').trim();
    if (!line) continue;
    if (/:$/.test(line) && line.length < 60 && !/\d/.test(line.slice(0, 3))) { groups.push({ name: line.slice(0, -1).trim(), [key]: [] }); continue; }
    groups[groups.length - 1][key].push(line);
  }
  return groups.filter((g) => g[key].length);
}

async function viewEditor(id, draft) {
  state.view = 'editor';
  recipeView = null;
  placeComposer('none');
  setTop(guestTopButtons());
  let recipe = draft || null;
  let folderId = null;
  if (id) {
    if (!state.user) { viewHome(); openAuth('login', { onSuccess: () => navigate(`/edit/${id}`, true) }); return; }
    try {
      const d = await api('GET', `recipes/${id}`);
      recipe = d.recipe;
      folderId = d.folder_id;
    } catch (e) { viewError(e, null); return; }
  }
  const r = recipe || {};
  document.title = `${id || draft ? t('editor.edit') : t('editor.new')} · RecipAI`;
  const field = (label, input, help) => h('label', { class: 'field' }, h('span', { class: 'field-label' }, label), input, help ? h('span', { class: 'field-help' }, help) : null);
  const title = h('input', { class: 'input big', type: 'text', maxlength: '200', value: r.title || '', placeholder: t('editor.titlePh'), required: true });
  const desc = h('textarea', { class: 'input textarea', rows: '2', maxlength: '2000' }, r.description || '');
  const image = h('input', { class: 'input', type: 'url', value: r.image || '', placeholder: 'https://…' });
  const serv = h('input', { class: 'input', type: 'number', min: '1', max: '500', step: '1', value: r.servings ?? '' });
  const prep = duurVeld(r.prep_min, { naam: t('editor.prep'), klasse: 'input' });
  const cook = duurVeld(r.cook_min, { naam: t('editor.cook'), klasse: 'input' });
  const ings = h('textarea', { class: 'input textarea mono', rows: '10', placeholder: t('editor.ingredientsPh') }, groupsToText(r.ingredient_groups, 'items'));
  const steps = h('textarea', { class: 'input textarea', rows: '10', placeholder: t('editor.stepsPh') }, groupsToText(r.instruction_groups, 'steps'));
  const notes = h('textarea', { class: 'input textarea', rows: '3' }, r.notes || '');
  const source = h('input', { class: 'input', type: 'url', value: r.source_url || '', placeholder: 'https://…' });
  const err = h('p', { class: 'form-error', hidden: true });

  const save = async (e) => {
    e?.preventDefault();
    err.hidden = true;
    const p = prep.minuten();
    const c = cook.minuten();
    const rec = {
      ...r,
      title: title.value.trim(),
      description: desc.value.trim(),
      image: image.value.trim(),
      servings: parseFloat(serv.value) || null,
      prep_min: p,
      cook_min: c,
      total_min: totaleTijd(r, p, c),
      ingredient_groups: textToGroups(ings.value, 'items'),
      instruction_groups: textToGroups(steps.value, 'steps'),
      notes: notes.value.trim(),
      source_url: source.value.trim(),
      source_name: source.value.trim() ? (r.source_url === source.value.trim() ? r.source_name : hostOf(source.value.trim())) : '',
      method: r.method || 'manual',
    };
    if (!rec.title) { err.textContent = t('error.recipe_no_title'); err.hidden = false; title.focus(); return; }
    if (!state.user) {
      openAuth('login', { reason: t('auth.saveFirst'), onSuccess: () => save() });
      return;
    }
    try {
      if (id) {
        await api('PUT', `recipes/${id}`, { recipe: rec });
        toast(t('toast.updated'));
        await loadLibrary();
        renderSidebar();
        state.current = null;
        navigate(`/recipe/${id}`, true);
      } else {
        const res = await api('POST', 'recipes', { recipe: rec, folder_id: folderId });
        toast(t('toast.saved'));
        await loadLibrary();
        renderSidebar();
        navigate(`/recipe/${res.id}`, true);
      }
    } catch (ex) { err.textContent = errorText(ex.code); err.hidden = false; }
  };

  const form = h('form', { class: 'editor', onsubmit: save },
    h('h1', { class: 'editor-title' }, id || draft ? t('editor.edit') : t('editor.new')),
    field(t('editor.title'), title),
    field(t('editor.description'), desc),
    h('div', { class: 'field-row tijden' }, field(t('editor.servings'), serv), field(t('editor.prep'), prep), field(t('editor.cook'), cook)),
    field(t('editor.ingredients'), ings, t('editor.ingredientsHelp')),
    field(t('editor.steps'), steps, t('editor.stepsHelp')),
    field(t('editor.notes'), notes),
    h('div', { class: 'field-row two' }, field(t('editor.image'), image), field(t('editor.source'), source)),
    err,
    h('div', { class: 'editor-actions' },
      h('button', { type: 'button', class: 'btn btn-ghost', onclick: () => history.length > 1 ? history.back() : navigate('/') }, t('editor.cancel')),
      h('button', { type: 'submit', class: 'btn btn-light' }, t('editor.save'))));
  $('#content').className = 'content';
  $('#content').replaceChildren(h('div', { class: 'thread' }, form));
  $('#content').scrollTop = 0;
  if (!id && !draft) title.focus();
}


// ============================================================================ diner

function dinerCtx() {
  return {
    state, navigate, openModal, toast, openAuth, loadLibrary, renderSidebar, setTop, isMobile, leesBestanden,
    openRecept: (g, d) => {
      zetConcept(d);
      const i = d.gangen.indexOf(g);
      navigate(`${d.id ? `/diner/${d.id}` : '/diner'}?gang=${i}`);
    },
  };
}

function dinerPad(d) { return d?.id ? `/diner/${d.id}` : '/diner'; }

async function viewDiner(id, gang) {
  state.view = 'diner';
  state.current = null;
  recipeView = null;
  placeComposer('none');
  setTop(guestTopButtons());
  let d = huidigConcept();
  if (id) {
    if (!d || d.id !== id) {
      if (!state.user) { viewHome(); openAuth('login', { onSuccess: () => navigate(`/diner/${id}`, true) }); return; }
      $('#content').className = 'content';
      $('#content').replaceChildren(h('div', { class: 'thread' }, h('div', { class: 'thinking' }, h('div', { class: 'assistant-mark', html: LOGO }), h('div', { class: 'shimmer' }, '…'))));
      try {
        const res = await api('GET', `diners/${id}`);
        d = { ...res.diner, id: res.id };
      } catch (e) {
        if (e.status === 404) { zetConcept(null); navigate('/diner', true); return; }
        viewError(e, null);
        return;
      }
      zetConcept(d);
    }
  } else if (!d || (d.id && gang == null)) {
    // Een nieuw diner (het vorige was al bewaard)
    d = leegDiner();
    zetConcept(d);
  }
  // Een gerecht uit het diner bekijken
  if (gang != null && d.gangen[Number(gang)]?.recept) {
    const g = d.gangen[Number(gang)];
    showRecipe({ recipe: g.recept, id: g.recept_id || null, servings: d.personen, diner: { d, g } });
    return;
  }
  if (gang != null) history.replaceState(null, '', dinerPad(d));
  markActive();
  const pagina = dinerPagina(dinerCtx(), d);
  $('#content').className = 'content';
  $('#content').replaceChildren(h('div', { class: 'diner-modus-rij' }, modusSchakelaar('diner', () => navigate('/'))), pagina);
  $('#content').scrollTop = 0;
  const knoppen = [];
  if (!state.user) {
    knoppen.push(h('button', { class: 'btn btn-light', onclick: () => openAuth('login', { reason: t('diner.bewaarInloggen'), onSuccess: () => pagina.bewaarNu() }) },
      h('span', { html: icon('bookmark') }), t('recipe.save')));
  }
  const meer = h('button', { class: 'icon-btn', 'aria-label': t('recipe.more'), title: t('recipe.more'), html: icon('more') });
  meer.addEventListener('click', () => openMenu(meer, [
    { icon: 'cart', label: t('diner.boodschappen'), onclick: () => pagina.toonLijst() },
    { icon: 'plus', label: t('diner.nieuw'), onclick: () => { zetConcept(leegDiner()); navigate('/diner'); } },
    d.id ? { sep: true } : null,
    d.id ? { icon: 'trash', label: t('diner.weg'), danger: true, onclick: () => verwijderDiner(d.id, d.titel) } : null,
  ]));
  setTop(...knoppen, meer);
  document.title = `${d.titel || t('diner.standaardTitel')} · RecipAI`;
  if (d.vuil) { d.vuil = false; pagina.bewaarNu?.(); }
}

function verwijderDiner(id, titel) {
  confirmDialog({
    title: t('diner.weg'),
    text: t('diner.wegTekst', { naam: titel || t('diner.standaardTitel') }),
    confirm: t('confirm.delete'),
    danger: true,
    onConfirm: async () => {
      try {
        await api('DELETE', `diners/${id}`);
        if (huidigConcept()?.id === id) zetConcept(null);
        await loadLibrary();
        renderSidebar();
        toast(t('diner.weggegooid'));
        if (location.pathname === `/diner/${id}`) navigate('/diner', true);
      } catch (e) { toast(errorText(e.code)); }
    },
  });
}

// Een recept aan een diner toevoegen: aan het diner waar je mee bezig bent, een bewaard diner, of een nieuw.
function aanDinerToevoegen(cur) {
  const concept = huidigConcept();
  const lijst = h('div', { class: 'pick-list' });
  const kies = async (welk) => {
    m.close();
    let d = welk;
    if (welk === 'nieuw') d = leegDiner();
    else if (welk && welk.id && !welk.gangen?.[0]?.hasOwnProperty('recept')) {
      try { const res = await api('GET', `diners/${welk.id}`); d = { ...res.diner, id: res.id }; } catch (e) { toast(errorText(e.code)); return; }
    }
    kiesGang(d, cur);
  };
  if (concept && !concept.id && concept.gangen.some((g) => g.recept)) {
    lijst.append(h('button', { class: 'pick', onclick: () => kies(concept) }, h('span', { html: icon('utensils') }), h('span', null, concept.titel || t('diner.concept'))));
  }
  for (const x of state.library.diners || []) {
    lijst.append(h('button', { class: 'pick', onclick: () => kies(concept?.id === x.id ? concept : x) }, h('span', { html: icon('utensils') }), h('span', null, x.titel)));
  }
  lijst.append(h('button', { class: 'pick pick-new', onclick: () => kies('nieuw') }, h('span', { html: icon('plus') }), t('diner.nieuw')));
  const m = openModal({ title: t('diner.toevoegenAan'), body: lijst, small: true });
}

function kiesGang(d, cur) {
  const lijst = h('div', { class: 'pick-list' });
  const zet = (g) => {
    m.close();
    g.recept = cur.recipe;
    g.recept_id = cur.van ? null : (cur.id || null); // een recept van je huishouden gaat als kopie mee
    g.bron = cur.url || cur.recipe.source_url || '';
    d.vuil = true;
    zetConcept(d);
    navigate(dinerPad(d));
  };
  for (const g of d.gangen) {
    lijst.append(h('button', { class: 'pick', onclick: () => zet(g) }, h('span', { html: icon(g.recept ? 'check' : 'utensils') }),
      h('span', null, g.naam || t('diner.gang'), g.recept ? h('span', { class: 'muted small' }, ` · ${t('diner.vervangt', { titel: g.recept.title })}`) : null)));
  }
  lijst.append(h('button', { class: 'pick pick-new', onclick: () => { const g = { naam: '', recept: null, recept_id: null, bron: '' }; d.gangen.push(g); zet(g); } },
    h('span', { html: icon('plus') }), t('diner.gangToevoegen')));
  const m = openModal({ title: t('diner.welkeGang'), body: lijst, small: true });
}

// ============================================================================ foto's, PDF en Word

let bestandInput = null;
function kiesBestanden(accept) {
  bestandInput?.remove();
  bestandInput = h('input', { type: 'file', multiple: true, accept, hidden: true });
  bestandInput.addEventListener('change', () => {
    const files = [...bestandInput.files];
    bestandInput.remove();
    if (files.length) viewBestanden(files);
  });
  document.body.append(bestandInput);
  bestandInput.click();
}

// Een foto verkleinen tot hij snel verstuurd is maar nog goed te lezen (3000 pixels aan de lange kant is ruim).
// Draait hem meteen goed (EXIF) en maakt van een iPhone-foto (HEIC) een JPEG, als de browser dat kan lezen.
// Een bestand als data:-adres (voor het voorbeeld van een foto).
function alsDataUrl(blob) {
  return new Promise((ok, nee) => {
    const r = new FileReader();
    r.onload = () => ok(r.result);
    r.onerror = () => nee(r.error);
    r.readAsDataURL(blob);
  });
}

async function verkleinFoto(file) {
  if (!file.type.startsWith('image/') || file.type === 'image/gif') return file;
  try {
    const bm = await createImageBitmap(file);
    const max = 3000;
    const f = Math.min(1, max / Math.max(bm.width, bm.height));
    if (f === 1 && file.size < 2.5e6 && /jpe?g|png/.test(file.type)) { bm.close?.(); return file; }
    const c = document.createElement('canvas');
    c.width = Math.round(bm.width * f);
    c.height = Math.round(bm.height * f);
    c.getContext('2d').drawImage(bm, 0, 0, c.width, c.height);
    bm.close?.();
    const blob = await new Promise((ok) => { c.toBlob(ok, 'image/jpeg', 0.92); });
    return blob ? new File([blob], (file.name || 'foto').replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg' }) : file;
  } catch {
    return file; // de server probeert het zelf
  }
}

const STAP_TEKST = { wacht: 'bestand.wacht', start: 'bestand.start', pdf: 'bestand.pdf', rechtzetten: 'bestand.rechtzetten', lezen: 'bestand.lezen', nakijken: 'bestand.nakijken', opbouwen: 'bestand.opbouwen' };

// Bestanden naar de server, en wachten tot ze gelezen zijn. Geeft { recipe, onzeker, info }.
async function leesBestanden(files, { voortgang, verkleind = false, gebieden = null } = {}) {
  if (files.length > 12) throw new ApiError('te_veel_bestanden', 400);
  voortgang?.(t('bestand.versturen'));
  const fd = new FormData();
  if (gebieden) fd.append('gebieden', JSON.stringify(gebieden)); // alleen de kaders die je zelf aanwees
  for (const f of files) {
    const klaar = verkleind ? f : await verkleinFoto(f);
    fd.append('bestand', klaar, klaar.name || 'bestand');
  }
  let res;
  try {
    res = await fetch('/api/bestand', { method: 'POST', body: fd, headers: { 'X-RecipAI': '1' }, credentials: 'same-origin' });
  } catch { throw new ApiError('network', 0); }
  let data = null;
  try { data = await res.json(); } catch { /* */ }
  if (!res.ok) {
    if (res.status === 413) throw new ApiError('bestand_te_groot', 413);
    throw new ApiError(data?.error || 'generic', res.status);
  }
  const job = data.job;
  const start = Date.now();
  for (;;) {
    await new Promise((ok) => { setTimeout(ok, 900); });
    const st = await api('GET', `bestand/${job}`);
    if (st.status === 'klaar') return st;
    if (st.status === 'mislukt') throw new ApiError(st.error || 'bestand_onleesbaar', 422);
    if (st.stap === 'pagina') voortgang?.(t('bestand.pagina', { n: st.pagina, van: st.van }));
    else if (st.stap === 'kader') voortgang?.(t('bestand.kader', { n: st.pagina, van: st.van }));
    else voortgang?.(t(STAP_TEKST[st.stap] || 'bestand.start'));
    if (Date.now() - start > 15 * 60 * 1000) throw new ApiError('timeout', 504);
  }
}

// Foto's of een document uitlezen, met voortgang in het gesprek, en daarna het recept nakijken naast de foto.
async function viewBestanden(files, { klaar } = {}) {
  const seq = ++importSeq;
  state.view = 'loading';
  state.current = null;
  recipeView = null;
  markActive();
  placeComposer('dock');
  const isFoto = (f) => f.type.startsWith('image/');
  const fotos = files.filter(isFoto).map((f) => ({ url: '', naam: f.name }));
  const duimen = fotos.slice(0, 6).map(() => h('img', { alt: '' }));
  const bubbel = h('div', { class: 'bubble-row' }, h('div', { class: 'bubble bestand-bubbel' },
    duimen.length ? h('div', { class: 'bestand-duimen' }, duimen) : null,
    files.filter((f) => !isFoto(f)).map((f) => h('div', { class: 'bestand-naam' }, h('span', { html: icon('file') }), f.name))));
  const status = h('div', { class: 'shimmer' }, t('bestand.versturen'));
  $('#content').className = 'content';
  $('#content').replaceChildren(h('div', { class: 'thread' }, bubbel, h('div', { class: 'thinking' }, h('div', { class: 'assistant-mark', html: LOGO }), h('div', null, status))));
  try {
    // Eén keer verkleinen: dezelfde foto gaat naar de server en blijft hier te zien naast het recept.
    // Als data:-adres, want de CSP van de site laat geen blob:-adressen toe voor afbeeldingen.
    const verkleind = await Promise.all(files.map((f) => verkleinFoto(f)));
    const kleineFotos = verkleind.filter(isFoto);
    for (let i = 0; i < fotos.length; i++) {
      fotos[i].bestand = kleineFotos[i]; // om later stukken aan te wijzen en opnieuw te lezen
      try { fotos[i].url = await alsDataUrl(kleineFotos[i]); } catch { /* dan alleen geen voorbeeld */ }
      if (duimen[i] && fotos[i].url) duimen[i].src = fotos[i].url;
    }
    if (seq !== importSeq) return;
    const res = await leesBestanden(verkleind, { verkleind: true, voortgang: (tekst) => { if (seq === importSeq) status.textContent = tekst; } });
    if (seq !== importSeq) return;
    viewBeoordeel(res, fotos, { klaar });
  } catch (e) {
    if (seq !== importSeq) return;
    viewError(e, null);
  }
}

// Nakijken: het recept in de bewerker, met de twijfelachtige regels gemarkeerd en de foto ernaast.
function viewBeoordeel(res, alleFotos, { klaar } = {}) {
  const fotos = alleFotos.filter((x) => x.url);
  state.view = 'edit';
  recipeView = null;
  const recipe = res.recipe;
  const onzeker = res.onzeker || [];
  liveEditor = new LiveEditor(recipe, { system: state.system, lang: getLang(), markeer: onzeker, zoalsGelezen: true });
  const n = onzeker.length;
  const status = h('span', { class: 'ed-status' }, res.melding || (n ? t('bestand.controleer', { n }) : t('bestand.gelezen')));
  const kanAanwijzen = fotos.length && fotos.every((x) => x.bestand);
  // De OCR een handje helpen: zelf aanwijzen wat de titel, ingrediënten en bereiding zijn
  const helpen = async () => {
    const gebieden = await aanwijzen(fotos);
    if (!gebieden || !liveEditor) return;
    const huidig = liveEditor.recipe();
    kop.classList.add('bezig');
    knoppen.forEach((k) => { k.disabled = true; });
    status.textContent = t('aanwijzen.bezig');
    try {
      const st = await leesBestanden(fotos.map((x) => x.bestand), { verkleind: true, gebieden, voortgang: (tekst) => { status.textContent = tekst; } });
      const nieuw = samenvoegen(huidig, st.deel);
      const twijfel = markeringen(onzeker, st.onzeker, st.delen || [], recipe, huidig);
      const delen = (st.delen || []).map((d) => t(`aanwijzen.rol.${d}`).toLowerCase()).join(', ');
      const melding = t('aanwijzen.gedaan', { delen }) + (twijfel.length ? ` ${t('aanwijzen.nakijken', { n: twijfel.length })}` : '');
      viewBeoordeel({ recipe: nieuw, onzeker: twijfel, melding }, alleFotos, { klaar });
    } catch (e) {
      kop.classList.remove('bezig');
      knoppen.forEach((k) => { k.disabled = false; });
      status.textContent = errorText(e.code, e.extra || {});
    }
  };
  const knoppen = [
    kanAanwijzen ? h('button', { type: 'button', class: 'btn btn-ghost beoordeel-aanwijs', onclick: helpen },
      h('span', { html: icon('kader') }), h('span', { class: 'lang' }, t('aanwijzen.knop')), h('span', { class: 'kort' }, t('aanwijzen.knopKort'))) : null,
    h('button', { type: 'button', class: 'btn btn-light beoordeel-klopt', onclick: () => {
      const r = liveEditor.recipe();
      liveEditor = null;
      if (klaar) { klaar(r); return; }
      history.replaceState(null, '', '/');
      showRecipe({ recipe: r, id: null, url: null });
    } }, h('span', { html: icon('check') }), t('bestand.klopt')),
  ].filter(Boolean);
  const kop = h('div', { class: 'ed-bar beoordeel-bar no-print' }, h('span', { html: icon(n ? 'edit' : 'check') }),
    status, h('span', { class: 'ed-bar-spacer' }), h('div', { class: 'beoordeel-knoppen' }, ...knoppen));
  const fotoPaneel = fotos.length ? h('aside', { class: 'beoordeel-fotos' },
    fotos.map((x) => h('button', { type: 'button', class: 'beoordeel-foto', onclick: () => openFoto(x.url) }, h('img', { src: x.url, alt: t('bestand.origineel') }))),
    h('p', { class: 'muted small' }, t('bestand.fotoTip')),
    kanAanwijzen ? h('button', { type: 'button', class: 'beoordeel-help', onclick: helpen }, h('span', { html: icon('kader') }), t('aanwijzen.tip')) : null) : null;
  const thread = h('div', { class: 'thread recipe-thread beoordeel' + (fotoPaneel ? ' met-foto' : '') }, kop,
    h('div', { class: 'beoordeel-raster' }, fotoPaneel, h('div', { class: 'beoordeel-recept' }, liveEditor.el)));
  $('#content').className = 'content';
  $('#content').replaceChildren(thread);
  $('#content').scrollTop = 0;
  placeComposer('none');
  setTop();
  document.title = `${recipe.title} · RecipAI`;
}

function openFoto(url) {
  const img = h('img', { src: url, class: 'foto-groot', alt: '' });
  openModal({ title: t('bestand.origineel'), body: h('div', { class: 'foto-kader' }, img), className: 'modal-foto' });
}

// Bestanden op het venster laten vallen (computer)
document.addEventListener('dragover', (e) => {
  if ([...(e.dataTransfer?.types || [])].includes('Files')) { e.preventDefault(); document.body.classList.add('bestand-erboven'); }
});
document.addEventListener('dragleave', (e) => { if (!e.relatedTarget) document.body.classList.remove('bestand-erboven'); });
document.addEventListener('drop', (e) => {
  document.body.classList.remove('bestand-erboven');
  const files = [...(e.dataTransfer?.files || [])];
  if (!files.length) return;
  e.preventDefault();
  if (state.view === 'diner') return; // in een diner zet je een bestand in een gang
  viewBestanden(files);
});

// ============================================================================ instellingen

function seg(options, value, onChange) {
  const el = h('div', { class: 'seg', role: 'radiogroup' });
  for (const [val, label] of options) {
    el.append(h('button', {
      type: 'button', role: 'radio', 'aria-checked': String(val === value), class: val === value ? 'on' : '',
      onclick: () => { el.querySelectorAll('button').forEach((b) => { b.classList.remove('on'); b.setAttribute('aria-checked', 'false'); }); const b = el.querySelector(`[data-v="${val}"]`); b.classList.add('on'); b.setAttribute('aria-checked', 'true'); onChange(val); },
      dataset: { v: val },
    }, label));
  }
  return el;
}

// ---------------------------------------------------------------------------- doorsturen vanuit je eigen browser
// Laat een site RecipAI niet binnen (ook niet via de browserhulp of het archief), dan stuurt je eigen browser de
// pagina door zoals hij hem al heeft geladen. Op de computer met de bladwijzer "→ RecipAI", op de iPhone met een
// opdracht "Naar RecipAI" in het deelmenu van Safari. RecipAI bezoekt de site dan zelf niet.

function isIOS() {
  return /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
}

// De bladwijzer: formulier naar /api/ontvang in een nieuw tabblad. Staat de receptsite geen formulieren naar buiten
// toe (CSP form-action), dan opent hij RecipAI en stuurt hij de pagina met een bericht.
function bookmarkletCode(origin) {
  const o = JSON.stringify(origin);
  // Alleen wat nodig is: zonder opmaak, plaatjes-als-code en scripts (behalve receptgegevens), dus klein genoeg.
  return 'javascript:(()=>{const o=' + o + ',c=document.documentElement.cloneNode(true);'
    + 'c.querySelectorAll("style,svg,iframe,video,canvas").forEach(e=>e.remove());'
    + 'c.querySelectorAll("script").forEach(s=>{if(!/json/i.test(s.type)&&!/ngredient|__next_f/.test(s.textContent))s.remove()});'
    + 'const d={type:"recipai-pagina",url:location.href,html:c.outerHTML};'
    + 'let k=0;const p=()=>{if(k++)return;const w=window.open(o+"/ontvang","_blank");if(!w)return;'
    + 'const t=setInterval(()=>{try{w.postMessage(d,o)}catch(e){}},400);'
    + 'addEventListener("message",e=>{if(e.origin===o&&e.data==="recipai-ok")clearInterval(t)});setTimeout(()=>clearInterval(t),20000)};'
    + 'document.addEventListener("securitypolicyviolation",e=>{if(/form-action/.test(e.violatedDirective))p()});'
    + 'const f=document.createElement("form");f.method="post";f.action=o+"/api/ontvang";f.target="_blank";f.acceptCharset="UTF-8";'
    + 'f.style.display="none";for(const n of["url","html"]){const a=document.createElement("textarea");a.name=n;a.value=d[n];f.append(a)}'
    + 'document.body.append(f);f.submit();f.remove()})()';
}

// Voor de actie "Voer JavaScript uit op webpagina" in de opdracht "Naar RecipAI" (iPhone).
const OPDRACHT_JS = 'var c=document.documentElement.cloneNode(true);\n'
  + 'c.querySelectorAll("style,svg,iframe,video,canvas").forEach(function(e){e.remove();});\n'
  + 'c.querySelectorAll("script").forEach(function(s){if(!/json/i.test(s.type)&&!/ngredient|__next_f/.test(s.textContent))s.remove();});\n'
  + 'completion(JSON.stringify({url:location.href,html:c.outerHTML}));';

function kopieerVeld(tekst, label) {
  const veld = h('code', { class: 'copy-code' }, tekst);
  const knop = h('button', { class: 'btn btn-outline btn-small', type: 'button' }, h('span', { html: icon('copy') }), label || t('forward.copy'));
  knop.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(tekst);
      toast(t('forward.copied'));
    } catch {
      const r = document.createRange();
      r.selectNodeContents(veld);
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(r);
    }
  });
  return h('div', { class: 'copy-block' }, veld, knop);
}

function doorsturenUitleg() {
  const stappen = (...items) => h('ol', { class: 'forward-steps' }, items.map((x) => h('li', null, x)));
  const ios = h('div', { class: 'forward-part' },
    h('p', { class: 'set-label' }, t('forward.iosTitle')),
    h('p', { class: 'muted small' }, t('forward.iosIntro')),
    stappen(
      t('forward.ios1'),
      t('forward.ios2'),
      h('div', null, t('forward.ios3'), kopieerVeld(OPDRACHT_JS)),
      h('div', null, t('forward.ios4'), kopieerVeld(`${location.origin}/api/ontvang`)),
      t('forward.ios5'),
    ),
    h('p', { class: 'muted small' }, t('forward.iosUse')));
  const desk = h('div', { class: 'forward-part' },
    h('p', { class: 'set-label' }, t('forward.deskTitle')),
    h('p', { class: 'muted small' }, t('settings.bookmarkletText')),
    h('a', { class: 'btn btn-outline bookmarklet', href: bookmarkletCode(location.origin), onclick: (e) => e.preventDefault(), draggable: 'true' },
      t('settings.bookmarkletBtn')),
    h('p', { class: 'muted small' }, t('forward.deskPhone')));
  return isIOS() ? [ios, desk] : [desk, ios];
}

function openDoorsturen(url) {
  const acties = [];
  if (url && /^https?:\/\//.test(url)) {
    acties.push(h('a', { class: 'btn btn-light', href: url, target: '_blank', rel: 'noopener noreferrer' },
      h('span', { html: icon('globe') }), t('forward.open')));
  }
  openModal({
    title: t('forward.title'),
    className: 'forward-modal',
    body: h('div', null, h('p', { class: 'muted' }, t('forward.intro')), ...doorsturenUitleg()),
    actions: acties.length ? acties : null,
  });
}

function openSettings() {
  const u = state.user;
  const persist = (f) => { if (state.user) api('PATCH', 'me', f).then((res) => { state.user = res.user; }).catch(() => {}); };
  const rows = [
    h('div', { class: 'set-row' }, h('span', null, t('settings.language')),
      seg([['nl', 'Nederlands'], ['en', 'English']], getLang(), (v) => { setLang(v); persist({ lang: v }); m.close(); rerender(); openSettings(); })),
    h('div', { class: 'set-row' }, h('span', null, t('settings.units')),
      seg([['metric', t('units.metric')], ['us', t('units.us')]], state.system, (v) => changeSystem(v))),
    state.status.translate ? h('div', { class: 'set-row' }, h('span', null, t('settings.autoTranslate')),
      seg([['1', t('settings.on')], ['0', t('settings.off')]], getAutoTranslate() ? '1' : '0', (v) => setAutoTranslate(v === '1'))) : null,
    state.status.translate ? h('p', { class: 'muted small set-note' }, `${t('settings.autoTranslateText')} ${t('settings.translateCredit')}`) : null,
    h('div', { class: 'set-row' }, h('span', null, t('settings.theme')),
      seg([['system', t('settings.theme.system')], ['dark', t('settings.theme.dark')], ['light', t('settings.theme.light')]], getTheme(), (v) => { setTheme(v); persist({ theme: v }); })),
  ];
  rows.push(h('div', { class: 'set-block' }, h('p', { class: 'set-label' }, t('forward.settingsTitle')),
    h('p', { class: 'muted small' }, t('forward.intro')),
    h('button', { class: 'btn btn-outline', type: 'button', onclick: () => openDoorsturen(null) },
      h('span', { html: icon(isIOS() ? 'share' : 'link') }), t('forward.settingsBtn'))));

  if (u) {
    rows.push(
      h('div', { class: 'set-row' }, h('span', null, `${t('dobbel.instelling')}: ${t('dobbel.instellingVraag').toLowerCase()}`),
        seg([['1', t('settings.on')], ['0', t('settings.off')]], u.dobbelsteen === false ? '0' : '1', (v) => persist({ dobbelsteen: v === '1' }))),
      h('p', { class: 'muted small set-note' }, t('dobbel.instellingTekst')));
    rows.push(h('div', { class: 'set-block' }, h('p', { class: 'set-label' }, t('huis.titel')),
      h('p', { class: 'muted small' }, t('huis.instellingTekst')),
      h('button', { class: 'btn btn-outline', type: 'button', onclick: () => { m.close(); navigate('/huishouden'); } },
        h('span', { html: icon('users') }), t('huis.beheren'))));
    const name = h('input', { class: 'input', type: 'text', value: u.name || '', maxlength: '60' });
    const saveName = h('button', { class: 'btn btn-outline', onclick: async () => {
      try { const res = await api('PATCH', 'me', { name: name.value }); state.user = res.user; renderAccount(); toast(t('toast.settings')); } catch (e) { toast(errorText(e.code)); }
    } }, t('settings.save'));
    const oldPw = h('input', { class: 'input', type: 'password', autocomplete: 'current-password', placeholder: t('settings.oldPassword') });
    const newPw = h('input', { class: 'input', type: 'password', autocomplete: 'new-password', placeholder: `${t('settings.newPassword')} (${t('auth.passwordHint').toLowerCase()})` });
    const pwBtn = h('button', { class: 'btn btn-outline', onclick: async () => {
      try { await api('POST', 'me/password', { old: oldPw.value, new: newPw.value }); oldPw.value = ''; newPw.value = ''; toast(t('toast.passwordChanged')); } catch (e) { toast(errorText(e.code)); }
    } }, t('settings.changePassword'));
    const delPw = h('input', { class: 'input', type: 'password', autocomplete: 'current-password', placeholder: t('auth.password') });
    const delBtn = h('button', { class: 'btn btn-danger', onclick: async () => {
      try { await api('DELETE', 'me', { password: delPw.value }); m.close(); state.user = null; state.library = { folders: [], recipes: [], diners: [], huishouden: null, uitnodigingen: [] }; renderSidebar(); navigate('/'); } catch (e) { toast(errorText(e.code)); }
    } }, t('settings.deleteAccount'));
    rows.push(
      h('div', { class: 'set-block' }, h('p', { class: 'set-label' }, t('settings.account'), h('span', { class: 'muted small' }, ' · ' + u.email)),
        h('div', { class: 'inline-form' }, name, saveName)),
      h('div', { class: 'set-block' }, h('p', { class: 'set-label' }, t('settings.changePassword')), h('div', { class: 'inline-form col' }, oldPw, newPw, pwBtn)),
      h('details', { class: 'set-block danger-zone' }, h('summary', null, t('settings.deleteAccount')),
        h('p', { class: 'muted small' }, t('settings.deleteText')), h('div', { class: 'inline-form' }, delPw, delBtn)));
  }
  const m = openModal({ title: t('settings.title'), body: h('div', { class: 'settings' }, rows.filter(Boolean)) });
}

// ============================================================================

window.addEventListener('keydown', (e) => {
  // Ctrl/Cmd+K: nieuwe link plakken
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    if (state.view !== 'home') navigate('/');
    composerInput.focus();
  }
});

init();
