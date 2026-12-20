// Deck Lab engine (PROJECT_GUIDE.md §18): interaction edges, combo chains, clusters, probabilities
// and deck metrics, computed in the browser from data/card_effects.json.
//
// The edge rules are a line-for-line port of scripts/build_edges.py, which stays the reference (the
// package builder uses it). Change both together: scripts/test_edges_parity.py checks that they give
// identical edges for every saved deck. Loaded by deck-lab.html, and by Node for the tests.
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.DeckLab = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  // ---------------------------------------------------------------- edges (port of build_edges.py)
  const BASE = { state: 1.0, cheat: 1.0, tutor: 0.7, enable: 0.6, leader: 0.8, named: 0.5, fuel: 0.5, anti: -0.6 };
  const MIN_W = 0.12;
  const EDGE_TYPES = ['state', 'cheat', 'tutor', 'enable', 'leader', 'fuel', 'named', 'anti'];
  const r3 = x => Math.round(x * 1000) / 1000;

  const abilities = c => c.abilities || [];
  function* clauses(c, sections = ['conditions', 'costs', 'effects']) {
    const ab = abilities(c);
    for (let ai = 0; ai < ab.length; ai++) for (const sec of sections) for (const r of (ab[ai][sec] || [])) yield [ai, sec, r];
  }
  function* toks(c, side) {
    const ab = abilities(c);
    for (let ai = 0; ai < ab.length; ai++) for (const t of (ab[ai][side] || [])) yield [ai, t];
  }
  const namesOf = c => new Set([c.name, ...(c.aliases || [])]);
  const meets = (set, list) => (list || []).some(x => set.has(x));

  function matches(c, f, anyCat = false) {
    if (!f || !Object.keys(f).length) return false;
    if (f.any && f.any.length) return f.any.some(g => matches(c, g, anyCat));
    const cats = (f.cat || []).filter(x => x !== 'DON');
    if (cats.length && !cats.includes(c.cat) && !anyCat) return false;
    const nm = namesOf(c);
    if (f.names && f.names.length && !meets(nm, f.names)) {
      const alt = f.alt;
      if (!(alt && alt.names && alt.names.length && meets(nm, alt.names))) return false;
    }
    if (f.not_names && f.not_names.length && meets(nm, f.not_names)) return false;
    if (f.types && f.types.length) {
      const have = new Set(c.types || []);
      let ok = f.types_all ? f.types.every(t => have.has(t)) : f.types.some(t => have.has(t));
      const alt = f.alt;
      if (!ok && alt && alt.names && alt.names.length && meets(nm, alt.names)) ok = true;
      if (!ok) return false;
    }
    if (f.type_includes && f.type_includes.length && !f.type_includes.some(inc => (c.types || []).some(t => t.includes(inc)))) return false;
    const cost = c.cost, pw = c.power;
    if ('cost_max' in f && (cost == null || cost > f.cost_max)) return false;
    if ('cost_min' in f && (cost == null || cost < f.cost_min)) return false;
    if ('power_max' in f && (pw == null || pw > f.power_max)) return false;
    if ('power_min' in f && (pw == null || pw < f.power_min)) return false;
    if (f.colors && f.colors.length && !f.colors.some(x => (c.colors || []).includes(x))) return false;
    if (f.has_trigger && !c.has_trigger) return false;
    if (f.no_counter && c.counter) return false;
    if (f.attr && f.attr.length && !f.attr.some(a => (c.attr || '').includes(a))) return false;
    if (f.multicolor && (c.colors || []).length < 2) return false;
    return true;
  }
  function informative(f) {
    if (f.any && f.any.length) return f.any.some(informative);
    return ['types', 'names', 'type_includes', 'colors', 'attr', 'has_trigger', 'cost_max', 'cost_min', 'power_max', 'power_min'].some(k => k in f);
  }
  // a stable key for caching a filter (Python: json.dumps(f, sort_keys=True); only the value matters)
  const keyOf = v => JSON.stringify(v, (k, x) => (x && typeof x === 'object' && !Array.isArray(x)) ? Object.fromEntries(Object.keys(x).sort().map(y => [y, x[y]])) : x);

  class Pool {
    constructor(ir) {
      this.cards = ir;
      this.ids = Object.keys(ir).sort();
      this.leaders = this.ids.filter(i => ir[i].cat === 'LEADER');
      this.chars = this.ids.filter(i => ir[i].cat === 'CHARACTER').map(i => ir[i]);
      const seen = new Set();
      this.leaderColorSets = [];
      for (const l of this.leaders) {
        const cols = [...new Set(ir[l].colors || [])].sort();
        if (!cols.length) continue;
        const k = cols.join('|');
        if (!seen.has(k)) { seen.add(k); this.leaderColorSets.push(new Set(cols)); }
      }
      this._spec = new Map(); this._overlap = new Map(); this._byname = null;
    }
    compatible(a, b) {
      const A = this.cards[a], B = this.cards[b];
      const inter = (x, y) => (x || []).some(c => (y || []).includes(c));
      if (A.cat === 'LEADER') return inter(A.colors, B.colors) || B.cat === 'LEADER';
      if (B.cat === 'LEADER') return inter(A.colors, B.colors);
      return this.leaderColorSets.some(L => (A.colors || []).some(c => L.has(c)) && (B.colors || []).some(c => L.has(c)));
    }
    spec(f) {
      if (f.names && f.names.length) return [1.0, this.ids.filter(i => namesOf(this.cards[i]).has(f.names[0])).length];
      const key = keyOf(f);
      if (!this._spec.has(key)) {
        const n = this.ids.filter(i => this.cards[i].cat !== 'LEADER' && matches(this.cards[i], f)).length;
        this._spec.set(key, [n <= 4 ? 1.0 : Math.max(0.35, 1 - 0.15 * Math.log2(n / 4)), n]);
      }
      return this._spec.get(key);
    }
    overlap(pf, cf) {
      const keys = ['cost_max', 'cost_min', 'power_max', 'power_min', 'types'];
      const p = {}, c = {};
      keys.forEach(k => { if (k in pf) p[k] = pf[k]; if (k in cf) c[k] = cf[k]; });
      if (!Object.keys(c).length) return [1.0, null];
      const key = keyOf([p, c]);
      if (!this._overlap.has(key)) {
        const pr = this.chars.filter(x => !Object.keys(p).length || matches(x, { ...p, cat: ['CHARACTER'] }));
        if (!pr.length) this._overlap.set(key, [0.0, null]);
        else {
          const both = pr.filter(x => matches(x, { ...c, cat: ['CHARACTER'] })).length;
          this._overlap.set(key, [both / pr.length, [both, pr.length]]);
        }
      }
      return this._overlap.get(key);
    }
    byName(nm, idset) {
      if (!this._byname) {
        this._byname = new Map();
        for (const i of this.ids) for (const n of namesOf(this.cards[i])) {
          if (!this._byname.has(n)) this._byname.set(n, []);
          this._byname.get(n).push(i);
        }
      }
      return (this._byname.get(nm) || []).filter(i => idset.has(i));
    }
  }

  function rng(f) {
    const out = [];
    if ('cost_max' in f && f.cost_min === f.cost_max) out.push(`cost ${f.cost_max}`);
    else {
      if ('cost_max' in f) out.push(`cost ≤ ${f.cost_max}`);
      if ('cost_min' in f) out.push(`cost ≥ ${f.cost_min}`);
    }
    if ('power_max' in f) out.push(`power ≤ ${f.power_max}`);
    if ('power_min' in f) out.push(`power ≥ ${f.power_min}`);
    if (f.types && f.types.length) out.push(f.types.map(t => '{' + t + '}').join(' or '));
    return out.join(', ') || 'any';
  }
  function quote(c, ai, kinds) {
    const a = abilities(c)[ai];
    for (const sec of ['effects', 'costs', 'conditions']) for (const r of (a[sec] || [])) if (kinds && kinds.includes(r.k)) return r.q;
    return a.q || '';
  }
  function cardLine(c) {
    const bits = [c.name];
    if (c.types && c.types.length) bits.push('{' + c.types.join('} {') + '}');
    if (c.cost != null) bits.push(`cost ${c.cost}`);
    if (c.power != null && c.cat === 'CHARACTER') bits.push(`${c.power} power`);
    return bits.join(' · ');
  }
  const KINDS_FOR = {
    opp_char_rested: ['rest'], opp_power_down: ['power'], opp_cost_down: ['cost_mod'],
    life_minus: ['life_to_hand', 'life_trash'], life_plus: ['life_add'], don_returned: ['don_minus', 'don_return'],
    don_added: ['add_don'], cards_in_trash: ['trash_hand', 'mill', 'trash_self', 'trash_own', 'own_ko', 'ko'],
    opp_char_removed: ['ko', 'bounce', 'bottom', 'opp_to_life'], own_don_active: ['don_active', 'set_active'],
  };
  const CKINDS_FOR = {
    opp_char_rested: ['ko', 'freeze', 'bounce', 'bottom', 'opp_has', 'opp_rested_ge'], opp_power_down: ['ko'],
    opp_cost_down: ['ko', 'rest', 'bounce', 'bottom'], life_low: ['life_le', 'life_less_opp', 'life_none', 'life_total_le'],
    life_high: ['life_ge'], don_returned: ['when_don_returned'], don_count: ['don_ge', 'don_any'],
    don_added: ['don_minus', 'don_return'], trash_count: ['play', 'play_self', 'add_from_trash', 'trash_ge', 'event_trash', 'place_trash_bottom'],
    opp_char_removed: ['opp_chars_le'], own_don_active: ['rest_don'],
  };
  const STATE_PAIRS = [
    ['opp_char_rested', 'opp_char_rested', 'state', (A, B, pr, cr) => `${A} rests an opponent's Character (${pr}); ${B} uses rested Characters (${cr})`],
    ['opp_power_down', 'opp_power_down', 'state', (A, B, pr, cr) => `${A} lowers an opponent's power; ${B} hits Characters by power (${cr})`],
    ['opp_cost_down', 'opp_cost_down', 'state', (A, B, pr, cr) => `${A} lowers an opponent's cost; ${B} hits Characters by cost (${cr})`],
    ['life_minus', 'life_low', 'state', (A, B) => `${A} lowers your Life; ${B} needs few Life cards`],
    ['life_plus', 'life_high', 'state', (A, B) => `${A} adds Life; ${B} needs many Life cards`],
    ['don_returned', 'don_returned', 'state', (A, B) => `${A} returns DON!! to the DON!! deck; ${B} triggers when DON!! is returned`],
    ['don_added', 'don_count', 'state', (A, B) => `${A} adds DON!!; ${B} needs DON!! on the field`],
    ['don_added', 'don_added', 'fuel', (A, B) => `${A} adds DON!!; ${B} pays DON!! −N`],
    ['cards_in_trash', 'trash_count', 'fuel', (A, B) => `${A} puts cards in the trash; ${B} uses the trash`],
    ['opp_char_removed', 'opp_char_removed', 'state', (A, B) => `${A} removes an opponent's Character; ${B} wants the opponent to have few Characters`],
    ['own_don_active', 'own_don_active', 'enable', (A, B) => `${A} sets DON!! active; ${B} rests DON!! as a cost`],
  ];
  const ANTI_PAIRS = [['life_plus', 'life_low', (A, B) => `${A} adds Life cards; ${B} needs few Life cards`]];
  const hasTiming = (c, t) => abilities(c).some(a => a.timing.includes(t));
  const GRANT_USE = {
    'Rush': c => (c.power || 0) >= 5000 || hasTiming(c, 'when_attacking') || (c.keywords || []).some(k => k === 'Double Attack' || k === 'Banish'),
    'Double Attack': c => (c.power || 0) >= 5000,
    'Banish': c => (c.power || 0) >= 5000,
    'Unblockable': c => (c.power || 0) >= 5000,
  };
  const donGated = c => abilities(c).some(a => a.gates && a.gates.don);
  const hasRestCost = c => [...toks(c, 'consumes')].some(([, t]) => t.t === 'own_rest_cost');
  const cannotBePlayedByEffects = c => [...clauses(c)].some(([, , r]) => r.k === 'cannot' && (r.what || '').includes('played by effects'));

  function leaderOk(L, r) {
    switch (r.k) {
      case 'leader_type': return (r.types || []).some(t => (L.types || []).includes(t));
      case 'leader_type_inc': return (L.types || []).some(t => t.includes(r.type_includes || ''));
      case 'leader_name': return meets(namesOf(L), r.names);
      case 'leader_multicolor': return (L.colors || []).length > 1;
      case 'leader_color': return (L.colors || []).includes(r.color);
      default: return null;
    }
  }

  // build(pool, only, focus): edges among `only` (ids; default the whole pool); with `focus`, only
  // those touching a focus card. Same rules, same order and same numbers as build_edges.build().
  function build(pool, only = null, focus = null) {
    const ir = pool.cards;
    const ids = only ? [...only].sort() : pool.ids;
    const F = focus ? new Set(focus) : null;
    const idset = new Set(ids);
    const focusIds = F ? ids.filter(i => F.has(i)) : null;
    const partners = a => (!F || F.has(a)) ? ids : focusIds;
    const best = new Map();
    const add = (typ, a, b, spec, overlap, why, qa, qb) => {
      if (a === b || (F && !F.has(a) && !F.has(b))) return;
      if (!pool.compatible(a, b)) return;
      const w = BASE[typ] * spec * overlap;
      if (Math.abs(w) < MIN_W) return;
      const e = { t: typ, a, b, w: r3(w), c: [BASE[typ], r3(spec), r3(overlap)], why, qa, qb, measured: null };
      const key = typ + '\u0000' + a + '\u0000' + b;
      const cur = best.get(key);
      if (!cur || Math.abs(cur.w) < Math.abs(e.w)) best.set(key, e);
    };
    const consumers = new Map(), focusConsumers = new Map();
    const push = (m, k, v) => { if (!m.has(k)) m.set(k, []); m.get(k).push(v); };
    for (const b of ids) for (const [ai, t] of toks(ir[b], 'consumes')) {
      push(consumers, t.t, [b, ai, t]);
      if (F && F.has(b)) push(focusConsumers, t.t, [b, ai, t]);
    }

    for (const a of ids) {
      const A = ir[a];
      const consOf = (!F || F.has(a)) ? consumers : focusConsumers;
      // ---- state / fuel / anti through tokens
      for (const [ai, pt] of toks(A, 'produces')) {
        for (const [ptok, ctok, typ, why] of STATE_PAIRS) {
          if (pt.t !== ptok) continue;
          for (const [b, bi, ct] of (consOf.get(ctok) || [])) {
            if (b === a) continue;
            let [ov, cnt] = ['opp_char_rested', 'opp_power_down', 'opp_cost_down'].includes(ptok) ? pool.overlap(pt, ct) : [1.0, null];
            if (ptok === 'opp_power_down' && !('power_max' in ct)) continue;
            if (ptok === 'opp_cost_down' && !('cost_max' in ct)) continue;
            if (ptok === 'opp_power_down' || ptok === 'opp_cost_down') ov = 1.0;
            if (ov <= 0) continue;
            if (ptok === 'cards_in_trash' && ct.types && ct.types.length && pt.types && pt.types.length && !ct.types.some(t => pt.types.includes(t))) continue;
            if (ptok === 'cards_in_trash' && !(pt.types && pt.types.length)) ov = 0.5;
            let w = why(A.name, ir[b].name, rng(pt), rng(ct));
            if (cnt && cnt[0] < cnt[1]) w += ` — ${Math.round(ov * 100)}% of the Characters ${A.name} can reach are in ${ir[b].name}'s range (${cnt[0]} of ${cnt[1]} in the card list)`;
            add(typ, a, b, 1.0, ov, w, quote(A, ai, KINDS_FOR[ptok]), quote(ir[b], bi, CKINDS_FOR[ctok]));
          }
        }
        for (const [ptok, ctok, why] of ANTI_PAIRS) {
          if (pt.t !== ptok) continue;
          for (const [b, bi] of (consOf.get(ctok) || [])) {
            if (b !== a) add('anti', a, b, 1.0, 1.0, why(A.name, ir[b].name), quote(A, ai, ['life_add']), quote(ir[b], bi, ['life_le', 'life_less_opp', 'life_none', 'life_total_le']));
          }
        }
      }

      for (const [, sec, r] of clauses(A)) {
        const f = r.f || {};
        const k = r.k;
        const hasF = Object.keys(f).length > 0;
        // ---- cheat
        if ((k === 'play' || (k === 'search' && r.verb === 'play')) && hasF && !f.self) {
          const zone = r.zone || (k === 'search' ? 'deck' : 'hand');
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a || !['CHARACTER', 'STAGE'].includes(B.cat) || !matches(B, f) || cannotBePlayedByEffects(B)) continue;
            const val = 0.4 + 0.6 * Math.min(B.cost || 0, 8) / 8;
            const [sp, n] = pool.spec(f);
            add('cheat', a, b, sp, val, `${A.name} plays ${B.name} (cost ${B.cost}) for free from your ${zone} [${rng(f)}; ${n} cards match]`, r.q, cardLine(B));
          }
        }
        // ---- tutor
        if ((k === 'search' || k === 'add_from_trash') && hasF && !f.self) {
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a || B.cat === 'LEADER' || !matches(B, f)) continue;
            const where = k === 'search' ? 'deck' : 'trash';
            const [sp, n] = pool.spec(f);
            add('tutor', a, b, sp, k === 'search' ? 1.0 : 0.7, `${A.name} finds ${B.name} in your ${where} [${informative(f) ? rng(f) : 'any card'}; ${n} cards match]`, r.q, cardLine(B));
          }
        }
        // ---- enable
        if (k === 'grant_kw' && hasF && !f.self && GRANT_USE[r.kw]) {
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a || B.cat !== 'CHARACTER' || !matches(B, f) || !GRANT_USE[r.kw](B)) continue;
            const [sp] = pool.spec(f);
            add('enable', a, b, sp, 1.0, `${A.name} gives ${B.name} [${r.kw}] (${B.name}: ${B.power} power)`, r.q, cardLine(B));
          }
        }
        if (k === 'give_don' && hasF && !f.self) {
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a || !donGated(B) || !matches(B, f)) continue;
            const ga = abilities(B).find(x => x.gates && x.gates.don);
            const [sp] = pool.spec(f);
            add('enable', a, b, sp, 1.0, `${A.name} gives DON!! to ${B.name}, which has a [DON!! x${ga.gates.don}] ability`, r.q, ga.q);
          }
        }
        if (k === 'set_active' && hasF && f.owner === 'own' && !f.self && !(f.cat || []).includes('DON')) {
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a || B.cat !== 'CHARACTER' || !matches(B, f)) continue;
            if (!hasRestCost(B) && !(B.keywords || []).includes('Blocker')) continue;
            const use = hasRestCost(B) ? 'a rest cost' : '[Blocker]';
            const [sp] = pool.spec(f);
            add('enable', a, b, sp, 1.0, `${A.name} sets ${B.name} active again; ${B.name} has ${use}`, r.q, cardLine(B));
          }
        }
        if (k === 'cost_reduce' && hasF) {
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a || (B.cost || 0) < 4 || !matches(B, f)) continue;
            const [sp] = pool.spec(f);
            add('enable', a, b, sp, 1.0, `${A.name} lowers the cost of ${B.name} (cost ${B.cost})`, r.q, cardLine(B));
          }
        }
        if (k === 'bounce' && f.owner === 'own' && !f.self) {
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a || B.cat !== 'CHARACTER' || !hasTiming(B, 'on_play') || !matches(B, f)) continue;
            const [sp] = pool.spec(f);
            add('enable', a, b, sp, 0.7, `${A.name} returns ${B.name} to your hand, so its [On Play] can be used again`, r.q, abilities(B).find(x => x.timing.includes('on_play')).q);
          }
        }
        // ---- fuel (edge B -> A: B is the fodder)
        const altNames = (f.alt && f.alt.names) || [];
        if (sec === 'costs' && k === 'trash_hand' && hasF && ((f.types && f.types.length) || (f.names && f.names.length) || altNames.length)) {
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a || !matches(B, f, true)) continue;
            const named = meets(namesOf(B), [...(f.names || []), ...altNames]);
            let sp;
            if (f.names && f.names.length) sp = 1.0;
            else { const g = { ...f }; delete g.alt; sp = pool.spec(g)[0]; }
            add('fuel', b, a, named ? 1.0 : sp, 1.0, `${B.name} is fodder for ${A.name}'s cost [${named ? B.name : rng(f)}]`, cardLine(B), r.q);
          }
        }
        if (sec === 'costs' && (k === 'own_ko' || (k === 'ko' && f.owner === 'own')) && !f.self) {
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a || B.cat !== 'CHARACTER' || !hasTiming(B, 'on_ko') || !matches(B, f)) continue;
            const [sp] = pool.spec(f);
            add('fuel', b, a, sp, 1.0, `${A.name} K.O.s your ${B.name} as a cost, which sets off its [On K.O.]`, abilities(B).find(x => x.timing.includes('on_ko')).q, r.q);
          }
        }
        // ---- named (edge B -> A: A's text names B)
        const names = new Set([...(f.names || []), ...(k !== 'leader_name' ? (r.names || []) : [])]);
        const want = (f.cat || []).filter(x => x !== 'DON');
        for (const nm of [...names].sort()) {
          for (const b of pool.byName(nm, idset)) {
            if (b !== a && (!want.length || want.includes(ir[b].cat))) add('named', b, a, 1.0, 1.0, `${A.name}'s text names [${nm}]`, cardLine(ir[b]), r.q);
          }
        }
        const types = k !== 'leader_type' ? new Set([...(f.types || []), ...(r.types || [])]) : new Set();
        if (types.size && f.owner !== 'opp' && !['search', 'play', 'add_from_trash', 'grant_kw', 'give_don', 'trash_hand'].includes(k)) {
          const sorted = [...types].sort();
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a || B.cat === 'LEADER' || !(B.types || []).some(t => types.has(t))) continue;
            const [sp] = pool.spec({ types: sorted });
            add('named', b, a, sp, 1.0, `${A.name} refers to {${sorted.join('}/{')}}, which ${B.name} has`, cardLine(B), r.q);
          }
        }
        // ---- anti: A's own "cannot"
        if (k === 'cannot' && r.who === 'own' && !/^this (?:character|leader)/i.test(r.q)) {
          const what = (r.what || '').toLowerCase();
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a) continue;
            if (what.includes('add life') && [...toks(B, 'produces')].some(([, t]) => t.t === 'life_minus'))
              add('anti', a, b, 1.0, 0.8, `${A.name} stops you adding Life cards to your hand; ${B.name} does that`, r.q, cardLine(B));
            else if (what.includes('draw') && [...clauses(B)].some(x => x[2].k === 'draw'))
              add('anti', a, b, 1.0, 0.4, `${A.name} stops you drawing by your own effects; ${B.name} draws`, r.q, cardLine(B));
            else if (what.includes('play character') && B.cat === 'CHARACTER') {
              const lim = {};
              if ('cost_min' in (r.f || {})) lim.cost_min = r.f.cost_min;
              if (Object.keys(lim).length && matches(B, { ...lim, cat: ['CHARACTER'] }))
                add('anti', a, b, 1.0, 0.5, `${A.name} stops you playing Characters like ${B.name} (${rng(lim)}) that turn`, r.q, cardLine(B));
            }
          }
        }
      }

      // ---- leader edges
      if (A.cat === 'LEADER') {
        for (const b of partners(a)) {
          const B = ir[b];
          if (b === a || B.cat === 'LEADER') continue;
          for (const [, , r] of clauses(B, ['conditions'])) {
            const ok = leaderOk(A, r);
            if (ok === null) continue;
            if (ok) add('leader', a, b, 1.0, 1.0, `${B.name} needs this Leader: “${r.q}” — ${A.name} qualifies`, cardLine(A), r.q);
            else add('anti', a, b, 1.0, 0.6, `${B.name}'s condition is never met with ${A.name}: “${r.q}”`, cardLine(A), r.q);
          }
        }
        for (const [, , r] of clauses(A)) {
          const f = r.f || {};
          if (f.owner === 'opp' || f.self || !informative(f) || !((f.types && f.types.length) || (f.names && f.names.length) || (f.type_includes && f.type_includes.length))) continue;
          for (const b of partners(a)) {
            const B = ir[b];
            if (b === a || B.cat === 'LEADER' || !matches(B, f, !(f.cat && f.cat.length))) continue;
            const [sp] = pool.spec(f);
            add('leader', a, b, sp, 1.0, `The Leader ${A.name}'s text covers ${B.name} [${rng(f)}]`, r.q, cardLine(B));
          }
        }
      }
    }

    // ---- anti: same scarce hand fodder; heavy top-end vs "3 or more Characters"
    const fodder = new Map();
    for (const a of ids) for (const [, , r] of clauses(ir[a], ['costs'])) {
      if (r.k === 'trash_hand' && r.f && r.f.types && r.f.types.length) for (const t of r.f.types) push(fodder, t, [a, r]);
    }
    const heavy = ids.filter(a => ir[a].cat === 'CHARACTER' && (ir[a].cost || 0) >= 8);
    for (const b of ids) for (const [, , r] of clauses(ir[b], ['conditions'])) {
      if (r.k !== 'count_chars' || (r.n || 0) < 3) continue;
      for (const a of heavy) {
        if (a !== b && (!F || F.has(a) || F.has(b)))
          add('anti', a, b, 1.0, 0.4, `${ir[a].name} costs ${ir[a].cost}: the turns spent on it don't add the bodies ${ir[b].name} counts (it needs ${r.n} or more Characters). A curve heuristic.`, cardLine(ir[a]), r.q);
      }
    }
    for (const [t, lst] of fodder) for (let i = 0; i < lst.length; i++) for (let j = i + 1; j < lst.length; j++) {
      const [a, ra] = lst[i], [b, rb] = lst[j];
      if (a !== b) add('anti', a, b, 1.0, 0.3, `${ir[a].name} and ${ir[b].name} both trash {${t}} cards from your hand as a cost: they compete for the same fodder`, ra.q, rb.q);
    }

    // named only where no stronger positive edge explains the pair
    const all = [...best.values()];
    const strong = new Set(all.filter(e => e.t !== 'named' && e.t !== 'anti').map(e => e.a + '\u0000' + e.b));
    const out = all.filter(e => !(e.t === 'named' && strong.has(e.a + '\u0000' + e.b)));
    const cmp = (x, y) => x < y ? -1 : x > y ? 1 : 0;
    out.sort((x, y) => cmp(x.a, y.a) || cmp(x.b, y.b) || cmp(x.t, y.t));
    return out;
  }

  // ---------------------------------------------------------------- deck-level graph helpers
  // deck weight = edge weight × sqrt(qA × qB) / 4 (a Leader counts as 4; copies capped at 4)
  function deckWeight(e, qty, ir) {
    const q = i => ir[i].cat === 'LEADER' ? 4 : Math.min(4, qty[i] || 0);
    return e.w * Math.sqrt(q(e.a) * q(e.b)) / 4;
  }

  // combo chains: paths of 2–3 positive non-named edges; score = geometric mean weight × (1 + 0.25 per extra step)
  function chains(edges, ids, top = 12) {
    const idset = new Set(ids);
    const out = new Map();
    for (const e of edges) if (e.w > 0 && e.t !== 'named' && idset.has(e.a) && idset.has(e.b)) {
      if (!out.has(e.a)) out.set(e.a, []);
      out.get(e.a).push(e);
    }
    const paths = [];
    for (const a of [...idset].sort()) for (const e1 of (out.get(a) || [])) {
      paths.push([e1]);
      for (const e2 of (out.get(e1.b) || [])) if (e2.b !== a && e2.b !== e1.b) paths.push([e1, e2]);
    }
    const score = p => Math.pow(p.reduce((s, e) => s * e.w, 1), 1 / p.length) * (1 + 0.25 * (p.length - 1));
    const keep = paths.filter(p => p.length >= 2 || p[0].t === 'state' || p[0].t === 'cheat');
    keep.sort((x, y) => score(y) - score(x));
    const seen = new Set(), res = [];
    for (const p of keep) {
      const cards = [p[0].a, ...p.map(e => e.b)];
      const key = cards.join('>');
      if (seen.has(key)) continue;
      seen.add(key);
      res.push({ cards, edges: p, types: p.map(e => e.t), score: r3(score(p)) });
      if (res.length >= top) break;
    }
    return res;
  }

  // communities by label propagation (deterministic: ids in order, ties → the smallest label)
  function communities(ids, edges, weightOf = e => e.w) {
    const nbr = new Map(ids.map(i => [i, []]));
    for (const e of edges) {
      const w = weightOf(e);
      if (w <= 0 || !nbr.has(e.a) || !nbr.has(e.b)) continue;
      nbr.get(e.a).push([e.b, w]); nbr.get(e.b).push([e.a, w]);
    }
    const label = new Map(ids.map(i => [i, i]));
    const order = [...ids].sort();
    for (let it = 0; it < 20; it++) {
      let changed = false;
      for (const i of order) {
        const score = new Map();
        for (const [j, w] of nbr.get(i)) score.set(label.get(j), (score.get(label.get(j)) || 0) + w);
        if (!score.size) continue;
        let bestL = label.get(i), bestS = score.get(bestL) || 0;
        for (const [l, s] of [...score].sort((x, y) => x[0] < y[0] ? -1 : 1)) if (s > bestS + 1e-9) { bestL = l; bestS = s; }
        if (bestL !== label.get(i)) { label.set(i, bestL); changed = true; }
      }
      if (!changed) break;
    }
    return label;
  }

  // personalized PageRank from seed cards over positive edges (seed mode's "what clusters around it")
  function personalizedPageRank(ids, edges, seeds, alpha = 0.15, iters = 40) {
    const idx = new Map(ids.map((i, k) => [i, k]));
    const outW = new Array(ids.length).fill(0);
    const adj = ids.map(() => []);
    for (const e of edges) {
      if (e.w <= 0 || !idx.has(e.a) || !idx.has(e.b)) continue;
      const a = idx.get(e.a), b = idx.get(e.b);
      adj[a].push([b, e.w]); adj[b].push([a, e.w]); outW[a] += e.w; outW[b] += e.w;
    }
    const s = new Array(ids.length).fill(0);
    const sv = seeds.filter(x => idx.has(x));
    sv.forEach(x => { s[idx.get(x)] = 1 / sv.length; });
    let p = s.slice();
    for (let it = 0; it < iters; it++) {
      const q = s.map(v => alpha * v);
      for (let a = 0; a < ids.length; a++) {
        if (!p[a]) continue;
        if (!outW[a]) { for (let k = 0; k < ids.length; k++) q[k] += (1 - alpha) * p[a] * s[k]; continue; }
        for (const [b, w] of adj[a]) q[b] += (1 - alpha) * p[a] * w / outW[a];
      }
      p = q;
    }
    return new Map(ids.map((i, k) => [i, p[k]]));
  }

  // ---------------------------------------------------------------- probability (hypergeometric)
  const lnFact = (() => { const t = [0]; for (let i = 1; i <= 200; i++) t[i] = t[i - 1] + Math.log(i); return n => t[n]; })();
  const lnChoose = (n, k) => (k < 0 || k > n) ? -Infinity : lnFact(n) - lnFact(k) - lnFact(n - k);
  // P(exactly k successes) drawing n from N with K successes
  function hyperPmf(N, K, n, k) {
    if (k < 0 || k > K || k > n || n - k > N - K) return 0;
    return Math.exp(lnChoose(K, k) + lnChoose(N - K, n - k) - lnChoose(N, n));
  }
  // P(at least k successes)
  function hyperAtLeast(N, K, n, k = 1) {
    let s = 0;
    for (let j = k; j <= Math.min(K, n); j++) s += hyperPmf(N, K, n, j);
    return Math.min(1, s);
  }
  // fractional K (copies + discounted searcher outs): linear between floor and ceil
  function atLeastOneFrac(N, K, n) {
    const lo = Math.floor(K), hi = Math.ceil(K);
    const f = x => hyperAtLeast(N, Math.min(N, x), n, 1);
    return lo === hi ? f(lo) : f(lo) + (K - lo) * (f(hi) - f(lo));
  }
  // P(at least 1 of A and at least 1 of B) for disjoint card sets: 1 − P(no A) − P(no B) + P(neither)
  function probBoth(N, Ka, Kb, n) {
    const none = K => 1 - atLeastOneFrac(N, K, n);
    return Math.max(0, Math.min(1, 1 - none(Ka) - none(Kb) + none(Ka + Kb)));
  }
  // cards seen by your turn t (rules 5-2-1-6 opening 5, 6-3-1 no draw on the first player's turn 1)
  const seenBy = (t, first) => 5 + (first ? t - 1 : t);
  // DON!! in the cost area on your turn t (rule 6-4-1: 2 a turn, 1 on the first player's first turn)
  const donBy = (t, first, cap = 10) => Math.min(cap, first ? 2 * t - 1 : 2 * t);

  // ---------------------------------------------------------------- deck metrics
  const STANDARD_BLOCKS = ['2', '3', '4', '5', 'X'];

  // the "vanilla test": power by cost, split by counter value, over every Character in the card list
  function statCurve(ir) {
    const buckets = new Map();
    for (const c of Object.values(ir)) {
      if (c.cat !== 'CHARACTER' || c.cost == null || c.power == null) continue;
      const k = c.cost + '|' + (c.counter || 0);
      if (!buckets.has(k)) buckets.set(k, []);
      buckets.get(k).push(c.power);
    }
    for (const v of buckets.values()) v.sort((a, b) => a - b);
    const median = v => v.length % 2 ? v[(v.length - 1) / 2] : (v[v.length / 2 - 1] + v[v.length / 2]) / 2;
    return {
      buckets,
      // percentile of c's power among Characters with the same cost and counter (ties count half)
      percentile(c) {
        const v = buckets.get(c.cost + '|' + (c.counter || 0));
        if (!v || c.cat !== 'CHARACTER') return null;
        const below = v.filter(p => p < c.power).length, eq = v.filter(p => p === c.power).length;
        return { pct: (below + eq / 2) / v.length, n: v.length, median: median(v) };
      },
      medianAt(cost, counter) { const v = buckets.get(cost + '|' + counter); return v ? median(v) : null; },
    };
  }

  function deckRules(leader) {
    // "Under the rules of this game ..." on the Leader: deck-building rules and DON!! deck size
    const out = { donCap: 10, onlyTypes: null, maxCost: null, maxEventCost: null, notes: [] };
    if (!leader) return out;
    for (const [, , r] of clauses(leader, ['effects'])) {
      if (r.k !== 'deck_rule') continue;
      out.notes.push(r.q);
      let m;
      if ((m = r.q.match(/DON!! deck consists of (\d+) cards/))) out.donCap = +m[1];
      if ((m = r.q.match(/can only include \{([^}]+)\} type cards/))) out.onlyTypes = [m[1]];
      if ((m = r.q.match(/cannot include cards with a cost of (\d+) or more/))) out.maxCost = +m[1] - 1;
      if ((m = r.q.match(/cannot include Events with a cost of (\d+) or more/))) out.maxEventCost = +m[1] - 1;
    }
    return out;
  }

  // legality: warnings only (like index.html's deckWarnings), plus Block / Standard and Leader rules
  function legality(ir, qty, leaderId, format, banlist) {
    const w = [];
    const L = leaderId ? ir[leaderId] : null;
    const main = Object.entries(qty).filter(([i]) => ir[i] && ir[i].cat !== 'LEADER');
    const mainQty = main.reduce((s, [, q]) => s + q, 0);
    if (!L) w.push('No Leader: a deck needs exactly 1 Leader card (rule 5-1-2).');
    if (mainQty !== 50) w.push(`Main deck has ${mainQty} cards: it must be exactly 50 (rule 5-1-2).`);
    for (const [i, q] of main) if (q > 4 && !ir[i].any_copies) w.push(`${i} ${ir[i].name}: ${q} copies (max 4, rule 5-1-2-3).`);
    if (L) for (const [i] of main) {
      const c = ir[i];
      if (c.colors.length && !c.colors.some(x => L.colors.includes(x))) w.push(`${i} ${c.name} (${c.colors.join('/')}) doesn't match the Leader's colors (rule 5-1-2-2).`);
    }
    const rules = deckRules(L);
    for (const [i] of main) {
      const c = ir[i];
      if (rules.onlyTypes && !(c.types || []).some(t => rules.onlyTypes.includes(t))) w.push(`${i} ${c.name}: the Leader allows only {${rules.onlyTypes.join('}/{')}} cards.`);
      if (rules.maxCost != null && (c.cost || 0) > rules.maxCost) w.push(`${i} ${c.name}: the Leader allows no cards with a cost of ${rules.maxCost + 1} or more.`);
      if (rules.maxEventCost != null && c.cat === 'EVENT' && (c.cost || 0) > rules.maxEventCost) w.push(`${i} ${c.name}: the Leader allows no Events with a cost of ${rules.maxEventCost + 1} or more.`);
    }
    if (format === 'standard') for (const [i] of [...main, ...(L ? [[leaderId]] : [])]) {
      const c = ir[i];
      if (!(c.legalBlocks || c.blocks || []).some(b => STANDARD_BLOCKS.includes(b))) w.push(`${i} ${c.name}: not legal in Standard (Block ${(c.blocks || []).join('/')}).`);
    }
    if (banlist === null) w.push('Ban list not checked (no ban-list data yet).');
    return w;
  }

  // removal reach of an effect: [kind, cost reach, power reach, what it needs]
  const REMOVAL = { ko: 'K.O.', bounce: 'Return to hand', bottom: 'Bottom of deck', opp_to_life: 'To their Life', trash_opp: 'Trash', rest: 'Rest', freeze: 'Freeze', power: 'Power −', cost_mod: 'Cost −' };
  function removalEffects(c) {
    const out = [];
    abilities(c).forEach((a, ai) => {
      if (a.timing.includes('keyword')) return;
      for (const r of (a.effects || [])) {
        const f = r.f || {};
        const opp = f.owner === 'opp' || (f.owner == null && !f.self);
        if (!REMOVAL[r.k] || !opp) continue;
        if ((r.k === 'power' || r.k === 'cost_mod') && r.sign !== '-') continue;
        if (r.k === 'rest' && (f.cat || []).includes('DON')) continue;
        if ((f.cat || []).length && !(f.cat || []).includes('CHARACTER')) continue;
        const donCost = (a.costs || []).reduce((s, x) => s + (x.k === 'rest_don' ? (x.n || 0) : 0) + (x.k === 'don_minus' ? (x.n || 0) : 0), 0);
        out.push({ kind: r.k, label: REMOVAL[r.k], costMax: f.cost_max != null ? f.cost_max : (f.cost_min != null ? 99 : 99), costMin: f.cost_min || 0,
          powerMax: f.power_max != null ? f.power_max : Infinity, rested: f.state === 'rested', n: r.n, timing: a.timing, gate: (a.gates || {}).don || 0, donCost, q: r.q });
      }
    });
    return out;
  }

  // the seven radar axes (0–100); each formula is in RADAR_HELP and PROJECT_GUIDE.md §18
  // full marks for each axis: set near the top of the raw values over the 29 saved decks (Dec 2026), so a
  // typical deck lands near the middle instead of every deck pinning at 100
  const RADAR_FULL = { 'Early pressure': 36, 'Defense': 80, 'Removal reach': 18, 'Card advantage': 44, 'Consistency': 15, 'Reach / finish': 14, 'Resilience': 24 };
  const RADAR_HELP = {
    'Early pressure': 'Copies of Characters with cost ≤ 4 (Rush ones count double). Full marks at 36.',
    'Defense': 'Total counter in the deck in thousands (Characters\' Counter + Counter Events\' boost) + 1.5 per Blocker copy. Full marks at 80.',
    'Removal reach': 'Per copy of a removal card: its best reach as cost ≤ N ÷ 10 (no limit = 1; rest / freeze count half). Full marks at 18.',
    'Card advantage': 'Per copy: cards drawn + 1 per search or trash-to-hand − cards it trashes from your hand. Full marks at 44.',
    'Consistency': 'Σ over searcher copies of P(a hit) (look at N, hypergeometric) + copies of 4-of non-searchers ÷ 8. Full marks at 15.',
    'Reach / finish': 'Copies with Rush, Double Attack, Banish or Unblockable (printed or self-granted), or that trash an opponent\'s Life. Full marks at 14.',
    'Resilience': 'Copies with [On K.O.], play-from-trash, add-from-trash, or protection (cannot be K.O.\'d / "instead"). Full marks at 24.',
  };

  function searchHits(ir, qty, id) {
    // each search clause of card id: P(at least one hit) when looking at N cards of a 49-card deck
    const out = [];
    for (const [, , r] of clauses(ir[id], ['effects'])) {
      if (r.k !== 'search' || !r.f) continue;
      const K = Object.entries(qty).filter(([i]) => i !== id && ir[i].cat !== 'LEADER' && matches(ir[i], r.f)).reduce((s, [, q]) => s + Math.min(4, q), 0);
      const n = r.n || 0;
      out.push({ q: r.q, look: n, K, p: n ? hyperAtLeast(49, K, n, 1) : 0, hits: Object.keys(qty).filter(i => i !== id && ir[i].cat !== 'LEADER' && matches(ir[i], r.f)) });
    }
    return out;
  }

  function metrics(ir, qty, leaderId, edges, curve) {
    const ids = Object.keys(qty).filter(i => ir[i] && ir[i].cat !== 'LEADER');
    const copies = i => Math.min(4, qty[i] || 0);
    const L = leaderId ? ir[leaderId] : null;
    const rules = deckRules(L);
    const N = ids.reduce((s, i) => s + qty[i], 0) || 50;
    // curve vs DON!!
    const curveCounts = {};
    ids.forEach(i => { const c = ir[i].cost || 0; curveCounts[c] = (curveCounts[c] || 0) + qty[i]; });
    const turns = [1, 2, 3, 4, 5, 6, 7];
    const don = { first: turns.map(t => donBy(t, true, rules.donCap)), second: turns.map(t => donBy(t, false, rules.donCap)) };
    // attack thresholds: an attack wins at power >= the target's (rule 7-1-4-1); each given DON!! is +1000 (6-5-5-2).
    // To force k counter vs a 5000 Leader the attacker needs 5000 + k (the defender must end above it).
    const thresholds = [0, 1000, 2000, 4000].map(k => ({ force: k, need: 5000 + k }));
    const bodies = [...(L ? [leaderId] : []), ...ids.filter(i => ir[i].cat === 'CHARACTER')].map(i => ({ id: i, power: ir[i].power || 0, cost: ir[i].cost }));
    // defense
    const cnt = { c2000: 0, c1000: 0, events: 0, total: 0, blockers: 0 };
    ids.forEach(i => {
      const c = ir[i], q = qty[i];
      if (c.cat === 'CHARACTER' && c.counter === 2000) cnt.c2000 += q;
      if (c.cat === 'CHARACTER' && c.counter === 1000) cnt.c1000 += q;
      if (c.cat === 'EVENT' && c.counter) cnt.events += q;
      cnt.total += (c.counter || 0) * q;
      if ((c.keywords || []).includes('Blocker')) cnt.blockers += q;
    });
    const counterInHand = turns.map(t => ({ t, first: cnt.total * seenBy(t, true) / N, second: cnt.total * seenBy(t, false) / N }));
    const life = L ? (L.life || 0) : 0;
    const trig = ids.filter(i => ir[i].has_trigger).reduce((s, i) => s + qty[i], 0);
    // removal coverage: cost columns 0..10 → cards that reach it
    const removal = ids.flatMap(i => removalEffects(ir[i]).map(r => ({ ...r, id: i, copies: copies(i), playCost: ir[i].cost })));
    if (L) removal.push(...removalEffects(L).map(r => ({ ...r, id: leaderId, copies: 1, playCost: 0 })));
    // consistency
    const searchers = ids.filter(i => (ir[i].roles || []).includes('searcher')).map(i => ({ id: i, copies: copies(i), hits: searchHits(ir, qty, i) }));
    // radar
    const effs = c => [...clauses(c, ['effects'])].map(x => x[2]);
    const axis = {};
    axis['Early pressure'] = ids.filter(i => ir[i].cat === 'CHARACTER' && (ir[i].cost || 0) <= 4)
      .reduce((s, i) => s + copies(i) * (((ir[i].keywords || []).some(k => k.startsWith('Rush'))) ? 2 : 1), 0);
    axis['Defense'] = cnt.total / 1000 + 1.5 * cnt.blockers;
    axis['Removal reach'] = ids.reduce((s, i) => {
      const rs = removalEffects(ir[i]);
      if (!rs.length) return s;
      const reach = Math.max(...rs.map(r => (r.costMax >= 99 ? 1 : Math.min(1, r.costMax / 10)) * (r.kind === 'rest' || r.kind === 'freeze' ? 0.5 : 1)));
      return s + copies(i) * reach;
    }, 0);
    axis['Card advantage'] = ids.reduce((s, i) => {
      const e = effs(ir[i]);
      const g = e.reduce((x, r) => x + (r.k === 'draw' ? (r.n || 1) : 0) + (r.k === 'search' || r.k === 'add_from_trash' ? 1 : 0) - (r.k === 'trash_hand' ? (r.n || 0) : 0), 0);
      return s + copies(i) * Math.max(0, g);
    }, 0);
    axis['Consistency'] = (searchers.reduce((s, x) => s + x.copies * (x.hits.length ? Math.max(...x.hits.map(h => h.p)) : 0), 0) +
      ids.filter(i => qty[i] >= 4 && !(ir[i].roles || []).includes('searcher')).length / 8);
    axis['Reach / finish'] = ids.filter(i => (ir[i].keywords || []).some(k => ['Rush', 'Rush: Character', 'Double Attack', 'Banish', 'Unblockable'].includes(k)) ||
      effs(ir[i]).some(r => (r.k === 'grant_kw' && (r.f || {}).self && ['Rush', 'Double Attack', 'Banish', 'Unblockable'].includes(r.kw)) || r.k === 'opp_life_trash'))
      .reduce((s, i) => s + copies(i), 0);
    axis['Resilience'] = ids.filter(i => hasTiming(ir[i], 'on_ko') || effs(ir[i]).some(r => r.k === 'add_from_trash' || r.k === 'protect' || r.k === 'replace' ||
      ((r.k === 'play' || r.k === 'play_self') && (r.zone || '').includes('trash'))))
      .reduce((s, i) => s + copies(i), 0);
    const radar = Object.fromEntries(Object.entries(axis).map(([k, v]) => [k, Math.round(100 * Math.min(1, v / RADAR_FULL[k]))]));
    // stat efficiency
    const stats = ids.filter(i => ir[i].cat === 'CHARACTER').map(i => ({ id: i, ...(curve.percentile(ir[i]) || {}) }));
    return { N, curveCounts, don, turns, thresholds, bodies, counters: cnt, counterInHand, life, triggers: { count: trig, inLife: life * trig / N },
      removal, searchers, radar, radarRaw: axis, stats, rules };
  }

  // combo assembly: P(at least one A and one B seen by turn t); searchers that can find A (or B) add
  // their copies × their hit chance as extra outs
  function comboOdds(ir, qty, a, b, edges) {
    const outs = x => {
      let k = Math.min(4, qty[x] || 0);
      for (const e of edges) if (e.t === 'tutor' && e.b === x && qty[e.a]) {
        const hit = searchHits(ir, qty, e.a).find(h => h.hits.includes(x));
        if (hit) k += Math.min(4, qty[e.a]) * hit.p / Math.max(1, hit.hits.length);
      }
      return k;
    };
    const Ka = outs(a), Kb = outs(b);
    const lead = ir[a].cat === 'LEADER' || ir[b].cat === 'LEADER';
    return [1, 2, 3, 4, 5, 6].map(t => ({ t,
      first: lead ? atLeastOneFrac(50, ir[a].cat === 'LEADER' ? Kb : Ka, seenBy(t, true)) : probBoth(50, Ka, Kb, seenBy(t, true)),
      second: lead ? atLeastOneFrac(50, ir[a].cat === 'LEADER' ? Kb : Ka, seenBy(t, false)) : probBoth(50, Ka, Kb, seenBy(t, false)) }));
  }

  return { BASE, MIN_W, EDGE_TYPES, Pool, build, matches, informative, rng, cardLine, deckWeight, chains, communities, personalizedPageRank,
    hyperPmf, hyperAtLeast, atLeastOneFrac, probBoth, seenBy, donBy, statCurve, deckRules, legality, removalEffects, metrics, searchHits,
    comboOdds, RADAR_HELP, RADAR_FULL, REMOVAL, STANDARD_BLOCKS, clauses, abilities, leaderOk };
});
