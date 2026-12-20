// Tests for deck-lab-meta.js (PROJECT_GUIDE.md §18.6–18.9): node --test scripts/test_deck_lab_meta.js
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const ROOT = path.join(__dirname, '..');
const DL = require(path.join(ROOT, 'deck-lab-engine.js'));
const DM = require(path.join(ROOT, 'deck-lab-meta.js'));
const ir = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/card_effects.json'), 'utf8')).cards;
const pool = new DL.Pool(ir);
const curve = DL.statCurve(ir);
const lab = new DM.Lab(ir, pool, curve);

function load(name) {
  const st = JSON.parse(fs.readFileSync(path.join(ROOT, 'saved_states', name + '.json'), 'utf8'));
  const q = {};
  for (const e of st.deck) { const b = e.id.replace(/_[pr]\d+$/, ''); if (ir[b]) q[b] = (q[b] || 0) + e.qty; }
  return q;
}
const leaderOf = q => Object.keys(q).find(i => ir[i].cat === 'LEADER');
const decks = fs.readdirSync(path.join(ROOT, 'saved_states')).map(f => f.replace(/\.json$/, ''))
  .filter(n => !['collection', 'receiving', 'default'].includes(n));
const profile = name => { const q = load(name); const L = leaderOf(q); return lab.profile(q, L, lab.graph(DL.build(pool, Object.keys(q))), name); };

test('the fast radar equals DL.metrics on every saved deck', () => {
  for (const n of decks) {
    const q = load(n), L = leaderOf(q);
    const M = DL.metrics(ir, q, L, DL.build(pool, Object.keys(q)), curve);
    const r = lab.radar(q);
    for (const k of Object.keys(M.radarRaw)) assert.ok(Math.abs(M.radarRaw[k] - r.raw[k]) < 1e-9, `${n} ${k}`);
    assert.deepEqual(r.pct, M.radar, n);
  }
});

test('ban list: banned card, banned pair (Leader + card), restricted copies', () => {
  const bi = DM.banIndex({ banned: [{ id: 'OP06-086' }], restricted: [{ id: 'OP01-016' }],
    pairs: [[{ id: 'EB05-001' }, { id: 'OP13-001' }]], effective: '2026-11-27' });
  const w = DM.banWarnings(bi, { 'OP13-001': 1, 'EB05-001': 2, 'OP06-086': 1, 'OP01-016': 2 }, ir);
  assert.equal(w.length, 3);
  assert.ok(w.some(x => /banned pair/.test(x)) && w.some(x => /is banned/.test(x)) && w.some(x => /restricted to 1/.test(x)));
  assert.equal(DM.banAllows(bi, 'EB05-001', ['OP13-001']), false);
  assert.equal(DM.banAllows(bi, 'EB05-001', ['OP12-020']), true);
  assert.equal(DM.banAllows(bi, 'OP06-086', []), false);
  assert.deepEqual(DM.banWarnings(null, {}, ir), ['Ban list not checked (data/ban_list.json missing).']);
});

test('data/ban_list.json: every card number is in the card list', () => {
  const ban = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/ban_list.json'), 'utf8'));
  const ids = [...ban.banned, ...ban.restricted, ...ban.pairs.flat()].map(c => c.id);
  assert.ok(ids.length > 0);
  for (const i of ids) assert.ok(ir[i], i);
  for (const p of ban.pairs) assert.equal(p.length, 2);
});

test('matchup edge is antisymmetric, answers odds are probabilities', () => {
  const a = profile('2UPERFREAK'), b = profile('Spandam_OP18-079');
  const ab = DM.matchup(lab, a, b), ba = DM.matchup(lab, b, a);
  assert.ok(Math.abs(ab.edge + ba.edge) < 1e-12);
  for (const r of [...ab.answers.rows, ...ab.exposure.rows]) assert.ok(r.p >= 0 && r.p <= 1);
  assert.equal(a.keys.length, 8);
});

test('removal: conditions and limits are read (Leader conditions, power of 0, cost N or less)', () => {
  // Giolla OP14-064: K.O. only a base power of 0
  const giolla = lab.info('OP14-064').removal.find(r => r.kind === 'ko');
  assert.equal(giolla.powerMax, 0);
  assert.equal(giolla.fac, 0.5);            // [On K.O.]
  // God Thread OP10-079: "with a cost 5 or less"
  assert.equal(lab.info('OP10-079').removal.find(r => r.kind === 'ko').costMax, 5);
  // Zephyr OP06-074: "if that Character has 5000 power or less, K.O. it"
  assert.equal(lab.info('OP06-074').removal.find(r => r.kind === 'ko').powerMax, 5000);
  // a Kaido 10-cost source counts × 0.35 by turn 4
  assert.equal(lab.info('OP17-063').cast, 0.35);
});

test('measured: orientation, Wilson range and shrinking', () => {
  const meta = { matchups: { 'OP18-021|OP18-079': [9, 17, 0] } };
  const a = DM.measured(meta, 'OP18-021', 'OP18-079'), b = DM.measured(meta, 'OP18-079', 'OP18-021');
  assert.equal(a.w, 9); assert.equal(a.l, 17); assert.equal(b.w, 17); assert.equal(b.l, 9);
  assert.ok(a.lo < a.rate && a.rate < a.hi);
  assert.ok(Math.abs(DM.shrunk(a) - 14 / 36) < 1e-12);
  assert.equal(DM.shrunk(null), 0.5);
  assert.equal(DM.measured(meta, 'OP18-021', 'OP18-021'), null);
});

test('leadersVsField ranks by shrunk measured results, mirror left out', () => {
  const meta = { leaders: [{ id: 'A', share: 0.2, win_rate: 0.5 }, { id: 'B', share: 0.1, win_rate: 0.5 }],
    matchups: { 'A|C': [30, 10, 0], 'B|C': [10, 30, 0], 'A|B': [5, 5, 0] } };
  const r = DM.leadersVsField(meta, [{ deck: 'c', w: 1, leader: 'C' }, { deck: 'a', w: 1, leader: 'A' }]);
  assert.equal(r[0].id, 'A');
  assert.ok(Math.abs(r[0].score - (35 / 50)) < 1e-12);   // A's mirror isn't counted
  assert.ok(r[1].score < 0.5);
});

test('swaps: every suggested move raises J, keeps 50 cards and respects the ban list', () => {
  const q = load('Zoro'), L = leaderOf(q);
  const L0 = ir[L];
  const cand = pool.ids.filter(i => ir[i].cat !== 'LEADER' && !q[i] && (ir[i].colors || []).some(c => L0.colors.includes(c)) &&
    (ir[i].blocks || []).some(b => DL.STANDARD_BLOCKS.includes(b))).slice(0, 120);
  const bi = DM.banIndex({ banned: [{ id: cand[0] }], restricted: [], pairs: [] });
  const G = lab.graph(DL.build(pool, [...Object.keys(q), ...cand]));
  const r = DM.swaps(lab, q, L, G, { cand, opps: [], ban: bi, maxCuts: 6, maxAdds: 15, plan: 2 });
  assert.ok(r.moves.length > 0);
  for (const m of r.moves) {
    assert.ok(m.dJ > 0);
    assert.notEqual(m.add, cand[0]);
    const after = { ...q }; after[m.cut] -= m.n; after[m.add] = (after[m.add] || 0) + m.n;
    assert.equal(Object.keys(after).filter(i => i !== L).reduce((s, i) => s + Math.max(0, after[i]), 0), 50);
    assert.ok((after[m.add] || 0) <= 4);
  }
});

test('draft: a legal 50-card deck for a Leader, deterministic', () => {
  const L = 'OP12-020';
  const L0 = ir[L], rules = DL.deckRules(L0);
  const cand = pool.ids.filter(i => ir[i].cat !== 'LEADER' && (ir[i].colors || []).some(c => L0.colors.includes(c)) &&
    (ir[i].blocks || []).some(b => DL.STANDARD_BLOCKS.includes(b)) && (!rules.onlyTypes || (ir[i].types || []).some(t => rules.onlyTypes.includes(t))));
  const G = lab.graph(DL.build(pool, [L, ...cand]));
  const run = () => DM.runAll(DM.draft(lab, L, G, { cand, opps: [], ban: null, iters: 5 }));
  const a = run(), b = run();
  assert.deepEqual(a.qty, b.qty);
  assert.equal(Object.keys(a.qty).filter(i => i !== L).reduce((s, i) => s + a.qty[i], 0), 50);
  assert.deepEqual(DL.legality(ir, a.qty, L, 'standard'), []);
});

test('field weights: unknown decks and bad weights are dropped; online field maps Leaders to saved decks', () => {
  const f = DM.normField([{ deck: 'Zoro', w: 5 }, { deck: 'nope', w: 5 }, { deck: 'Zoro', w: -1 }, { deck: 'Zoro', w: 'x' }, null], n => n === 'Zoro');
  assert.deepEqual(f, [{ deck: 'Zoro', w: 5 }]);
  const of = DM.onlineField({ leaders: [{ id: 'X', share: 0.3 }, { id: 'Y', share: 0.01 }, { id: 'Z', share: 0.2 }] }, { d1: 'X', d2: 'Y' });
  assert.deepEqual(of, [{ deck: 'd1', w: 30 }]);
});
