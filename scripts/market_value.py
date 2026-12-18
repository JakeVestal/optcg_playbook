#!/usr/bin/env python3
"""Nightly market value calculation -> data/market_value.csv (feeds the graph on the Utility Cards page).

One row per series per night:  date,series,value,cards
  * "Collection": cards in the house: manual entries (saved_states/collection.json) + arrived
    purchases (saved_states/receiving.json), per card + version, never below 0. A recorded version is priced at its own TCGplayer
    market price; a copy without a version at the standard version's price.
  * one series per saved deck (saved_states/<name>.json, except default, collection and receiving)
    that has cards in its Deck: copies used from the collection (the deck entry's "alloc", by
    version) at that version's price, the rest at the standard version's price.
  * "TCGPlayer Total Spend": what we've paid TCGplayer so far: every purchase line in
    saved_states/receiving.json (all imported orders) that isn't cancelled / refunded, price x copies,
    the same figure as "$ paid" in the Collection box. cards = copies bought. Only buying adds to it;
    it goes down only when a line is marked removed (cancelled or refunded). Recorded from
    the first nightly run after 2026-12-08 on (no earlier rows).
Same pricing as index.html (priceOf / stdPrice / defaultVersion). Re-running on the same day
replaces that day's rows, so a manual run never creates duplicates. History is kept forever; the
page shows the last 3 months by default.

The Market page (market.html) reads the files below. They are dated by the prices' own date
(tcgplayer.json "updated", i.e. when tcgcsv.com last refreshed them), so a night without new prices
just rewrites that date instead of adding a flat day.

Per card + version -> data/card_prices.csv:  date,card,pid,price,owned
  One row per card + version we care about, with that night's TCGplayer market price, so price
  history builds up as we go (tcgplayer.json only ever holds today's prices). Two versions of the
  same card (e.g. the standard art and a manga alt) are separate rows, each with its own price:
  * every version in the collection (owned = copies in the house); a copy without a version has an
    empty pid and is priced at the standard version, as above;
  * every version still coming (in the mail or missing, not refunded), owned 0 unless we also have it;
  * every version a saved deck uses from the collection (its alloc and claims on arrived mail);
  * every card in a saved deck's Deck at its standard price (empty pid, like a copy without a
    version: the cheapest standard printing that day, which can switch between printings from day to
    day, so this row's history stays unbroken), plus that night's standard version itself, so a
    deck's cards are tracked even before we own them.
  price is empty when TCGplayer has no price that night. Same-day re-runs replace the day's rows.

What we hold now -> data/holdings.json (rewritten each night): every tracked card's name and colors,
every tracked version's name, set and art type (standard / alt art), the collection by version and
each saved deck as [card, pid|null, copies, ours]: copies from the collection at their versions
(ours = true; null = version not specified), the rest at the standard price (null pid, ours = false),
as deck_value() prices them. The Market page values these against the price history.

The whole market -> data/market_index.csv:  date,group,index,value,products,up,down,median_pct
  A price-weighted index of every TCGplayer One Piece single (one copy of each version), chained
  day to day over the versions priced on both days, starting at 100: groups All, Standard, Alt art
  and each color (multicolor cards in Multicolor). value = the group's total market price today;
  up / down = versions that rose / fell; median_pct = the median version's change (%).
  data/market_snapshot.json keeps the last two days' prices for the chaining (same-day re-runs
  chain from the day before again). data/market_movers.json: the day's biggest risers and fallers
  among versions worth $1+ on both days.

Deck list changes -> data/deck_changes.json:  {"lists": {deck: {card: copies}}, "changes": [...]}
  "lists" is each saved deck's card list as of the last run (card numbers, alt arts counted as their
  card, the Leader included). Each night the decks are compared with it; a deck whose list differs
  gets a change {"date", "deck", "diff": {card: +copies / -copies}} dated like market_value.csv, so the
  value graph can mark that the step in its line came from the list, not from prices. A same-day re-run
  adds to that day's change. Only card lists count: using our own copies (versions) or claiming from
  the mail is not a list change. A new deck has nothing to compare with (its line just starts); a
  renamed deck is compared with its old name's list ("renamedFrom").

python3 scripts/market_value.py --backfill first replays every past tcgplayer.json in git history
(with the saved states of that commit) into card_prices.csv and the market files, then runs as usual.
"""
import csv, datetime, json, re, statistics, subprocess, sys
from pathlib import Path
from scraper_status import report

PRICES = Path("data/tcgplayer.json")
STATES = Path("saved_states")
OUT = Path("data/market_value.csv")
FIELDS = ["date", "series", "value", "cards"]
SPEND = "TCGPlayer Total Spend"   # never a deck name: saved state names have no spaces
CARD_OUT = Path("data/card_prices.csv")
CARD_FIELDS = ["date", "card", "pid", "price", "owned"]
HOLDINGS_OUT = Path("data/holdings.json")
CARDS_CSV = Path("data/cards.csv")
INDEX_OUT = Path("data/market_index.csv")
INDEX_FIELDS = ["date", "group", "index", "value", "products", "up", "down", "median_pct"]
SNAPSHOT = Path("data/market_snapshot.json")
MOVERS_OUT = Path("data/market_movers.json")
COLORS = ["Red", "Green", "Blue", "Purple", "Black", "Yellow"]
INDEX_GROUPS = ["All", "Standard", "Alt art"] + COLORS + ["Multicolor"]
MOVER_MIN = 1.00   # market movers: worth at least this on both days (pennies swing by huge percents)
VARIANT_WORDS = re.compile(r"alternate art|manga|parallel|\bsp\b|gold|treasure|full art|serial|pre-?release|jolly roger|textured|foil", re.I)
VARIANT_SUFFIX = re.compile(r"_[pr]\d+$")
CARD_ID = re.compile(r"^[A-Z]{1,4}\d{0,3}-\d{1,4}(?:_[pr]\d{1,2})?$")
STATE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def base_id(cid):
    return VARIANT_SUFFIX.sub("", cid)


def standard_version(versions):
    """Same rule as defaultVersion() in index.html: a version not flagged as special art, cheapest
    first (no price sorts last); otherwise the cheapest version overall. [pid, name, abbr, price]"""
    key = lambda v: (v[3] is None, v[3] if v[3] is not None else 0)
    plain = sorted((v for v in versions if not VARIANT_WORDS.search(v[1] or "")), key=key)
    return plain[0] if plain else (sorted(versions, key=key)[0] if versions else None)


def standard_price(versions):
    pick = standard_version(versions)
    return pick[3] if pick else None


def qty(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def owned_versions(col, recv):
    """Cards in the house: {(card id, pid or None): copies}, manual entries + arrived purchases."""
    owned = {}
    for d in col.get("owned") or []:
        cid, pid, q = str(d.get("id") or ""), d.get("pid"), qty(d.get("qty"))
        if CARD_ID.match(cid) and q:
            key = (cid, pid if isinstance(pid, int) else None)
            owned[key] = owned.get(key, 0) + q
    for p in recv.get("purchases") or []:
        cid, pid, q = str(p.get("id") or ""), p.get("pid"), qty(p.get("qty"))
        if p.get("arrived") and not p.get("removed") and CARD_ID.match(cid) and q > 0 and isinstance(pid, int):
            owned[(cid, pid)] = owned.get((cid, pid), 0) + q
    return owned


def collection_value(owned, by_pid, std):
    total, cards = 0.0, 0
    for (cid, pid), q in owned.items():
        if q <= 0:
            continue
        cards += q
        price = by_pid.get(pid) if pid else None
        if price is None and not (pid and pid in by_pid):
            price = std.get(base_id(cid))
        if price is not None:
            total += price * q
    return round(total, 2), cards


def version_price(cid, pid, by_pid, std):
    # a recorded version at its own price (None if TCGplayer has no price for it); else the standard
    if pid and pid in by_pid:
        return by_pid[pid]
    return std.get(base_id(cid))


def total_spend(recv):
    """What we've paid TCGplayer: (dollars, copies) over every purchase line that isn't removed
    (cancelled / refunded), unit price x copies; a line without a price adds its copies but no dollars.
    Same lines and sum as the Collection box's "$ paid" (index.html, renderOwned)."""
    total, cards = 0.0, 0
    for p in recv.get("purchases") or []:
        cid, pid, q = str(p.get("id") or ""), p.get("pid"), qty(p.get("qty"))
        if p.get("removed") or not CARD_ID.match(cid) or q <= 0 or not isinstance(pid, int) or pid <= 0:
            continue
        cards += q
        try:
            price = float(p.get("price"))
        except (TypeError, ValueError):
            continue
        if price == price and price >= 0:   # not NaN
            total += price * q
    return round(total, 2), cards


def card_rows(today, owned, recv, decks, by_pid, std, std_pid, extra=(), arrived=None):
    """Rows for data/card_prices.csv (see the top of this file). extra: more (card, pid) to track
    (the backfill tracks today's versions on past days too)."""
    have = {}   # (card number, pid or None) -> copies in the house
    for (cid, pid), q in owned.items():
        if q > 0:
            k = (base_id(cid), pid)
            have[k] = have.get(k, 0) + q
    tracked = set(have) | set(extra)
    for p in recv.get("purchases") or []:
        cid, pid = str(p.get("id") or ""), p.get("pid")
        if not p.get("arrived") and not p.get("removed") and CARD_ID.match(cid) and isinstance(pid, int):
            tracked.add((base_id(cid), pid))
    for deck in decks:
        for cid, pid, _n, ours in deck_parts(deck, arrived):
            num = base_id(cid)
            tracked.add((num, None))   # the standard price, unbroken when the standard printing switches
            if std_pid.get(num):
                tracked.add((num, std_pid[num]))
            if ours and pid:
                tracked.add((num, pid))   # a version the deck uses, even one the collection doesn't list
    rows = []
    for num, pid in sorted(tracked, key=lambda k: (k[0], k[1] or 0)):
        price = by_pid.get(pid) if pid else std.get(num)
        rows.append({"date": today, "card": num, "pid": pid or "", "price": "" if price is None else f"{price:.2f}",
                     "owned": have.get((num, pid), 0)})
    return rows


def write_csv(path, fields, today, rows, sort_key):
    """Keep every other day's rows, replace today's, write atomically."""
    old = []
    if path.exists():
        with open(path, newline="", encoding="utf-8") as fh:
            old = [r for r in csv.DictReader(fh) if r.get("date") != today]
    tmp = path.with_suffix(".csv.tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(old + rows, key=sort_key))
    tmp.replace(path)


def deck_parts(deck, arrived=None):
    """A deck's copies by how they're priced: [(card id, pid or None, copies, ours)]. ours = copies
    from the collection (the entry's alloc, plus claims on arrived mail lines) at their versions
    (pid None = version not specified); the rest are ours=False, priced at the standard version.
    arrived: {purchase line key: pid} for lines that arrived; a deck's claim on such a line ("mail")
    counts as one of our copies of that version, as the page settles it (settleClaims)."""
    out = []
    for d in deck or []:
        cid, q = str((d or {}).get("id") or ""), qty((d or {}).get("qty"))
        if not CARD_ID.match(cid) or q <= 0:
            continue
        left = q
        alloc = (d or {}).get("alloc")
        mail = (d or {}).get("mail")
        ours = list(alloc.items() if isinstance(alloc, dict) else [])
        ours += [(str(arrived[k]) if arrived[k] else "none", n)
                 for k, n in (mail.items() if isinstance(mail, dict) else []) if k in (arrived or {})]
        for v, n in ours:
            n = min(qty(n), left)
            if n <= 0:
                continue
            out.append((cid, int(v) if re.fullmatch(r"\d{1,12}", str(v)) else None, n, True))
            left -= n
        if left > 0:
            out.append((cid, None, left, False))
    return out


def deck_value(deck, std, by_pid, arrived=None):
    total, cards = 0.0, 0
    for cid, pid, n, ours in deck_parts(deck, arrived):
        cards += n
        price = version_price(cid, pid, by_pid, std) if ours else std.get(base_id(cid))
        if price is not None:
            total += price * n
    return round(total, 2), cards


# ---------- Prices, holdings and the market

def price_tables(doc):
    """tcgplayer.json -> (by_pid {pid: price}, std {card: price}, std_pid {card: pid},
    meta {pid: (card, name, set)}, as-of date)."""
    by_pid, std, std_pid, meta = {}, {}, {}, {}
    for num, prods in doc["cards"].items():
        pick = standard_version(prods)
        std[num], std_pid[num] = (pick[3], pick[0]) if pick else (None, None)
        for pid, name, abbr, price in prods:
            by_pid[pid] = price
            meta[pid] = (num, name, abbr)
    asof = str(doc.get("updated") or "")[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", asof):
        asof = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    return by_pid, std, std_pid, meta, asof


def card_info():
    """data/cards.csv -> {card number: {"name", "colors", "category"}} (the base printing's)."""
    info = {}
    try:
        with open(CARDS_CSV, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                cid = r.get("id") or ""
                num = base_id(cid)
                if num not in info or cid == num:
                    info[num] = {"name": r.get("name") or "", "colors": r.get("colors") or "",
                                 "category": (r.get("category") or "").upper()}
    except OSError as e:
        print(f"::warning title=Market value::could not read {CARDS_CSV}: {e}")
    return info


def arrived_lines(recv):
    return {p["key"]: p.get("pid") for p in recv.get("purchases") or []
            if p.get("arrived") and not p.get("removed") and p.get("key")}


def holdings_doc(asof, owned, decks, crows, std_pid, meta, cinfo, arrived):
    """data/holdings.json (see the top of this file). decks: {name: deck list}."""
    have = {}
    for (cid, pid), q in owned.items():
        if q > 0:
            k = (base_id(cid), pid)
            have[k] = have.get(k, 0) + q
    deck_out = {}
    for name, deck in decks.items():
        items = {}
        for cid, pid, n, ours in deck_parts(deck, arrived):
            k = (base_id(cid), pid if ours else None, ours)
            items[k] = items.get(k, 0) + n
        if items:
            lead = next((base_id(cid) for cid, _p, _n, _o in deck_parts(deck)
                         if (cinfo.get(base_id(cid)) or {}).get("category") == "LEADER"), None)
            deck_out[name] = {"leader": lead, "items": [[c, p, n, o] for (c, p, o), n in
                                                        sorted(items.items(), key=lambda kv: (kv[0][0], kv[0][1] or 0, not kv[0][2]))]}
    cards = sorted({r["card"] for r in crows})
    pids = sorted({int(r["pid"]) for r in crows if r["pid"]})
    return {
        "date": asof,
        "cards": {c: {"name": (cinfo.get(c) or {}).get("name", ""), "colors": (cinfo.get(c) or {}).get("colors", ""),
                      "std": std_pid.get(c)} for c in cards},
        "versions": {str(p): {"name": meta[p][1], "set": meta[p][2], "alt": bool(VARIANT_WORDS.search(meta[p][1] or ""))}
                     for p in pids if p in meta},
        "owned": [[c, p, n] for (c, p), n in sorted(have.items(), key=lambda kv: (kv[0][0], kv[0][1] or 0))],
        "decks": deck_out,
    }


def index_groups(name, colors):
    gs = ["All", "Alt art" if VARIANT_WORDS.search(name or "") else "Standard"]
    cs = [c for c in (colors or "").split("|") if c]
    if len(cs) == 1 and cs[0] in COLORS:
        gs.append(cs[0])
    elif len(cs) > 1:
        gs.append("Multicolor")
    return gs


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def market_update(asof, by_pid, meta, cinfo):
    """data/market_index.csv, market_snapshot.json and market_movers.json (see the top of this file)."""
    cur = {str(p): v for p, v in by_pid.items() if v}
    snap = read_json(SNAPSHOT, {}).get("days") or {}
    prev_date = max((d for d in snap if d < asof), default=None)
    prev = snap.get(prev_date) or {}
    old = []
    if INDEX_OUT.exists():
        with open(INDEX_OUT, newline="", encoding="utf-8") as fh:
            old = list(csv.DictReader(fh))
    prev_idx = {r["group"]: float(r["index"]) for r in old if r.get("date") == prev_date and r.get("index")}
    acc = {g: {"cur": 0.0, "prev": 0.0, "value": 0.0, "n": 0, "up": 0, "down": 0, "pcts": []} for g in INDEX_GROUPS}
    movers = []
    for p, v in cur.items():
        num, name, abbr = meta[int(p)]
        groups = index_groups(name, (cinfo.get(num) or {}).get("colors"))
        before = prev.get(p)
        for g in groups:
            a = acc[g]
            a["value"] += v
            a["n"] += 1
            if before:
                a["cur"] += v
                a["prev"] += before
                a["up"] += v > before
                a["down"] += v < before
                a["pcts"].append((v / before - 1) * 100)
        if before and v >= MOVER_MIN and before >= MOVER_MIN and v != before:
            movers.append({"pid": int(p), "card": num, "name": name, "set": abbr, "price": v, "prev": before,
                           "pct": round((v / before - 1) * 100, 2)})
    rows = []
    for g in INDEX_GROUPS:
        a = acc[g]
        if not a["n"]:
            continue
        chained = prev_date and a["prev"] > 0
        idx = prev_idx.get(g, 100.0) * (a["cur"] / a["prev"]) if chained else 100.0
        rows.append({"date": asof, "group": g, "index": f"{idx:.3f}", "value": f"{a['value']:.2f}", "products": a["n"],
                     "up": a["up"] if chained else "", "down": a["down"] if chained else "",
                     "median_pct": f"{statistics.median(a['pcts']):.3f}" if chained and a["pcts"] else ""})
    write_csv(INDEX_OUT, INDEX_FIELDS, asof, rows, lambda r: (r["date"], INDEX_GROUPS.index(r["group"]) if r["group"] in INDEX_GROUPS else 99))
    write_json(SNAPSHOT, {"days": {d: snap[d] for d in [prev_date] if d} | {asof: cur}})
    movers.sort(key=lambda m: m["pct"])
    write_json(MOVERS_OUT, {"date": asof, "prev": prev_date, "min": MOVER_MIN,
                            "gainers": [m for m in reversed(movers) if m["pct"] > 0][:20],
                            "losers": [m for m in movers if m["pct"] < 0][:20]})
    return rows


def is_deck_state(name):
    return name.lower() not in ("default", "collection", "receiving") and bool(STATE_NAME.match(name))


def price_day(doc, col, recv, deck_states, cinfo, extra=()):
    """One day's per-card rows and market files from a tcgplayer.json and the saved states.
    deck_states: {name: state}. -> (asof, tables, owned, card rows)"""
    by_pid, std, std_pid, meta, asof = tables = price_tables(doc)
    owned = owned_versions(col, recv)
    crows = card_rows(asof, owned, recv, [st.get("deck") for st in deck_states.values()], by_pid, std, std_pid, extra,
                      arrived_lines(recv))
    write_csv(CARD_OUT, CARD_FIELDS, asof, crows, lambda r: (r["date"], r["card"], int(r["pid"] or 0)))
    market_update(asof, by_pid, meta, cinfo)
    return asof, tables, owned, crows


DECK_CHANGES = Path("data/deck_changes.json")


def deck_list(deck):
    """{card number: copies} of a deck's Deck (the Leader included; alt-art ids count as their card)."""
    out = {}
    for d in deck or []:
        cid, q = str((d or {}).get("id") or ""), qty((d or {}).get("qty"))
        if CARD_ID.match(cid) and q > 0:
            out[base_id(cid)] = out.get(base_id(cid), 0) + q
    return out


def list_diff(before, now):
    """{card: copies now - copies before}, only the cards that changed."""
    return {c: now.get(c, 0) - before.get(c, 0) for c in sorted(set(before) | set(now)) if now.get(c, 0) != before.get(c, 0)}


def deck_changes_update(doc, today, decks, unread=()):
    """Compare every saved deck's card list with the last run's (doc["lists"]) and log the ones that
    changed under today's date. decks: {name: state}; unread: decks whose file couldn't be read
    tonight (their last list is kept). Returns the new doc and the changes logged."""
    lists = doc.get("lists") if isinstance(doc.get("lists"), dict) else {}
    changes = [c for c in doc.get("changes", []) if isinstance(c, dict)]
    now, logged = {n: lists[n] for n in unread if n in lists}, []
    for name, state in decks.items():
        cur = deck_list(state.get("deck"))
        if not cur:
            continue
        now[name] = cur
        before = lists.get(name)
        if before is None:   # renamed: compare with the list under its earlier name
            olds = state.get("renamedFrom") if isinstance(state.get("renamedFrom"), list) else []
            before = next((lists[o] for o in reversed(olds) if isinstance(o, str) and o in lists), None)
        if before is None:
            continue   # a new deck: its line just starts
        diff = list_diff(before, cur)
        if not diff:
            continue
        same = next((c for c in changes if c.get("date") == today and c.get("deck") == name), None)
        if same:   # a second change on the same day: one mark, the day's net change
            merged = dict(same.get("diff") or {})
            for c, n in diff.items():
                merged[c] = merged.get(c, 0) + n
            same["diff"] = {c: n for c, n in sorted(merged.items()) if n}
            if not same["diff"]:
                changes.remove(same)
        else:
            changes.append({"date": today, "deck": name, "diff": diff})
        logged.append((name, diff))
    changes.sort(key=lambda c: (c.get("date", ""), c.get("deck", "")))
    return {"lists": now, "changes": changes}, logged


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def backfill(cinfo, extra):
    """Replay every tcgplayer.json in git history, oldest first, with that commit's saved states
    (owned counts as they were then), tracking today's versions (extra) on every day too."""
    for commit in git("log", "--reverse", "--format=%H", "--", str(PRICES)).split():
        try:
            doc = json.loads(git("show", f"{commit}:{PRICES}"))
        except (subprocess.CalledProcessError, ValueError) as e:
            print(f"backfill: skipped {commit[:7]}: {e}")
            continue
        states = {}
        for path in git("ls-tree", "--name-only", commit, f"{STATES}/").split():
            name = Path(path).stem
            if path.endswith(".json") and (is_deck_state(name) or name in ("collection", "receiving")):
                try:
                    states[name] = json.loads(git("show", f"{commit}:{path}"))
                except (subprocess.CalledProcessError, ValueError):
                    pass
        col, recv = states.pop("collection", {}), states.pop("receiving", {})
        asof, _t, _o, crows = price_day(doc, col, recv, states, cinfo, extra)
        print(f"backfill: {commit[:7]} prices of {asof}: {len(crows)} cards/versions")


def load_state(path):
    """A saved state file, or {} when it doesn't exist. A file that exists but can't be read raises:
    better a failed step than a night recorded as an empty collection."""
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def main():
    cinfo = card_info()
    try:
        doc = json.loads(PRICES.read_text(encoding="utf-8"))
        by_pid, std, std_pid, meta, asof = price_tables(doc)
    except Exception as e:
        report("market_value", False, f"could not read {PRICES}: {e}")
        return 1
    col_file, recv_file = STATES / "collection.json", STATES / "receiving.json"
    try:
        col, recv = load_state(col_file), load_state(recv_file)
    except (OSError, ValueError) as e:
        report("market_value", False, f"could not read the collection or receiving file: {e}")
        return 1
    decks, unread = {}, []
    for f in sorted(STATES.glob("*.json")):
        if not is_deck_state(f.stem):
            continue
        try:
            decks[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"::warning title=Market value::skipped saved state {f.stem}: {e}")
            unread.append(f.stem)
    owned, arrived = owned_versions(col, recv), arrived_lines(recv)

    # 1. data/market_value.csv (the value graph), dated by the run, written first so a problem in
    #    the price-history steps below never costs the graph its point
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    rows = []
    if col_file.exists() or recv_file.exists():
        value, cards = collection_value(owned, by_pid, std)
        rows.append({"date": today, "series": "Collection", "value": f"{value:.2f}", "cards": cards})
    if recv_file.exists():
        value, cards = total_spend(recv)
        rows.append({"date": today, "series": SPEND, "value": f"{value:.2f}", "cards": cards})
    for name, state in decks.items():
        value, cards = deck_value(state.get("deck"), std, by_pid, arrived)
        if cards:
            rows.append({"date": today, "series": name, "value": f"{value:.2f}", "cards": cards})
    write_csv(OUT, FIELDS, today, rows, lambda r: (r["date"], {"Collection": 0, SPEND: 1}.get(r["series"], 2), r["series"]))
    for r in rows:
        print(f"{r['date']}  {r['series']:<20} ${r['value']:>10}  ({r['cards']} cards)")

    # 1b. deck list changes (marked on the value graph); a problem here never costs the graph its point
    try:
        if DECK_CHANGES.exists():
            dc_doc = json.loads(DECK_CHANGES.read_text(encoding="utf-8"))   # unreadable: fail, don't start over
        else:
            dc_doc = {}
        dc_doc, logged = deck_changes_update(dc_doc, today, decks, unread)
        write_json(DECK_CHANGES, dc_doc)
        for name, diff in logged:
            print(f"{today}  {name}: card list changed " + ", ".join(f"{n:+d} {c}" for c, n in diff.items()))
        dc_error = None
    except Exception as e:
        dc_error = f"value graph updated, but the deck list changes failed: {e!r}"

    # 2. price history, holdings and the market (the Market page)
    try:
        if "--backfill" in sys.argv[1:]:
            now = card_rows("", owned, recv, [st.get("deck") for st in decks.values()], by_pid, std, std_pid, (), arrived)
            backfill(cinfo, {(r["card"], int(r["pid"]) if r["pid"] else None) for r in now})
        asof, _t, _o, crows = price_day(doc, col, recv, decks, cinfo)
        write_json(HOLDINGS_OUT, holdings_doc(asof, owned, {n: st.get("deck") for n, st in decks.items()},
                                              crows, std_pid, meta, cinfo, arrived))
    except Exception as e:
        report("market_value", False, f"value graph updated, but the price history / market files failed: {e!r}")
        return 1
    print(f"prices of {asof}: {len(crows)} cards/versions -> {CARD_OUT}, {HOLDINGS_OUT}, market index")
    if dc_error:
        report("market_value", False, dc_error)
        return 1
    report("market_value", True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
