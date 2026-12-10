// node --test tests/aanwijzen.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { samenvoegen, markeringen, gebiedenVan, binnenFoto } from '../web/js/aanwijzen.js';

const recept = {
  title: 'Salade', servings: 2, prep_min: null, cook_min: null, total_min: 15, description: '',
  ingredient_groups: [{ name: '', items: ['800 g champignons', 'Vs rode ui'] }],
  instruction_groups: [{ name: '', steps: ['Maak schoon.'] }],
};

test('kaders naar de server: in tekenvolgorde, binnen de foto', () => {
  const fotos = [
    { kaders: [{ rol: 'bereiding', x: 0.5, y: 0.4, b: 0.6, h: 0.3, n: 3 }, { rol: 'titel', x: 0.1, y: 0.1, b: 0.5, h: 0.1, n: 1 }] },
    { kaders: [{ rol: 'ingredienten', x: -0.02, y: 0.2, b: 0.3, h: 0.5, n: 2 }] },
  ];
  assert.deepEqual(gebiedenVan(fotos), [
    { foto: 0, rol: 'titel', x: 0.1, y: 0.1, b: 0.5, h: 0.1 },
    { foto: 1, rol: 'ingredienten', x: 0, y: 0.2, b: 0.3, h: 0.5 },
    { foto: 0, rol: 'bereiding', x: 0.5, y: 0.4, b: 0.5, h: 0.3 }, // niet buiten de foto
  ]);
  assert.deepEqual(binnenFoto({ x: 1.2, y: -1, b: 0.3, h: 2 }), { x: 1, y: 0, b: 0, h: 1 });
});

test('samenvoegen: alleen wat de kaders opleverden, de rest blijft', () => {
  const deel = { ingredient_groups: [{ name: '', items: ['800 g champignons', '½ rode ui'] }, { name: 'Yoghurtmayonaise', items: ['1 eierdooier'] }],
    servings: 4, prep_min: 15, cook_min: 5 };
  const r = samenvoegen(recept, deel);
  assert.equal(r.title, 'Salade');
  assert.deepEqual(r.instruction_groups, recept.instruction_groups);
  assert.deepEqual(r.ingredient_groups, deel.ingredient_groups);
  assert.equal(r.servings, 4);
  assert.equal(r.total_min, 20); // voorbereiden en koken veranderd: de som
  assert.equal(samenvoegen(recept, { title: '' }).title, 'Salade'); // leeg overschrijft niets
  assert.equal(samenvoegen(recept, { title: 'Nieuw' }).total_min, 15); // tijden niet aangeraakt
});

test('markeringen: nieuw voor wat opnieuw gelezen is, oud voor de rest (als je die niet veranderde)', () => {
  const oud = [{ waar: 'titel', groep: 0, index: 0, woorden: ['Salade'] }, { waar: 'ingr', groep: 0, index: 1, woorden: ['Vs'] },
    { waar: 'stap', groep: 0, index: 0, woorden: ['schoon.'] }];
  const nieuw = [{ waar: 'ingr', groep: 0, index: 1, woorden: ['½'] }];
  const nu = { ...recept, title: 'Salade met champignons' }; // de titel heb je zelf al verbeterd
  assert.deepEqual(markeringen(oud, nieuw, ['ingredienten'], recept, nu), [
    { waar: 'stap', groep: 0, index: 0, woorden: ['schoon.'] },
    { waar: 'ingr', groep: 0, index: 1, woorden: ['½'] },
  ]);
});
