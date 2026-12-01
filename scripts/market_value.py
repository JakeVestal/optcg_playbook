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
"""
import csv, datetime, json, re, sys
from pathlib import Path
from scraper_status import report

PRICES = Path("data/tcgplayer.json")
STATES = Path("saved_states")
OUT = Path("data/market_value.csv")
FIELDS = ["date", "series", "value", "cards"]
VARIANT_WORDS = re.compile(r"alternate art|manga|parallel|\bsp\b|gold|treasure|full art|serial|pre-?release|jolly roger|textured|foil", re.I)
VARIANT_SUFFIX = re.compile(r"_[pr]\d+$")
CARD_ID = re.compile(r"^[A-Z]{1,4}\d{0,3}-\d{1,4}(?:_[pr]\d{1,2})?$")
STATE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def base_id(cid):
    return VARIANT_SUFFIX.sub("", cid)


def standard_price(versions):
    """Same rule as defaultVersion() in index.html: a version not flagged as special art, cheapest
    first (no price sorts last); otherwise the cheapest version overall."""
    key = lambda v: (v[3] is None, v[3] if v[3] is not None else 0)
    plain = sorted((v for v in versions if not VARIANT_WORDS.search(v[1] or "")), key=key)
    pick = plain[0] if plain else (sorted(versions, key=key)[0] if versions else None)
    return pick[3] if pick else None


def qty(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def collection_value(col, recv, by_pid, std):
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


def deck_value(deck, std, by_pid):
    total, cards = 0.0, 0
    for d in deck or []:
        cid, q = str((d or {}).get("id") or ""), qty((d or {}).get("qty"))
        if not CARD_ID.match(cid) or q <= 0:
            continue
        cards += q
        left = q
        alloc = (d or {}).get("alloc")
        for v, n in (alloc.items() if isinstance(alloc, dict) else []):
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
    by_pid, std = {}, {}
    for num, prods in prices.items():
        std[num] = standard_price(prods)
        for pid, _name, _abbr, price in prods:
            by_pid[pid] = price

    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    rows = []
    col_file, recv_file = STATES / "collection.json", STATES / "receiving.json"
    if col_file.exists() or recv_file.exists():
        col = json.loads(col_file.read_text(encoding="utf-8")) if col_file.exists() else {}
        recv = json.loads(recv_file.read_text(encoding="utf-8")) if recv_file.exists() else {}
        value, cards = collection_value(col, recv, by_pid, std)
        rows.append({"date": today, "series": "Collection", "value": f"{value:.2f}", "cards": cards})
    for f in sorted(STATES.glob("*.json")):
        name = f.stem
        if name.lower() in ("default", "collection", "receiving") or not STATE_NAME.match(name):
            continue
        try:
            state = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"::warning title=Market value::skipped saved state {name}: {e}")
            continue
        value, cards = deck_value(state.get("deck"), std, by_pid)
        if cards:
            rows.append({"date": today, "series": name, "value": f"{value:.2f}", "cards": cards})

    old = []
    if OUT.exists():
        with open(OUT, newline="", encoding="utf-8") as fh:
            old = [r for r in csv.DictReader(fh) if r.get("date") != today]
    allrows = sorted(old + rows, key=lambda r: (r["date"], r["series"] != "Collection", r["series"]))
    tmp = OUT.with_suffix(".csv.tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(allrows)
    tmp.replace(OUT)
    for r in rows:
        print(f"{r['date']}  {r['series']:<20} ${r['value']:>10}  ({r['cards']} cards)")
    report("market_value", True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
