// Een recept netjes tonen (gebruikt door de app en door de deelpagina).

import { h, hostOf, safeUrl } from './dom.js';
import { icon } from './icons.js';
import { t, langName } from './i18n.js';
import { labelNaam } from './zoeken.js';
import { formatIngredient, convertText, detectSystem } from './units.js';

export function fmtMinutes(m) {
  if (!m) return '';
  if (m < 60) return t('recipe.min', { n: m });
  const hh = Math.floor(m / 60), mm = m % 60;
  return mm ? t('recipe.hours', { h: hh, m: mm }) : t('recipe.hoursOnly', { h: hh });
}

// De schuifschakelaar Metrisch | US
export function unitSwitch(system, onChange, extraClass = '') {
  const el = h('div', { class: `unit-switch ${extraClass}`, role: 'radiogroup', 'aria-label': t('units.label'), dataset: { sys: system } },
    h('span', { class: 'thumb', 'aria-hidden': 'true' }));
  const mk = (sys, label, short, long) => h('button', {
    type: 'button', role: 'radio', 'aria-checked': String(system === sys), title: long, 'aria-label': long, dataset: { val: sys },
    onclick: () => set(sys, true),
  }, h('span', { class: 'u-long' }, label), h('span', { class: 'u-short' }, short));
  const bm = mk('metric', t('units.metric'), 'EU', t('units.metric.long'));
  const bu = mk('us', t('units.us'), 'US', t('units.us.long'));
  el.append(bm, bu);
  function set(sys, fire) {
    el.dataset.sys = sys;
    bm.setAttribute('aria-checked', String(sys === 'metric'));
    bu.setAttribute('aria-checked', String(sys === 'us'));
    if (fire && onChange) onChange(sys);
  }
  el.setSystem = (s) => set(s, false);
  // Met de pijltjestoetsen wisselen
  el.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      const next = el.dataset.sys === 'metric' ? 'us' : 'metric';
      set(next, true);
      (next === 'us' ? bu : bm).focus();
    }
  });
  return el;
}

let wakeLock = null;
async function toggleWake(btn) {
  try {
    if (wakeLock) {
      await wakeLock.release();
      wakeLock = null;
    } else {
      wakeLock = await navigator.wakeLock.request('screen');
      wakeLock.addEventListener('release', () => { if (btn.isConnected && !document.hidden) { wakeLock = null; btn.classList.remove('on'); } });
    }
  } catch { wakeLock = null; }
  btn.classList.toggle('on', !!wakeLock);
  btn.setAttribute('aria-pressed', String(!!wakeLock));
  btn.title = wakeLock ? t('recipe.wakeOn') : t('recipe.wake');
}
document.addEventListener('visibilitychange', async () => {
  // Het scherm-aan-slot vervalt als je even een andere app opent; daarna weer aanzetten.
  const btn = document.querySelector('.tool-wake.on');
  if (btn && !document.hidden && !wakeLock) {
    try { wakeLock = await navigator.wakeLock.request('screen'); } catch { /* niet erg */ }
  }
});

export class RecipeView {
  constructor(recipe, opts = {}) {
    this.r = recipe;
    this.o = opts;
    this.system = opts.system || 'metric';
    this.lang = opts.lang || 'nl';
    this.base = recipe.servings || null;
    // Vanuit een diner: meteen voor het aantal personen van het diner.
    this.servings = (this.base && opts.servings) ? opts.servings : (this.base || 1);
    this.checkedIng = new Set();
    this.checkedStep = new Set();
    this.el = this.build();
    this.update();
  }

  factor() { return this.base ? this.servings / this.base : this.servings; }

  setSystem(s) {
    this.system = s;
    this.switchEl.setSystem(s);
    this.update();
  }

  build() {
    const r = this.r;
    const src = safeUrl(r.source_url);
    const head = h('header', { class: 'recipe-head' });
    if (src) {
      head.append(h('a', { class: 'source-chip', href: src, target: '_blank', rel: 'noopener noreferrer' },
        h('span', { html: icon('link') }), r.source_name || hostOf(src), h('span', { class: 'ext', html: icon('external') })));
    } else if (r.method === 'manual' || !src) {
      // Zonder bron: bij je eigen recept "Eigen recept", bij dat van een ander (huishouden, dobbelsteen) "Huisrecept"
      head.append(h('span', { class: 'source-chip plain' }, h('span', { html: icon('pencilBook') }), t(this.o.vanAnder ? 'recipe.huisrecept' : 'recipe.ownRecipe')));
    }
    head.append(h('h1', { class: 'recipe-title' }, r.title));
    if (r.translated_from && r.translated_from !== r.lang) {
      const note = h('div', { class: 'translated-note' }, h('span', { html: icon('translate') }), t('recipe.translatedFrom', { lang: langName(r.translated_from) }));
      if (this.o.onShowOriginal) {
        note.append(' · ', h('button', { type: 'button', class: 'link-btn', onclick: () => this.o.onShowOriginal() }, t('recipe.showOriginal')));
      }
      if (this.o.verfijnen) {
        note.append(' · ', h('span', { class: 'refining', title: t('recipe.refiningHint') }, t('recipe.refining')));
      }
      head.append(note);
    }
    if (r.description) head.append(h('p', { class: 'recipe-desc' }, r.description));
    // Labels (voor het zoeken in je receptenboek): keuken, soort, gang en dieet
    const labels = r.labels ? ['keuken', 'soort', 'gang', 'dieet'].flatMap((k) => r.labels[k] || []) : [];
    if (labels.length) head.append(h('p', { class: 'recipe-labels no-print' }, labels.slice(0, 8).map((x) => h('span', { class: 'label-chip' }, labelNaam(x)))));

    const meta = h('div', { class: 'recipe-meta' });
    const times = [];
    if (r.total_min) times.push([t('recipe.total'), r.total_min]);
    if (r.prep_min) times.push([t('recipe.prep'), r.prep_min]);
    if (r.cook_min) times.push([t('recipe.cook'), r.cook_min]);
    if (times.length) {
      meta.append(h('span', { class: 'meta-item' }, h('span', { html: icon('clock') }),
        h('span', { class: 'meta-times' }, times.map(([label, m]) => h('span', { class: 'meta-time' }, h('span', { class: 'muted' }, label + ' '), fmtMinutes(m))))));
    }
    if (r.author) meta.append(h('span', { class: 'meta-item' }, h('span', { html: icon('user') }), t('recipe.by', { name: r.author })));
    if (meta.children.length) head.append(meta);

    const img = safeUrl(r.image);
    const hero = img ? h('figure', { class: 'recipe-hero' },
      h('img', { src: img, alt: '', referrerpolicy: 'no-referrer', loading: 'lazy', onerror: (e) => e.target.closest('figure').remove() })) : null;

    // Gereedschap: porties, maten, scherm aan, extra knoppen van de app
    this.servText = h('span', { class: 'serv-text' });
    const minus = h('button', { type: 'button', class: 'step-btn', 'aria-label': '-', html: icon('minus'), onclick: () => this.changeServings(-1) });
    const plus = h('button', { type: 'button', class: 'step-btn', 'aria-label': '+', html: icon('plus'), onclick: () => this.changeServings(1) });
    const stepper = h('div', { class: 'stepper' }, minus, h('span', { html: icon('users') }), this.servText, plus);
    this.switchEl = unitSwitch(this.system, (s) => { this.system = s; this.update(); this.o.onSystem?.(s); }, 'small');
    const tools = h('div', { class: 'recipe-tools no-print' }, stepper, this.switchEl);
    if ('wakeLock' in navigator) {
      const wb = h('button', { type: 'button', class: 'tool-btn tool-wake', 'aria-pressed': 'false', title: t('recipe.wake') },
        h('span', { html: icon('screen') }), h('span', { class: 'label' }, t('recipe.wake')));
      wb.addEventListener('click', () => toggleWake(wb));
      tools.append(wb);
    }
    for (const x of this.o.extraTools || []) tools.append(x);

    this.note = h('div', { class: 'converted-note no-print', hidden: true });
    const notes = [];
    if (r.method === 'ai') notes.push(h('div', { class: 'ai-note' }, h('span', { html: icon('sparkle') }), t('recipe.viaAi')));
    const archief = /^archief:(\d{4})-(\d{2})-(\d{2})$/.exec(r.via || '');
    if (archief) {
      const datum = new Date(Date.UTC(+archief[1], +archief[2] - 1, +archief[3]));
      const tekst = datum.toLocaleDateString(this.o.lang === 'en' ? 'en-GB' : 'nl-NL', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
      notes.push(h('div', { class: 'ai-note' }, h('span', { html: icon('clock') }), t('recipe.viaArchive', { date: tekst })));
    }

    this.ingList = h('div', { class: 'ing-groups' });
    this.stepList = h('div', { class: 'step-groups' });
    const body = h('div', { class: 'recipe-body' },
      h('section', { class: 'ingredients' }, h('h2', null, t('recipe.ingredients')), this.ingList),
      h('section', { class: 'steps' }, h('h2', null, t('recipe.steps')), this.stepList));

    const parts = [head, hero, tools, this.note, ...notes, body];
    if (r.notes) parts.push(h('section', { class: 'recipe-notes' }, h('h2', null, t('recipe.notes')), ...r.notes.split('\n').map((p) => h('p', null, p))));
    if (src) {
      parts.push(h('footer', { class: 'recipe-foot' }, h('a', { href: src, target: '_blank', rel: 'noopener noreferrer' },
        t('recipe.source', { site: r.source_name || hostOf(src) }), h('span', { html: icon('external') }))));
    }
    return h('article', { class: 'recipe' }, ...parts);
  }

  changeServings(d) {
    if (this.base) {
      const step = this.base >= 12 ? 2 : 1;
      this.servings = Math.max(1, Math.round(this.servings + d * step));
    } else {
      const steps = [0.5, 1, 1.5, 2, 3, 4];
      const i = steps.indexOf(this.servings);
      this.servings = steps[Math.min(steps.length - 1, Math.max(0, (i < 0 ? 1 : i) + d))];
    }
    this.update();
  }

  update() {
    const o = { system: this.system, lang: this.lang, factor: this.factor() };
    if (this.base) this.servText.textContent = this.servings === 1 ? t('recipe.servings1') : t('recipe.servings', { n: String(this.servings).replace('.', this.lang === 'nl' ? ',' : '.') });
    else this.servText.textContent = t('recipe.times', { n: String(this.servings).replace('.', this.lang === 'nl' ? ',' : '.') });

    let converted = false;
    const ingFrag = [];
    let idx = 0;
    for (const g of this.r.ingredient_groups || []) {
      const ul = h('ul', { class: 'ing-list' });
      for (const line of g.items) {
        const i = idx++;
        const f = formatIngredient(line, o);
        if (f.converted) converted = true;
        const li = h('li', {
          class: 'ing' + (this.checkedIng.has(i) ? ' done' : ''), tabindex: '0', role: 'checkbox',
          'aria-checked': String(this.checkedIng.has(i)), title: f.converted ? f.original : null,
        },
        h('span', { class: 'box', html: icon('check') }),
        h('span', { class: 'ing-text' }, f.qty || f.unit ? h('strong', { class: 'qty' }, [f.qty, f.unit].filter(Boolean).join(' ')) : null, f.qty || f.unit ? ' ' : '', f.rest));
        const toggle = () => {
          if (this.checkedIng.has(i)) this.checkedIng.delete(i); else this.checkedIng.add(i);
          li.classList.toggle('done', this.checkedIng.has(i));
          li.setAttribute('aria-checked', String(this.checkedIng.has(i)));
        };
        li.addEventListener('click', toggle);
        li.addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); toggle(); } });
        ul.append(li);
      }
      ingFrag.push(h('div', { class: 'ing-group' }, g.name ? h('h3', null, g.name) : null, ul));
    }
    this.ingList.replaceChildren(...ingFrag);

    const stepFrag = [];
    let n = 0;
    for (const g of this.r.instruction_groups || []) {
      const ol = h('ol', { class: 'step-list' });
      for (const s of g.steps) {
        const i = n++;
        const text = convertText(s, o);
        if (text !== s) converted = true;
        const li = h('li', { class: 'step' + (this.checkedStep.has(i) ? ' done' : ''), tabindex: '0', title: t('recipe.stepDone') },
          h('span', { class: 'num' }, String(i + 1)), h('p', null, text));
        const toggle = () => {
          if (this.checkedStep.has(i)) this.checkedStep.delete(i); else this.checkedStep.add(i);
          li.classList.toggle('done', this.checkedStep.has(i));
        };
        li.addEventListener('click', toggle);
        li.addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); toggle(); } });
        ol.append(li);
      }
      stepFrag.push(h('div', { class: 'step-group' }, g.name ? h('h3', null, g.name) : null, ol));
    }
    this.stepList.replaceChildren(...stepFrag);

    const all = (this.r.ingredient_groups || []).flatMap((g) => g.items);
    const orig = detectSystem(all);
    if (converted && orig && orig !== this.system) {
      this.note.hidden = false;
      this.note.replaceChildren(h('span', { html: icon('sparkle') }),
        t('recipe.converted', { system: this.system === 'us' ? t('units.us.long') : t('units.metric.long') }));
    } else {
      this.note.hidden = true;
    }
  }
}
