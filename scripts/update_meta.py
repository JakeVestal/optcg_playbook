"""Nightly tournament meta for Deck Lab (PROJECT_GUIDE.md §18.6): which Leaders are played, how they
place, and measured Leader-vs-Leader match results, from the Limitless TCG public API.

Source: https://play.limitlesstcg.com/api (docs: https://docs.limitlesstcg.com/developer.html). The
tournament endpoints need no API key; the rate limit is 50 calls per 5 minutes, so calls are paced
and each run fetches only events it hasn't stored yet (two calls per event: standings and pairings).
Other meta sites (oplaytcg.com, onepiece.gg, exburst.dev) disallow AI and research bots in their
robots.txt, so they are not used.

Writes data/meta_stats.json. Only per-Leader totals are stored per event, never player names.
Usage: python3 scripts/update_meta.py [--dry-run]
"""
import datetime, json, re, sys, time, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scraper_status import report  # noqa: E402

API = "https://play.limitlesstcg.com/api"
OUT = Path("data/meta_stats.json")
UA = {"User-Agent": "optcg-playbook-meta/1.0 (nightly Deck Lab meta summary)"}
WINDOW_DAYS = 35        # events older than this drop out
MIN_PLAYERS = 16        # skip small locals: too few games to say much
MAX_NEW = 20            # new events per run (2 calls each); the rest come on later nights
PACE = 6.5              # seconds between calls: about 46 per 5 minutes, under the 50 limit
LEADER = re.compile(r"^[A-Z]{1,4}\d{0,3}-\d{1,4}$")
_last = [0.0]


def get(path):
    wait = PACE - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(API + path, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        _last[0] = time.time()
        rl = r.headers.get("ratelimit") or ""
        m = re.search(r"r=(\d+);\s*t=(\d+)", rl)
        if m and int(m.group(1)) < 3:          # nearly out of calls: wait for the window to reset
            time.sleep(int(m.group(2)) + 2)
        return json.loads(r.read().decode("utf-8"))


def event_summary(t, standings, pairings):
    """Per-Leader totals and Leader-pair match results for one event (no player names kept)."""
    if not isinstance(standings, list) or not isinstance(pairings, list):
        raise ValueError("standings / pairings are not lists")
    leader_of, decks = {}, {}
    for s in standings:
        if not isinstance(s, dict) or "player" not in s or "placing" not in s:
            raise ValueError("a standings row lacks player / placing")
        lid = ((s.get("deck") or {}).get("id") or "").strip()
        if not LEADER.match(lid):
            continue
        leader_of[s["player"]] = lid
        rec = s.get("record") or {}
        d = decks.setdefault(lid, [0, 0, 0, 0, 0, 0])      # decks, top 8, won the event, wins, losses, ties
        d[0] += 1
        d[1] += 1 if (s.get("placing") or 999) <= 8 else 0
        d[2] += 1 if s.get("placing") == 1 else 0
        d[3] += int(rec.get("wins") or 0)
        d[4] += int(rec.get("losses") or 0)
        d[5] += int(rec.get("ties") or 0)
    pairs = {}
    for p in pairings:
        if not isinstance(p, dict) or "player1" not in p:
            raise ValueError("a pairing lacks player1")
        a, b = leader_of.get(p.get("player1")), leader_of.get(p.get("player2"))
        if not a or not b or a == b:          # byes, unknown decks and mirrors say nothing about a matchup
            continue
        w = p.get("winner")
        res = 0 if w == p["player1"] else 1 if w == p["player2"] else 2
        key, flip = (f"{a}|{b}", False) if a < b else (f"{b}|{a}", True)
        r = pairs.setdefault(key, [0, 0, 0])   # wins of the first Leader, of the second, ties / unfinished
        r[2 if res == 2 else (res ^ 1 if flip else res)] += 1
    return {"id": t["id"], "date": t["date"][:10], "players": t.get("players"), "decks": decks, "pairs": pairs}


def aggregate(events, names):
    lead, pairs = {}, {}
    for e in events:
        for lid, d in e["decks"].items():
            a = lead.setdefault(lid, [0] * 6)
            for i in range(6):
                a[i] += d[i]
        for k, r in e["pairs"].items():
            a = pairs.setdefault(k, [0, 0, 0])
            for i in range(3):
                a[i] += r[i]
    total = sum(v[0] for v in lead.values()) or 1
    leaders = []
    for lid, (n, top8, won, w, l, t) in lead.items():
        leaders.append({"id": lid, "name": names.get(lid, ""), "decks": n, "share": round(n / total, 4), "top8": top8,
                        "events_won": won, "wins": w, "losses": l, "ties": t,
                        "win_rate": round(w / (w + l), 4) if w + l else None})
    leaders.sort(key=lambda x: (-x["decks"], x["id"]))
    return leaders, dict(sorted(pairs.items()))


def card_names():
    import csv
    try:
        with open("data/cards.csv", encoding="utf-8") as f:
            return {r["id"]: r["name"] for r in csv.DictReader(f) if r.get("category") == "LEADER"}
    except OSError:
        return {}


def main(argv):
    dry = "--dry-run" in argv
    try:
        old = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    today = datetime.date.today()
    since = (today - datetime.timedelta(days=WINDOW_DAYS)).isoformat()
    kept = [e for e in old.get("events", []) if e.get("date", "") >= since]
    have = {e["id"] for e in kept}
    try:
        found, page = [], 1
        while page <= 6:
            ts = get(f"/tournaments?game=OP&limit=50&page={page}")
            if not isinstance(ts, list):
                raise ValueError("/tournaments did not return a list")
            if not ts:
                break
            for t in ts:
                if not isinstance(t, dict) or "id" not in t or "date" not in t:
                    raise ValueError("a tournament lacks id / date")
                if (t.get("date") or "")[:10] < since:
                    continue
                if t.get("format") not in (None, "", "STANDARD") or (t.get("players") or 0) < MIN_PLAYERS:
                    continue
                if t["id"] not in have and (t.get("date") or "")[:10] <= today.isoformat():
                    found.append(t)
            if (ts[-1].get("date") or "")[:10] < since:
                break
            page += 1
        found.sort(key=lambda t: t["date"])
        new = []
        for t in found[:MAX_NEW]:
            new.append(event_summary(t, get(f"/tournaments/{t['id']}/standings"), get(f"/tournaments/{t['id']}/pairings")))
    except ValueError as e:
        report("meta", False, f"Limitless API answered in an unexpected shape: {e}", broken=True,
               fix_hint="Check https://docs.limitlesstcg.com/developer/tournaments.html and update scripts/update_meta.py.")
        return 1
    except Exception as e:  # network, rate limit, HTTP errors: keep the last file
        report("meta", False, f"Limitless API not reachable: {e}")
        return 1
    events = sorted(kept + new, key=lambda e: (e["date"], e["id"]))
    leaders, pairs = aggregate(events, card_names())
    data = {
        "version": 1,
        "source": "Limitless TCG API (play.limitlesstcg.com/api): One Piece events with 16+ players, Standard",
        "window_days": WINDOW_DAYS, "min_players": MIN_PLAYERS,
        "from": events[0]["date"] if events else None, "to": events[-1]["date"] if events else None,
        "n_events": len(events), "n_decks": sum(x["decks"] for x in leaders),
        "leaders": leaders, "matchups": pairs, "events": events,
    }
    print(f"update_meta: {len(events)} events ({len(new)} new, {len(found) - len(new)} left for later nights), "
          f"{data['n_decks']} decks, {len(leaders)} Leaders, {len(pairs)} Leader pairs")
    for x in leaders[:10]:
        wr = f"{x['win_rate']:.0%}" if x["win_rate"] is not None else "—"
        print(f"  {x['share']:6.1%}  {x['id']} {x['name']}: {x['decks']} decks, {x['top8']} top 8, won {x['events_won']}, win rate {wr}")
    if data["events"] and old.get("events") == data["events"]:
        print("update_meta: no change")
    elif not dry:
        tmp = OUT.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        tmp.replace(OUT)
        print(f"update_meta: wrote {OUT}")
    report("meta", True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
