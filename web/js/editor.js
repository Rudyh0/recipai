// Live bewerken: het recept ziet eruit zoals altijd, maar elke tekst is direct aan te passen.
// Enter maakt een nieuwe regel, Backspace op een lege regel haalt hem weg, plakken van meerdere regels
// geeft meerdere ingrediënten of stappen, en met het handvat sleep je regels naar een andere plek.
// Maten en temperaturen bewerk je zoals je ze ziet (metrisch of US): een regel die je niet aanraakt blijft
// precies zoals hij was.
import { h } from './dom.js';
import { icon } from './icons.js';
import { t } from './i18n.js';
import { formatIngredient, convertText } from './units.js';
import { duurVeld, totaleTijd } from './duur.js';

const PLAIN = (() => {
  const d = document.createElement('div');
  try { d.contentEditable = 'plaintext-only'; } catch { return 'true'; }
  return d.contentEditable === 'plaintext-only' ? 'plaintext-only' : 'true';
})();

function editable(tag, text, cls, ph, multiline = false) {
  const el = h(tag, { class: `ed-field ${cls || ''}`, contenteditable: PLAIN, spellcheck: 'true', 'data-ph': ph || '' });
  el.textContent = text || '';
  el.dataset.multiline = multiline ? '1' : '';
  return el;
}

// De tekst van een veld zoals hij getypt is. Niet innerText: die geeft de tekst zoals hij getoond wordt, dus met
// bijvoorbeeld HOOFDLETTERS als de opmaak een kopje in hoofdletters zet.
function textOf(el) {
  let uit = '';
  const loop = (n) => {
    for (const c of n.childNodes) {
      if (c.nodeType === Node.TEXT_NODE) uit += c.nodeValue;
      else if (c.nodeName === 'BR') uit += '\n';
      else if (c.nodeType === Node.ELEMENT_NODE) {
        const blok = /^(DIV|P|LI)$/.test(c.nodeName);
        if (blok && uit && !uit.endsWith('\n')) uit += '\n';
        loop(c);
        if (blok && !uit.endsWith('\n')) uit += '\n';
      }
    }
  };
  loop(el);
  return uit.replace(/ /g, ' ').replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
}

export class LiveEditor {
  constructor(recipe, opts = {}) {
    this.r = recipe;
    this.o = opts;
    this.el = this.build();
  }

  // Hoe een regel er nu uitziet (in de gekozen maten), zodat je bewerkt wat je ziet.
  // Na het uitlezen van een foto (zoalsGelezen): precies zoals het in het boek staat, om naast de foto te vergelijken.
  shownIng(line) {
    if (this.o.zoalsGelezen) return line;
    const f = formatIngredient(line, { system: this.o.system, lang: this.o.lang, factor: 1 });
    const q = [f.qty, f.unit].filter(Boolean).join(' ');
    return q ? `${q} ${f.rest}`.trim() : line;
  }

  shownStep(s) {
    if (this.o.zoalsGelezen) return s;
    return convertText(s, { system: this.o.system, lang: this.o.lang, factor: 1 });
  }

  changed() {
    this.dirty = true;
    this.o.onChange?.();
  }

  build() {
    const r = this.r;
    // Na het uitlezen van een foto: regels waar de OCR twijfelde, markeren tot je ze aanraakt.
    const twijfel = new Map((this.o.markeer || []).map((m) => [`${m.waar}:${m.groep}:${m.index}`, m.woorden || []]));
    this.twijfel = twijfel;
    this.title = editable('h1', r.title, 'recipe-title', t('editor.titlePh'));
    if (twijfel.has('titel:0:0')) this.markeer(this.title, twijfel.get('titel:0:0'));
    this.desc = editable('p', r.description, 'recipe-desc', t('live.descPh'), true);
    const num = (v, min, max) => h('input', { class: 'ed-num', type: 'number', inputmode: 'numeric', min, max, value: v ?? '' });
    this.serv = num(r.servings, '1', '500');
    this.prep = duurVeld(r.prep_min, { naam: t('editor.prep') });
    this.cook = duurVeld(r.cook_min, { naam: t('editor.cook') });
    const meta = h('div', { class: 'recipe-meta ed-meta' },
      h('label', null, h('span', { class: 'muted' }, t('editor.servings')), this.serv),
      h('label', null, h('span', { class: 'muted' }, t('editor.prep')), this.prep),
      h('label', null, h('span', { class: 'muted' }, t('editor.cook')), this.cook));
    // Labels voor het zoeken (keuken, soort, gang, dieet) in één regel; RecipAI deelt ze zelf in.
    this.labelsBegin = r.labels ? ['keuken', 'soort', 'gang', 'dieet'].flatMap((k) => r.labels[k] || []).join(', ') : '';
    this.labels = editable('p', this.labelsBegin, 'ed-labels', t('live.labelsPh'));
    const labelRij = h('div', { class: 'ed-labelrij' }, h('span', { class: 'muted' }, t('live.labels')), this.labels);

    this.ingWrap = h('div', { class: 'ing-groups' });
    (r.ingredient_groups?.length ? r.ingredient_groups : [{ name: '', items: [] }]).forEach((g, gi) => {
      this.ingWrap.append(this.group('ing', g.name, g.items.map((x, ii) => ({ orig: x, shown: this.shownIng(x), twijfel: twijfel.get(`ingr:${gi}:${ii}`) }))));
    });
    this.stepWrap = h('div', { class: 'step-groups' });
    (r.instruction_groups?.length ? r.instruction_groups : [{ name: '', steps: [] }]).forEach((g, gi) => {
      this.stepWrap.append(this.group('step', g.name, g.steps.map((x, si) => ({ orig: x, shown: this.shownStep(x), twijfel: twijfel.get(`stap:${gi}:${si}`) }))));
    });
    const addGroup = (kind, wrap) => h('button', { type: 'button', class: 'ed-add ed-add-group', onclick: () => {
      const g = this.group(kind, '', [{ orig: null, shown: '' }]);
      wrap.append(g);
      g.querySelector('.ed-groupname').focus();
      this.changed();
    } }, h('span', { html: icon('plus') }), t('live.addGroup'));

    this.notes = editable('div', r.notes, 'ed-notes', t('live.notesPh'), true);
    const body = h('div', { class: 'recipe-body' },
      h('section', { class: 'ingredients' }, h('h2', null, t('recipe.ingredients')), this.ingWrap, addGroup('ing', this.ingWrap)),
      h('section', { class: 'steps' }, h('h2', null, t('recipe.steps')), this.stepWrap, addGroup('step', this.stepWrap)));

    const art = h('article', { class: 'recipe live-edit' },
      h('header', { class: 'recipe-head' }, this.title, this.desc, meta, labelRij), body,
      h('section', { class: 'recipe-notes' }, h('h2', null, t('recipe.notes')), this.notes));
    art.addEventListener('input', () => this.changed());
    art.addEventListener('paste', (e) => this.onPaste(e));
    art.addEventListener('keydown', (e) => this.onKey(e));
    return art;
  }

  group(kind, name, rows) {
    const list = h(kind === 'ing' ? 'ul' : 'ol', { class: kind === 'ing' ? 'ing-list ed-list' : 'step-list ed-list' });
    for (const row of rows) list.append(this.row(kind, row));
    const head = h('div', { class: 'ed-grouphead' },
      editable('h3', name, 'ed-groupname', kind === 'ing' ? t('live.groupPhIng') : t('live.groupPhStep')),
      h('button', { type: 'button', class: 'ed-del', title: t('live.delGroup'), 'aria-label': t('live.delGroup'), html: icon('trash'),
        onclick: (e) => { e.currentTarget.closest('.ed-group').remove(); this.changed(); } }));
    const add = h('button', { type: 'button', class: 'ed-add', onclick: () => {
      const li = this.row(kind, { orig: null, shown: '' });
      list.append(li);
      li.querySelector('.ed-text').focus();
      this.changed();
    } }, h('span', { html: icon('plus') }), kind === 'ing' ? t('live.addIng') : t('live.addStep'));
    return h('div', { class: `${kind === 'ing' ? 'ing-group' : 'step-group'} ed-group`, 'data-kind': kind }, head, list, add);
  }

  markeer(el, woorden) {
    el.classList.add('onzeker');
    if (woorden?.length) el.title = t('bestand.twijfelWoorden', { woorden: woorden.join(', ') });
    el.addEventListener('input', () => { el.classList.remove('onzeker'); el.removeAttribute('title'); }, { once: true });
  }

  row(kind, { orig, shown, twijfel }) {
    const text = editable(kind === 'ing' ? 'span' : 'p', shown, 'ed-text', kind === 'ing' ? t('live.ingPh') : t('live.stepPh'), kind === 'step');
    const handle = h('span', { class: 'ed-handle', title: t('live.drag'), 'aria-hidden': 'true', html: icon('grip') });
    const del = h('button', { type: 'button', class: 'ed-del', title: t('live.delRow'), 'aria-label': t('live.delRow'), html: icon('close'),
      onclick: () => { const li = del.closest('li'); const prev = li.previousElementSibling; li.remove(); prev?.querySelector('.ed-text')?.focus(); this.changed(); } });
    const li = h('li', { class: `ed-row ${kind === 'ing' ? 'ing' : 'step'}` }, handle, text, del);
    if (twijfel) {
      li.classList.add('onzeker');
      li.title = twijfel.length ? t('bestand.twijfelWoorden', { woorden: twijfel.join(', ') }) : t('bestand.twijfel');
      text.addEventListener('input', () => { li.classList.remove('onzeker'); li.removeAttribute('title'); }, { once: true });
    }
    li._orig = orig;
    li._shown = shown;
    this.dragbaar(handle, li);
    return li;
  }

  // Slepen met muis of vinger aan het handvat, binnen hetzelfde onderdeel (ingrediënten of stappen).
  // De luisteraars zitten op window: als de regel in de DOM verhuist, raakt het handvat zijn "pointer capture" kwijt.
  dragbaar(handle, li) {
    handle.addEventListener('pointerdown', (e) => {
      if (e.button > 0) return;
      e.preventDefault();
      li.classList.add('dragging');
      const kind = li.closest('.ed-group').dataset.kind;
      let verplaatst = false;
      const move = (ev) => {
        ev.preventDefault();
        const onder = document.elementFromPoint(ev.clientX, ev.clientY)?.closest('.ed-row, .ed-list');
        if (!onder || onder === li || onder.closest('.ed-group')?.dataset.kind !== kind) return;
        if (onder.classList.contains('ed-list')) {
          if (!onder.querySelector('.ed-row')) { onder.append(li); verplaatst = true; }
          return;
        }
        const box = onder.getBoundingClientRect();
        const voor = ev.clientY < box.top + box.height / 2 ? onder : onder.nextElementSibling;
        if (voor === li || voor === li.nextElementSibling) return; // staat er al
        onder.parentNode.insertBefore(li, voor);
        verplaatst = true;
      };
      const stop = () => {
        li.classList.remove('dragging');
        window.removeEventListener('pointermove', move);
        window.removeEventListener('pointerup', stop);
        window.removeEventListener('pointercancel', stop);
        if (verplaatst) this.changed();
      };
      window.addEventListener('pointermove', move, { passive: false });
      window.addEventListener('pointerup', stop);
      window.addEventListener('pointercancel', stop);
    });
  }

  onKey(e) {
    const field = e.target.closest?.('.ed-field');
    if (!field) return;
    const li = field.closest('.ed-row');
    if (e.key === 'Enter' && !e.shiftKey) {
      if (field.dataset.multiline && !li) return; // in een beschrijving of tips mag een nieuwe alinea
      e.preventDefault();
      if (field.classList.contains('ed-groupname')) {
        field.closest('.ed-group').querySelector('.ed-text')?.focus();
        return;
      }
      if (li) {
        const kind = li.closest('.ed-group').dataset.kind;
        const nieuw = this.row(kind, { orig: null, shown: '' });
        li.after(nieuw);
        nieuw.querySelector('.ed-text').focus();
        this.changed();
      } else if (field === this.title) {
        this.desc.focus();
      }
      return;
    }
    if (e.key === 'Backspace' && li && !textOf(field)) {
      e.preventDefault();
      const prev = li.previousElementSibling?.querySelector('.ed-text');
      li.remove();
      if (prev) {
        prev.focus();
        const sel = window.getSelection();
        sel.selectAllChildren(prev);
        sel.collapseToEnd();
      }
      this.changed();
    }
  }

  // Plakken: altijd platte tekst; meerdere regels in een ingrediënt of stap worden meerdere regels.
  onPaste(e) {
    const field = e.target.closest?.('.ed-field');
    if (!field) return;
    e.preventDefault();
    const text = (e.clipboardData?.getData('text/plain') || '').replace(/\r/g, '');
    const li = field.closest('.ed-row');
    const lines = text.split('\n').map((x) => x.replace(/^\s*(?:[-•*·▢☐]|\d{1,2}[.)])\s*/, '').trim()).filter(Boolean);
    if (li && lines.length > 1) {
      const kind = li.closest('.ed-group').dataset.kind;
      document.execCommand('insertText', false, lines[0]);
      let after = li;
      for (const line of lines.slice(1)) {
        const nieuw = this.row(kind, { orig: null, shown: line });
        after.after(nieuw);
        after = nieuw;
      }
      after.querySelector('.ed-text').focus();
    } else {
      document.execCommand('insertText', false, field.dataset.multiline ? text : text.replace(/\s*\n\s*/g, ' '));
    }
    this.changed();
  }

  // Het bewerkte recept. Een regel die je niet hebt aangeraakt, blijft precies zoals hij was opgeslagen.
  recipe() {
    const regels = (li) => {
      const now = textOf(li.querySelector('.ed-text')).replace(/\s*\n\s*/g, ' ');
      if (!now) return null;
      return li._orig != null && now === (li._shown || '').trim() ? li._orig : now;
    };
    const groups = (wrap, key) => [...wrap.querySelectorAll(':scope > .ed-group')].map((g) => ({
      name: textOf(g.querySelector('.ed-groupname')).replace(/:$/, ''),
      [key]: [...g.querySelectorAll('.ed-row')].map(regels).filter(Boolean),
    })).filter((g) => g[key].length);
    const n = (el) => (el.value === '' ? null : Math.max(0, Math.round(Number(el.value))));
    const labelsNu = textOf(this.labels).replace(/\s+/g, ' ').trim();
    const prep = this.prep.minuten(), cook = this.cook.minuten();
    return {
      ...this.r,
      ...(labelsNu !== this.labelsBegin ? { labels_tekst: labelsNu } : {}),
      title: textOf(this.title).replace(/\s+/g, ' ') || this.r.title,
      description: textOf(this.desc),
      notes: textOf(this.notes),
      servings: n(this.serv) || null,
      prep_min: prep,
      cook_min: cook,
      total_min: totaleTijd(this.r, prep, cook),
      ingredient_groups: groups(this.ingWrap, 'items'),
      instruction_groups: groups(this.stepWrap, 'steps'),
    };
  }
}
