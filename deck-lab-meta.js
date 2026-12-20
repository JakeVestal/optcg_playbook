// Deck Lab: matchups, the field, swaps and the deck drafter (PROJECT_GUIDE.md §18.6–18.9).
// Built on deck-lab-engine.js (window.DeckLab); loaded by deck-lab.html and by Node for the tests.
//
// Card-text matchup facts are descriptive, not a win-rate prediction: checked against 53 measured
// Leader matchups (≥ 15 games, Dec 2026) the card-text numbers did not predict results (r ≈ −0.1), while
// the measured matchups do vary (sd ≈ 0.1 beyond sampling noise). So measured results (data/meta_stats.json)
// are the headline; the card-text part says which cards answer which, and swaps use it to aim at the
// matchups you measurably lose. Change a number here → update §18 of the guide.
(function (root, factory) {
  const isNode = typeof module === 'object' && module.exports;
  const api = factory(isNode ? require('./deck-lab-engine.js') : root.DeckLab);
  if (isNode) module.exports = api;
  else root.DeckLabMeta = api;
})(typeof self !== 'undefined' ? self : this, function (DL) {
  'use strict';

  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const copiesOf = (ir, qty, i) => ir[i].cat === 'LEADER' ? 4 : Math.min(4, qty[i] || 0);

  // ---------------------------------------------------------------- ban list (data/ban_list.json)
  function banIndex(ban) {
    if (!ban || !Array.isArray(ban.banned)) return null;
    const pairs = new Map();
    const link = (a, b) => { if (!pairs.has(a)) pairs.set(a, new Set()); pairs.get(a).add(b); };
    for (const p of (ban.pairs || [])) if (p.length === 2) { link(p[0].id, p[1].id); link(p[1].id, p[0].id); }
    return { banned: new Set(ban.banned.map(c => c.id)), restricted: new Set((ban.restricted || []).map(c => c.id)), pairs,
      effective: ban.effective || null };
  }
  // warnings for a deck (the Leader counts: several banned pairs are Leader + card)
  function banWarnings(bi, qty, ir) {
    if (!bi) return ['Ban list not checked (data/ban_list.json missing).'];
    const w = [], ids = Object.keys(qty), nm = i => `${i} ${ir[i] ? ir[i].name : ''}`;
    for (const i of ids) {
      if (bi.banned.has(i)) w.push(`${nm(i)} is banned.`);
      if (bi.restricted.has(i) && qty[i] > 1) w.push(`${nm(i)} is restricted to 1 copy (${qty[i]} in the deck).`);
      for (const j of (bi.pairs.get(i) || [])) if (i < j && qty[j]) w.push(`${nm(i)} and ${nm(j)} are a banned pair: not in the same deck.`);
    }
    return w;
  }
  // may card id join a deck holding deckIds?
  function banAllows(bi, id, deckIds) {
    if (!bi) return true;
    if (bi.banned.has(id)) return false;
    for (const j of (bi.pairs.get(id) || [])) if (deckIds.includes(j)) return false;
    return true;
  }

  // ---------------------------------------------------------------- per-card facts (cached)
  const KIND_W = { ko: 1, bounce: 1, bottom: 1, trash_opp: 1, opp_to_life: 0.9, rest: 0.45, freeze: 0.45, power: 0.25, cost_mod: 0.2 };
  const FINISH_KW = ['Rush', 'Rush: Character', 'Double Attack', 'Banish', 'Unblockable'];

  // a card's protection from the opponent's effects: factor its removal is multiplied by, per kind
  function protectionOf(c) {
    const out = { all: 1, ko: 1, rest: 1, why: [] };
    DL.abilities(c).forEach(a => {
      const gated = !(a.timing.length === 1 && a.timing[0] === 'static') || (a.conditions || []).length || (a.gates || {}).don;
      const hard = gated ? 0.5 : 0.15;
      for (const r of (a.effects || [])) {
        const self = (r.f || {}).self;
        if (r.k === 'protect' && self) {
          if (/removed from the field by/.test(r.q)) { out.all = Math.min(out.all, hard); out.why.push(r.q); }
          else if (/K\.O\.'d by (?:your opponent's )?effects/.test(r.q)) { out.ko = Math.min(out.ko, hard); out.why.push(r.q); }
          else if (/cannot be rested/.test(r.q)) { out.rest = Math.min(out.rest, hard); out.why.push(r.q); }
        }
        if (r.k === 'replace' && /this Character would be (?:K\.O\.'d|removed)/.test(a.q || '')) {
          const f = 0.6;
          if (/removed from the field/.test(a.q)) out.all = Math.min(out.all, f); else out.ko = Math.min(out.ko, f);
          out.why.push((a.q || '').slice(0, 120));
        }
      }
    });
    return out;
  }

  // the radar's per-copy contributions, exactly as DL.metrics computes them (tested against it)
  function radarParts(c) {
    const effs = [...DL.clauses(c, ['effects'])].map(x => x[2]);
    const kw = c.keywords || [];
    const rs = DL.removalEffects(c);
    const g = effs.reduce((x, r) => x + (r.k === 'draw' ? (r.n || 1) : 0) + (r.k === 'search' || r.k === 'add_from_trash' ? 1 : 0) - (r.k === 'trash_hand' ? (r.n || 0) : 0), 0);
    return {
      ep: c.cat === 'CHARACTER' && (c.cost || 0) <= 4 ? (kw.some(k => k.startsWith('Rush')) ? 2 : 1) : 0,
      counter: (c.counter || 0) / 1000, blocker: kw.includes('Blocker') ? 1.5 : 0,
      rem: rs.length ? Math.max(...rs.map(r => (r.costMax >= 99 ? 1 : Math.min(1, r.costMax / 10)) * (r.kind === 'rest' || r.kind === 'freeze' ? 0.5 : 1))) : 0,
      ca: Math.max(0, g),
      reach: kw.some(k => FINISH_KW.includes(k)) || effs.some(r => (r.k === 'grant_kw' && (r.f || {}).self && ['Rush', 'Double Attack', 'Banish', 'Unblockable'].includes(r.kw)) || r.k === 'opp_life_trash') ? 1 : 0,
      resil: DL.abilities(c).some(a => a.timing.includes('on_ko')) || effs.some(r => r.k === 'add_from_trash' || r.k === 'protect' || r.k === 'replace' ||
        ((r.k === 'play' || r.k === 'play_self') && (r.zone || '').includes('trash'))) ? 1 : 0,
      searches: (c.roles || []).includes('searcher') ? [...DL.clauses(c, ['effects'])].map(x => x[2]).filter(r => r.k === 'search' && r.f).map(r => ({ f: r.f, n: r.n || 0 })) : null,
    };
  }

  // removal for matchups: like DL.removalEffects, plus what the radar ignores. Each effect carries its
  // ability's conditions, so a deck whose Leader can't meet them gets nothing from it (removalFor), and a
  // factor: [On K.O.] × 0.5, [When Attacking] × 0.8, another condition × 0.75; a power limit written as a
  // condition ("if that Character has 5000 power or less, K.O. it") is read as one.
  function removalOf(c) {
    const out = [];
    DL.abilities(c).forEach(a => {
      if (a.timing.includes('keyword')) return;
      const conds = a.conditions || [];
      for (const r of (a.effects || [])) {
        const f = r.f || {};
        const opp = f.owner === 'opp' || (f.owner == null && !f.self);
        if (!DL.REMOVAL[r.k] || !opp) continue;
        if ((r.k === 'power' || r.k === 'cost_mod') && r.sign !== '-') continue;
        if (r.k === 'rest' && (f.cat || []).includes('DON')) continue;
        if ((f.cat || []).length && !(f.cat || []).includes('CHARACTER')) continue;
        let powerMax = f.power_max != null ? f.power_max : Infinity, fac = 1;
        for (const k of conds) {
          const m = /(\d+) (?:base )?power or less/.exec(k.q || '');
          if (k.k === 'if_other' && m) powerMax = Math.min(powerMax, +m[1]);
          else if (!/^leader_/.test(k.k)) fac = Math.min(fac, 0.75);
        }
        if (a.timing.includes('on_ko')) fac *= 0.5;
        else if (a.timing.includes('when_attacking')) fac *= 0.8;
        out.push({ kind: r.k, costMax: f.cost_max != null ? f.cost_max : 99, costMin: f.cost_min || 0, powerMax, powerMin: f.power_min || 0,
          rested: f.state === 'rested', timing: a.timing, gate: (a.gates || {}).don || 0, fac, conds: conds.filter(k => /^leader_/.test(k.k)), q: r.q });
      }
    });
    return out;
  }
  // a source's play cost against "by turn 4": cost ≤ 5 counts fully, 6–7 × 0.6, 8+ × 0.35
  const castable = c => c.cat === 'LEADER' ? 1 : (c.cost || 0) <= 5 ? 1 : (c.cost || 0) <= 7 ? 0.6 : 0.35;

  // the cost shape of a deck's main 50: copies by cost bucket, averaged over the 29 saved decks (Dec 2026)
  // composition: Characters by counter (0 / 1000 / 2000), Events, Stages; same 29 decks
  const COMP_BUCKETS = ['Character, no counter', 'Character, 1000 counter', 'Character, 2000 counter', 'Event', 'Stage'];
  const COMP_TARGET = [0.261, 0.373, 0.159, 0.168, 0.039];
  const compOf = c => c.cat === 'CHARACTER' ? ((c.counter || 0) >= 2000 ? 2 : (c.counter || 0) >= 1000 ? 1 : 0) : c.cat === 'EVENT' ? 3 : 4;
  const CONN_TAU = 1.64;   // the median card's positive links (product weights) in the saved decks
  const CURVE_BUCKETS = ['0–1', '2', '3', '4', '5', '6', '7', '8+'];
  const CURVE_TARGET = [0.298, 0.106, 0.088, 0.128, 0.15, 0.08, 0.047, 0.102];
  const bucketOf = cost => cost <= 1 ? 0 : cost >= 8 ? 7 : cost - 1;

  // ---------------------------------------------------------------- the lab: one per card list
  class Lab {
    constructor(ir, pool, curve) {
      this.ir = ir; this.pool = pool; this.curve = curve;
      this.cache = new Map();
    }
    info(id) {
      let x = this.cache.get(id);
      if (!x) {
        const c = this.ir[id];
        x = { removal: removalOf(c), cast: castable(c), prot: protectionOf(c), rp: radarParts(c), roles: c.roles || [],
          pct: c.cat === 'CHARACTER' ? ((this.curve.percentile(c) || {}).pct ?? 0.5) : null };
        this.cache.set(id, x);
      }
      return x;
    }
    // an adjacency index over an edge list: id → Map(other → summed edge weight)
    graph(edges) {
      const adj = new Map(), pos = new Map();
      const put = (m, a, b, w) => { if (!m.has(a)) m.set(a, new Map()); const n = m.get(a); n.set(b, (n.get(b) || 0) + w); };
      for (const e of edges) {
        put(adj, e.a, e.b, e.w); put(adj, e.b, e.a, e.w);
        if (e.w > 0) { put(pos, e.a, e.b, e.w); put(pos, e.b, e.a, e.w); }
      }
      return { edges, adj, pos };
    }
    // synergy: Σ links inside the deck × copies A × copies B ÷ 16 (anti subtracts; the Leader counts as 4).
    // A product, not the graph's √: the chance of drawing both grows with the product, and with √ a deck
    // spread over more 2-ofs would always score higher. conn: each card's positive links, the same way.
    synergy(qty, G) {
      const ir = this.ir, ids = Object.keys(qty).filter(i => qty[i] > 0);
      let s = 0;
      const conn = {};
      for (const i of ids) {
        const ci = copiesOf(ir, qty, i);
        const nb = G.adj.get(i);
        if (nb) for (const [o, w] of nb) if (qty[o] > 0 && o > i) s += w * ci * copiesOf(ir, qty, o) / 16;
        let p = 0;
        const np = G.pos.get(i);
        if (np) for (const [o, w] of np) if (qty[o] > 0 && o !== i) p += w * ci * copiesOf(ir, qty, o) / 16;
        conn[i] = p;
      }
      // well-connected share: Σ copies × (1 − e^(−conn / CONN_TAU)) ÷ 50 over the main deck. Diminishing
      // returns, so the drafter wants every card linked a little rather than one dense knot of cards
      let sat = 0;
      for (const i of ids) if (ir[i].cat !== 'LEADER') sat += qty[i] * (1 - Math.exp(-(conn[i] || 0) / CONN_TAU));
      return { s, conn, sat: sat / 50 };
    }
    // the seven radar axes, raw and 0–100 (same formulas as DL.metrics, but fast)
    radar(qty) {
      const ir = this.ir, a = { ep: 0, def: 0, rem: 0, ca: 0, cons: 0, reach: 0, resil: 0 };
      const ids = Object.keys(qty).filter(i => qty[i] > 0 && ir[i].cat !== 'LEADER');
      let fours = 0;
      for (const i of ids) {
        const p = this.info(i).rp, q = qty[i], c = Math.min(4, q);
        a.ep += c * p.ep; a.def += q * p.counter + q * p.blocker; a.rem += c * p.rem; a.ca += c * p.ca; a.reach += c * p.reach; a.resil += c * p.resil;
        if (p.searches) {
          let best = 0, any = false;
          for (const s of p.searches) {
            any = true;
            let K = 0;
            for (const j of ids) if (j !== i && DL.matches(ir[j], s.f)) K += Math.min(4, qty[j]);
            best = Math.max(best, s.n ? DL.hyperAtLeast(49, K, s.n, 1) : 0);
          }
          a.cons += c * (any ? best : 0);
        } else if (q >= 4) fours++;
      }
      a.cons += fours / 8;
      const raw = { 'Early pressure': a.ep, 'Defense': a.def, 'Removal reach': a.rem, 'Card advantage': a.ca, 'Consistency': a.cons, 'Reach / finish': a.reach, 'Resilience': a.resil };
      const pct = Object.fromEntries(Object.entries(raw).map(([k, v]) => [k, Math.round(100 * Math.min(1, v / DL.RADAR_FULL[k]))]));
      return { raw, pct };
    }
    // key Characters: the ones the deck leans on (links, copies, roles, big bodies), top n
    keys(qty, conn, n = 8) {
      const ir = this.ir;
      return Object.keys(qty).filter(i => qty[i] > 0 && ir[i].cat === 'CHARACTER').map(i => {
        const c = ir[i], r = c.roles || [];
        const imp = (Math.min(4, qty[i]) / 4) * (0.6 + Math.min(2, conn[i] || 0) + (r.includes('finisher') ? 0.4 : 0) + (r.includes('engine') ? 0.3 : 0) +
          (r.includes('blocker') ? 0.3 : 0) + ((c.cost || 0) >= 7 ? 0.25 : 0));
        return { id: i, imp, cost: c.cost || 0, power: c.power || 0 };
      }).sort((a, b) => b.imp - a.imp || (a.id < b.id ? -1 : 1)).slice(0, n);
    }
    // the deck's removal: per card, its copies and the removal its Leader lets it use (the Leader's own
    // once, as 1 copy)
    removal(qty, leader) {
      const out = [], L = leader ? this.ir[leader] : null;
      for (const i of Object.keys(qty)) {
        if (!(qty[i] > 0)) continue;
        const inf = this.info(i);
        const rs = inf.removal.filter(r => !L || r.conds.every(k => DL.leaderOk(L, k) !== false));
        if (rs.length) out.push({ id: i, copies: i === leader ? 1 : Math.min(4, qty[i]), cast: inf.cast, rs });
      }
      return out;
    }
    // a deck's profile for matchups
    profile(qty, leader, G, name = '') {
      const syn = this.synergy(qty, G);
      return { name, leader, qty, syn, radar: this.radar(qty), keys: this.keys(qty, syn.conn), removal: this.removal(qty, leader),
        n: Object.keys(qty).filter(i => i !== leader).reduce((s, i) => s + (qty[i] || 0), 0) };
    }
  }

  // ---------------------------------------------------------------- matchups
  const SEEN = 8;   // cards seen by turn 4 going first (5 + 3 draws): the odds below are "by turn 4"
  // how well one removal effect handles a target card (0–1)
  function effectFit(r, t, prot) {
    if (t.cost < r.costMin || (r.costMax < 99 && t.cost > r.costMax) || t.power > r.powerMax || t.power < r.powerMin) return 0;
    let f = (KIND_W[r.kind] || 0) * r.fac;
    if (r.rested) f *= 0.5;
    if (r.timing.length === 1 && r.timing[0] === 'trigger') f *= 0.4;
    if (r.gate >= 2) f *= 0.8;
    f *= prot.all;
    if (r.kind === 'ko') f *= prot.ko;
    if (r.kind === 'rest' || r.kind === 'freeze') f *= prot.rest;
    return f;
  }
  // P(you've seen at least one answer to target t by turn 4), and which cards answer it
  function answerOdds(lab, removal, t) {
    const prot = lab.info(t.id).prot;
    let A = 0;
    const by = [];
    for (const x of removal) {
      let best = 0, how = null;
      for (const r of x.rs) { const f = effectFit(r, t, prot); if (f > best) { best = f; how = r; } }
      best *= x.cast;
      if (best > 0) { A += x.copies * best; by.push({ id: x.id, copies: x.copies, f: best, kind: how.kind, q: how.q }); }
    }
    by.sort((a, b) => b.copies * b.f - a.copies * a.f);
    return { p: DL.atLeastOneFrac(50, Math.min(A, 50), SEEN), outs: A, by, prot: prot.why };
  }
  function coverage(lab, removal, keys) {
    const rows = keys.map(t => ({ ...t, ...answerOdds(lab, removal, t) }));
    const W = rows.reduce((s, r) => s + r.imp, 0) || 1;
    return { score: rows.reduce((s, r) => s + r.imp * r.p, 0) / W, rows };
  }
  // pressure (early bodies + finishers) against the other side's defense
  function race(me, opp) {
    const P = d => (d.radar.pct['Early pressure'] + d.radar.pct['Reach / finish']) / 2, D = d => d.radar.pct['Defense'];
    const mine = (P(me) + 10) / (D(opp) + 10), theirs = (P(opp) + 10) / (D(me) + 10);
    return { score: Math.tanh(Math.log(mine / theirs)), mine, theirs };
  }
  // edge = your answers to their key cards − their answers to yours (−1…1, antisymmetric). The race
  // (pressure vs defense) is shown but not scored: neither predicted measured results.
  function matchup(lab, me, opp) {
    const answers = coverage(lab, me.removal, opp.keys), exposure = coverage(lab, opp.removal, me.keys), rc = race(me, opp);
    return { edge: answers.score - exposure.score, answers, exposure, race: rc };
  }
  // measured Leader-vs-Leader results from data/meta_stats.json: [wins, losses, ties] for leader a
  function measured(meta, a, b) {
    if (!meta || !meta.matchups || !a || !b || a === b) return null;
    const flip = a > b, r = meta.matchups[flip ? `${b}|${a}` : `${a}|${b}`];
    if (!r) return null;
    const w = flip ? r[1] : r[0], l = flip ? r[0] : r[1], n = w + l;
    // Wilson 80% interval on the win share (ties left out)
    const z = 1.2816, p = n ? w / n : 0, d = 1 + z * z / n, c = (p + z * z / (2 * n)) / d, h = n ? z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d : 0;
    return { w, l, t: r[2], n, rate: n ? p : null, lo: n ? c - h : null, hi: n ? c + h : null };
  }
  // a measured matchup shrunk toward 50% by 10 pseudo-games (small samples say little)
  const shrunk = m => m ? (m.w + 5) / (m.n + 10) : 0.5;
  // the field: Σ weight × focus × edge ÷ Σ weight × focus, where focus = 1 + 2 × max(0, 0.5 − shrunk
  // measured win rate of your Leader against theirs): matchups you lose in real games count more.
  // opps: [{ name, w, profile, meas? }]
  function fieldScore(lab, me, opps) {
    const rows = opps.map(o => ({ ...o, focus: 1 + 2 * Math.max(0, 0.5 - shrunk(o.meas)), m: matchup(lab, me, o.profile) }));
    const W = rows.reduce((s, r) => s + r.w * r.focus, 0);
    if (!W) return { score: 0, rows: [] };
    return { score: rows.reduce((s, r) => s + r.w * r.focus * r.m.edge, 0) / W, rows };
  }
  // Leaders ranked by their measured results against a field: Σ w × shrunk win rate ÷ Σ w over the
  // field Leaders with data; coverage = share of the field's weight with ≥ 10 measured games
  function leadersVsField(meta, field) {
    if (!meta || !meta.leaders) return [];
    const W = field.reduce((s, f) => s + f.w, 0) || 1;
    return meta.leaders.map(L => {
      let s = 0, w = 0, cov = 0, games = 0;
      const rows = field.map(f => { const m = measured(meta, L.id, f.leader); return { ...f, m }; });
      for (const r of rows) {
        if (r.leader === L.id) continue;
        s += r.w * shrunk(r.m); w += r.w;
        if (r.m && r.m.n >= 10) cov += r.w;
        games += r.m ? r.m.n : 0;
      }
      return { id: L.id, name: L.name, share: L.share, overall: L.win_rate, score: w ? s / w : null, coverage: cov / W, games, rows };
    }).filter(x => x.score != null).sort((a, b) => b.score - a.score || b.games - a.games);
  }

  // ---------------------------------------------------------------- the objective
  // J = 1.0 × synergy + 1.0 × balance + 0.5 × field + 0.6 × curve fit + 0.6 × composition fit + 0.3 × (stat percentile − 0.5)
  // synergy = well-connected share ÷ SYN_NORM (the saved decks' median, Dec 2026, so a typical deck is ~1);
  // field at half weight: card-text matchups didn't predict measured results (see the top of this file)
  const OBJ_W = { syn: 1.0, bal: 1.0, field: 0.5, curve: 0.6, comp: 0.6, stat: 0.3 };
  const SYN_NORM = 0.6;
  function objective(lab, qty, leader, G, opps) {
    const ir = lab.ir;
    const me = lab.profile(qty, leader, G);
    const r = Object.values(me.radar.pct);
    const bal = (r.reduce((s, x) => s + x, 0) / r.length + Math.min(...r)) / 200;
    const sh = new Array(8).fill(0), cp = new Array(5).fill(0);
    let n = 0, ps = 0, pn = 0;
    for (const i of Object.keys(qty)) {
      if (i === leader || !(qty[i] > 0)) continue;
      sh[bucketOf(ir[i].cost || 0)] += qty[i]; cp[compOf(ir[i])] += qty[i]; n += qty[i];
      const p = lab.info(i).pct;
      if (p != null) { ps += p * qty[i]; pn += qty[i]; }
    }
    const curve = n ? 1 - 0.5 * sh.reduce((s, x, k) => s + Math.abs(x / n - CURVE_TARGET[k]), 0) : 0;
    const comp = n ? 1 - 0.5 * cp.reduce((s, x, k) => s + Math.abs(x / n - COMP_TARGET[k]), 0) : 0;
    const f = opps && opps.length ? fieldScore(lab, me, opps) : { score: 0, rows: [] };
    const parts = { syn: me.syn.sat / SYN_NORM, bal, field: f.score, curve, comp, stat: pn ? ps / pn - 0.5 : 0 };
    const J = Object.keys(OBJ_W).reduce((s, k) => s + OBJ_W[k] * parts[k], 0);
    return { J, parts, me, field: f };
  }

  // ---------------------------------------------------------------- swaps
  // Try "−n X, +n Y" for the weakest cards X and the most promising Y; rank by the change in J.
  // opts: { cand: ids the deck may add (legal, colors, Leader rules, ban list), opps, ban (index),
  //         maxCuts 12, maxAdds 40, top 10, plan 3 }
  function swaps(lab, qty, leader, G, opts) {
    const ir = lab.ir, o = Object.assign({ maxCuts: 12, maxAdds: 40, top: 10, plan: 3 }, opts);
    const base = objective(lab, qty, leader, G, o.opps);
    const deckIds = Object.keys(qty).filter(i => qty[i] > 0);
    const main = deckIds.filter(i => i !== leader);
    // cut candidates: how much J drops when one copy goes (the least is the weakest)
    const keepScore = i => { const q = { ...qty }; q[i] -= 1; if (!q[i]) delete q[i]; return base.J - objective(lab, q, leader, G, o.opps).J; };
    const cuts = main.map(i => ({ id: i, k: keepScore(i) })).sort((a, b) => a.k - b.k).slice(0, o.maxCuts).map(x => x.id);
    // add candidates: J gain of one extra copy, on top of the deck (51 cards: fine for ranking)
    const addable = [...new Set([...o.cand.filter(i => !qty[i]), ...main.filter(i => qty[i] < 4 || ir[i].any_copies)])]
      .filter(i => ir[i] && ir[i].cat !== 'LEADER' && banAllows(o.ban, i, deckIds));
    const pre = addable.map(i => { const q = { ...qty }; q[i] = (q[i] || 0) + 1; return { id: i, g: objective(lab, q, leader, G, o.opps).J - base.J }; })
      .sort((a, b) => b.g - a.g || (a.id < b.id ? -1 : 1)).slice(0, o.maxAdds).map(x => x.id);
    const moves = [];
    for (const x of cuts) for (const y of pre) {
      if (x === y) continue;
      const room = ir[y].any_copies ? qty[x] : 4 - (qty[y] || 0);
      for (const n of [...new Set([Math.min(2, qty[x], room), Math.min(qty[x], room)])]) {
        if (n < 1) continue;
        const q = { ...qty }; q[x] -= n; if (!q[x]) delete q[x]; q[y] = (q[y] || 0) + n;
        if (!banAllows(o.ban, y, Object.keys(q).filter(i => i !== y))) continue;
        const r = objective(lab, q, leader, G, o.opps);
        moves.push({ cut: x, add: y, n, dJ: r.J - base.J, after: r });
      }
    }
    moves.sort((a, b) => b.dJ - a.dJ || (a.cut + a.add < b.cut + b.add ? -1 : 1));
    // variety: each added card once, each cut card at most twice
    const used = {}, top = [];
    for (const m of moves) {
      if (m.dJ <= 0.002) break;
      if ((used['c' + m.cut] || 0) >= 2 || (used['a' + m.add] || 0) >= 1) continue;
      used['c' + m.cut] = (used['c' + m.cut] || 0) + 1; used['a' + m.add] = (used['a' + m.add] || 0) + 1;
      top.push(m);
      if (top.length >= o.top) break;
    }
    // a plan: the best move, then the best move on the result, … (up to o.plan steps)
    const plan = [];
    let cur = { ...qty }, curJ = base;
    for (let s = 0; s < o.plan; s++) {
      const r = s === 0 ? { moves: top } : swaps(lab, cur, leader, G, { ...o, plan: 0, top: 1 });
      const m = r.moves[0];
      if (!m || m.dJ <= 0.002) break;
      const q = { ...cur }; q[m.cut] -= m.n; if (!q[m.cut]) delete q[m.cut]; q[m.add] = (q[m.add] || 0) + m.n;
      plan.push({ ...m, dJ: m.after.J - curJ.J });
      cur = q; curJ = m.after;
    }
    return { base, moves: top, plan, final: plan.length ? { qty: cur, obj: curJ } : null };
  }

  // what changed between two objective results, in words (for a swap's "why")
  function explainDelta(lab, before, after, opts = {}) {
    const ir = lab.ir, out = [];
    const ax = Object.keys(before.me.radar.pct).map(k => [k, after.me.radar.pct[k] - before.me.radar.pct[k]]).filter(x => Math.abs(x[1]) >= 3)
      .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
    if (ax.length) out.push({ k: 'radar', text: ax.map(([k, d]) => `${k} ${d > 0 ? '+' : ''}${d}`).join(', ') });
    const ds = after.me.syn.s - before.me.syn.s;
    if (Math.abs(ds) >= 0.2) out.push({ k: 'links', text: `links inside the deck ${ds > 0 ? '+' : ''}${ds.toFixed(1)}` });
    const fl = [];
    (after.field.rows || []).forEach((r, k) => {
      const b = before.field.rows[k];
      if (!b) return;
      const d = r.m.edge - b.m.edge;
      if (Math.abs(d) < 0.02) return;
      // the threat whose answer odds moved most
      let best = null;
      r.m.answers.rows.forEach(t => { const tb = b.m.answers.rows.find(x => x.id === t.id); const dd = t.p - (tb ? tb.p : 0); if (!best || Math.abs(dd) > Math.abs(best.d)) best = { id: t.id, d: dd, p0: tb ? tb.p : 0, p1: t.p }; });
      fl.push({ k: 'field', opp: r.name, d, w: r.w * (r.focus || 1), text: `vs ${String(r.name).replace(/_/g, ' ')} ${d > 0 ? '+' : ''}${d.toFixed(2)}` +
        (best && Math.abs(best.d) >= 0.05 ? ` (an answer to ${best.id} ${ir[best.id] ? ir[best.id].name : ''} by turn 4: ${Math.round(best.p0 * 100)}% → ${Math.round(best.p1 * 100)}%)` : '') });
    });
    // the two matchups it moves most (by weight × change), then a count of the rest
    fl.sort((a, b) => Math.abs(b.d) * b.w - Math.abs(a.d) * a.w);
    out.push(...fl.slice(0, 2));
    if (fl.length > 2) out.push({ k: 'field', text: `and ${fl.length - 2} more matchup${fl.length - 2 === 1 ? '' : 's'} ${fl.slice(2).every(x => x.d > 0) ? 'better' : fl.slice(2).every(x => x.d < 0) ? 'worse' : 'changed'}` });
    return out;
  }

  // ---------------------------------------------------------------- the deck drafter
  // Leader-first greedy build, then local search; a generator so the page can run it in slices
  // and show progress. opts: { cand, opps, ban, iters 30 }. Yields {phase, done, total}; returns
  // { qty, obj, steps: [{id, n, why}] }.
  function* draft(lab, leader, G, opts) {
    const ir = lab.ir, o = Object.assign({ iters: 30 }, opts);
    const qty = { [leader]: 1 };
    const steps = [];
    const mainN = () => Object.keys(qty).filter(i => i !== leader).reduce((s, i) => s + qty[i], 0);
    let cur = objective(lab, qty, leader, G, o.opps);
    // 1. greedy: add the card (as up to 4 copies) that raises J most, until 50
    while (mainN() < 50) {
      const n = Math.min(4, 50 - mainN());
      const ids = Object.keys(qty);
      let best = null;
      for (const y of o.cand) {
        if (qty[y] || !banAllows(o.ban, y, ids)) continue;
        const q = { ...qty, [y]: n };
        const r = objective(lab, q, leader, G, o.opps);
        if (!best || r.J > best.r.J || (r.J === best.r.J && y < best.y)) best = { y, r };
      }
      if (!best) break;
      qty[best.y] = n;
      steps.push({ id: best.y, n, dJ: best.r.J - cur.J, why: explainDelta(lab, cur, best.r) });
      cur = best.r;
      yield { phase: 'build', done: mainN(), total: 50 };
    }
    // 2. local search: the best swap (copy counts included) until nothing helps or o.iters
    for (let it = 0; it < o.iters; it++) {
      const r = swaps(lab, qty, leader, G, { cand: o.cand, opps: o.opps, ban: o.ban, top: 1, plan: 0, maxCuts: 10, maxAdds: 25 });
      const m = r.moves[0];
      yield { phase: 'improve', done: it + 1, total: o.iters };
      if (!m || m.dJ <= 0.002) break;
      qty[m.cut] -= m.n; if (!qty[m.cut]) delete qty[m.cut]; qty[m.add] = (qty[m.add] || 0) + m.n;
      steps.push({ swap: true, cut: m.cut, add: m.add, n: m.n, dJ: m.dJ });
      cur = m.after;
    }
    return { qty, obj: cur, steps };
  }
  // run a generator to the end (Node, tests)
  function runAll(gen) { let r; do { r = gen.next(); } while (!r.done); return r.value; }

  // ---------------------------------------------------------------- field weights
  // { deck: saved deck name, w: weight } lists; the page keeps one per "your deck" in localStorage
  function normField(list, known) {
    return (Array.isArray(list) ? list : []).filter(x => x && typeof x.deck === 'string' && known(x.deck) && Number.isFinite(+x.w) && +x.w > 0)
      .map(x => ({ deck: x.deck, w: Math.min(1000, +x.w) }));
  }
  // the online meta as a field: each saved deck's Leader share in data/meta_stats.json (one deck per Leader)
  function onlineField(meta, deckLeaders, minShare = 0.02) {
    if (!meta || !meta.leaders) return [];
    const byLeader = {};
    for (const [deck, L] of Object.entries(deckLeaders)) if (L && !byLeader[L]) byLeader[L] = deck;
    return meta.leaders.filter(x => x.share >= minShare && byLeader[x.id]).map(x => ({ deck: byLeader[x.id], w: Math.round(x.share * 1000) / 10 }));
  }

  return { banIndex, banWarnings, banAllows, protectionOf, radarParts, Lab, answerOdds, coverage, race, matchup, measured, shrunk, fieldScore, leadersVsField,
    objective, swaps, explainDelta, draft, runAll, normField, onlineField, OBJ_W, SYN_NORM, CONN_TAU, KIND_W, CURVE_TARGET, CURVE_BUCKETS, COMP_TARGET, COMP_BUCKETS, SEEN };
});
