"""Shared health reporting for every nightly scraper / parser.

Each scraper calls report(name, ok, message, broken=...) once per run:
  * GitHub Actions: an "::error"/"::warning" annotation (shown in red on the run page and in the
    failure e-mail) and a section in the run's Summary page.
  * data/scraper-status.json: read by the website, which shows a red banner while anything is
    failing. It only changes when a status changes, so healthy nights don't create commits.

broken=True means "the page/feed was reachable but its structure is not what the parser expects":
the scraper itself has to be rewritten. broken=False failures are usually temporary (network).
"""
import datetime, json, os
from pathlib import Path

STATUS_FILE = Path("data/scraper-status.json")

NAMES = {
    "cards": "Official card list (en.onepiece-cardgame.com/cardlist)",
    "optcgjson": "Community card data (optcgjson, promo supplement)",
    "rules": "Official Comprehensive Rules PDF",
    "block_exceptions": "Official block-number exceptions page",
    "prices": "TCGplayer prices (tcgcsv.com)",
    "market_value": "Nightly market value calculation",
    "art": "Art grouping (TCGplayer image fingerprints)",
    "meta": "Tournament meta (Limitless TCG API)",
    "ban_list": "Official banned / restricted list check",
}


def _load():
    try:
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"scrapers": {}}


def report(name, ok, message="", broken=False, fix_hint=""):
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    label = NAMES.get(name, name)
    data = _load()
    scrapers = data.setdefault("scrapers", {})
    prev = scrapers.get(name, {})
    state = "ok" if ok else ("broken" if broken else "failed")
    entry = {
        "name": label,
        "state": state,
        "message": "" if ok else message[:500],
        "fix": "" if ok else fix_hint[:300],
        "since": prev.get("since", today) if prev.get("state") == state else today,
        "lastOk": today if ok else prev.get("lastOk", ""),
    }
    # "lastOk" is today on every good run, so a failure message's "Last OK" is the real last success
    # (the nightly job commits fresh prices every day anyway, so this adds no extra commits)
    scrapers[name] = entry
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if ok:
        print(f"[ok] {label}")
        return
    if broken:
        title = f"SCRAPER BROKEN: {label}"
        text = (f"{message} -- The source's page structure seems to have changed, so this scraper must be "
                f"rewritten. {fix_hint} Until then the site keeps showing the last good data "
                f"(last OK: {entry['lastOk'] or 'never'}).")
    else:
        title = f"Scraper failed: {label}"
        text = f"{message} -- Often temporary (network); if it repeats, investigate. Last OK: {entry['lastOk'] or 'never'}."
    # GitHub Actions annotation (red on the run page, included in failure e-mails)
    print(f"::error title={title}::{text}")
    print("=" * 78)
    print(title)
    print(text)
    print("=" * 78)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"## {'🛑' if broken else '⚠️'} {title}\n\n{text}\n\n")


class ScraperBroken(Exception):
    """The source was reachable but didn't have the structure the parser expects."""
