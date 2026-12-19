#!/usr/bin/env python3
"""Parity test: deck-lab-engine.js build() must give the same edges as scripts/build_edges.py build().

For every saved deck: the edges among its cards; for a few decks also "focus" mode (the deck against
every card in the pool: what the page's suggested additions use). Each edge is compared on type,
ends, weight (±0.0015 for rounding), weight parts, explanation and both quotes.

Run: python3 scripts/test_edges_parity.py      (needs Node 18+)
"""
import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_edges as be  # noqa: E402

NODE = r"""
const fs = require('fs');
const DL = require(process.argv[1]);
const ir = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')).cards;
const jobs = JSON.parse(fs.readFileSync(0, 'utf8'));
const pool = new DL.Pool(ir);
const out = {};
for (const [key, job] of Object.entries(jobs)) out[key] = job.focus ? DL.build(pool, null, job.ids) : DL.build(pool, job.ids);
process.stdout.write(JSON.stringify(out));
"""
FOCUS_DECKS = ("Zoro", "Saint_Gunko_OP18-060", "Yves-Franky")


def main():
    ir = be.load_ir()
    pool = be.Pool(ir)
    decks = sorted(p.stem for p in be.STATES.glob("*.json") if p.stem not in ("default", "collection", "receiving"))
    jobs, py = {}, {}
    for name in decks:
        ids = sorted(be.load_deck(name, ir))
        if not ids:
            continue
        jobs[name] = {"ids": ids, "focus": False}
        py[name] = be.build(pool, set(ids))
    for name in FOCUS_DECKS:
        if name in jobs:
            jobs[name + " (focus)"] = {"ids": jobs[name]["ids"], "focus": True}
            py[name + " (focus)"] = be.build(pool, None, set(jobs[name]["ids"]))
    res = subprocess.run(["node", "-e", NODE, str(ROOT / "deck-lab-engine.js"), str(be.IR_FILE)],
                         input=json.dumps(jobs), capture_output=True, text=True, check=True)
    js = json.loads(res.stdout)
    bad = 0
    total = 0
    for key in jobs:
        a = {(e["t"], e["a"], e["b"]): e for e in py[key]}
        b = {(e["t"], e["a"], e["b"]): e for e in js[key]}
        total += len(a)
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                bad += 1
                print(f"{key}: {'only in Python' if k in a else 'only in JS'} {k}")
                continue
            x, y = a[k], b[k]
            diffs = [f for f in ("why", "qa", "qb") if x[f] != y[f]]
            if abs(x["w"] - y["w"]) > 0.0015 or any(abs(p - q) > 0.0015 for p, q in zip(x["c"], y["c"])):
                diffs.append(f"w {x['w']} vs {y['w']}")
            if diffs:
                bad += 1
                print(f"{key}: {k} differs in {', '.join(diffs)}")
                for f in ("why", "qa", "qb"):
                    if x[f] != y[f]:
                        print(f"    py: {x[f]}\n    js: {y[f]}")
        if [(e["t"], e["a"], e["b"]) for e in py[key]] != [(e["t"], e["a"], e["b"]) for e in js[key]] and not bad:
            bad += 1
            print(f"{key}: same edges, different order")
    print(f"parity: {len(jobs)} edge sets, {total} edges, {bad} differences")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
