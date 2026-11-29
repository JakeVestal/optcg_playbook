#!/usr/bin/env python3
"""Nightly: group each card's TCGplayer printings by artwork -> data/art_groups.json.

Different printings of a card often share one illustration: deck reprints, promos with a small
"Winner" / "4th Anniversary" stamp, an "EN" mark, a recoloured "Winner" background, a full-art
version... Names can't tell which, so we compare the images.

Method: keypoint matching (OpenCV ORB). In the illustration area of each 400px product image we
find ~1500 small distinctive spots (corners of eyes, folds, hair strands), match them between two
images and fit one upright move + zoom (RANSAC) that most matches agree on. The same illustration
keeps its line art through recolouring (tinted "Winner" backgrounds, silver/monochrome "Anniversary"
treatments, black-and-white "Parallel" versions), stamps and full-art framing, so its matches line
up under a clean transform: rotation ~0 and a moderate zoom (art placed a bit larger or smaller in
the frame). Different illustrations give only a few scattered matches whose best transform is
nonsense (rotated, or zoomed far in/out). Rule, checked with aligned overlays on hand-reviewed pairs
across the whole range:
  * STRONG_INLIERS or more agreeing matches = same picture, whatever the transform. Every such pair
    with odd geometry was the same picture: tilted product photos (Winner Pack Vol. 1, up to 24
    degrees), Box Toppers (the drawing framed at half size), a close-up crop.
  * MIN_INLIERS..STRONG_INLIERS = same picture only with a clean transform: rotation within
    MAX_ROTATION degrees, zoom within ZOOM_RANGE. Odd geometry at these counts is coincidence.
  * "Manga" versions (a reused figure on a manga background) always stay their own picture.
The page folds reprints and special editions of one picture into one tile (cheapest price).
Only printings of ONE card number are compared.

Files
  data/art_fingerprints.json  {productId: "<64 hex>" | "missing:<date>" | "placeholder:<date>"}
                              a small whole-image hash per product, used to spot TCGplayer's
                              placeholder ("no image") picture; missing/placeholder products are
                              re-checked every RETRY_DAYS days in case a real image appears.
  data/art_pairs.json         {"<pidA>-<pidB>": [matches, zoom, rotation]} cache of compared pairs,
                              so each pair is computed once; nightly runs only handle new or
                              newly-imaged products. Changing the thresholds needs no recompute.
  data/art_groups.json        {"groups": {cardNumber: [[productId, ...], ...]},   one list per art
                               "unknown": {cardNumber: [productId, ...]},          no usable image
                               "placeholderHashes": [...], "rule": {thresholds used}}
"""
import datetime, json, sys, time, urllib.error, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import cv2
import numpy as np
from scraper_status import report

PRICES = Path("data/tcgplayer.json")
FPS = Path("data/art_fingerprints.json")
PAIRS = Path("data/art_pairs.json")
OUT = Path("data/art_groups.json")
IMG = "https://tcgplayer-cdn.tcgplayer.com/product/{}_400w.jpg"
HEADERS = {"User-Agent": "optcg-playbook/1.0 (art grouping)"}
STRONG_INLIERS = 40       # this many agreeing keypoint matches = same picture, whatever the transform
MIN_INLIERS = 20          # agreeing matches needed (with a clean transform) for "same picture"
MAX_ROTATION = 3.0        # degrees; printings of one art are never rotated
ZOOM_RANGE = (0.55, 1.8)  # the art may sit somewhat larger/smaller in the frame; beyond = a close-up crop
ORB_FEATURES = 1500
PLACEHOLDER_SPREAD = 5    # an identical hash on this many different card numbers = placeholder image
RETRY_DAYS = 7            # re-check products without a (real) image weekly
WORKERS = 4               # polite: a few downloads at a time
FIX = "Fix scripts/art_fingerprints.py."
TODAY = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

cv2.setRNGSeed(0)   # RANSAC is randomised; a fixed seed keeps results identical between runs
ORB = cv2.ORB_create(nfeatures=ORB_FEATURES, scaleFactor=1.2, nlevels=8, edgeThreshold=15, patchSize=21)
MATCHER = cv2.BFMatcher(cv2.NORM_HAMMING)


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def download(pid):
    """-> (pid, grayscale image | "missing" | None for a temporary failure)"""
    for attempt in range(3):
        try:
            req = urllib.request.Request(IMG.format(pid), headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as r:
                img = cv2.imdecode(np.frombuffer(r.read(), np.uint8), cv2.IMREAD_GRAYSCALE)
            return pid, img if img is not None else "missing"
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):   # TCGplayer answers 403 for products without an image
                return pid, "missing"
        except Exception:
            pass
        time.sleep(1 + attempt)
    return pid, None


def dhash(img):
    small = cv2.resize(img, (17, 16), interpolation=cv2.INTER_AREA).astype(int)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return f"{int(''.join('1' if b else '0' for b in bits), 2):064x}"


# Compared area: the illustration only. Left out: the top frame band (cost, power, attribute), the
# left counter strip, the text box, and the "SAMPLE" watermark band that TCGplayer puts on every
# image (all identical on every printing, so they made different arts look alike).
ART_BOX = (0.10, 0.12, 0.92, 0.62)        # x0, y0, x1, y1 as fractions of the card
SAMPLE_BAND = (0.40, 0.58)                # y range of the watermark, masked out


def features(img):
    h, w = img.shape
    x0, y0, x1, y1 = ART_BOX
    art = cv2.equalizeHist(img[int(h * y0):int(h * y1), int(w * x0):int(w * x1)])
    mask = np.full(art.shape, 255, np.uint8)
    mask[int(h * SAMPLE_BAND[0]) - int(h * y0):int(h * SAMPLE_BAND[1]) - int(h * y0), :] = 0
    return ORB.detectAndCompute(art, mask)


def matches(fa, fb):
    """-> [agreeing matches, zoom, rotation in degrees] for the best upright move + zoom"""
    (ka, da), (kb, db) = fa, fb
    if da is None or db is None or len(ka) < 8 or len(kb) < 8:
        return [0, 0, 0]
    good = [m[0] for m in MATCHER.knnMatch(da, db, k=2) if len(m) == 2 and m[0].distance < 0.8 * m[1].distance]
    if len(good) < 8:
        return [len(good), 0, 0]
    src = np.float32([ka[m.queryIdx].pt for m in good])
    dst = np.float32([kb[m.trainIdx].pt for m in good])
    M, mask = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=4.0)
    if M is None or mask is None:
        return [0, 0, 0]
    zoom = float(np.hypot(M[0, 0], M[1, 0]))
    rot = float(np.degrees(np.arctan2(M[1, 0], M[0, 0])))
    return [int(mask.sum()), round(zoom, 3), round(rot, 2)]


def same_art(v, name_a="", name_b=""):
    if not isinstance(v, list) or len(v) != 3:
        return False
    n, zoom, rot = v
    if ("manga" in name_a.lower()) != ("manga" in name_b.lower()):
        return False
    if n >= STRONG_INLIERS:
        return True
    return n >= MIN_INLIERS and abs(rot) <= MAX_ROTATION and ZOOM_RANGE[0] <= zoom <= ZOOM_RANGE[1]


def pair_key(a, b):
    return f"{min(a, b)}-{max(a, b)}"


def stale(v):
    """missing/placeholder results older than RETRY_DAYS are fetched again."""
    if ":" not in v:
        return False
    when = v.partition(":")[2] or "2000-01-01"
    return (datetime.date.fromisoformat(TODAY) - datetime.date.fromisoformat(when)).days >= RETRY_DAYS


def group(pids, pairs, names):
    parent = {p: p for p in pids}
    def root(p):
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p
    for i, a in enumerate(pids):
        for b in pids[i + 1:]:
            if same_art(pairs.get(pair_key(a, b)), names.get(a, ""), names.get(b, "")):
                parent[root(a)] = root(b)
    out = defaultdict(list)
    for p in pids:
        out[root(p)].append(p)
    return sorted((sorted(g) for g in out.values()), key=lambda g: g[0])


def write_map(path, mapping):
    """one entry per line, so nightly diffs stay small"""
    body = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}" for k, v in mapping)
    path.write_text("{\n" + body + "\n}\n", encoding="utf-8")


def main():
    try:
        cards = json.loads(PRICES.read_text(encoding="utf-8"))["cards"]
    except Exception as e:
        report("art", False, f"could not read {PRICES}: {e}", fix_hint=FIX)
        return 1
    fps = load_json(FPS, {})
    pairs = {k: v for k, v in load_json(PAIRS, {}).items() if isinstance(v, list)}   # older format: recompute
    prev = load_json(OUT, {})
    placeholder_hashes = set(prev.get("placeholderHashes", []))
    multi = {num: [p[0] for p in prods] for num, prods in cards.items() if len(prods) > 1}
    names = {p[0]: p[1] or "" for prods in cards.values() for p in prods}

    def usable(pid):
        v = fps.get(str(pid))
        return bool(v) and ":" not in v and v not in placeholder_hashes

    # card numbers needing work: a product without a fresh result, or a usable pair never compared
    work = {}
    for num, pids in multi.items():
        need_fetch = [p for p in pids if str(p) not in fps or stale(fps[str(p)])]
        ok = [p for p in pids if usable(p)]
        missing_pairs = any(pair_key(a, b) not in pairs for i, a in enumerate(ok) for b in ok[i + 1:])
        if need_fetch or missing_pairs:
            work[num] = pids
    print(f"Art grouping: {len(multi)} cards with several printings; {len(work)} need work")

    started, failed, computed = time.time(), 0, 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for n, (num, pids) in enumerate(sorted(work.items()), 1):
            todo = [p for p in pids if str(p) not in fps or stale(fps[str(p)]) or usable(p)]
            feats = {}
            for pid, img in pool.map(download, todo):
                if img is None:
                    failed += 1
                elif isinstance(img, str):
                    fps[str(pid)] = f"missing:{TODAY}"
                else:
                    h = dhash(img)
                    fps[str(pid)] = f"placeholder:{TODAY}" if h in placeholder_hashes else h
                    if h not in placeholder_hashes:
                        feats[pid] = features(img)
            got = sorted(feats)
            for i, a in enumerate(got):
                for b in got[i + 1:]:
                    k = pair_key(a, b)
                    if k not in pairs:
                        pairs[k] = matches(feats[a], feats[b])
                        computed += 1
            if n % 200 == 0:
                print(f"  {n}/{len(work)} cards ({time.time() - started:.0f}s)")

    # placeholder pictures: the identical hash on many unrelated card numbers
    spread = defaultdict(set)
    for num, pids in multi.items():
        for p in pids:
            v = fps.get(str(p))
            if v and ":" not in v:
                spread[v].add(num)
    new_ph = {h for h, nums in spread.items() if len(nums) >= PLACEHOLDER_SPREAD}
    placeholder_hashes |= new_ph
    for k, v in list(fps.items()):
        if v in placeholder_hashes:
            fps[k] = f"placeholder:{TODAY}"

    groups, unknown = {}, {}
    for num, pids in sorted(multi.items()):
        ok = [p for p in pids if usable(p)]
        bad = [p for p in pids if not usable(p)]
        if ok:
            groups[num] = group(sorted(ok), pairs, names)
        if bad:
            unknown[num] = sorted(bad)
    write_map(FPS, sorted(fps.items(), key=lambda kv: int(kv[0])))
    write_map(PAIRS, sorted(pairs.items(), key=lambda kv: tuple(int(x) for x in kv[0].split("-"))))
    rule = {"strongInliers": STRONG_INLIERS, "minInliers": MIN_INLIERS, "maxRotation": MAX_ROTATION, "zoomRange": list(ZOOM_RANGE)}
    OUT.write_text(json.dumps({"rule": rule, "placeholderHashes": sorted(placeholder_hashes),
                               "groups": groups, "unknown": unknown}, separators=(",", ":")) + "\n", encoding="utf-8")
    arts = sum(len(g) for g in groups.values())
    print(f"Wrote {OUT}: {len(groups)} cards -> {arts} distinct arts; {computed} new pair comparisons; "
          f"{len(placeholder_hashes)} placeholder picture(s); {sum(len(v) for v in unknown.values())} printings without a usable image; "
          f"{time.time() - started:.0f}s")
    if failed > max(20, sum(len(p) for p in work.values()) * 0.1):
        report("art", False, f"{failed} images could not be downloaded (will retry next night)", fix_hint=FIX)
        return 1
    report("art", True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
