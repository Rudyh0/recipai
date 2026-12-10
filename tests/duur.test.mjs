// node --test tests/duur.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { leesVakje, totaal, splits, totaleTijd, MAX_MIN } from '../web/js/duur.js';

test('een vakje lezen: uren, minuten, breuken en klok', () => {
  assert.equal(leesVakje('', 60), null);
  assert.equal(leesVakje('   ', 1), null);
  assert.equal(leesVakje('2', 60), 120);
  assert.equal(leesVakje('1,5', 60), 90);
  assert.equal(leesVakje('1.5', 60), 90);
  assert.equal(leesVakje('1½', 60), 90);
  assert.equal(leesVakje('1 ½', 60), 90);
  assert.equal(leesVakje('½', 60), 30);
  assert.equal(leesVakje('¾', 60), 45);
  assert.equal(leesVakje('1:30', 60), 90);
  assert.equal(leesVakje('1u30', 60), 90);
  assert.equal(leesVakje('1 uur 30 min', 60), 90);
  assert.equal(leesVakje('2h 15m', 60), 135);
  assert.equal(leesVakje('1:30', 1), 90); // ook in het minutenvakje: uren en minuten
  assert.equal(leesVakje('90 min', 60), 90); // zegt zelf wat het is
  assert.equal(leesVakje('2 uur', 1), 120);
  assert.equal(leesVakje('3 hours', 1), 180);
  assert.equal(leesVakje('45', 1), 45);
  assert.equal(leesVakje('7,5', 1), 8);
  assert.ok(Number.isNaN(leesVakje('abc', 60)));
  assert.ok(Number.isNaN(leesVakje('-5', 1)));
  assert.ok(Number.isNaN(leesVakje('1,5,3', 60)));
});

test('de twee vakjes samen en weer terug', () => {
  assert.equal(totaal('', ''), null);
  assert.equal(totaal('0', '0'), null);
  assert.equal(totaal('1', '30'), 90);
  assert.equal(totaal('', '90'), 90);
  assert.equal(totaal('2', '75'), 195);
  assert.equal(totaal('8', ''), 480);
  assert.equal(totaal('abc', '20'), 20); // onleesbaar telt niet mee (het veld wordt rood)
  assert.equal(totaal('400', ''), MAX_MIN); // meer dan twee weken kan de server niet bewaren
  assert.deepEqual(splits(90), ['1', '30']);
  assert.deepEqual(splits(120), ['2', '']);
  assert.deepEqual(splits(45), ['', '45']);
  assert.deepEqual(splits(480), ['8', '']);
  assert.deepEqual(splits(null), ['', '']);
  assert.deepEqual(splits(0), ['', '']);
  for (const m of [1, 59, 60, 61, 135, 1439, 1440, MAX_MIN]) assert.equal(totaal(...splits(m)), m);
});

test('de totale tijd na het bewerken', () => {
  const r = { prep_min: 15, cook_min: 30, total_min: 75 }; // met een half uur rijzen erbij
  assert.equal(totaleTijd(r, 15, 30), 75); // niets aan de tijden veranderd: de totale tijd blijft
  assert.equal(totaleTijd(r, 15, 120), 135); // wel veranderd: de som
  assert.equal(totaleTijd(r, null, null), 75); // leeggemaakt: dan maar de oude
  assert.equal(totaleTijd({ total_min: 150 }, null, null), 150);
  assert.equal(totaleTijd({}, 90, null), 90);
  assert.equal(totaleTijd({}, null, 240), 240);
  assert.equal(totaleTijd({}, null, null), null);
});
