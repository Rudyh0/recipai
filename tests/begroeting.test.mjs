// node --test tests/begroeting.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { begroeting, begroetingen, dagdeel } from '../web/js/begroeting.js';

test('elke keer een andere kop, passend bij het moment van de dag', () => {
  assert.equal(dagdeel(8), 'ochtend');
  assert.equal(dagdeel(13), 'middag');
  assert.equal(dagdeel(19), 'avond');
  assert.equal(dagdeel(2), 'nacht');
  const nl = begroetingen('nl', 8);
  assert.ok(nl.includes('Chef, waar mag ik je mee helpen?'));
  assert.ok(nl.includes('Goedemorgen, chef! Wat gaan we vandaag maken?'));
  assert.ok(!nl.includes('Wat staat er vanavond op tafel?')); // niet 's ochtends
  assert.ok(begroetingen('en', 19).includes('What is on the table tonight?'));
  assert.equal(new Set(nl).size, nl.length); // geen dubbele
  let vorige = null;
  for (let i = 0; i < 200; i++) {
    const nu = begroeting('nl', 19);
    assert.notEqual(nu, vorige); // nooit twee keer achter elkaar dezelfde
    assert.ok(begroetingen('nl', 19).includes(nu));
    vorige = nu;
  }
  const gezien = new Set(Array.from({ length: 400 }, () => begroeting('nl', 13)));
  assert.ok(gezien.size > 15, `maar ${gezien.size} verschillende`);
  assert.ok(begroeting('xx', 12)); // onbekende taal: Nederlands
});
