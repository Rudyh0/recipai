// Huishouden: andere gebruikers uitnodigen (op e-mailadres of met een link die je deelt waar je wilt) en elkaars
// recepten zien. Een recept van een ander kun je bewerken; dat bewaart een kopie in je eigen recepten.

import { h } from './dom.js';
import { t, errorText, getLang } from './i18n.js';
import { icon } from './icons.js';

const OPEN_SLEUTEL = 'recipai.huishoudenOpen';

function leesOpen() {
  try { return localStorage.getItem(OPEN_SLEUTEL) === '1'; } catch { return false; }
}
function bewaarOpen(open) {
  try { localStorage.setItem(OPEN_SLEUTEL, open ? '1' : '0'); } catch { /* geen opslag: dan dicht bij de volgende keer */ }
}

const datum = (s) => new Date(s * 1000).toLocaleDateString(getLang() === 'en' ? 'en-GB' : 'nl-NL', { day: 'numeric', month: 'long' });

// ---------------------------------------------------------------------------- zijbalk

// "Recepten van je huishouden": uitklapbaar, onder je eigen recepten.
export function huishoudenSectie(ctx) {
  const hh = ctx.state.library?.huishouden;
  if (!hh || hh.leden.length < 2) return null;
  const recepten = hh.recepten || [];
  const open = leesOpen();
  const kop = h('button', {
    type: 'button', class: `sb-head sb-huis-kop${open ? ' open' : ''}`, 'aria-expanded': String(open),
    onclick: () => { bewaarOpen(!open); ctx.renderSidebar(); },
  }, h('span', { class: 'sb-huis-tekst' }, t('huis.recepten')), h('span', { class: 'sb-huis-pijl', html: icon('chevronRight') }));
  const sectie = h('div', { class: 'sb-section sb-huishouden' }, kop);
  if (open) {
    sectie.append(...(recepten.length ? recepten.map((r) => {
      const a = h('a', { href: `/recipe/${r.id}`, class: 'sb-recipe sb-huis-recept', 'data-link': '', dataset: { id: r.id } },
        h('span', { class: 'sb-label' }, r.title), h('span', { class: 'sb-van' }, r.van.naam));
      if (ctx.state.current?.id === r.id) a.classList.add('active');
      return a;
    }) : [h('p', { class: 'sb-empty small' }, t('huis.nogGeen'))]),
    h('a', { href: '/huishouden', class: 'sb-recipe sb-huis-beheer', 'data-link': '' }, h('span', { class: 'f-ic', html: icon('users') }),
      h('span', { class: 'sb-label' }, t('huis.beheren'))));
  }
  return sectie;
}

// Een uitnodiging die voor jou klaarstaat (bovenaan de zijbalk).
export function uitnodigingKaarten(ctx) {
  const lijst = ctx.state.library?.uitnodigingen || [];
  if (!lijst.length) return null;
  return h('div', { class: 'sb-section sb-uitnodigingen' }, lijst.map((u) => h('div', { class: 'huis-kaart' },
    h('p', { class: 'huis-kaart-tekst' }, h('span', { html: icon('users') }),
      h('span', null, t('huis.uitnodigingVan', { van: u.van, naam: u.huishouden }))),
    h('div', { class: 'huis-kaart-knoppen' },
      h('button', { type: 'button', class: 'btn btn-light small', onclick: () => accepteer(ctx, u) }, t('huis.meedoen')),
      h('button', { type: 'button', class: 'btn btn-ghost small', onclick: () => afslaan(ctx, u) }, t('huis.nee'))))));
}

async function accepteer(ctx, u, overstappen = false) {
  try {
    await ctx.api('POST', `uitnodigingen/${u.id}`, overstappen ? { overstappen: true } : {});
    await ctx.herlaad();
    ctx.toast(t('huis.welkom', { naam: u.huishouden }));
  } catch (e) {
    if (e.code === 'al_in_huishouden') {
      ctx.confirmDialog({
        title: t('huis.overstappenTitel'), text: t('huis.overstappenTekst', { naam: u.huishouden, huidig: ctx.state.library?.huishouden?.naam || '' }),
        confirm: t('huis.overstappen'), onConfirm: () => accepteer(ctx, u, true),
      });
    } else ctx.toast(errorText(e.code));
  }
}

async function afslaan(ctx, u) {
  try {
    await ctx.api('DELETE', `uitnodigingen/${u.id}`);
    await ctx.herlaad();
  } catch (e) { ctx.toast(errorText(e.code)); }
}

// ---------------------------------------------------------------------------- een link delen

async function deel(ctx, url, naam) {
  const tekst = t('huis.deelTekst', { naam });
  if (navigator.share) {
    try { await navigator.share({ title: 'RecipAI', text: tekst, url }); return; } catch (e) { if (e?.name === 'AbortError') return; }
  }
  await kopieer(ctx, url);
}

async function kopieer(ctx, tekst) {
  try {
    await navigator.clipboard.writeText(tekst);
    ctx.toast(t('huis.gekopieerd'));
  } catch {
    window.prompt(t('huis.kopieerZelf'), tekst); // eslint-disable-line no-alert
  }
}

// ---------------------------------------------------------------------------- de pagina /huishouden

export function huishoudenPagina(ctx) {
  const el = h('div', { class: 'thread huis-pagina' });
  let laatsteLink = null; // de link die je net maakte (met https://...)

  const teken = () => {
    const { huishouden: hh, uitnodigingen } = ctx.state.huis || {};
    const delen = [h('h1', { class: 'page-title' }, t('huis.titel'))];
    if (uitnodigingen?.length) {
      delen.push(h('section', { class: 'huis-blok' }, h('h2', null, t('huis.voorJou')),
        uitnodigingen.map((u) => h('div', { class: 'huis-uitnodiging' },
          h('span', null, t('huis.uitnodigingVan', { van: u.van, naam: u.huishouden })),
          h('span', { class: 'huis-knoppen' },
            h('button', { type: 'button', class: 'btn btn-light small', onclick: async () => { await accepteer(ctx, u); await vernieuw(); } }, t('huis.meedoen')),
            h('button', { type: 'button', class: 'btn btn-ghost small', onclick: async () => { await afslaan(ctx, u); await vernieuw(); } }, t('huis.nee')))))));
    }
    if (!hh) {
      delen.push(h('p', { class: 'huis-intro' }, t('huis.intro')));
    } else {
      // Naam (de eigenaar kan hem veranderen) en de leden
      const naam = h('input', { class: 'input huis-naam', value: hh.naam, maxlength: '60', 'aria-label': t('huis.naam'), disabled: !hh.ik_eigenaar });
      const bewaarNaam = async () => {
        if (!naam.value.trim() || naam.value.trim() === hh.naam) { naam.value = hh.naam; return; }
        try { ctx.state.huis = await ctx.api('PATCH', 'huishouden', { naam: naam.value }); await ctx.herlaad(); teken(); ctx.toast(t('huis.naamBewaard')); } catch (e) { ctx.toast(errorText(e.code)); }
      };
      naam.addEventListener('change', bewaarNaam);
      naam.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); naam.blur(); } });
      delen.push(h('section', { class: 'huis-blok' },
        h('label', { class: 'huis-label' }, t('huis.naam')), naam,
        h('h2', null, t('huis.leden')),
        h('ul', { class: 'huis-leden' }, hh.leden.map((l) => h('li', { class: 'huis-lid' },
          h('span', { class: 'avatar small' }, l.naam.charAt(0).toUpperCase()),
          h('span', { class: 'huis-lid-naam' },
            h('span', null, h('span', { class: 'huis-lid-noem' }, l.naam), l.ik ? h('span', { class: 'muted' }, ` (${t('huis.jij')})`) : null),
            h('span', { class: 'muted small huis-lid-mail' }, l.email)),
          l.eigenaar ? h('span', { class: 'huis-rol' }, t('huis.eigenaar')) : null,
          hh.ik_eigenaar && !l.ik ? h('button', { type: 'button', class: 'btn btn-ghost small', onclick: () => ctx.confirmDialog({
            title: t('huis.verwijderTitel', { naam: l.naam }), text: t('huis.verwijderTekst', { naam: l.naam }), confirm: t('huis.verwijder'), danger: true,
            onConfirm: async () => { try { ctx.state.huis = await ctx.api('DELETE', `huishouden/leden/${l.id}`); await ctx.herlaad(); teken(); } catch (e) { ctx.toast(errorText(e.code)); } },
          }) }, t('huis.verwijder')) : null)))));
    }

    // Uitnodigen: op e-mailadres, of met een link
    const email = h('input', { class: 'input', type: 'email', placeholder: t('huis.emailPh'), autocomplete: 'off', 'aria-label': t('huis.emailPh') });
    const melding = h('p', { class: 'muted small huis-melding', 'aria-live': 'polite' });
    const nodigUit = h('button', { type: 'submit', class: 'btn btn-light' }, t('huis.uitnodigen'));
    const form = h('form', { class: 'inline-form huis-form', onsubmit: async (e) => {
      e.preventDefault();
      if (!email.value.trim()) { email.focus(); return; }
      nodigUit.disabled = true;
      melding.replaceChildren();
      try {
        ctx.state.huis = await ctx.api('POST', 'huishouden/uitnodigingen', { email: email.value.trim() });
        const adres = email.value.trim();
        await ctx.herlaad();
        teken();
        ctx.toast(t('huis.uitgenodigd', { email: adres }));
      } catch (err) {
        nodigUit.disabled = false;
        if (err.code === 'geen_account') {
          // Nog geen account: stuur een link (daarmee maakt diegene eerst een account en doet dan mee)
          melding.replaceChildren(t('huis.geenAccount'), ' ',
            h('button', { type: 'button', class: 'link-btn', onclick: () => maakLink({ mailNaar: email.value.trim() }) }, t('huis.mailLink')));
        } else melding.textContent = errorText(err.code);
      }
    } }, email, nodigUit);

    const link = hh?.link ? (laatsteLink || `${location.origin}/huishouden/doe-mee/${hh.link.token}`) : null;
    const linkBlok = link
      ? h('div', { class: 'huis-link' },
        h('input', { class: 'input huis-link-veld', value: link, readonly: true, 'aria-label': t('huis.link'), onfocus: (e) => e.target.select() }),
        h('div', { class: 'huis-knoppen' },
          h('button', { type: 'button', class: 'btn btn-light', onclick: () => deel(ctx, link, hh.naam) },
            h('span', { html: icon('share') }), t('huis.deel')),
          h('button', { type: 'button', class: 'btn btn-outline', onclick: () => kopieer(ctx, link) },
            h('span', { html: icon('copy') }), t('huis.kopieer')),
          h('button', { type: 'button', class: 'btn btn-ghost', onclick: async () => {
            try { ctx.state.huis = await ctx.api('DELETE', 'huishouden/link'); laatsteLink = null; teken(); ctx.toast(t('huis.linkIngetrokken')); } catch (e) { ctx.toast(errorText(e.code)); }
          } }, t('huis.intrekken'))),
        h('p', { class: 'muted small' }, t('huis.linkGeldig', { datum: datum(hh.link.verloopt) })))
      : h('button', { type: 'button', class: 'btn btn-outline', onclick: () => maakLink() }, h('span', { html: icon('link') }), t('huis.maakLink'));

    delen.push(h('section', { class: 'huis-blok' }, h('h2', null, t('huis.iemandUitnodigen')),
      h('p', { class: 'muted small' }, t('huis.uitlegEmail')), form, melding,
      h('p', { class: 'muted small huis-of' }, t('huis.uitlegLink')), linkBlok));

    if (hh?.uitnodigingen?.length) {
      delen.push(h('section', { class: 'huis-blok' }, h('h2', null, t('huis.open')),
        h('ul', { class: 'huis-leden' }, hh.uitnodigingen.map((u) => h('li', { class: 'huis-lid' },
          h('span', { class: 'huis-lid-naam' }, u.email, h('span', { class: 'muted small huis-lid-mail' }, t('huis.verstuurd', { datum: datum(u.created) }))),
          h('button', { type: 'button', class: 'btn btn-ghost small', onclick: async () => {
            try { ctx.state.huis = await ctx.api('DELETE', `huishouden/uitnodigingen/${u.id}`); teken(); } catch (e) { ctx.toast(errorText(e.code)); }
          } }, t('huis.intrekken')))))));
    }
    if (hh) {
      delen.push(h('section', { class: 'huis-blok' }, h('button', { type: 'button', class: 'btn btn-outline danger-text', onclick: () => ctx.confirmDialog({
        title: t('huis.verlatenTitel'), text: t('huis.verlatenTekst'), confirm: t('huis.verlaten'), danger: true,
        onConfirm: async () => { try { ctx.state.huis = await ctx.api('DELETE', 'huishouden/leden/ik'); laatsteLink = null; await ctx.herlaad(); teken(); } catch (e) { ctx.toast(errorText(e.code)); } },
      }) }, t('huis.verlaten'))));
    }
    el.replaceChildren(...delen);
  };

  async function maakLink({ mailNaar } = {}) {
    try {
      const res = await ctx.api('POST', 'huishouden/link');
      ctx.state.huis = res;
      laatsteLink = res.url;
      await ctx.herlaad();
      teken();
      if (mailNaar) {
        const onderwerp = t('huis.mailOnderwerp');
        const tekst = `${t('huis.deelTekst', { naam: res.huishouden.naam })}\n\n${res.url}`;
        window.location.href = `mailto:${encodeURIComponent(mailNaar)}?subject=${encodeURIComponent(onderwerp)}&body=${encodeURIComponent(tekst)}`;
      }
    } catch (e) { ctx.toast(errorText(e.code)); }
  }

  async function vernieuw() {
    try { ctx.state.huis = await ctx.api('GET', 'huishouden'); } catch (e) { ctx.toast(errorText(e.code)); }
    teken();
  }

  el.append(h('div', { class: 'shimmer' }, '…'));
  vernieuw();
  return el;
}

// ---------------------------------------------------------------------------- de pagina achter een uitnodigingslink

export function doeMeePagina(ctx, token) {
  const el = h('div', { class: 'thread huis-pagina huis-doe-mee' }, h('div', { class: 'shimmer' }, '…'));
  const toon = async () => {
    let info;
    try {
      info = await ctx.api('GET', `huishouden/doe-mee/${encodeURIComponent(token)}`);
    } catch (e) {
      el.replaceChildren(h('h1', { class: 'page-title' }, t('huis.titel')), h('p', null, errorText(e.code)),
        h('a', { class: 'btn btn-light', href: '/', 'data-link': '' }, t('huis.naarHuis')));
      return;
    }
    const kop = [h('div', { class: 'huis-doe-mee-ic', html: icon('users') }), h('h1', { class: 'page-title' }, t('huis.uitgenodigd2', { naam: info.naam })),
      h('p', { class: 'huis-intro' }, t('huis.doeMeeTekst', { van: info.van, n: info.leden }))];
    if (info.al_lid) {
      el.replaceChildren(...kop, h('p', null, t('huis.alLid')), h('a', { class: 'btn btn-light', href: '/', 'data-link': '' }, t('huis.naarHuis')));
      return;
    }
    if (!ctx.state.user) {
      el.replaceChildren(...kop, h('p', null, t('huis.eerstAccount')),
        h('div', { class: 'huis-knoppen' },
          ctx.state.status.registration ? h('button', { type: 'button', class: 'btn btn-light', onclick: () => ctx.openAuth('signup', { onSuccess: ctx.opnieuw }) }, t('auth.signup')) : null,
          h('button', { type: 'button', class: 'btn btn-outline', onclick: () => ctx.openAuth('login', { onSuccess: ctx.opnieuw }) }, t('auth.login'))));
      return;
    }
    const meedoen = async (overstappen) => {
      try {
        await ctx.api('POST', `huishouden/doe-mee/${encodeURIComponent(token)}`, overstappen ? { overstappen: true } : {});
        await ctx.herlaad();
        ctx.toast(t('huis.welkom', { naam: info.naam }));
        ctx.navigate('/huishouden', true);
      } catch (e) { ctx.toast(errorText(e.code)); }
    };
    const knoppen = h('div', { class: 'huis-knoppen' },
      h('button', { type: 'button', class: 'btn btn-light', onclick: () => meedoen(info.ander_huishouden) },
        info.ander_huishouden ? t('huis.overstappen') : t('huis.meedoen')),
      h('a', { class: 'btn btn-ghost', href: '/', 'data-link': '' }, t('huis.neeBedankt')));
    el.replaceChildren(...kop, info.ander_huishouden ? h('p', { class: 'huis-let-op' }, t('huis.anderHuishouden')) : null, knoppen);
  };
  toon();
  return el;
}
