"""Nightly: the official banned / restricted / banned-pair list → data/ban_list.json (Deck Lab, §18.7).

Source: https://en.onepiece-cardgame.com/news/restriction.html, the section "Cards with Active
Restrictions": an <h4> per category (Banned Cards, Restricted Cards, Banned Pair Cards) followed by
<ul> lists of card links; each banned pair is its own two-item <ul>. Alt-art printings are included by
the official rule ("Parallel cards included"), so ids are base card numbers.

Refuses to write when the section or a category heading is missing, or a pair doesn't have exactly two
cards (the page changed: report as broken). Rewrites only on change.
Usage: python3 scripts/update_ban_list.py [--dry-run] [--file saved.html]
"""
import csv, datetime, html, json, re, sys, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scraper_status import report  # noqa: E402

URL = "https://en.onepiece-cardgame.com/news/restriction.html"
OUT = Path("data/ban_list.json")
UA = {"User-Agent": "Mozilla/5.0 (compatible; optcg-playbook-bot/1.0; nightly ban list sync)"}
CARD = re.compile(r">\s*((?:OP|ST|EB|PRB|P)\d{0,3}-\d{1,4})\s+([^<]+)<")


def parse(page):
    i = page.find("Cards with Active Restrictions")
    if i < 0:
        raise ValueError('no "Cards with Active Restrictions" section')
    j = page.find("<h3", i + 10)
    sec = page[i: j if j > 0 else len(page)]
    heads = {k: sec.find(f"<h4>{k}</h4>") for k in ("Banned Cards", "Restricted Cards", "Banned Pair Cards")}
    if min(heads.values()) < 0:
        raise ValueError(f"missing category heading(s): {[k for k, v in heads.items() if v < 0]}")
    order = sorted(heads.items(), key=lambda x: x[1]) + [("end", len(sec))]
    part = {k: sec[a:order[n + 1][1]] for n, (k, a) in enumerate(order[:-1])}
    cards = lambda s: [{"id": m.group(1), "name": html.unescape(m.group(2)).strip()} for m in CARD.finditer(s)]
    pairs = []
    for ul in re.findall(r"<ul>([\s\S]*?)</ul>", part["Banned Pair Cards"]):
        c = cards(ul)
        if len(c) != 2:
            raise ValueError(f"a banned pair lists {len(c)} cards")
        pairs.append(c)
    m = re.search(r"Banned/Restricted Cards effective from ([A-Z][a-z]+ \d{1,2}, \d{4})", page)
    eff = datetime.datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat() if m else None
    return {"banned": cards(part["Banned Cards"]), "restricted": cards(part["Restricted Cards"]), "pairs": pairs, "effective": eff}


def main(argv):
    dry = "--dry-run" in argv
    try:
        if "--file" in argv:
            page = Path(argv[argv.index("--file") + 1]).read_text(encoding="utf-8")
        else:
            with urllib.request.urlopen(urllib.request.Request(URL, headers=UA), timeout=30) as r:
                page = r.read().decode("utf-8", "replace")
    except Exception as e:
        report("ban_list", False, f"official ban list page not reachable: {e}")
        return 1
    try:
        got = parse(page)
    except ValueError as e:
        report("ban_list", False, f"the official ban list page changed: {e}", broken=True,
               fix_hint="Update parse() in scripts/update_ban_list.py; data/ban_list.json keeps the last good list.")
        return 1
    with open("data/cards.csv", encoding="utf-8") as f:
        known = {r["id"] for r in csv.DictReader(f)}
    ids = [c["id"] for c in got["banned"] + got["restricted"]] + [c["id"] for p in got["pairs"] for c in p]
    unknown = sorted(set(i for i in ids if i not in known))
    if unknown:
        print(f"WARNING: ban list ids not in data/cards.csv: {', '.join(unknown)}")
    data = {"version": 1, "source": URL, "effective": got["effective"],
            "note": "Official and sanctioned tournaments. Alt-art printings are included (base card numbers).",
            "banned": got["banned"], "restricted": got["restricted"], "pairs": got["pairs"]}
    print(f"update_ban_list: {len(got['banned'])} banned, {len(got['restricted'])} restricted, {len(got['pairs'])} banned pairs"
          f" (effective {got['effective']})")
    try:
        old = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    if old == data:
        print("update_ban_list: no change")
    elif not dry:
        if old:
            print("update_ban_list: the official list CHANGED (see the diff of data/ban_list.json)")
        tmp = OUT.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(OUT)
        print(f"update_ban_list: wrote {OUT}")
    report("ban_list", True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
