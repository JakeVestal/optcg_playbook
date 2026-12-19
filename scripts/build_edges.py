#!/usr/bin/env python3
"""Interaction edges for Deck Lab: data/card_effects.json -> data/card_edges.json (nightly, after
parse_effects.py).

An edge is typed, directed and explainable: card A does something that card B uses.

  state   A produces a game state B consumes         Camie rests a Character -> Megalo K.O.s rested ones
  tutor   A searches for / returns cards matching B  "Look at 5 ... add a {Fish-Man} card"
  cheat   A plays B for free                         "Play up to 1 {Animal} Character with a cost of 3 or less"
  enable  A grants B a keyword / DON!! / restand / a lower cost, where B has a use for it
  named   B's text names A (or A's {Type}) and no stronger edge explains the pair
  leader  the Leader's text references the card, or the card's condition needs this Leader
  fuel    A supplies a cost that B pays             a {Fish-Man} card for Vander Decken's trash cost
  anti    A and B work against each other (negative weight): A adds Life while B needs low Life;
          both need the same hand fodder; A forbids what B does; a Leader condition that isn't met

weight = base(type) x spec x overlap, each part stored (`w`, `c`: [base, spec, overlap]) so the page
can show the formula. The deck page multiplies by copies: sqrt(qA x qB) / 4 (a Leader counts as 4).
  * spec: how specific the link is. A filter that matches n cards of the pool: 1 for n <= 4, falling
    with log2(n / 4) to a floor of 0.35 (a broad "{Straw Hat Crew} card" search is a weaker link
    than a named one). Name references are always 1.
  * overlap: for state edges whose two sides both filter the opponent's Characters (rest cost <= 2,
    K.O. rested power <= 8000), the share of the Characters in the producer's range that are also in
    the consumer's range, over every Character in the card list. 0 -> no edge.
`measured` is reserved for simulation results and is always null for now.

Every quote in an edge (`qa`, `qb`) is a clause from data/card_effects.json, which keeps exact
source spans of data/cards.csv. Pairs no legal Leader could play together get no edge.

Run: python3 scripts/build_edges.py Zoro Yves-Franky   (prints each saved deck's edges and combo chains)
     python3 scripts/build_edges.py           (pool-wide edge counts; --write also writes data/card_edges.json)
"""
import collections, datetime, json, math, os, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IR_FILE = ROOT / "data" / "card_effects.json"
OUT = ROOT / "data" / "card_edges.json"
STATES = ROOT / "saved_states"
MIN_KEEP_RATIO = 0.80          # refuse to write if the edge count collapses below 80% of the last file
EDGE_VERSION = 1

BASE = {"state": 1.0, "cheat": 1.0, "tutor": 0.7, "enable": 0.6, "leader": 0.8, "named": 0.5, "fuel": 0.5, "anti": -0.6}
MIN_W = 0.12                   # edges lighter than this are dropped (|weight|)

# ---------------------------------------------------------------- loading


def load_ir(path=IR_FILE):
    return json.loads(Path(path).read_text(encoding="utf-8"))["cards"]


def abilities(c):
    return c.get("abilities", [])


def clauses(c, sections=("conditions", "costs", "effects")):
    """(ability_index, section, record) for every parsed clause of a card."""
    for ai, a in enumerate(abilities(c)):
        for sec in sections:
            for r in a.get(sec, []):
                yield ai, sec, r


def toks(c, side):
    """(ability_index, token) for every produced / consumed token."""
    for ai, a in enumerate(abilities(c)):
        for t in a.get(side, []):
            yield ai, t

# ---------------------------------------------------------------- filters


def names_of(c):
    return {c["name"], *c.get("aliases", [])}


def matches(c, f, *, any_cat=False):
    """Does card c satisfy target filter f (as parsed by parse_effects.parse_filter)?"""
    if not f:
        return False
    if f.get("any"):                         # "X cards or Y cards"
        return any(matches(c, g, any_cat=any_cat) for g in f["any"])
    cats = [x for x in f.get("cat", []) if x != "DON"]
    if cats and c["cat"] not in cats and not any_cat:
        return False
    if f.get("names") and not (names_of(c) & set(f["names"])):
        alt = f.get("alt")
        if not (alt and alt.get("names") and names_of(c) & set(alt["names"])):
            return False
    if f.get("not_names") and names_of(c) & set(f["not_names"]):
        return False
    types = f.get("types")
    if types:
        have = set(c.get("types", []))
        ok = have.issuperset(types) if f.get("types_all") else bool(have & set(types))
        alt = f.get("alt")
        if not ok and alt and alt.get("names") and names_of(c) & set(alt["names"]):
            ok = True
        if not ok:
            return False
    if f.get("type_includes") and not any(inc in t for inc in f["type_includes"] for t in c.get("types", [])):
        return False
    cost = c.get("cost")
    if "cost_max" in f and (cost is None or cost > f["cost_max"]):
        return False
    if "cost_min" in f and (cost is None or cost < f["cost_min"]):
        return False
    pw = c.get("power")
    if "power_max" in f and (pw is None or pw > f["power_max"]):
        return False
    if "power_min" in f and (pw is None or pw < f["power_min"]):
        return False
    if f.get("colors") and not set(f["colors"]) & set(c.get("colors", [])):
        return False
    if f.get("has_trigger") and not c.get("has_trigger"):
        return False
    if f.get("no_counter") and c.get("counter"):
        return False
    if f.get("attr") and not any(a in (c.get("attr") or "") for a in f["attr"]):
        return False
    if f.get("multicolor") and len(c.get("colors", [])) < 2:
        return False
    return True


def informative(f):
    """A filter that says something about the card beyond 'a Character' (worth an edge)."""
    if f.get("any"):
        return any(informative(g) for g in f["any"])
    return any(k in f for k in ("types", "names", "type_includes", "colors", "attr", "has_trigger", "cost_max", "cost_min", "power_max", "power_min"))

# ---------------------------------------------------------------- graph


class Pool:
    def __init__(self, ir):
        self.cards = ir
        self.ids = sorted(ir)
        self.leaders = [i for i in self.ids if ir[i]["cat"] == "LEADER"]
        self.chars = [ir[i] for i in self.ids if ir[i]["cat"] == "CHARACTER"]
        combos = {frozenset(ir[l]["colors"]) for l in self.leaders if ir[l]["colors"]}
        self.leader_color_sets = combos
        self._spec = {}
        self._overlap = {}

    def compatible(self, a, b):
        """Some Leader could run both cards (every card shares a color with the Leader)."""
        A, B = self.cards[a], self.cards[b]
        if A["cat"] == "LEADER":
            return bool(set(A["colors"]) & set(B["colors"])) or B["cat"] == "LEADER"
        if B["cat"] == "LEADER":
            return bool(set(A["colors"]) & set(B["colors"]))
        ca, cb = set(A["colors"]), set(B["colors"])
        return any(L & ca and L & cb for L in self.leader_color_sets)

    def spec(self, f):
        """Specificity of a filter: 1 for <= 4 matching cards, down to 0.35 for broad filters."""
        if f.get("names"):
            return 1.0, sum(1 for i in self.ids if f["names"][0] in names_of(self.cards[i]))
        key = json.dumps(f, sort_keys=True)
        if key not in self._spec:
            n = sum(1 for i in self.ids if self.cards[i]["cat"] != "LEADER" and matches(self.cards[i], f))
            self._spec[key] = (1.0 if n <= 4 else max(0.35, 1 - 0.15 * math.log2(n / 4)), n)
        return self._spec[key]

    def overlap(self, pf, cf):
        """Share of opponent Characters in producer range pf that are also in consumer range cf."""
        keys = ("cost_max", "cost_min", "power_max", "power_min", "types")
        p = {k: pf[k] for k in keys if k in pf}
        c = {k: cf[k] for k in keys if k in cf}
        if not c:
            return 1.0, None
        key = json.dumps([p, c], sort_keys=True)
        if key not in self._overlap:
            self._overlap[key] = self._overlap_calc(p, c)
        return self._overlap[key]

    def _overlap_calc(self, p, c):
        pr = [x for x in self.chars if not p or matches(x, {**p, "cat": ["CHARACTER"]})]
        if not pr:
            return 0.0, None
        both = sum(1 for x in pr if matches(x, {**c, "cat": ["CHARACTER"]}))
        return both / len(pr), (both, len(pr))


def rng(f):
    """'cost <= 2', 'power <= 8000' ... for explanations."""
    out = []
    if "cost_max" in f and f.get("cost_min") == f["cost_max"]:
        out.append(f"cost {f['cost_max']}")
    else:
        if "cost_max" in f:
            out.append(f"cost ≤ {f['cost_max']}")
        if "cost_min" in f:
            out.append(f"cost ≥ {f['cost_min']}")
    if "power_max" in f:
        out.append(f"power ≤ {f['power_max']}")
    if "power_min" in f:
        out.append(f"power ≥ {f['power_min']}")
    if f.get("types"):
        out.append(" or ".join("{" + t + "}" for t in f["types"]))
    return ", ".join(out) or "any"


def quote(c, ai, kinds=None, token=None):
    """The clause(s) of ability ai that carry this link."""
    a = abilities(c)[ai]
    for sec in ("effects", "costs", "conditions"):
        for r in a.get(sec, []):
            if kinds and r["k"] in kinds:
                return r["q"]
    return a.get("q", "")


class Edges:
    def __init__(self, pool, focus=None):
        self.pool = pool
        self.focus = focus      # None, or a set: keep only edges touching it
        self.best = {}          # (type, a, b) -> edge

    def add(self, typ, a, b, spec, overlap, why, qa, qb):
        if a == b or (self.focus is not None and a not in self.focus and b not in self.focus):
            return
        if not self.pool.compatible(a, b):
            return
        w = BASE[typ] * spec * overlap
        if abs(w) < MIN_W:
            return
        e = {"t": typ, "a": a, "b": b, "w": round(w, 3), "c": [BASE[typ], round(spec, 3), round(overlap, 3)],
             "why": why, "qa": qa, "qb": qb, "measured": None}
        key = (typ, a, b)
        if key not in self.best or abs(self.best[key]["w"]) < abs(e["w"]):
            self.best[key] = e

    def finish(self):
        # named only where no stronger positive edge already explains the pair
        strong = {(e["a"], e["b"]) for e in self.best.values() if e["t"] not in ("named", "anti")}
        out = [e for e in self.best.values() if not (e["t"] == "named" and (e["a"], e["b"]) in strong)]
        out.sort(key=lambda e: (e["a"], e["b"], e["t"]))
        return out

# ---------------------------------------------------------------- rules

# producer token -> consumer token: (edge type, explanation)
STATE_PAIRS = [
    ("opp_char_rested", "opp_char_rested", "state", "{A} rests an opponent's Character ({pr}); {B} uses rested Characters ({cr})"),
    ("opp_power_down", "opp_power_down", "state", "{A} lowers an opponent's power; {B} hits Characters by power ({cr})"),
    ("opp_cost_down", "opp_cost_down", "state", "{A} lowers an opponent's cost; {B} hits Characters by cost ({cr})"),
    ("life_minus", "life_low", "state", "{A} lowers your Life; {B} needs few Life cards"),
    ("life_plus", "life_high", "state", "{A} adds Life; {B} needs many Life cards"),
    ("don_returned", "don_returned", "state", "{A} returns DON!! to the DON!! deck; {B} triggers when DON!! is returned"),
    ("don_added", "don_count", "state", "{A} adds DON!!; {B} needs DON!! on the field"),
    ("don_added", "don_added", "fuel", "{A} adds DON!!; {B} pays DON!! −N"),
    ("cards_in_trash", "trash_count", "fuel", "{A} puts cards in the trash; {B} uses the trash"),
    ("opp_char_removed", "opp_char_removed", "state", "{A} removes an opponent's Character; {B} wants the opponent to have few Characters"),
    ("own_don_active", "own_don_active", "enable", "{A} sets DON!! active; {B} rests DON!! as a cost"),
]
ANTI_PAIRS = [
    ("life_plus", "life_low", "{A} adds Life cards; {B} needs few Life cards"),
]
GRANT_USE = {
    "Rush": lambda c: (c.get("power") or 0) >= 5000 or any("when_attacking" in a["timing"] for a in abilities(c)) or bool({"Double Attack", "Banish"} & set(c.get("keywords", []))),
    "Double Attack": lambda c: (c.get("power") or 0) >= 5000,
    "Banish": lambda c: (c.get("power") or 0) >= 5000,
    "Unblockable": lambda c: (c.get("power") or 0) >= 5000,
}


def has_on_play(c):
    return any("on_play" in a["timing"] for a in abilities(c))


def has_on_ko(c):
    return any("on_ko" in a["timing"] for a in abilities(c))


def don_gated(c):
    return any(a.get("gates", {}).get("don") for a in abilities(c))


def has_rest_cost(c):
    return any(t["t"] == "own_rest_cost" for _, t in toks(c, "consumes"))


def cannot_be_played_by_effects(c):
    return any(r["k"] == "cannot" and "played by effects" in r.get("what", "") for _, _, r in clauses(c))


def build(pool, only=None, focus=None):
    """All edges among `only` (a set of ids; default the whole pool). With `focus` (a set), only the
    edges that touch a focus card: e.g. a deck's links to every other legal card (ghost nodes).
    deck-lab-engine.js build() is a line-for-line port: keep the two identical
    (scripts/test_edges_parity.py)."""
    ir = pool.cards
    ids = sorted(only) if only else pool.ids
    focus = set(focus) if focus is not None else None
    E = Edges(pool, focus)
    idset = set(ids)
    focus_ids = [i for i in ids if i in focus] if focus is not None else None

    def partners(a):
        """The cards a can form a kept edge with (all of them, or the focus cards)."""
        return ids if focus is None or a in focus else focus_ids

    # index consumers by token (all of them, and the focus cards' alone)
    consumers = collections.defaultdict(list)
    focus_consumers = collections.defaultdict(list)
    for b in ids:
        for ai, t in toks(ir[b], "consumes"):
            consumers[t["t"]].append((b, ai, t))
            if focus is not None and b in focus:
                focus_consumers[t["t"]].append((b, ai, t))

    for a in ids:
        A = ir[a]
        cons_of = consumers if focus is None or a in focus else focus_consumers
        # ---- state / fuel / anti through tokens
        for ai, pt in toks(A, "produces"):
            for ptok, ctok, typ, why in STATE_PAIRS:
                if pt["t"] != ptok:
                    continue
                for b, bi, ct in cons_of.get(ctok, []):
                    if b == a:
                        continue
                    ov, cnt = (pool.overlap(pt, ct) if ptok in ("opp_char_rested", "opp_power_down", "opp_cost_down") else (1.0, None))
                    if ptok == "opp_power_down" and "power_max" not in ct:
                        continue
                    if ptok == "opp_cost_down" and "cost_max" not in ct:
                        continue
                    if ptok in ("opp_power_down", "opp_cost_down"):
                        ov = 1.0                    # lowering power / cost widens the consumer's reach
                    if ov <= 0:
                        continue
                    if ptok == "cards_in_trash" and ct.get("types") and pt.get("types") and not set(ct["types"]) & set(pt["types"]):
                        continue                    # trashes {Fish-Man}, uses {Navy} from the trash: no link
                    if ptok == "cards_in_trash" and not pt.get("types"):
                        ov = 0.5                    # any card trashed: a loose link to a trash payoff
                    w_why = why.format(A=A["name"], B=ir[b]["name"], pr=rng(pt), cr=rng(ct))
                    if cnt and cnt[0] < cnt[1]:
                        w_why += f" — {ov:.0%} of the Characters {A['name']} can reach are in {ir[b]['name']}'s range ({cnt[0]} of {cnt[1]} in the card list)"
                    E.add(typ, a, b, 1.0, ov, w_why, quote(A, ai, kinds=_kinds_for(ptok)), quote(ir[b], bi, kinds=_ckinds_for(ctok)))
            for ptok, ctok, why in ANTI_PAIRS:
                if pt["t"] != ptok:
                    continue
                for b, bi, ct in cons_of.get(ctok, []):
                    if b != a:
                        E.add("anti", a, b, 1.0, 1.0, why.format(A=A["name"], B=ir[b]["name"]),
                              quote(A, ai, kinds=("life_add",)), quote(ir[b], bi, kinds=("life_le", "life_less_opp", "life_none", "life_total_le")))

        for ai, sec, r in clauses(A):
            f = r.get("f") or {}
            k = r["k"]
            # ---- cheat: A plays B
            if (k == "play" or (k == "search" and r.get("verb") == "play")) and f and not f.get("self"):
                zone = r.get("zone") or ("deck" if k == "search" else "hand")
                for b in partners(a):
                    B = ir[b]
                    if b == a or B["cat"] not in ("CHARACTER", "STAGE") or not matches(B, f) or cannot_be_played_by_effects(B):
                        continue
                    val = 0.4 + 0.6 * min(B.get("cost") or 0, 8) / 8
                    sp, n = pool.spec(f)   # lazily: only once a partner matched (cached per filter)
                    E.add("cheat", a, b, sp, val, f"{A['name']} plays {B['name']} (cost {B.get('cost')}) for free from your {zone} [{rng(f)}; {n} cards match]",
                          r["q"], _card_line(B))
            # ---- tutor: A searches B / returns B from trash
            if k in ("search", "add_from_trash") and f and not f.get("self"):
                for b in partners(a):
                    B = ir[b]
                    if b == a or B["cat"] == "LEADER" or not matches(B, f):
                        continue
                    where = "deck" if k == "search" else "trash"
                    sp, n = pool.spec(f)   # lazily: only once a partner matched (cached per filter)
                    E.add("tutor", a, b, sp, 1.0 if k == "search" else 0.7,
                          f"{A['name']} finds {B['name']} in your {where} [{rng(f) if informative(f) else 'any card'}; {n} cards match]",
                          r["q"], _card_line(B))
            # ---- enable: keyword grants, DON!! given, restand, cost reduction
            if k == "grant_kw" and f and not f.get("self") and r.get("kw") in GRANT_USE:
                for b in partners(a):
                    B = ir[b]
                    if b == a or B["cat"] != "CHARACTER" or not matches(B, f) or not GRANT_USE[r["kw"]](B):
                        continue
                    sp, n = pool.spec(f)   # lazily: only once a partner matched (cached per filter)
                    E.add("enable", a, b, sp, 1.0, f"{A['name']} gives {B['name']} [{r['kw']}] ({B['name']}: {B.get('power')} power)", r["q"], _card_line(B))
            if k == "give_don" and f and not f.get("self"):
                for b in partners(a):
                    B = ir[b]
                    if b == a or not don_gated(B) or not matches(B, f):
                        continue
                    gate = next(x["gates"]["don"] for x in abilities(B) if x.get("gates", {}).get("don"))
                    sp, n = pool.spec(f)   # lazily: only once a partner matched (cached per filter)
                    E.add("enable", a, b, sp, 1.0, f"{A['name']} gives DON!! to {B['name']}, which has a [DON!! x{gate}] ability",
                          r["q"], next(x["q"] for x in abilities(B) if x.get("gates", {}).get("don")))
            if k == "set_active" and f and f.get("owner") == "own" and not f.get("self") and "DON" not in f.get("cat", []):
                for b in partners(a):
                    B = ir[b]
                    if b == a or B["cat"] != "CHARACTER" or not matches(B, f):
                        continue
                    if not has_rest_cost(B) and "Blocker" not in B.get("keywords", []):
                        continue
                    use = "a rest cost" if has_rest_cost(B) else "[Blocker]"
                    sp, n = pool.spec(f)   # lazily: only once a partner matched (cached per filter)
                    E.add("enable", a, b, sp, 1.0, f"{A['name']} sets {B['name']} active again; {B['name']} has {use}", r["q"], _card_line(B))
            if k == "cost_reduce" and f:
                for b in partners(a):
                    B = ir[b]
                    if b == a or (B.get("cost") or 0) < 4 or not matches(B, f):
                        continue
                    sp, n = pool.spec(f)   # lazily: only once a partner matched (cached per filter)
                    E.add("enable", a, b, sp, 1.0, f"{A['name']} lowers the cost of {B['name']} (cost {B.get('cost')})", r["q"], _card_line(B))
            if k == "bounce" and f.get("owner") == "own" and not f.get("self"):
                for b in partners(a):
                    B = ir[b]
                    if b == a or B["cat"] != "CHARACTER" or not has_on_play(B) or not matches(B, f):
                        continue
                    sp, n = pool.spec(f)   # lazily: only once a partner matched (cached per filter)
                    E.add("enable", a, b, sp, 0.7, f"{A['name']} returns {B['name']} to your hand, so its [On Play] can be used again",
                          r["q"], next(x["q"] for x in abilities(B) if "on_play" in x["timing"]))
            # ---- fuel: A is the fodder B's cost asks for (typed or named)
            if sec == "costs" and k == "trash_hand" and f and (f.get("types") or f.get("names") or (f.get("alt") or {}).get("names")):
                for b in partners(a):              # here the edge runs B -> A (B is the fodder)
                    B = ir[b]
                    if b == a or not matches(B, f, any_cat=True):
                        continue
                    named = bool(set(f.get("names", []) + (f.get("alt") or {}).get("names", [])) & names_of(B))
                    sp, n = pool.spec({x: y for x, y in f.items() if x != "alt"}) if not f.get("names") else (1.0, 1)   # lazily: only once a partner matched (cached per filter)
                    E.add("fuel", b, a, 1.0 if named else sp, 1.0, f"{B['name']} is fodder for {A['name']}'s cost [{rng(f) if not named else B['name']}]",
                          _card_line(B), r["q"])
            if sec == "costs" and (k == "own_ko" or (k == "ko" and f.get("owner") == "own")) and not f.get("self"):
                for b in partners(a):
                    B = ir[b]
                    if b == a or B["cat"] != "CHARACTER" or not has_on_ko(B) or not matches(B, f):
                        continue
                    sp, n = pool.spec(f)   # lazily: only once a partner matched (cached per filter)
                    E.add("fuel", b, a, sp, 1.0, f"{A['name']} K.O.s your {B['name']} as a cost, which sets off its [On K.O.]",
                          next(x["q"] for x in abilities(B) if "on_ko" in x["timing"]), r["q"])
            # ---- named: B's text names A  (edge A -> B, handled from B's side)
            # a [Name] in a Leader condition ("If your Leader is [Zoro]") or a Leader-only target is a
            # Leader link (handled below), not a reference to the Character of that name
            names = set(f.get("names", [])) | (set(r.get("names", [])) if k != "leader_name" else set())
            want = [x for x in f.get("cat", []) if x != "DON"]
            for nm in sorted(names):
                for b in by_name(pool, nm, idset):
                    if b != a and (not want or ir[b]["cat"] in want):
                        E.add("named", b, a, 1.0, 1.0, f"{A['name']}'s text names [{nm}]", _card_line(ir[b]), r["q"])
            types = set(f.get("types", [])) | set(r.get("types", [])) if k not in ("leader_type",) else set()
            if types and f.get("owner") != "opp" and k not in ("search", "play", "add_from_trash", "grant_kw", "give_don", "trash_hand"):
                for b in partners(a):
                    B = ir[b]
                    if b == a or B["cat"] == "LEADER" or not set(B.get("types", [])) & types:
                        continue
                    sp, n = pool.spec({"types": sorted(types)})   # lazily: only once a partner matched (cached per filter)
                    E.add("named", b, a, sp, 1.0, f"{A['name']} refers to {{{'}/{'.join(sorted(types))}}}, which {B['name']} has", _card_line(B), r["q"])
            # ---- anti: A's own "cannot" vs B
            if k == "cannot" and r.get("who") == "own" and not re.match(r"(?i)this (?:character|leader)", r["q"]):
                what = r.get("what", "").lower()
                for b in partners(a):
                    B = ir[b]
                    if b == a:
                        continue
                    if "add life" in what and any(t["t"] == "life_minus" for _, t in toks(B, "produces")):
                        E.add("anti", a, b, 1.0, 0.8, f"{A['name']} stops you adding Life cards to your hand; {B['name']} does that", r["q"], _card_line(B))
                    elif "draw" in what and any(x[2]["k"] == "draw" for x in clauses(B)):
                        E.add("anti", a, b, 1.0, 0.4, f"{A['name']} stops you drawing by your own effects; {B['name']} draws", r["q"], _card_line(B))
                    elif "play character" in what and B["cat"] == "CHARACTER":
                        fl = r.get("f") or {}
                        lim = {x: y for x, y in fl.items() if x in ("cost_min",)}
                        if lim and matches(B, {**lim, "cat": ["CHARACTER"]}):
                            E.add("anti", a, b, 1.0, 0.5, f"{A['name']} stops you playing Characters like {B['name']} ({rng(lim)}) that turn", r["q"], _card_line(B))

        # ---- leader edges
        if A["cat"] == "LEADER":
            for b in partners(a):
                B = ir[b]
                if b == a or B["cat"] == "LEADER":
                    continue
                for bi, sec, r in clauses(B, ("conditions",)):
                    ok = leader_ok(A, r)
                    if ok is None:
                        continue
                    if ok:
                        E.add("leader", a, b, 1.0, 1.0, f"{B['name']} needs this Leader: “{r['q']}” — {A['name']} qualifies", _card_line(A), r["q"])
                    else:
                        E.add("anti", a, b, 1.0, 0.6, f"{B['name']}'s condition is never met with {A['name']}: “{r['q']}”", _card_line(A), r["q"])
            for ai, sec, r in clauses(A):
                f = r.get("f") or {}
                if f.get("owner") == "opp" or f.get("self") or not informative(f) or not (f.get("types") or f.get("names") or f.get("type_includes")):
                    continue
                for b in partners(a):
                    B = ir[b]
                    if b == a or B["cat"] == "LEADER" or not matches(B, f, any_cat=not f.get("cat")):
                        continue
                    sp, n = pool.spec(f)   # lazily: only once a partner matched (cached per filter)
                    E.add("leader", a, b, sp, 1.0, f"The Leader {A['name']}'s text covers {B['name']} [{rng(f)}]", r["q"], _card_line(B))

    # ---- anti between cards with the same scarce hand fodder (both typed trash-from-hand costs)
    fodder = collections.defaultdict(list)
    for a in ids:
        for ai, sec, r in clauses(ir[a], ("costs",)):
            if r["k"] == "trash_hand" and (r.get("f") or {}).get("types"):
                for t in r["f"]["types"]:
                    fodder[t].append((a, r))
    # ---- anti (heuristic, curve): a cost-8+ Character next to "if you have 3 or more Characters".
    # The turns spent on the big card don't add the bodies the condition counts (the prototype's
    # Rush payoff + "3 or more of a type" pair measured -9.2 points).
    heavy = [a for a in ids if ir[a]["cat"] == "CHARACTER" and (ir[a].get("cost") or 0) >= 8]
    for b in ids:
        for bi, sec, r in clauses(ir[b], ("conditions",)):
            if r["k"] != "count_chars" or (r.get("n") or 0) < 3:
                continue
            for a in heavy:
                if a != b and (focus is None or a in focus or b in focus):
                    E.add("anti", a, b, 1.0, 0.4, f"{ir[a]['name']} costs {ir[a]['cost']}: the turns spent on it don't add the bodies "
                          f"{ir[b]['name']} counts (it needs {r['n']} or more Characters). A curve heuristic.", _card_line(ir[a]), r["q"])
    for t, lst in fodder.items():
        for i, (a, ra) in enumerate(lst):
            for b, rb in lst[i + 1:]:
                if a != b:
                    E.add("anti", a, b, 1.0, 0.3, f"{ir[a]['name']} and {ir[b]['name']} both trash {{{t}}} cards from your hand as a cost: they compete for the same fodder", ra["q"], rb["q"])
    return E.finish()


def by_name(pool, nm, idset):
    if not hasattr(pool, "_byname"):
        pool._byname = collections.defaultdict(list)
        for i in pool.ids:
            for n in names_of(pool.cards[i]):
                pool._byname[n].append(i)
    return [i for i in pool._byname.get(nm, []) if i in idset]


def leader_ok(L, r):
    """Does Leader L satisfy condition r? None if r is not a Leader condition."""
    k = r["k"]
    if k == "leader_type":
        return bool(set(r.get("types", [])) & set(L.get("types", [])))
    if k == "leader_type_inc":
        return any(r.get("type_includes", "") in t for t in L.get("types", []))
    if k == "leader_name":
        return bool(set(r.get("names", [])) & names_of(L))
    if k == "leader_multicolor":
        return len(L.get("colors", [])) > 1
    if k == "leader_color":
        return r.get("color") in L.get("colors", [])
    return None


def _card_line(c):
    """A card's whole text as the quote when the link is the card itself (its type, name, cost)."""
    bits = [c["name"]]
    if c.get("types"):
        bits.append("{" + "} {".join(c["types"]) + "}")
    if c.get("cost") is not None:
        bits.append(f"cost {c['cost']}")
    if c.get("power") is not None and c["cat"] == "CHARACTER":
        bits.append(f"{c['power']} power")
    return " · ".join(bits)


def _kinds_for(tok):
    return {"opp_char_rested": ("rest",), "opp_power_down": ("power",), "opp_cost_down": ("cost_mod",),
            "life_minus": ("life_to_hand", "life_trash"), "life_plus": ("life_add",), "don_returned": ("don_minus", "don_return"),
            "don_added": ("add_don",), "cards_in_trash": ("trash_hand", "mill", "trash_self", "trash_own", "own_ko", "ko"),
            "opp_char_removed": ("ko", "bounce", "bottom", "opp_to_life"), "own_don_active": ("don_active", "set_active")}.get(tok)


def _ckinds_for(tok):
    return {"opp_char_rested": ("ko", "freeze", "bounce", "bottom", "opp_has", "opp_rested_ge"), "opp_power_down": ("ko",),
            "opp_cost_down": ("ko", "rest", "bounce", "bottom"), "life_low": ("life_le", "life_less_opp", "life_none", "life_total_le"),
            "life_high": ("life_ge",), "don_returned": ("when_don_returned",), "don_count": ("don_ge", "don_any"),
            "don_added": ("don_minus", "don_return"), "trash_count": ("play", "play_self", "add_from_trash", "trash_ge", "event_trash", "place_trash_bottom"),
            "opp_char_removed": ("opp_chars_le",), "own_don_active": ("rest_don",)}.get(tok)

# ---------------------------------------------------------------- chains


def chains(edges, ids, max_len=3, top=12):
    """Named combo lines: paths of 2-3 positive edges (tutor -> cheat -> payoff ...), best first."""
    out_e = collections.defaultdict(list)
    for e in edges:
        if e["w"] > 0 and e["t"] != "named" and e["a"] in ids and e["b"] in ids:
            out_e[e["a"]].append(e)
    paths = []
    for a in ids:
        for e1 in out_e[a]:
            paths.append([e1])
            if max_len >= 3:
                for e2 in out_e[e1["b"]]:
                    if e2["b"] not in (a, e1["b"]):
                        paths.append([e1, e2])
    def score(p):
        return math.prod(e["w"] for e in p) ** (1 / len(p)) * (1 + 0.25 * (len(p) - 1))
    paths = [p for p in paths if len(p) >= 2 or p[0]["t"] in ("state", "cheat")]
    paths.sort(key=score, reverse=True)
    seen, res = set(), []
    for p in paths:
        key = tuple([p[0]["a"]] + [e["b"] for e in p])
        if key in seen:
            continue
        seen.add(key)
        res.append({"cards": list(key), "types": [e["t"] for e in p], "score": round(score(p), 3)})
        if len(res) >= top:
            break
    return res

# ---------------------------------------------------------------- decks


def load_deck(name, ir):
    d = json.loads((STATES / f"{name}.json").read_text(encoding="utf-8"))
    qty = collections.Counter()
    for e in d.get("deck", []):
        base = re.sub(r"_[pr]\d+$", "", e["id"])
        if base in ir:
            qty[base] += int(e.get("qty", 0))
    return qty


def deck_weight(e, qty, ir):
    def q(i):
        return 4 if ir[i]["cat"] == "LEADER" else min(4, qty.get(i, 0))
    return e["w"] * math.sqrt(q(e["a"]) * q(e["b"])) / 4


def print_deck(name, pool, all_edges=None):
    ir = pool.cards
    qty = load_deck(name, ir)
    ids = set(qty)
    edges = all_edges if all_edges is not None else build(pool, ids)
    edges = [e for e in edges if e["a"] in ids and e["b"] in ids]
    leader = next((i for i in ids if ir[i]["cat"] == "LEADER"), None)
    print(f"\n=== {name}: Leader {leader} {ir[leader]['name'] if leader else ''} · {sum(q for i, q in qty.items() if i != leader)} cards, {len(ids)} different · {len(edges)} edges")
    by_t = collections.Counter(e["t"] for e in edges)
    print("   by type:", dict(by_t))
    for e in sorted(edges, key=lambda e: -abs(deck_weight(e, qty, ir))):
        dw = deck_weight(e, qty, ir)
        print(f"  {e['t']:6s} {dw:+.2f}  {e['a']} {ir[e['a']]['name']} → {e['b']} {ir[e['b']]['name']}")
        print(f"           {e['why']}")
        print(f"           A: «{e['qa'][:150]}»")
        print(f"           B: «{e['qb'][:150]}»")
    print("  chains:")
    for c in chains(edges, ids):
        print("   ", " → ".join(f"{i} {ir[i]['name']}" for i in c["cards"]), f"({' → '.join(c['types'])}, {c['score']})")
    deg = collections.Counter()
    for e in edges:
        if e["w"] > 0:
            deg[e["a"]] += 1
            deg[e["b"]] += 1
    lonely = [i for i in ids if not deg[i]]
    print("  no positive edges:", ", ".join(f"{i} {ir[i]['name']}" for i in sorted(lonely)) or "none")


def write_atomic(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main(argv):
    ir = load_ir()
    pool = Pool(ir)
    if argv and argv[0] == "--json":
        # edges as JSON for the parity test: --json NAME... (deck-internal) or --json --focus NAME (deck vs the pool)
        out = {}
        if argv[1] == "--focus":
            for name in argv[2:]:
                out[name] = build(pool, None, set(load_deck(name, ir)))
        else:
            for name in argv[1:]:
                out[name] = build(pool, set(load_deck(name, ir)))
        print(json.dumps(out, ensure_ascii=False))
        return
    if argv and argv[0] != "--write":
        for name in argv:
            print_deck(name, pool)
        return
    edges = build(pool)
    print(f"build_edges: {len(edges)} edges over the whole pool", dict(collections.Counter(e["t"] for e in edges)))
    if "--write" not in argv:
        # Pool-wide the file is ~450k edges / ~150 MB: not written until its storage is decided
        # (see PROJECT_GUIDE.md §18). --write writes it anyway, for local experiments.
        return
    old = 0
    if OUT.exists():
        try:
            old = len(json.loads(OUT.read_text(encoding="utf-8")).get("edges", []))
        except Exception:
            old = 0
    if not edges or (old and len(edges) < old * MIN_KEEP_RATIO):
        print(f"build_edges: {len(edges)} edges (last file {old}); refusing to write {OUT.name}")
        sys.exit(1)
    data = {"version": EDGE_VERSION, "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"),
            "base": BASE, "min_w": MIN_W, "edges": edges}
    write_atomic(OUT, data)
    print(f"build_edges: {len(edges)} edges", dict(collections.Counter(e["t"] for e in edges)))


if __name__ == "__main__":
    main(sys.argv[1:])
