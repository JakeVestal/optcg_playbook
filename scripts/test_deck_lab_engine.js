// Unit tests for deck-lab-engine.js: probability helpers, the DON!! / draw schedule, and the deck
// metrics on real saved decks. Expected probabilities were computed exactly with Python's math.comb.
// Run: node --test scripts/test_deck_lab_engine.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const DL = require('../deck-lab-engine.js');

const close = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} ≉ ${b}`);

test('hypergeometric: no copy of a 4-of in the opening 5', () => {
  close(DL.hyperPmf(50, 4, 5, 0), 0.6469604863221885);
  close(DL.hyperAtLeast(50, 4, 5, 1), 0.3530395136778115);
});

test('hypergeometric: the pmf sums to 1 and impossible draws are 0', () => {
  let s = 0;
  for (let k = 0; k <= 10; k++) s += DL.hyperPmf(50, 10, 6, k);
  close(s, 1);
  assert.equal(DL.hyperPmf(50, 4, 5, 5), 0);
  assert.equal(DL.hyperPmf(50, 0, 5, 1), 0);
  close(DL.hyperAtLeast(50, 10, 6, 2), 0.3443674602125772);
});

test('combo: at least one A and one B (inclusion-exclusion = exact multivariate count)', () => {
  close(DL.probBoth(50, 4, 4, 7), 0.1983629876136814);
});

test('fractional outs sit between the whole-number values', () => {
  const lo = DL.atLeastOneFrac(50, 4, 5), hi = DL.atLeastOneFrac(50, 5, 5), mid = DL.atLeastOneFrac(50, 4.5, 5);
  assert.ok(lo < mid && mid < hi);
  close(mid, (lo + hi) / 2);
});

test('cards seen and DON!! by turn (rules 5-2-1-6, 6-3-1, 6-4-1)', () => {
  assert.equal(DL.seenBy(1, true), 5);    // the first player doesn't draw on turn 1
  assert.equal(DL.seenBy(1, false), 6);
  assert.equal(DL.seenBy(3, true), 7);
  assert.equal(DL.donBy(1, true), 1);     // 1 DON!! on the first player's first turn
  assert.equal(DL.donBy(1, false), 2);
  assert.equal(DL.donBy(5, true), 9);
  assert.equal(DL.donBy(6, true), 10);    // capped by the 10-card DON!! deck
  assert.equal(DL.donBy(6, false), 10);
  assert.equal(DL.donBy(4, false, 6), 6); // a Leader whose DON!! deck is 6 cards
});

const ir = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'data', 'card_effects.json'), 'utf8')).cards;
const deck = name => {
  const d = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'saved_states', name + '.json'), 'utf8'));
  const qty = {};
  for (const e of d.deck) { const b = e.id.replace(/_[pr]\d+$/, ''); if (ir[b]) qty[b] = (qty[b] || 0) + e.qty; }
  return qty;
};

test('metrics on the Zoro deck: in range, and the Leader rules hold', () => {
  const qty = deck('Zoro');
  const leader = Object.keys(qty).find(i => ir[i].cat === 'LEADER');
  const pool = new DL.Pool(ir);
  const edges = DL.build(pool, Object.keys(qty));
  const m = DL.metrics(ir, qty, leader, edges, DL.statCurve(ir));
  assert.equal(m.N, 50);
  for (const v of Object.values(m.radar)) assert.ok(v >= 0 && v <= 100);
  assert.equal(m.life, ir[leader].life);
  const w = DL.legality(ir, qty, leader, 'extra', []);
  assert.ok(!w.some(x => x.includes("doesn't match the Leader's colors")), w.join('\n'));
});

test('a 6-card DON!! deck Leader caps DON!! at 6 (OP15-058 Enel)', () => {
  const r = DL.deckRules(ir['OP15-058']);
  assert.equal(r.donCap, 6);
});

test('Leader-only deck rules: P-117 Nami allows only {East Blue} cards', () => {
  const r = DL.deckRules(ir['P-117']);
  assert.deepEqual(r.onlyTypes, ['East Blue']);
});

test('stat curve percentile is within [0, 1] and uses the cost + counter bucket', () => {
  const curve = DL.statCurve(ir);
  const p = curve.percentile(ir['OP01-120']);
  assert.ok(p && p.pct >= 0 && p.pct <= 1 && p.n > 0);
});

test('"any number of this card": Sleeptids (OP18-093) is exempt from the 4-copy warning', () => {
  assert.ok(ir['OP18-093'].any_copies);
  const w = DL.legality(ir, { 'OP18-060': 1, 'OP18-093': 10 }, 'OP18-060', 'extra', []);
  assert.ok(!w.some(x => x.includes('OP18-093') && x.includes('copies')), w.join('\n'));
});

test('a name alias inside a deck rule: EB04-038 also counts as [Trafalgar Law]', () => {
  assert.ok(ir['EB04-038'].aliases.includes('Trafalgar Law'));
});
