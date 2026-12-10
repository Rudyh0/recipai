// Nieuwe versie van RecipAI op de server? Een app op je beginscherm blijft soms uren open en laadt die dan niet
// vanzelf: je ziet oude teksten en mist verbeteringen. De server zet bij elke update /versie.json neer. Verandert die,
// dan ververst de app zich (alleen als je niets onaf hebt); anders verschijnt er een knop om te verversen.

let begin = null; // de versie waarmee deze pagina begon
let gemeld = false;

async function lees() {
  try {
    const r = await fetch('/versie.json', { cache: 'no-store', credentials: 'same-origin' });
    if (!r.ok) return null;
    const d = await r.json();
    return typeof d.versie === 'string' && d.versie ? d.versie : null;
  } catch {
    return null; // geen versie (bijv. de ontwikkelserver): niets doen
  }
}

// veilig(): mag de app nu verversen zonder dat je iets kwijtraakt? meld(): laat de knop om te verversen zien.
export function bewaakVersie({ veilig, meld, elke = 20 * 60 * 1000 }) {
  const kijk = async () => {
    const nu = await lees();
    if (!nu) return;
    if (!begin) { begin = nu; return; }
    if (nu === begin || gemeld) return;
    if (veilig()) location.reload();
    else { gemeld = true; meld(); }
  };
  kijk();
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') kijk(); });
  setInterval(kijk, elke);
  return kijk;
}
