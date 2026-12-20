#!/usr/bin/env python3
"""Card packages for Deck Lab: data/card_effects.json -> data/packages.json (nightly, after
parse_effects.py; deterministic: the same card list always gives the same file).

A package is a group of Standard-legal cards that work together: an {Elbaph} engine, the GERMA 66
siblings, Camie + Megalo. Found without a deck, from the card text alone:

 1. Atoms: every Standard-legal card (block icon or an unexpired official exception, as on the site).
    Leaders aren't clustered (they link to everything); they're scored against each package after.
 2. Hooks: a card's {Type} or [name] counts only when some other card's text refers to it ("{Elbaph}
    type card", "[Brogy]"). Two cards sharing a hook are related, more so for a rare hook
    (weight 1 / log2(1 + cards with that hook)).
 3. Pair affinity = Σ edge weights between the two (both directions, from build_edges.build; anti
    subtracts) + HOOK_W × shared-hook weight. Only for color-compatible pairs (some Leader could run
    both). The two parts are stored separately. Each card keeps its TOP_K strongest pairs.
 4. Communities: Louvain modularity by hand (move nodes, aggregate, repeat) with resolution GAMMA.
 5. Consensus: RUNS more Louvain runs on shuffled node orders (fixed seeds); a package's stability
    is how often its member pairs land together across them.
 6. Overlap: a card also belongs to another package when its affinity into it is at least
    OVERLAP_RATIO of its affinity into its own.
 7. Fringe: personalized PageRank from each package's members over the affinity graph; the best
    non-members are the cards to look at next.
 8. Scores (0-1, formulas in PROJECT_GUIDE.md §18): cohesion, self-sufficiency, depth, color fit,
    leader support, rotation risk, role coverage.
 9. Names: the package's colors + its most distinctive hooks + its most common link kind.
10. Validation: recall against ai_guidance/known_packages.json (found = one package holds at least
    half of a known core), and the strongest packages that match nothing known ("new").

Run: python3 scripts/build_packages.py            (writes data/packages.json; prints recall + new)
     python3 scripts/build_packages.py --dry-run  (prints only)
"""
import collections, json, math, random, re, sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_edges as be  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "packages.json"
KNOWN = ROOT / "ai_guidance" / "known_packages.json"
EXC = ROOT / "data" / "block_exceptions.json"
STANDARD = {"2", "3", "4", "5", "X"}
OLDEST = "2"            # the next block to leave Standard (rotation risk)
HOOK_W = 0.6            # weight of one shared rare hook relative to edge weights
TOP_K = 12              # neighbors kept per card
GAMMA = 12              # Louvain resolution (higher = smaller packages; 12 gives ~20-card packages, no size cap)
FAMILY_GAMMA = 4        # a coarser run: families of packages ({Whitebeard Pirates}, yellow Trigger) for the map view
RUNS = 8                # consensus runs
MIN_SIZE = 5            # smaller communities aren't packages
OVERLAP_RATIO = 0.6
ROLES = ("removal", "searcher", "engine", "finisher", "blocker", "counter")
MIN_KEEP_RATIO = 0.6    # refuse to write if the package count collapses
CARRY_MIN = 0.5         # a package keeps last night's id when it shares at least this Jaccard with it
CARD_ID = re.compile(r"^[A-Z]{1,4}\d{0,3}-\d{1,4}$")


def assign_ids(packages, old):
    """Stable ids: a package is named after its anchor card (the member with the most affinity inside it,
    `core[0]`), e.g. "OP17-085", so a saved link survives a new set. A package that still shares at
    least CARRY_MIN (Jaccard) of its members with one in the last file keeps that one's id even if its
    anchor changed; matches are taken best-first, one to one. New packages take the first core card (then
    member) whose id isn't already used."""
    old = [o for o in (old or []) if CARD_ID.match(str(o.get("id", ""))) and o.get("members")]
    cand = []
    for i, p in enumerate(packages):
        ps = set(p["members"])
        for o in old:
            om = set(o["members"])
            j = len(ps & om) / len(ps | om)
            if j >= CARRY_MIN:
                cand.append((-j, o["id"], i))
    cand.sort()
    got, used = {}, set()
    for _, oid, i in cand:
        if i not in got and oid not in used:
            got[i] = oid
            used.add(oid)
    for i, p in enumerate(packages):
        if i in got:
            p["id"] = got[i]
            continue
        for c in p["core"] + sorted(p["members"]):
            if c not in used:
                p["id"] = c
                used.add(c)
                break


# ---------------------------------------------------------------- pool
def standard_ids(ir, today=None):
    today = today or date.today().isoformat()
    ex = {}
    try:
        ex = json.loads(EXC.read_text()).get("cards", {}) or {}
    except (OSError, ValueError):
        pass
    out = []
    for i, c in ir.items():
        blocks = set(c.get("blocks") or [])
        e = ex.get(i)
        if e and str(e.get("block")) and not (e.get("until") and today > e["until"]):
            blocks.add(str(e["block"]))
        if blocks & STANDARD:
            out.append(i)
    return sorted(out)


def referenced_hooks(ir, ids):
    """{Type}s and [names] some card's text points at (filters anywhere in conditions/costs/effects)."""
    types, incl, names = set(), set(), set()

    def walk(f):
        if not isinstance(f, dict):
            return
        types.update(f.get("types") or [])
        incl.update(f.get("type_includes") or [])
        names.update(f.get("names") or [])
        for sub in f.get("any") or []:
            walk(sub)
    for i in ids:
        for _, _, r in be.clauses(ir[i]):
            walk(r.get("f"))
            if r.get("k") in ("leader_type", "leader_type_inc"):
                (types if r["k"] == "leader_type" else incl).update(r.get("types") or ([r["t"]] if r.get("t") else []))
    return types, incl, names


def card_hooks(c, types, incl, names):
    h = set()
    for t in c.get("types") or []:
        if t in types:
            h.add("{" + t + "}")
        for s in incl:
            if s in t:
                h.add('"' + s + '"')
    for n in be.names_of(c):
        if n in names:
            h.add("[" + n + "]")
    return h


# ---------------------------------------------------------------- affinity graph
def affinity(ir, ids, edges, hooks):
    pool_cards = set(ids)
    edge_part = collections.defaultdict(float)
    kinds = collections.defaultdict(collections.Counter)
    for e in edges:
        a, b = e["a"], e["b"]
        if a not in pool_cards or b not in pool_cards or a == b:
            continue
        k = (a, b) if a < b else (b, a)
        edge_part[k] += e["w"]
        if e["w"] > 0:
            kinds[k][e["t"]] += 1
    by_hook = collections.defaultdict(list)
    for i in ids:
        for h in hooks[i]:
            by_hook[h].append(i)
    hook_part = collections.defaultdict(float)
    for h, members in by_hook.items():
        if len(members) < 2:
            continue
        w = 1 / math.log2(1 + len(members))
        for x in range(len(members)):
            for y in range(x + 1, len(members)):
                hook_part[(members[x], members[y])] += w
    return edge_part, hook_part, kinds, by_hook


def pruned_graph(ids, pool, edge_part, hook_part):
    total = {}
    for k in set(edge_part) | set(hook_part):
        a, b = k
        if not pool.compatible(a, b):
            continue
        w = edge_part.get(k, 0.0) + HOOK_W * hook_part.get(k, 0.0)
        if w > 0:
            total[k] = w
    nbr = collections.defaultdict(list)
    for (a, b), w in total.items():
        nbr[a].append((w, b))
        nbr[b].append((w, a))
    keep = set()
    for a, lst in nbr.items():
        lst.sort(key=lambda x: (-x[0], x[1]))
        for w, b in lst[:TOP_K]:
            keep.add((a, b) if a < b else (b, a))
    g = {i: {} for i in ids}
    for a, b in sorted(keep):
        g[a][b] = g[b][a] = total[(a, b)]
    return g


# ---------------------------------------------------------------- Louvain (by hand)
def louvain(g, gamma=None, order_seed=None):
    """g: {node: {nbr: w}} undirected. Returns {node: community id} (ids are the smallest member)."""
    gamma = GAMMA if gamma is None else gamma
    nodes = sorted(g)
    part = {n: {n} for n in nodes}          # super-node -> original nodes
    graph = {n: dict(g[n]) for n in nodes}
    while True:
        comm, moved = _one_level(graph, gamma, order_seed)
        if not moved:
            break
        # aggregate
        groups = collections.defaultdict(set)
        for n, c in comm.items():
            groups[c].add(n)
        new_graph = {c: collections.defaultdict(float) for c in groups}
        for n, nb in graph.items():
            for m, w in nb.items():
                new_graph[comm[n]][comm[m]] += w
        part = {c: set().union(*(part[n] for n in members)) for c, members in groups.items()}
        graph = {c: dict(v) for c, v in new_graph.items()}
    out = {}
    for members in part.values():
        cid = min(members)
        for n in members:
            out[n] = cid
    return out


def _one_level(graph, gamma, order_seed):
    nodes = sorted(graph)
    if order_seed is not None:
        random.Random(order_seed).shuffle(nodes)
    deg = {n: sum(graph[n].values()) for n in nodes}
    m2 = sum(deg.values()) or 1.0
    comm = {n: n for n in nodes}
    tot = dict(deg)
    moved_any = False
    for _ in range(30):
        moved = False
        for n in nodes:
            c0 = comm[n]
            links = collections.defaultdict(float)
            for m, w in graph[n].items():
                if m != n:
                    links[comm[m]] += w
            tot[c0] -= deg[n]
            best, best_gain = c0, links.get(c0, 0.0) - gamma * tot[c0] * deg[n] / m2
            for c in sorted(links, key=str):
                gain = links[c] - gamma * tot[c] * deg[n] / m2
                if gain > best_gain + 1e-12:
                    best, best_gain = c, gain
            tot[best] += deg[n]
            if best != c0:
                comm[n] = best
                moved = moved_any = True
        if not moved:
            break
    return comm, moved_any


# ---------------------------------------------------------------- personalized PageRank
def ppr(g, seeds, alpha=0.15, eps=1e-5, deg=None):
    """Personalized PageRank by local push (Andersen-Chung-Lang): only the area around the seeds is
    touched, so it costs about the same for every package however big the pool is. Deterministic
    (FIFO from the sorted seeds); error per node below eps x its degree."""
    deg = deg or {n: sum(v.values()) for n, v in g.items()}
    p = collections.defaultdict(float)
    r = collections.defaultdict(float)
    for x in seeds:
        r[x] = 1 / len(seeds)
    queue = collections.deque(sorted(seeds))
    queued = set(queue)
    while queue:
        u = queue.popleft()
        queued.discard(u)
        ru = r[u]
        if not deg.get(u) or ru < eps * deg[u]:
            continue
        p[u] += alpha * ru
        r[u] = 0.0
        push = (1 - alpha) * ru / deg[u]
        for v, w in sorted(g[u].items()):
            r[v] += push * w
            if v not in queued and deg.get(v) and r[v] >= eps * deg[v]:
                queue.append(v)
                queued.add(v)
    return p


# ---------------------------------------------------------------- scores, names
def leader_support(ir, pool, members, edges_by_pair, leaders):
    out = []
    mset = set(members)
    for L in leaders:
        cols = set(ir[L]["colors"])
        fit = sum(1 for i in members if cols & set(ir[i]["colors"])) / len(members)
        if fit < 0.5:
            continue
        pos = sum(e["w"] for i in mset for e in edges_by_pair.get((L, i), []) if e["t"] == "leader" and e["w"] > 0)
        neg = sum(e["w"] for i in mset for e in edges_by_pair.get((L, i), []) if e["t"] == "anti")
        score = fit + pos / max(1, len(members)) * 4 + neg / max(1, len(members)) * 4
        if pos > 0 or fit == 1:
            out.append({"id": L, "score": round(score, 3), "fit": round(fit, 3), "links": round(pos, 3)})
    out.sort(key=lambda x: (-x["score"], x["id"]))
    return out[:5]


COLOR_ORDER = ["Red", "Green", "Blue", "Purple", "Black", "Yellow"]
KIND_WORD = {"state": "interaction", "cheat": "free plays", "tutor": "search", "enable": "enablers", "leader": "Leader-driven",
             "fuel": "fodder", "named": "named cards"}


def name_package(ir, members, hooks, by_hook, kinds_count, mech):
    cols = collections.Counter(c for i in members for c in ir[i]["colors"])
    main_cols = [c for c in COLOR_ORDER if cols[c] >= 0.3 * len(members)]
    hk = collections.Counter(h for i in members for h in hooks[i])
    # distinctive: share inside the package x rarity outside it
    ranked = sorted(hk, key=lambda h: (-(hk[h] / len(members)) * (hk[h] / len(by_hook[h])), h))
    tags = [h for h in ranked if hk[h] >= 2][:2]
    kind = kinds_count.most_common(1)[0][0] if kinds_count else None
    parts = ["/".join(main_cols) or "Mixed"]
    if tags:
        parts.append(" + ".join(tags))
    if mech:
        parts.append(mech)
    elif kind:
        parts.append(KIND_WORD.get(kind, kind))
    return " · ".join(parts), tags


def mechanic(ir, members, internal_edges):
    """The most common game-state token among the package's internal state links ("opp_char_rested")."""
    c = collections.Counter()
    for e in internal_edges:
        if e["t"] == "state":
            for tok in TOKEN_HINT:
                if tok in e["why"]:
                    c[TOKEN_HINT[tok]] += 1
    return c.most_common(1)[0][0] if c else None


TOKEN_HINT = {"rests an opponent": "rest-then-punish", "K.O.": "K.O. payoffs", "Life": "Life", "DON!!": "DON!!",
              "trash": "trash", "active": "restand", "cost": "cost reduction", "power": "power"}


# ---------------------------------------------------------------- main
def build(ir, old_packages=None):
    ids_all = standard_ids(ir)
    std_ir = {i: ir[i] for i in ids_all}
    pool = be.Pool(std_ir)
    leaders = [i for i in ids_all if ir[i]["cat"] == "LEADER"]
    atoms = [i for i in ids_all if ir[i]["cat"] != "LEADER"]
    edges = be.build(pool)
    edges_by_pair = collections.defaultdict(list)
    for e in edges:
        edges_by_pair[(e["a"], e["b"])].append(e)
    types, incl, names = referenced_hooks(ir, ids_all)
    hooks = {i: card_hooks(ir[i], types, incl, names) for i in atoms}
    edge_part, hook_part, kinds, by_hook = affinity(ir, atoms, edges, hooks)
    g = pruned_graph(atoms, pool, edge_part, hook_part)
    base = louvain(g)
    runs = [louvain(g, order_seed=s) for s in range(1, RUNS + 1)]

    comms = collections.defaultdict(list)
    for n, c in base.items():
        comms[c].append(n)
    groups = [sorted(v) for v in comms.values() if len(v) >= MIN_SIZE]
    groups.sort(key=lambda v: (-len(v), v[0]))
    home = {}
    for k, v in enumerate(groups):
        for i in v:
            home[i] = k

    # each card's affinity into every package, from its neighbor list (O(pairs), not O(cards × packages))
    aff = collections.defaultdict(lambda: collections.defaultdict(float))
    for i in atoms:
        for j, w in g[i].items():
            if j in home:
                aff[i][home[j]] += w

    degree = {n: sum(v.values()) for n, v in g.items()}
    packages = []
    for k, members in enumerate(groups):
        mset = set(members)
        internal = [e for a in members for b in members if a != b for e in edges_by_pair.get((a, b), [])]
        w_in = sum(g[a][b] for a in members for b in g[a] if b in mset) / 2
        w_out = sum(g[a][b] for a in members for b in g[a] if b not in mset)
        cohesion = w_in / (w_in + w_out) if w_in + w_out else 0.0
        fed = sum(1 for b in members if any(e["w"] > 0 and e["t"] != "named" for a in members if a != b for e in edges_by_pair.get((a, b), [])))
        self_suff = fed / len(members)
        deep = sum(1 for a in members if sum(1 for b in g[a] if b in mset) >= 2)
        depth = min(1.0, deep / 12)
        cols = collections.Counter(c for i in members for c in ir[i]["colors"])
        color_fit = max((sum(1 for i in members if set(ir[L]["colors"]) & set(ir[i]["colors"])) / len(members) for L in leaders), default=0)
        rot = sum(1 for i in members if (set(ir[i].get("blocks") or []) & STANDARD) <= {OLDEST}) / len(members)
        roles = {r for i in members for r in (ir[i].get("roles") or [])}
        role_cov = sum(1 for r in ROLES if r in roles) / len(ROLES)
        ls = leader_support(ir, pool, members, edges_by_pair, leaders)
        lead = min(1.0, ls[0]["score"] / 2) if ls else 0.0
        # stability: share of member pairs (linked ones) that every consensus run keeps together
        pairs = [(a, b) for a in members for b in g[a] if b in mset and a < b]
        stab = (sum(sum(1 for r in runs if r[a] == r[b]) / len(runs) for a, b in pairs) / len(pairs)) if pairs else 0.0
        # overlap and fringe
        overlap = sorted(i for i in atoms if i not in mset and i in home and aff[i].get(k, 0) > 0 and
                         aff[i][k] >= OVERLAP_RATIO * aff[i].get(home[i], 0))
        pr = ppr(g, members, deg=degree)
        fringe = sorted(((i, v) for i, v in pr.items() if i not in mset), key=lambda x: (-x[1], x[0]))[:10]
        kinds_count = collections.Counter()
        for e in internal:
            if e["w"] > 0:
                kinds_count[e["t"]] += 1
        mech = mechanic(ir, members, internal)
        name, tags = name_package(ir, members, hooks, by_hook, kinds_count, mech)
        strength = round(cohesion * (0.5 + 0.5 * self_suff) * (0.5 + 0.5 * depth) * (0.5 + 0.5 * lead), 4)
        core = sorted(members, key=lambda a: (-sum(w for b, w in g[a].items() if b in mset), a))   # core[0] = anchor
        packages.append({
            "id": None, "name": name, "hooks": tags, "colors": [c for c in COLOR_ORDER if cols[c]],
            "size": len(members), "members": members, "core": core[:8], "overlap": overlap,
            "fringe": [{"id": i, "ppr": round(v, 5)} for i, v in fringe],
            "leaders": ls, "links": dict(kinds_count.most_common()),
            "scores": {"cohesion": round(cohesion, 3), "self_sufficiency": round(self_suff, 3), "depth": round(depth, 3),
                       "color_fit": round(color_fit, 3), "leader_support": round(lead, 3), "rotation_risk": round(rot, 3),
                       "role_coverage": round(role_cov, 3), "stability": round(stab, 3), "strength": strength},
        })
    assign_ids(packages, old_packages)
    # families: the coarser partition; each package joins the family holding most of its members. A
    # family's id is "F-" + its biggest package's id (stable for the same reason)
    fam = louvain(g, gamma=FAMILY_GAMMA)
    fam_members = collections.defaultdict(list)
    for n, c in fam.items():
        fam_members[c].append(n)
    by_fam = collections.defaultdict(list)
    for p in packages:
        by_fam[collections.Counter(fam[i] for i in p["members"]).most_common(1)[0][0]].append(p)
    families = []
    for c, ps in by_fam.items():
        ps.sort(key=lambda p: (-p["size"], p["id"]))
        fid = "F-" + ps[0]["id"]
        for p in ps:
            p["family"] = fid
        families.append({"id": fid, "size": len(fam_members[c]), "packages": [p["id"] for p in ps]})
    families.sort(key=lambda f: (-f["size"], f["id"]))
    for f in families:
        members = sorted(i for pid in f["packages"] for p in packages if p["id"] == pid for i in p["members"])
        f["name"], f["hooks"] = name_package(ir, members, hooks, by_hook, collections.Counter(), None)
    # pair affinity, split into its two parts [edges, shared hooks], for pairs inside one family (the
    # drill-down view); between packages only the totals (the map view)
    affinity_out = {f"{a}|{b}": [round(edge_part.get((a, b), 0.0), 3), round(hook_part.get((a, b), 0.0), 3)]
                    for a in sorted(g) for b in sorted(g[a]) if a < b and fam[a] == fam[b]}
    pk_of = {i: p["id"] for p in packages for i in p["members"]}
    between = collections.defaultdict(float)
    for a in g:
        for b, w in g[a].items():
            if a < b and a in pk_of and b in pk_of and pk_of[a] != pk_of[b]:
                between[tuple(sorted((pk_of[a], pk_of[b])))] += w
    package_links = [{"a": x, "b": y, "w": round(w, 3)} for (x, y), w in sorted(between.items()) if w >= 0.5]
    return packages, families, affinity_out, package_links, len(atoms), len(edges)


def validate(packages, ir):
    try:
        known = json.loads(KNOWN.read_text())["packages"]
    except (OSError, ValueError):
        return {"known": [], "recall": None}
    res = []
    for kp in known:
        core = set(kp["core"])
        best = None
        for p in packages:
            have = set(p["members"]) | set(p["overlap"])
            cov = len(core & have) / len(core)
            if best is None or cov > best[0] + 1e-9:
                best = (cov, p)
        cov, p = best if best else (0.0, None)
        res.append({"key": kp["key"], "name": kp["name"], "found": cov >= 0.5, "coverage": round(cov, 3),
                    "package": p["id"] if p else None, "package_name": p["name"] if p else None,
                    "missing": sorted(core - (set(p["members"]) | set(p["overlap"]))) if p else sorted(core)})
    recall = sum(1 for r in res if r["found"]) / len(res) if res else None
    matched = {r["package"] for r in res if r["found"]}
    return {"known": res, "recall": recall, "matched": sorted(matched)}


def main(argv):
    ir = be.load_ir()
    try:
        old_file = json.loads(OUT.read_text())
    except (OSError, ValueError):
        old_file = {}
    packages, families, aff, package_links, n_atoms, n_edges = build(ir, old_file.get("packages"))
    val = validate(packages, ir)
    for p in packages:
        p["known"] = next((r["key"] for r in val["known"] if r["found"] and r["package"] == p["id"]), None)
    print(f"build_packages: {n_atoms} Standard cards, {n_edges} edges, {len(packages)} packages "
          f"(sizes {min(p['size'] for p in packages)}–{max(p['size'] for p in packages)}, median {sorted(p['size'] for p in packages)[len(packages) // 2]})")
    print(f"{len(families)} families: " + "; ".join(f"{f['name']} ({len(f['packages'])})" for f in families[:12]) + " …")
    print(f"known-package recall: {sum(1 for r in val['known'] if r['found'])}/{len(val['known'])}")
    for r in val["known"]:
        print(f"  {'✓' if r['found'] else '✗'} {r['name']}: {r['coverage']:.0%} of the core in {r['package']} “{r['package_name']}”"
              + (f"; missing {', '.join(i + ' ' + ir[i]['name'] for i in r['missing'])}" if r["missing"] else ""))
    new = sorted((p for p in packages if not p["known"]), key=lambda p: (-p["scores"]["strength"], p["id"]))[:10]
    print("top 10 new candidates (by strength = cohesion × self-sufficiency × depth × leader support):")
    for p in new:
        s = p["scores"]
        print(f"  {p['id']} {p['name']} ({p['size']} cards; strength {s['strength']}, cohesion {s['cohesion']}, stability {s['stability']})")
        print(f"      core: {', '.join(ir[i]['name'] for i in p['core'][:6])}"
              + (f"; best Leader {p['leaders'][0]['id']} {ir[p['leaders'][0]['id']]['name']}" if p["leaders"] else ""))
    if "--dry-run" in argv:
        return 0
    out = {"version": 1, "params": {"hook_w": HOOK_W, "top_k": TOP_K, "gamma": GAMMA, "runs": RUNS, "min_size": MIN_SIZE, "family_gamma": FAMILY_GAMMA,
                                    "overlap_ratio": OVERLAP_RATIO, "standard": sorted(STANDARD)},
           "validation": val, "families": families, "packages": packages, "package_links": package_links, "affinity": aff}
    try:
        old = json.loads(OUT.read_text())
        if len(packages) < MIN_KEEP_RATIO * len(old.get("packages", [])):
            print(f"build_packages: refusing to write: {len(packages)} packages vs {len(old['packages'])} last time")
            return 1
        if old == out:
            print("build_packages: no change")
            return 0
    except (OSError, ValueError):
        pass
    be.write_atomic(OUT, out)
    print(f"build_packages: wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
