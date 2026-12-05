#!/usr/bin/env python3
"""Nightly market value calculation -> data/market_value.csv (feeds the graph on the Utility Cards page).

One row per series per night:  date,series,value,cards
  * "Collection": cards in the house: manual entries (saved_states/collection.json) + arrived
    purchases (saved_states/receiving.json), per card + version, never below 0. A recorded version is priced at its own TCGplayer
    market price; a copy without a version at the standard version's price.
  * one series per saved deck (saved_states/<name>.json, except default, collection and receiving)
    that has cards in its Deck: copies used from the collection (the deck entry's "alloc", by
    version) at that version's price, the rest at the standard version's price.
Same pricing as index.html (priceOf / stdPrice / defaultVersion). Re-running on the same day
replaces that day's rows, so a manual run never creates duplicates. History is kept forever; the
page shows the last 3 months by default.

Also, per card -> data/card_prices.csv:  date,card,pid,price,owned
  One row per card + version we care about, with that night's TCGplayer market price, so price
  history builds up as we go (tcgplayer.json only ever holds today's prices):
  * every version in the collection (owned = copies in the house); a copy without a version has an
    empty pid and is priced at the standard version, as above;
  * every version still coming (in the mail or missing, not refunded), owned 0 unless we also have it;
  * the standard version of every card in a saved deck's Deck, so a deck's cards are tracked even
    before we own them.
  price is empty when TCGplayer has no price that night. Same-day re-runs replace the day's rows.
"""
import csv, datetime, json, re, sys
from pathlib import Path
from scraper_status import report

PRICES = Path("data/tcgplayer.json")
STATES = Path("saved_states")
OUT = Path("data/market_value.csv")
FIELDS = ["date", "series", "value", "cards"]
CARD_OUT = Path("data/card_prices.csv")
CARD_FIELDS = ["date", "card", "pid", "price", "owned"]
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


def card_rows(today, owned, recv, decks, by_pid, std, std_pid):
    """Rows for data/card_prices.csv (see the top of this file)."""
    have = {}   # (card number, pid or None) -> copies in the house
    for (cid, pid), q in owned.items():
        if q > 0:
            k = (base_id(cid), pid)
            have[k] = have.get(k, 0) + q
    tracked = set(have)
    for p in recv.get("purchases") or []:
        cid, pid = str(p.get("id") or ""), p.get("pid")
        if not p.get("arrived") and not p.get("removed") and CARD_ID.match(cid) and isinstance(pid, int):
            tracked.add((base_id(cid), pid))
    for deck in decks:
        for d in deck or []:
            num = base_id(str((d or {}).get("id") or ""))
            if CARD_ID.match(num) and qty((d or {}).get("qty")) > 0 and std_pid.get(num):
                tracked.add((num, std_pid[num]))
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


def deck_value(deck, std, by_pid, arrived=None):
    # arrived: {purchase line key: pid} for lines that arrived; a deck's claim on such a line ("mail")
    # counts as one of our copies of that version, as the page settles it (settleClaims)
    total, cards = 0.0, 0
    for d in deck or []:
        cid, q = str((d or {}).get("id") or ""), qty((d or {}).get("qty"))
        if not CARD_ID.match(cid) or q <= 0:
            continue
        cards += q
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
            pid = int(v) if re.fullmatch(r"\d{1,12}", str(v)) else None
            price = version_price(cid, pid, by_pid, std)
            if price is not None:
                total += price * n
            left -= n
        price = std.get(base_id(cid))
        if price is not None and left > 0:
            total += price * left
    return round(total, 2), cards


def main():
    try:
        prices = json.loads(PRICES.read_text(encoding="utf-8"))["cards"]
    except Exception as e:
        report("market_value", False, f"could not read {PRICES}: {e}")
        return 1
    by_pid, std, std_pid = {}, {}, {}
    for num, prods in prices.items():
        pick = standard_version(prods)
        std[num], std_pid[num] = (pick[3], pick[0]) if pick else (None, None)
        for pid, _name, _abbr, price in prods:
            by_pid[pid] = price

    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    rows, owned, recv, decks = [], {}, {}, []
    col_file, recv_file = STATES / "collection.json", STATES / "receiving.json"
    if col_file.exists() or recv_file.exists():
        col = json.loads(col_file.read_text(encoding="utf-8")) if col_file.exists() else {}
        recv = json.loads(recv_file.read_text(encoding="utf-8")) if recv_file.exists() else {}
        owned = owned_versions(col, recv)
        value, cards = collection_value(owned, by_pid, std)
        rows.append({"date": today, "series": "Collection", "value": f"{value:.2f}", "cards": cards})
    arrived = {}
    try:
        recv_all = json.loads(recv_file.read_text(encoding="utf-8")) if recv_file.exists() else {}
        for p in recv_all.get("purchases") or []:
            if p.get("arrived") and not p.get("removed") and p.get("key"):
                arrived[p["key"]] = p.get("pid")
    except Exception as e:
        print(f"::warning title=Market value::could not read receiving for deck claims: {e}")
    for f in sorted(STATES.glob("*.json")):
        name = f.stem
        if name.lower() in ("default", "collection", "receiving") or not STATE_NAME.match(name):
            continue
        try:
            state = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"::warning title=Market value::skipped saved state {name}: {e}")
            continue
        decks.append(state.get("deck"))
        value, cards = deck_value(state.get("deck"), std, by_pid, arrived)
        if cards:
            rows.append({"date": today, "series": name, "value": f"{value:.2f}", "cards": cards})

    write_csv(OUT, FIELDS, today, rows, lambda r: (r["date"], r["series"] != "Collection", r["series"]))
    for r in rows:
        print(f"{r['date']}  {r['series']:<20} ${r['value']:>10}  ({r['cards']} cards)")
    crows = card_rows(today, owned, recv, decks, by_pid, std, std_pid)
    write_csv(CARD_OUT, CARD_FIELDS, today, crows, lambda r: (r["date"], r["card"], int(r["pid"] or 0)))
    print(f"{today}  card prices: {len(crows)} cards/versions -> {CARD_OUT}")
    report("market_value", True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
