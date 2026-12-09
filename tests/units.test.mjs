// node --test tests/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseIngredient, formatIngredient, convertText, formatFraction } from '../web/js/units.js';

const show = (line, o) => { const r = formatIngredient(line, o); return [r.qty, r.unit, r.rest].filter(Boolean).join(' '); };
const M = { system: 'metric', lang: 'nl' }, U = { system: 'us', lang: 'en' };

test('parse', () => {
  assert.deepEqual(parseIngredient('2 1/4 cups (281g) all-purpose flour').qty, 2.25);
  assert.equal(parseIngredient('1½ tsp salt').unit, 'tsp');
  assert.equal(parseIngredient('1 T sugar').unit, 'tbsp');
  assert.equal(parseIngredient('1 t sugar').unit, 'tsp');
  assert.equal(parseIngredient('2 cloves garlic').unit, null);
  assert.equal(parseIngredient('3 large eggs').unit, null);
  assert.equal(parseIngredient('250g bloem').unit, 'g');
  assert.equal(parseIngredient('1 cinnamon stick').unit, null);
  assert.equal(parseIngredient('2 sticks cinnamon').unit, null);
  assert.equal(parseIngredient('snufje zout').qty, null);
  const r = parseIngredient('2-3 el olijfolie'); assert.equal(r.qty, 2); assert.equal(r.qty2, 3); assert.equal(r.unit, 'tbsp');
});

test('naar metrisch', () => {
  assert.equal(show('2 1/4 cups (281g) all-purpose flour', M), '281 g all-purpose flour');
  assert.equal(show('2 cups all-purpose flour', M), '250 g all-purpose flour');
  assert.equal(show('1 cup (2 sticks) unsalted butter, softened', M), '225 g unsalted butter, softened');
  assert.equal(show('1 cup milk', M), '240 ml milk');
  assert.equal(show('1/2 cup sugar', M), '100 g sugar');
  assert.equal(show('8 oz cream cheese', M), '225 g cream cheese');
  assert.equal(show('2 lbs chicken thighs', M), '910 g chicken thighs');
  assert.equal(show('3 lb pork shoulder', M), '1,35 kg pork shoulder');
  assert.equal(show('1 tbsp olive oil', M), '1 el olive oil');
  assert.equal(show('½ tsp salt', M), '½ tl salt');
  assert.equal(show('1 (14.5 oz) can diced tomatoes', M), '1 (410 g) can diced tomatoes');
  assert.equal(show('4 cups chicken broth', M), '960 ml chicken broth');
  assert.equal(show('1 stick butter', M), '115 g butter');
  assert.equal(show('1 inch fresh ginger', M), '2,5 cm fresh ginger');
});

test('naar US', () => {
  assert.equal(show('250 g bloem', U), '2 cups bloem');
  assert.equal(show('100 g roomboter', U), '½ cup roomboter');
  assert.equal(show('500 ml melk', U), '2 cups melk');
  assert.equal(show('1 kg aardappelen', U), '2 ¼ lb aardappelen');
  assert.equal(show('200 g kipfilet', U), '7 oz kipfilet');
  assert.equal(show('7 g gist', U), '7 g gist');
  assert.equal(show('2 el olijfolie', U), '2 tbsp olijfolie');
  assert.equal(show('200 g (1 cup) sugar', U), '1 cup sugar');
});

test('schalen', () => {
  assert.equal(show('3 eieren', { ...M, factor: 0.5 }), '1 ½ eieren');
  assert.equal(show('250 g bloem', { ...M, factor: 2 }), '500 g bloem');
  assert.equal(show('750 g bloem', { ...M, factor: 2 }), '1,5 kg bloem');
  assert.equal(show('1/2 cup sugar', { ...U, factor: 3 }), '1 ½ cups sugar');
});

test('tekst', () => {
  assert.equal(convertText('Preheat oven to 350°F (175°C).', M), 'Preheat oven to 180 °C.');
  assert.equal(convertText('Bake at 400 degrees F for 20 minutes in a 9x13 inch pan.', M), 'Bake at 200 °C for 20 minutes in a 23 × 33 cm pan.');
  assert.equal(convertText('Use an 8-inch skillet.', M), 'Use an 20 cm skillet.');
  assert.equal(convertText('Verwarm de oven voor op 180 graden.', U), 'Verwarm de oven voor op 350 °F.');
  assert.equal(convertText('Bak 25 min op 200°C in een springvorm van 24 cm.', U), 'Bak 25 min op 400 °F in een springvorm van 9 ½ inch.');
  assert.equal(convertText('Add 1 cup milk and 2 tbsp butter.', M), 'Add 240 ml milk and 2 tbsp butter.');
  assert.equal(convertText('Voeg 500 ml water toe.', U), 'Voeg 2 cups water toe.');
  assert.equal(convertText('Cook for 2 minutes.', M), 'Cook for 2 minutes.');
  assert.equal(convertText('Snijd in 2 cm blokjes.', M), 'Snijd in 2 cm blokjes.');
});

test('breuken', () => {
  assert.equal(formatFraction(0.333), '⅓'); assert.equal(formatFraction(2.5), '2 ½'); assert.equal(formatFraction(0.97), '1');
});
