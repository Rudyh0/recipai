// RecipAI: de app.

import { h, api, ApiError, hostOf, safeUrl } from './dom.js';
import { icon, LOGO } from './icons.js';
import { t, errorText, getLang, setLang, applyI18n, getSystem, setSystem, getTheme, setTheme, applyTheme, getAutoTranslate, setAutoTranslate } from './i18n.js';
import { RecipeView, unitSwitch } from './render.js';
import { LiveEditor } from './editor.js';

const $ = (s, r = document) => r.querySelector(s);

const state = {
  user: null,
  status: { ai: false, registration: true },
  library: { folders: [], recipes: [] },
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
    registration: status.registration !== false };
  if (me.user) adoptUser(me.user);
  if (state.user) await loadLibrary();
  renderSidebar();
  route();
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
    if (e.status === 401) { state.user = null; state.library = { folders: [], recipes: [] }; }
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
  composer = h('form', { class: 'composer', onsubmit: (e) => { e.preventDefault(); submitComposer(); } },
    h('span', { class: 'composer-icon', html: icon('link') }), composerInput, composerSwitch, send);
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
    h('h1', { class: 'home-title' }, t('home.title')),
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

// ============================================================================ recept uitlezen

function userBubble(text) {
  return h('div', { class: 'bubble-row' }, h('div', { class: 'bubble' }, text));
}

function doImport(url, fresh = false) {
  return runImport(url, () => api('POST', 'import', { url, lang: getLang(), fresh }), url);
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
  buttons.append(h('button', { class: 'btn btn-light', onclick: openPaste }, h('span', { html: icon('paste') }), t('error.paste')));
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
    system: state.system, lang: getLang(), onSystem: (s) => changeSystem(s), extraTools: extra, verfijnen: !!cur.verfijnen,
    onShowOriginal: cur.original ? () => showRecipe({ ...cur, recipe: cur.original, original: null, noAuto: true }, true) : null,
  });
  const thread = h('div', { class: 'thread recipe-thread' });
  if (cur.url && !cur.id) thread.append(userBubble(cur.url));
  thread.append(recipeView.el);
  $('#content').className = 'content';
  $('#content').replaceChildren(thread);
  if (keepScroll) $('#content').scrollTop = scroll;
  else $('#content').scrollTop = 0;
  // Bij een opgeslagen recept geen invoerbalk onderin: rustiger bij het koken.
  placeComposer(cur.id ? 'none' : 'dock');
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
      { icon: 'print', label: t('recipe.print'), onclick: () => window.print() },
      safeUrl(cur.recipe.source_url) ? { icon: 'external', label: t('recipe.original'), onclick: () => window.open(cur.recipe.source_url, '_blank', 'noopener,noreferrer') } : null,
      saved ? { sep: true } : null,
      saved ? { icon: 'trash', label: t('recipe.delete'), danger: true, onclick: () => deleteRecipe(cur.id, cur.recipe.title) } : null,
    ];
    openMenu(more, items);
  });
  setTop(shareBtn, saveBtn, more);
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
  const status = h('span', { class: 'ed-status muted' }, t(cur.id ? 'live.hintSaved' : 'live.hintNew'));
  const cancel = h('button', { type: 'button', class: 'btn btn-ghost' }, t('editor.cancel'));
  const save = h('button', { type: 'button', class: 'btn btn-light' }, h('span', { html: icon('check') }), t(cur.id ? 'editor.save' : 'live.apply'));
  cancel.addEventListener('click', () => {
    if (liveEditor?.dirty && !window.confirm(t('live.discard'))) return;
    liveEditor = null;
    showRecipe({ ...cur, bewerken: false }, true);
  });
  save.addEventListener('click', async () => {
    const recipe = liveEditor.recipe();
    if (!recipe.ingredient_groups.length && !recipe.instruction_groups.length) { toast(t('live.empty')); return; }
    save.disabled = true;
    try {
      if (cur.id) {
        const d = await api('PATCH', `recipes/${cur.id}`, { recipe });
        liveEditor = null;
        showRecipe({ ...cur, recipe: d.recipe, bewerken: false, verfijnen: false }, true);
        await loadLibrary();
        renderSidebar();
        toast(t('live.saved'));
      } else {
        liveEditor = null;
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
    if (recipe && cur.id && state.user) {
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
    showRecipe({ recipe: d.recipe, id: d.id, folder_id: d.folder_id, share_token: d.share_token, bewerken });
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
    history.replaceState(null, '', `/recipe/${res.id}`);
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
    if (cur.id && state.user) {
      res = await api('POST', `recipes/${cur.id}/share`);
      cur.share_token = res.token;
      const lr = state.library.recipes.find((x) => x.id === cur.id);
      if (lr) lr.shared = 1;
    } else {
      res = await api('POST', 'share', { recipe: cur.recipe });
    }
    openShareModal(res.url, cur.id && state.user ? cur.id : null, cur.recipe.title);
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
  $('#sb-search').hidden = false;
  state.search = '';
  $('#sb-search-input').value = '';
  $('#sb-search-input').focus();
  renderLibrary();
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
    root.replaceChildren(h('div', { class: 'sb-section' },
      hits.length ? hits.map(recipeItem) : h('p', { class: 'sb-empty' }, t('nav.noResults'))));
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

  const loose = recipes.filter((r) => !r.folder_id);
  const recSec = h('div', { class: 'sb-section sb-loose' },
    h('div', { class: 'sb-head' }, h('span', null, t('nav.recipes'))),
    loose.length ? loose.map(recipeItem) : (recipes.length ? null : h('p', { class: 'sb-empty' }, t('nav.empty'))));
  dropTarget(recSec, null);
  root.replaceChildren(folderSec, recSec);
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
  state.library = { folders: [], recipes: [] };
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
  const prep = h('input', { class: 'input', type: 'number', min: '0', max: '10000', value: r.prep_min ?? '' });
  const cook = h('input', { class: 'input', type: 'number', min: '0', max: '10000', value: r.cook_min ?? '' });
  const ings = h('textarea', { class: 'input textarea mono', rows: '10', placeholder: t('editor.ingredientsPh') }, groupsToText(r.ingredient_groups, 'items'));
  const steps = h('textarea', { class: 'input textarea', rows: '10', placeholder: t('editor.stepsPh') }, groupsToText(r.instruction_groups, 'steps'));
  const notes = h('textarea', { class: 'input textarea', rows: '3' }, r.notes || '');
  const source = h('input', { class: 'input', type: 'url', value: r.source_url || '', placeholder: 'https://…' });
  const err = h('p', { class: 'form-error', hidden: true });

  const save = async (e) => {
    e?.preventDefault();
    err.hidden = true;
    const p = parseInt(prep.value, 10) || null;
    const c = parseInt(cook.value, 10) || null;
    const rec = {
      ...r,
      title: title.value.trim(),
      description: desc.value.trim(),
      image: image.value.trim(),
      servings: parseFloat(serv.value) || null,
      prep_min: p,
      cook_min: c,
      total_min: (p || c) ? (p || 0) + (c || 0) : (r.total_min || null),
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
    h('div', { class: 'field-row' }, field(t('editor.servings'), serv), field(t('editor.prep'), prep), field(t('editor.cook'), cook)),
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
  const bm = `javascript:location.href=${JSON.stringify(location.origin + '/import?url=')}+encodeURIComponent(location.href)`;
  rows.push(h('div', { class: 'set-block' }, h('p', { class: 'set-label' }, t('settings.bookmarklet')), h('p', { class: 'muted small' }, t('settings.bookmarkletText')),
    h('a', { class: 'btn btn-outline bookmarklet', href: bm, onclick: (e) => e.preventDefault(), draggable: 'true' }, t('settings.bookmarkletBtn'))));

  if (u) {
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
      try { await api('DELETE', 'me', { password: delPw.value }); m.close(); state.user = null; state.library = { folders: [], recipes: [] }; renderSidebar(); navigate('/'); } catch (e) { toast(errorText(e.code)); }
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
