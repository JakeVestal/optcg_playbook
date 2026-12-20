# OPTCG Playbook — Guide for AI Assistants

Read this before changing anything in this repo.

## 1. What this project is

A static website (GitHub Pages: https://jakevestal.github.io/optcg_playbook/) for a competitive
**One Piece Card Game (OPTCG)** player. It has three jobs:

1. **Utility Cards tool (`index.html`)**: a searchable, filterable card database for finding and
   identifying cards while building **competitive 50-card tournament decks** (plus 1 Leader).
2. **Playbooks: removed 2026-12-09.** The five matchup pages (`playbooks/*.html`) were deleted,
   with every link to them, because their advice was not accurate enough. The owner wants a
   different approach for matchup pages; do not recreate the old ones. They are in git history.
3. **Rules page (`rules.html`)**: the official Bandai Comprehensive Rules, rendered from stored
   text, plus a log of rule changes.

There is no build step or framework. Every page is a single hand-written HTML file with inline
CSS and JS. The only live services the page calls are:
- our Cloudflare Worker `optcg-state` (reads the saved files and runs "Save changes", see §5 and §14);
- a community image proxy, `optcg-api.arjunbansal-ai.workers.dev/images/{id}`. If it fails, each
  image falls back to the official `en.onepiece-cardgame.com/images/cardlist/card/{id}.png`.
- TCGplayer's image CDN (shopping list only).

Everything else is a static file that the nightly job refreshes.

## 2. Repository map

| Path | Purpose |
|---|---|
| `index.html` | Utility Cards tool (the main page). Loads `data/cards.csv` at runtime. |
| `mobile.js`, `mobile.css` | The mobile site (§16): phone screens on top of `index.html`'s script. Loaded by `index.html` on every device; active only with `<html class="m-on">`. Bump their `?v=` in `index.html` when you change them. |
| `manifest.json`, `icons/` | Home-screen web app: name, colors and icons (`apple-touch-icon.png` 180px, 192px, 512px). |
| `rotation.html` | Reference page: official rotation exceptions (cards from rotated-out blocks that are still legal), rendered from `data/block_exceptions.json`. |
| `deck-lab.html`, `deck-lab-engine.js`, `deck-list.js` | Deck Lab (§18): card interactions, deck metrics, packages. Desktop page; `deck-list.js` (the deck-list line format) is shared with `index.html`. |
| `data/card_effects.json`, `data/packages.json` | Nightly Deck Lab data (§18): parsed card abilities; packages and families of Standard cards. Built by `scripts/parse_effects.py` and `scripts/build_packages.py` (`scripts/build_edges.py` is the reference edge builder). |
| `status-banner.js` | Loaded by `index.html`, `rotation.html`, `rules.html`, `market.html` and `deck-lab.html`. It shows a red banner while `data/scraper-status.json` reports a broken or failing scraper. |
| `market.html` | The Market page (§11): gainers / losers, momentum and volatility for our cards, decks and the whole OPTCG market, from the nightly price files. Static: reads only `data/`. |
| `rules.html` | **Generated** by `scripts/update_cards.py`. Do not hand-edit it; edit the generator. |
| `data/tcgplayer.json` | TCGplayer products and market prices per card number, built nightly by `scripts/update_prices.py` from tcgcsv.com. |
| `scripts/update_prices.py` | Nightly price sync: tcgcsv.com category 68 (One Piece), all groups, products + prices. |
| `worker/optcg-state.js` (**git-ignored, local only**) | Source of the Cloudflare Worker that reads the saved files and writes them for "Save changes" (§14). It is pasted into the Cloudflare dashboard by hand. It is kept on the owner's computer (back it up with `tools/`) and is no longer on GitHub; older versions remain in git history. |
| `data/cards.csv` | **Source of truth for all card data.** |
| `data/rules/comprehensive_rules.{pdf,txt}` | **Source of truth for the official rules.** |
| `data/rules/rule-changes-log.txt` | Append-only log of rule text changes (timestamp, old/new hash, URL). |
| `data/block_exceptions.json` | Official rotation exceptions, refreshed nightly from Bandai's "Overview of Cards Subject to Block Number Updates" page. |
| `data/market_value.csv` | Nightly total market value of the collection and of each saved deck, plus the total paid to TCGplayer (feeds the graph). |
| `data/deck_changes.json` | Nightly: each saved deck's card list as of the last run (`lists`) and a log of list changes by date (`changes`), marked on the value graph (§11). |
| `data/card_prices.csv` | Nightly per-version price history: `date,card,pid,price,owned` for every version owned or still coming, plus the standard version of every saved-deck card. |
| `data/holdings.json` | Nightly snapshot of what we hold now (collection and each saved deck, by version) with card / version names, colors and sets, for the Market page. |
| `data/market_index.csv` | Nightly index of the whole OPTCG singles market (All, Standard, Alt art, each color, Multicolor). |
| `data/market_snapshot.json`, `data/market_movers.json` | The last two days' prices of every TCGplayer version (to chain the index), and the day's biggest risers / fallers. |
| `scripts/market_value.py` | Nightly market value calculation, per-version price history, holdings and the market index (`--backfill` replays the prices in git history). |
| `scripts/art_fingerprints.py` | Nightly art grouping of TCGplayer printings by image (keypoint matching), see §13. |
| `data/art_groups.json`, `data/art_pairs.json`, `data/art_fingerprints.json` | Art groups per card number, plus their caches (§13). |
| `data/card-changes-log.txt` | Append-only log of added/removed/changed cards per nightly run (created on first change). |
| `saved_states/default.json` | The filters every deck opens with (page settings only, no cards). Never written by the page or the Worker; edit it in the repo. |
| `saved_states/collection.json` | The shared household collection: owned cards per version (manual changes). Written only by "Save changes". |
| `saved_states/receiving.json` | Imported TCGplayer orders: purchase lines (in the mail / arrived / missing / removed) and imported order keys. Written only by "Save changes". |
| `tools/` (**git-ignored, local only**) | `tcgplayer-import.js` (the "OPTCG import" bookmarklet) and `build_bookmarklet.py` (it copies the bookmark to the clipboard). These are never committed or served; see §9. |
| `saved_states/<name>.json` | Saved decks: Deck, Table and Set Aside (no filters), written through the Worker by "Save changes" (each file is its own commit to `main`). |
| `scripts/scraper_status.py` | Shared health reporting for every scraper (`report()`, `ScraperBroken`). It writes `data/scraper-status.json` plus GitHub `::error` annotations and the run summary. |
| `data/scraper-status.json` | Health of each scraper (`ok` / `failed` / `broken`, since, last OK). "Last OK" is updated on every good run (since 2026-12-01), so a failure message shows the real last success. |
| `scripts/update_cards.py` | Nightly updater: cards, then rules, then `rules.html`. |
| `.github/workflows/update-cards.yml` | Runs the updater daily at 05:37 UTC (and on manual dispatch), then commits. Not on the hour: GitHub delays jobs scheduled at :00 (06:00 runs were starting 9–12 hours late). |
| `scripts/apply-latest-patch.sh`, `patch-record.txt` | Local dev helper: applies `optcg-NNN-*.patch` files from `~/Downloads` and records them. |

## 3. Data: `data/cards.csv`

- **Requirement:** it must always be **up to date, accurate and complete** as of the last nightly
  run. Every card printed in English must be present, including parallels and reprints.
- Columns: `id,name,category,colors,cost,power,counter,effect,tags,blockIcon,imageUrl,types,life,trigger,attribute,rarity,source,counterValue`.
  `index.html` reads columns by position, so **only ever append new columns**.
  - `id`: card number, e.g. `OP18-021`. Variants use the suffixes `_p1`, `_p2`, … (parallel/alt
    art) and `_r1`, … (reprint).
  - `category`: `LEADER | CHARACTER | EVENT | STAGE`.
  - `colors` and `types`: lists joined with `|` (e.g. `Red|Green`, `Land of Wano|Kouzuki Clan`).
  - `effect`: one line of text, with newlines flattened to spaces. It can contain `<Slash>`,
    `<Strike>` and similar attribute markers, plus `""`-escaped quotes.
  - `tags`: comma-joined utility tags computed by `extract_tags()` from keyword heuristics:
    REST, FREEZE, DON, RESTAND_DON, DRAW, BLOCKER, RUSH, UNBLOCKABLE, DOUBLE_ATTACK, ON_KO,
    ADD_DON, ADD_LIFE, DON_MINUS, RESTAND_CHARACTER, STAGE, EVENT, LEADER.
    - `DON_MINUS` ("-DON!!" button and chip): an effect that triggers when DON!! cards on the field
      are returned to the DON!! deck (`DON_RETURNED`). 20 cards as of 2026-12-05.
    - `RESTAND_CHARACTER` ("RESTAND CHARACTER"): "set … as active" where what's set active is one of
      your Characters (`restands_character()`): not Leader-only or DON!!-only, not the opponent's,
      not "cannot set". 74 cards as of 2026-12-05.
    - Chips on the cards show `TAG_LABELS` (index.html) where a tag's label differs from its id.
  - `blockIcon`: rotation block (`1`–`5`, `X`). It drives format legality filtering.
- Sources:
  - **Primary:** the official English card list at `https://en.onepiece-cardgame.com/cardlist/`.
    The script scrapes every `series` option, about 62 pages, with a 1 s delay between pages.
  - **Supplement:** base ids that the official list lacks (mostly `P-` promos) are added from the
    community dataset `hugoprudente/optcgjson`. Their `source` column says `optcgjson`.
  - **Fallback:** if the official scrape fails or any series comes back empty, the whole list comes
    from optcgjson, and the job is marked failed.
  - Alt-art numbering (`_pN`) differs between the two sources, so variant ids are never merged
    across them.
  - `trigger` holds `[Trigger]` text separately from `effect`. Tags are computed from both.
  - Leaders have `life` set and `cost` empty.
  - The official site prints `-` for a value of 0. The scraper stores `0` for the cost of any
    non-Leader card and the power of any Character (e.g. OP02-068 Gum-Gum Rain costs 0). A blank
    cost or power therefore means "not applicable", never 0.
  - `counterValue` (computed by `counter_value()`): for Characters, the printed Counter. For
    Events, the first `+N power` boost inside the `[Counter]` effect (OP18-074 → 4000,
    OP02-045 → 6000). Conditional "additional" boosts and minus-power effects are ignored, and
    `[Counter]` Events without a power boost get a blank value.
  - Images: the page builds image URLs from the card id (proxy first, official site as the
    fallback). It does not use the `imageUrl` column.
- The whole CSV is regenerated on every run, so manual edits to it are overwritten. Fix the
  generator instead.

## 4. Rules: `data/rules/`

- The updater scrapes `https://en.onepiece-cardgame.com/rules/` for the `rule_comprehensive.pdf`
  link, downloads the PDF, and converts it with `pdftotext -layout`. If the text differs from the
  stored `.txt`, it overwrites the file and appends a line to `rule-changes-log.txt`.
  `rules.html` is regenerated on every run.
- **Requirement:** the rules wording must stay faithful to the official text. Formatting is only
  for readability.

## 5. Utility Cards page (`index.html`): features that must work

- **Box names** (what we call each area of the page; also noted in an HTML comment in `index.html`):
  - **block box**: Block 1–5 / X / All Blocks, plus "Include legal cards in rotated-out blocks".
  - **card type box**: Green … All Colors and Leaders … All Types (two rows).
  - **card functions box**: the tag buttons REST … Clear Tags (500px wide, fluid height).
  - **fine tuning box**: Sort (Cost / Power / Counter / Default) and "Hide cards in".
  - **Archetypes box**: top right, beside the filter boxes; its height matches them and it scrolls.
  - **Card List box**: `#cardlist-box`, a compact panel holding the search bar and the **Main Card
    List** (`#main-card-list`, the card tiles, in a 750px scrolling box). Its header ("▾ Card List ·
    N cards match the filters", `toggleCardList()`) folds it up so the Collection box moves up
    beside the Deck. Not remembered: every page load starts with it open.
  - **Collection box** and **Market value box** fold up the same way (`toggleBox('owned' | 'value')`,
    `.foldable`, the part that hides is `.fold-body`; not remembered). A folded Collection box still
    shows its title, counts, total value and any load warning.
  - **Box headers** (Table, Collection, In the mail): the title on the first row, then the subtitle
    ("(cards we own)" …), then a count line from `cardsCopies()`: "337 different cards · 701 copies"
    (different = card numbers, all versions together).
    A card tile's buttons (− × +Deck +Table +Own Alts) sit beside the title; when the box is too
    narrow they drop under it and wrap onto more rows (`.card-header` / `.card-actions` wrap), never
    cut off.
  - **Loaded deck banner**: `#deck-banner`, under the Change Log (§14).
  - **Deck box**: `#deck-panel`, in the right-hand column.

- **Load:** fetch `data/cards.csv` and parse it client-side (RFC 4180 parser `parseCSV`; all values are HTML-escaped with `esc()` before rendering). Variants are collapsed
  so that each base card shows once; the base id is preferred over `_p`/`_r` ids. Variants are kept
  in `window.cardVariants` for the alt-art view.
- **Filters** (they combine with AND across groups):
  - Search (id, name, effect and trigger text). It waits for a 200 ms pause in typing, because
    every change re-renders about 3,000 cards.
  - Block: multi-select, OR. A card matches if **any** of its printings has a selected block icon
    (`card.blocks`), because legality follows the icon printed on the copy you play and reprints
    can carry a newer icon. For example, OP05-004 is Block 1 but its reprints are Block 2. The
    badge shows every icon (e.g. "B1/2").
  - **Official rotation exceptions** come from `data/block_exceptions.json`. The nightly job reads
    https://en.onepiece-cardgame.com/news/blockicon-card.html, where each `<h3>` section has a
    list of `?freewords=<card>` links:
    - "Cards Generally Permitted in Standard Regulation" (Super Parallel card numbers) count as
      Block **X**;
    - "Cards Eligible for Use Under Block Number ④" count as Block **4** until the "to <date>" in
      the section text (currently 2029-03-31). ST02-007 Searcher Bonney is one of these.

    While an exception hasn't expired, its block is added to `card.blocks` (`card.printedBlocks`
    keeps the printed icons). The card shows "B1 →B4" and a green "Rotation exception" note
    linking to the official list. Informational sections, such as "reprinted with an updated
    number", don't change anything, because the printings already carry the new icon.
  - Color: multi-select, OR (a card matches if any of its colors is selected).
  - Category: multi-select.
  - Tags: multi-select, **AND** (the card must have every selected tag).
  - Archetypes panel (card `types`): OR.
- **"Include legal cards in rotated-out blocks"** (a toggle under the Block row; like every filter
  it comes from `default.json`, which turns it on; a missing key counts as on):
  - **On:** official rotation exceptions count toward the Block filter, using `card.blocks`.
  - **Off:** strict. Only block icons printed on the card's printings count, using
    `card.printedBlocks`. A card with a printing that carries a newer icon (e.g. OP05-004 "B1/2")
    still matches Block 2.
- **Cost / Power / Counter dropdowns** (▾ next to each sort button): multi-select checkboxes,
  OR within one property and AND with every other filter. Counts work like the Archetypes panel.
  The options run from 0 to the **max value in the CSV** (cost in steps of 1, power and counter in
  steps of 1,000), so a stronger new card shows up after the nightly run with no code change.
  The Counter filter and sort use `counterValue`; "None" means no counter value.
- **Hide cards in Deck / Table / Collection / In the mail:** toggle buttons that hide cards already in those lists.
- **Card indicators:** each card shows chips such as "Deck ×2", "Table ×1", "Own ×3" or "Mail ×1",
  counted per card number with all versions added together. They update in place when the lists change.
- **Archetypes panel:** lists every type in the dataset, including those with a count of 0. Counts
  reflect all the other active filters but ignore the archetype filter itself. Selected types
  float to the top, then the list sorts by count descending, then alphabetically.
- **Sort:** by cost, power or counter (descending), or Default.
- **Alternate arts of a card** (`cardArts()`), shown by the "Alts ×N" popup (`viewCardArts()`) and
  the hover strip on the card image (`altsHover()`):
  - **Rule:** one tile per distinct **picture**, made for someone who just wants to see which
    pictures exist and what the cheapest one costs. Reprints and special editions of the same
    picture (Winner, Tournament, Celebration, Anniversary, stamps, "EN" marks, full-art framing)
    are folded in.
  - **Each tile shows:** the cleanest printing's image (standard, then a plain reprint, then a style
    printing, then a special edition); the cheapest market price among all printings of that
    picture ("cheapest" when there are several); how many of that picture we have, over all its
    printings: "Own 2 · In the mail 1 · Missing 1" (green), or "None owned or ordered"
    (`ownedByVersion()`, `mailByVersion()`; pictures known only from the official list have no
    TCGplayer products, so no counts); and a quiet "+N other printings" line, with the full list
    (names, sets, prices) on mouse-over. Owned copies with the version not specified are noted
    under the tiles.
  - **Labels:** "Standard"; the style of the picture ("Alternate Art", "Manga", "Parallel", "SP"…);
    "Commemorative" when the picture only exists as special editions. `COMMEMORATIVE` and `STYLE`
    in index.html are display-only name patterns: grouping itself is by image.
  - **The version picker (+Own)** still lists every printing, because the collection records the
    exact printing.
  - **Groups** come from `data/art_groups.json` (§13). The standard art (the group containing
    `defaultVersion()`) is first; the rest are sorted by price.
  - **Printings without a usable image** on TCGplayer are only counted ("N more printings without a
    picture"), with the list on mouse-over.
  - **Completeness note:** if the official list has more `_pN` printings than TCGplayer has
    distinct alternate arts, the popup says so.
  - **Fallback:** no groups → the old name-based filter; not on TCGplayer → the official card
    list's images, without prices.
- **Card actions** (each card in the main list):
  - `−` minimizes the card text.
  - `×` sets the card aside, moving it to the "Set Aside" panel. Clicking it there restores it.
  - `+Deck` adds one copy to the deck.
  - `+Table` puts the card on the Table, the list of cards you're considering, with 4 copies (1 for
    a Leader); on the Table already, one more copy.
  - `+Own` records owned copies **per version**. A card with several TCGplayer products (alt arts,
    Manga and so on) opens the version picker in "own" mode, which shows a −/+ count per version and
    has no cap; Save records the difference. A card with a single version adds one copy directly.
- **Deck panel:** shows the main-deck count out of 50; the Leader is listed first and isn't
  counted. Clicking an entry removes one copy. "Copy OPTCGSim" copies `NxID` lines, Leader first.
  Copy OPTCGSim, View deck and View Alt Art show only once the deck has a card (`renderDeck()`).
- **View deck** (Deck panel, `openDeckView()`, `#deck-view-modal`; "View deck" on the phone's Deck
  screen too): the loaded deck as a grid of card pictures (Leader first; sort by Type & cost, To get
  first or Price ↓; Escape or Close shuts it). The header gives the deck's market value and how many
  copies are in the collection / in the mail / missing / still to buy (≈ cost), from
  `deckBreakdown()`. Each tile: ×copies, a bar with one segment per copy (green in the collection,
  purple in the mail, red missing, amber to buy) and the same in words, or "✓ all N owned"; "+N spare
  in the collection (use mine)" when owned copies no deck uses could go in; the standard version's
  market price each, the entry's total (owned copies at their own versions) and "to buy ≈"; and a
  **TCGplayer ↗** link to the standard version's product page (a TCGplayer search for the card number
  when there's no product). Per-entry counts come from `deckEntryStatus()`, which `deckBreakdown()`
  adds up, so the tiles and the Deck box's value lines always agree. Viewing only: nothing changes.
- **Paste deck list…** (Deck panel, `#paste-modal`): the reverse of Copy OPTCGSim. One card per
  line (`parseDeckList()`; the line format, `DECK_LINE` / `parseDeckLines()`, is in `deck-list.js`, shared with Deck Lab): `4xOP15-083`, `4x OP15-083`, `4 OP15-083 Spoil`,
  `OP15-083 x4`, or a bare id (1 copy); alt-art ids (`_p1`) count as the card, repeats add up,
  blank lines and `//` / `#` comments are skipped. The preview shows the Leader, the card count,
  the rules check for the list as a whole deck (`deckWarnings(list)`), every card with its name,
  what moves off the Table or out of Set Aside, and what's left out (ids not in the card list,
  lines that aren't a card). An empty deck gets "Add the cards to the deck"; otherwise **Replace
  the deck** (asks first) or **Add to the deck** (adds copies to what's there). Pasted cards come off
  the Table and out of Set Aside like +Deck (alt-art upgrades stay). Nothing changes until then,
  and afterwards it's ordinary "Deck +N" Change Log lines; a new deck then saves with Save changes
  and a name. Desktop only.
- **Tournament rules are warnings only and never block anything:**
  - exactly 1 Leader;
  - exactly 50 main-deck cards;
  - no more than 4 copies per card number, counting alt arts together;
  - every card shares at least one color with the Leader.
- **Table panel:** cards you're considering, `[{id, qty, pid?}]`, under the title "Table", the
  subtitle "(cards you're considering for this deck)" and a count line ("3 different cards · 12
  copies · 1 alt-art upgrade"). Plain entries keep a number of copies like the Deck (`TABLE_MAX` 99):
  a card goes on with 4 (1 for a Leader, `tableDefault()`), a card moved from the Deck keeps its deck
  copies, and each row has − / + (`tableAdj()`, never below 1), +Deck (`tableToDeck()`: the card
  moves to the deck with **all** its Table copies) and ×. Entries with a `pid` are alt-art upgrades:
  "(upgrade)", always 1 (notes about which art to buy), with only ×.
- **Collection panel:** the **one shared household collection**, tracked per card **and version**
  (the version is the TCGplayer product id, `pid`).
  - **Storage:** two files (split from one on 2026-11-30, so each column of the Changes box has its
    own file):
    - `saved_states/collection.json` (version 3): `owned: [{id, pid?, qty}]`, manual changes from
      +Own and −. A missing pid means "version not specified". qty can be negative, e.g. a
      purchased card that was traded away. Plus `trades` (the trade record, §17; written only once
      there is a trade), `version`, `updatedAt`.
    - `saved_states/receiving.json` (version 1):
      `purchases: [{key, order, date, est, id, pid, qty, price, arrived, removed, changedAt,
      missingAt?, from?, note?}]`, imported TCGplayer order lines with the **real price paid**
      (`changedAt` = when the line's status last changed), and `orders: [orderKey]`, imported orders,
      each a one-way hash of the order number. Plus `version`, `updatedAt`.
      - `missingAt` = the day those copies were logged as **Missing** (the order came short). It
        stays after they turn up (`arrived`) or are refunded (`removed`), as the record.
      - `from` = the line this one was split off when only some copies came (`<key>-m`).
      - `note` = a short follow-up note (plain text, ≤ 200 characters, public like the rest).
      - The optional fields are written only when set, so other lines don't change.
  - **Derived values:**
    - cards in the house = arrived purchases + manual changes (never below 0);
    - **In the mail** = purchases that are neither arrived, removed nor missing;
    - **Missing** (`missingLines()`) = `missingAt` set, neither arrived nor removed. Not in the
      collection, but counted as **still coming** for the shopping list and the deck's value split
      (`stillComing()`), so it isn't bought twice, until it's marked Refunded.
  - **Single source of truth:** the collection is **not** part of any deck file. The names
    `default`, `collection` and `receiving` are reserved (`isReservedName()`).
  - **Loading:** at page load, with every other saved file, straight from GitHub through the
    Worker (see "Loading the saved files" in §14). "Reload" in the Collection box loads the
    collection, receiving and the saved decks again (asking first if Collection or Receiving has
    unsaved changes).
  - **Saving:** only through "Save changes" (§14). There is no merging any more: if someone else
    saved the same file since it was loaded, the first save wins.
  - **Unsaved changes:** the panel says "click Save changes at the top", and leaving the page asks
    for confirmation.
- **View collection** (a Collection panel button): a popup grid of every owned card and version
  (from `ownedMap()`), showing image, quantity, TCGplayer market price and line total, plus a
  header with cards, versions and total market value. It sorts by color (Red, Green, Blue,
  Purple, Black, Yellow, with multicolor cards after each single color), price ↓, price ↑ or card
  number. Copies with no version are priced as the standard version and labeled that way. Cards
  in the mail aren't shown until they've arrived.
- **Specify versions (N)** (a Collection panel button; N = copies without a version):
  - **What it does:** steps through every card number that has "version not specified" copies,
    using the shopping picker in "specify" mode. Counters are capped at the number of unspecified
    copies, and leftovers stay unspecified (no guessing). Each tile shows how many of that version
    are already recorded.
  - **Single-version cards:** those with exactly one TCGplayer version are set automatically on
    Done.
  - **No TCGplayer data:** those cards stay unspecified, and the page says so.
  - **Close changes nothing.**
  - **Removing unspecified copies** goes through `adjustUnspecified()`, because older entries can
    be stored under an alt-art id.
- **Undo "Arrived"** (↩ on a Collection entry that came from a purchase): `moveBackToMail()` moves
  the most recently arrived purchase line of that card and version back to In the mail. Use "−"
  only for copies that really left (sold, traded or lost): it records a manual correction, not an
  undo.
- **A failed collection load is never treated as an empty collection.** `collectionLoadError`
  shows a red message, and saving and importing are paused until Reload works. Otherwise the import
  would see no imported orders and offer everything again. The import also recognizes an order
  from the order codes on its purchase lines.
- **In the mail panel:** purchases grouped by order, each showing its date and estimated delivery.
  "Arrived" moves one line into the collection, "All arrived" moves a whole order, and × removes a
  cancelled or refunded line.
  - **Search** (`#mail-search`, `mailMatcher()`): every word must match the line's card number,
    card / version name, set code, order date, estimated delivery or note. It filters In the mail,
    Missing and Missing history; the title counts stay the totals. "All arrived" is hidden while
    searching (it would also move the order's lines the search hides).
  - **By order / By card** (`#mail-view`): By card (`mailByCardHTML()`) adds up every card + version
    still coming (In the mail + Missing, matching the search) across orders: how many, how many
    missing, in how many orders, the earliest estimated delivery, what was paid (and per copy), and
    which decks claimed them. No buttons there; switch to By order to act on a line.
  - **Summary line** (shown while searching or By card): cards still coming, different cards (by
    version), orders, paid, and how many are missing.
- **An order came short: "Some missing…"** on every order opens the check-in pop-up
  (`openCheckIn()`, `#checkin-modal`): one row per line with − / + for how many arrived (all by
  default; All arrived / None arrived buttons), a running "18 of 21 arrived · 3 missing", and an
  optional note. Done (`applyCheckIn()`): a line that fully came is Arrived; a line where none came
  gets `missingAt` (today); a line where some came is **split**: the original keeps the copies that
  came (Arrived) and a new line `<key>-m` with `from` takes the rest (Missing). Nothing is saved
  until Save changes, and the Change Log shows "Checked in: 1 of 2x … arrived, 1 missing" /
  "Missing: …" lines that undo like the others (`restorePurchase()` also drops unsaved split-offs).
- **Missing** (red box on top of the In the mail panel, count in its title): the open follow-ups
  by order with the date logged and the note. Per line: **Arrived** (it turned up: "Arrived after
  all") and **Refunded** (`refundMissing()`, asks first: off the list, back on the shopping list).
  Per order: **Check in…** (some turned up: the same pop-up, starting at 0) and **Note**
  (`editMissingNote()`). "All arrived" never touches Missing lines. **Missing history** (folded)
  keeps every resolved one: card, order, date logged, arrived or refunded and when, note.
- **Import TCGplayer orders:**
  - **The bookmarklet** (`tools/tcgplayer-import.js`, **local only**): it's installed by hand with
    `python3 tools/build_bookmarklet.py`, and the site does not offer it. That script copies the
    bookmark to the clipboard and also writes a local `tools/install-bookmark.html` with a link to
    drag onto the bookmarks bar. Dragging copies the code exactly, whereas pasting can fail in some
    browsers, such as Opera. It runs on
    `store.tcgplayer.com/myaccount/orderhistory` while the user is logged in, and fetches every
    `?PageNumber=N` page itself. It reads only order date,
    shipping status, estimated delivery, and per item the product id, name, quantity and unit
    price. It never reads names, addresses, payment details or sellers, and it hashes order
    numbers.
  - **Handing over the data:** it opens the site with `#tcgimport=<json>`. The URL fragment never
    reaches a server, and the page clears it at once. A Copy / paste route also exists.
  - **Preview:** the site matches product ids against `data/tcgplayer.json` (`tcgByPid`). Orders
    whose key was imported before are skipped, which makes re-imports safe. Items that aren't
    known One Piece singles are listed as skipped. **Every imported line goes to In the mail**
    (`arrived: false`). Someone checks cards off with "Arrived" as the envelopes are opened, and
    only then do they count as owned. Nothing is added until the user confirms.
  - **The page structure it relies on** (TCGplayer's older order-history page, server-rendered):
    - each order is a `.orderWrap`;
    - the order number follows the "Order Number" `.orderTitle`;
    - the date is `[data-aid="spn-sellerorderwidget-orderdate"]`;
    - the shipping status is `[data-aid="spn-sellerorderwidget-trackingnumber"]`, with
      "est.delivery by …" in its parent element;
    - item rows are `table.orderTable tbody tr`: the product id is in the image's `data-original`
      (`/product/{pid}_25w.jpg`), the price per card in `.orderHistoryPrice`, the quantity in
      `.orderHistoryQuantity`;
    - the last page is `.pageLast[href]` (`PageNumber=N`).

    If TCGplayer redesigns that page, this is what needs updating.
  - **No "Mark as purchased":** it was deliberately left out. Importing after you buy records the
    real order and prices, and a manual mark plus an import would count the same cards twice.
- **Shopping list** (two buttons: "Deck", or "Deck + Table"):
  - **What it lists:** the wanted cards minus the owned **and in-the-mail** ones, counted per card number. A Table
    card counts as its Table copies. `P-` promo cards are left out of Mass Entry.
  - **The text block:** TCGplayer product codes (`{qty}-{productId}`, e.g. `1-712892`): the
    standard version of each card (`defaultVersion`), or the versions picked with "Select alt
    arts". On 2026-12-06 Mass Entry stopped matching the old name format (`4 Karoo [EB02] 001`)
    for every card. TCGplayer's names and set codes don't follow the official list anyway
    ("Nefeltari Vivi (024)", set "OP14-EB04"), so product codes are the only reliable form.
    - **Name format:** used only if the TCGplayer price file didn't load, and the page says so.
    - **While the price file is loading:** the text block is empty, and Send/Copy say to wait.
    - **Cards TCGplayer doesn't sell:** left off the list and named in the summary, so the two
      formats are never mixed.
  - **"Select alt arts":** a step-by-step picker, one card at a time, covering only cards that
    have more than one TCGplayer product. Each version shows its image, set and market price, with
    a −/+ counter. **What you see is what you order:** a card starts with its needed copies on the
    standard version (a version whose name doesn't flag it as special art, cheapest first), or the
    picks from last time. + on an alt art while the needed copies are all picked takes one from the
    standard version first (one click swaps an art). More or fewer than needed is allowed (up to
    `PICK_MAX` 99 per card), with a note: "⚠ You're ordering 4 more cards than "2UPERFREAK" needs"
    (`shopWho()`: the deck's name, plus "(Deck + Table)"; "needs" = beyond what's owned or coming).
    "Done" orders exactly what's picked, 0 included; the shopping list then lists the differences
    ("More or fewer than needed: OP18-063 +4"). Closing the picker discards the choices. If no card
    on the list has alt arts, the page says so.
  - **Grid:** a tile per version to order, showing image, quantity and unit price, plus the total
    market price for the order.
  - **Buttons:** "Send to TCGplayer" (Mass Entry prefilled through the `c=` parameter with `||`
    between lines; TCGplayer doesn't document this), Copy, and Open Mass Entry.
- **View Alt Art** (Deck panel): for each card in the deck with more than one TCGplayer version,
  a tile per version showing image, market price, "In collection: N · In the mail: M" (always
  shown), and a header with totals for the deck, the collection (including copies with no version)
  and in the mail. Each tile also has
  **+Table** (an "upgrade": a Table entry with a `pid`) and a **TCGplayer ↗** product link.
- **Upgrades in the shopping list:** Deck + Table adds one line per upgrade, using the exact
  product (`{qty}-{pid}`). The quantity is the copies of the card in the deck (4 if it isn't in the
  deck, 1 for a Leader), minus copies of that version owned or in the mail. Upgrade copies also
  count toward the deck copies needed. When upgrades are on the list, every line uses product
  codes, with the standard version unless alt arts are picked.
- **Load Deck** (in the loaded deck banner under the Change Log; the "Deck: <name>" chips on the
  Deck and Table boxes open it too): a picker of the saved decks plus
  "New deck (blank)", each deck with its Leader's picture, the Leader and the card count
  (`savedDeckList()`, `deckSummary()`). No password: the deck files are public, and the list comes
  from the Worker's `versions` call so decks created since the page loaded show up too; decks that
  are new or changed since the page loaded them are read (one `read` call) for their Leader and
  count. The chosen deck is read fresh from GitHub (`loadNamedState()`), and
  its Deck / Table / Set Aside replace the page's. If the loaded deck has unsaved Card Organization
  changes, it asks first; Collection and Receiving changes are kept. A deck file holds only
  `{version: 2, deck, table, setAside, renamedFrom?}`: older keys (filters, search, sortKey, owned)
  are ignored. `renamedFrom` (optional): the deck's earlier names, added by Rename and kept by later
  saves (not by "Save as a new deck"), so the value graph joins their history.
  **`version` 2** (2026-12-01, `ORG_VERSION`) means the Table copies are real. Older files saved
  every Table card as 1 copy while the shopping list counted it as a playset, so `cleanOrg()` loads
  their Table cards as 4 (1 for a Leader); both the loaded base and the page go through it, so
  nothing shows as changed, and the next save writes version 2.
- **Filters are never saved.** On page load and on every Load Deck, the filters reset to the
  defaults from `default.json` (`applyDeckFilters()`), except that a deck with a Leader sets the
  Color filter to the Leader's color(s). Changing a filter never shows up in the Changes box. The
  archetype selection is cleared too.
- **Password memory, a soft "login"** (`getPassword()`): the Worker password is kept **only in
  page memory**. Never put it in localStorage, sessionStorage or cookies: that storage is shared by
  every `*.github.io` page of the account. It's asked in the **password box** (`#pw-modal`,
  `askPasswordBox()`): a real password field, so it shows dots and a password manager (the
  iPhone's Passwords app with Face ID) can save and fill it. A hidden "OPTCG saving" username field
  gives the saved entry a name. The form never submits: `preventDefault()` runs first, and
  `method="post"` keeps the password out of any URL even if it did. The field is emptied when the
  box closes. Asked twice at once (a change and Save), there's one box and both get the answer.
- **When it's asked:** at the first change, and at the first new change after a logout (the Change
  Log count goes up and no password is remembered: `askPasswordForEdits()` from `renderChanges()`),
  so nobody makes changes they can't save. The box checks it with `{action: "check"}`: the Worker
  answers 401 for a wrong password before it looks at the action, and anything else means right.
  After Cancel or a wrong password (`passwordDeclined`), further changes don't ask; Save changes
  does, and undoing everything resets that. Only saving needs the password; loading never does.
- **Soft "logout"**, when it's forgotten:
  - the tab is reloaded or closed, the browser quits, or the phone app is swiped away (or closed by
    iOS in the background);
  - **30 minutes without using the page** (`PASSWORD_IDLE_MS`): any tap, click, key or scroll wheel
    counts as use (`noteActivity()`, capture-phase listeners on `window`). It goes by the clock
    (`lastActivityAt`) and is checked (`checkPasswordIdle()`) on the next use before that use
    counts, when the page comes back into view (`visibilitychange`), at every Change Log render,
    and by one timer (`armPasswordTimer()`, which waits again for the rest of the 30 minutes if the
    page was used meanwhile). The clock matters because a phone pauses timers while the app is in
    the background. The next password box says "You were logged out after 30 minutes without
    using the page." (`loggedOutIdle`);
  - the Worker answers 401;
  - the user clicks **🔒 Lock** (`lockPassword()`), which shows next to Save changes (and on the
    phone's Changes screen) while a password is remembered.

  Unsaved changes are never touched by a logout; only the next save needs the password again.
- **Loaded-deck chip:** the Deck and Table headers show "Deck: <name>" (`currentStateName`), or
  "New deck (not saved yet)" when no saved deck is loaded and the Deck, Table or Set Aside has
  cards.
- **"default" is not a deck.** The page opens as a new blank deck (`currentStateName` =
  `default`); `default.json` only holds the filters and can't be written by the page (the Worker
  refuses it too). This replaced the old "default state", which got saved over by accident on
  2026-11-29 (that deck is now `Green-Yellow_Robin`).
- **Image modal:** click a thumbnail to enlarge it.
- **Tooltips:** every button outside the filter boxes has a `title` saying what it does (Close /
  Cancel and phone-only buttons excepted; the picker's Next/Done sets its own in `renderPicker()`).
  Give new buttons one too.
- **Performance:** each official card image is a full-size PNG of about 290 KB. Thumbnails must stay
  `loading="lazy"`, or a page load downloads every card image.
- **Safety:** every value from the CSV or a saved state is HTML-escaped with `esc()`. Ids must
  match `VALID_ID` (`[A-Za-z0-9_-]`), and saved-state and collection lists go through
  `cleanList()`, because ids are placed inside `onclick="..."` attributes.
- The page must stay usable on narrow screens: the grid collapses to one column below 1100px.

## 6. Playbook pages (removed)

The playbook pages were removed on 2026-12-09 (see §1). If matchup pages come back, agree the new
approach with the owner first. Any card ids, names and effects on a page must match
`data/cards.csv`, and rules claims must agree with `data/rules/comprehensive_rules.txt`.
The nav bar on `rotation.html`, `rules.html` (template in `update_cards.py`) and `market.html`
links Utility Cards plus the other top-level pages; keep them consistent.

## 7. Nightly pipeline: invariants

1. Runs daily at 05:37 UTC on GitHub Actions (GitHub can still start it late) (Python 3.12 + poppler), with a 30-minute job
   timeout.
2. Rebuilds `data/cards.csv`, refreshes the rules, regenerates `rules.html`, syncs TCGplayer
   prices, and commits only if something changed (`github-actions[bot]`). The push rebases first,
   because the Worker also commits to `main`, and it retries 3 times; if every attempt fails, the
   job fails.
3. It must never commit a CSV that is empty or truncated. The script refuses to write a CSV
   when it fetches 0 cards or fewer than 95% of the current count (`MIN_KEEP_RATIO`). It writes
   the CSV atomically.
4. Any failure exits non-zero. The workflow still commits whatever succeeded, then marks the
   job as failed so that the problem gets noticed.
5. Prices: `update_prices.py` exits early if tcgcsv's `last-updated.txt` hasn't changed. It
   refuses to write if more than 10% of groups fail or the product count drops by more than 10%.
   For a group that fails, yesterday's products for that group are kept.
   tcgcsv blocks browser (CORS) requests and asks not to be called from user-facing apps, so the
   page only ever reads `data/tcgplayer.json`. Keep the pause between requests (about 180 per run).
6. Block exceptions: `update_block_exceptions()` keeps the old file if the page fails or lists
   no cards, and logs added, removed or changed exceptions in `rule-changes-log.txt`, so they show
   on the Rules page.
7. Rule changes are logged in `rule-changes-log.txt`. Card changes are logged in
   `card-changes-log.txt`.
8. Deck Lab (§18), after the card update: `parse_effects.py`, its tests, the engine tests
   (`node --test`) and the Python/JS edge parity test; then, only if those passed, `build_packages.py`.
   Both scripts refuse to write a collapsed file and rewrite only on change.
9. Card text: `_clean()` in `update_cards.py` strips only real (lowercase) HTML tags, because the official
   pages print some attributes raw ("has the <Slash> attribute"); until 2026-12-20 that `<Slash>` was
   deleted as a tag on 6 cards. The run logs a WARNING if card text ever reads "your attribute" /
   "by attribute" again.
10. Deck Lab meta (§18.6–18.7): `update_ban_list.py` (the official banned / restricted / banned-pair list →
    `data/ban_list.json`; refuses to write if the page's structure changes, reported as broken) and
    `update_meta.py` (Limitless TCG public API → `data/meta_stats.json`; only events it hasn't stored,
    paced under 50 calls per 5 minutes; keeps the last file on any error). Status names `ban_list`, `meta`.

## 8. Working conventions

- Plain HTML, CSS and vanilla JS only, with no dependencies. Keep each page self-contained.
- The site is dark-themed. Reuse each page's existing CSS variables.
- Pages are served from GitHub Pages, so use relative paths.
- Don't hand-edit generated files (`rules.html`, `data/cards.csv`).
- The user often delivers changes as `optcg-NNN-*.patch` files applied by
  `scripts/apply-latest-patch.sh`.

## 9. Security model (read before touching the import, the Worker or the page's HTML)

The only thing an attacker could really abuse is the owner's **logged-in TCGplayer session**: addresses
and saved payment methods. The only code of this project that runs there is the **OPTCG import
bookmarklet**. Every rule below protects that path.

1. **The bookmarklet never goes in the repo or on the site.** `tools/` is git-ignored. If the site
   served the bookmark, anyone who could write to the repo (the owner's GitHub account, or the
   Worker's GitHub token) could swap it before someone installs it. An installed bookmark is a
   frozen copy and loads no code. Never turn it into a "loader" that fetches a script.
2. **The bookmarklet is read-only and minimal.**
   - It sends only GET requests, and only to the order-history pages: nothing touching the cart,
     checkout or account settings.
   - It extracts only date, status, estimated delivery and per-item product id, name, quantity and
     price. It never reads addresses, payment details or sellers, and it hashes order numbers.
   - It runs only on `https://store.tcgplayer.com`.
   - It opens the site with `noopener,noreferrer`.
3. **The page must be XSS-free**, because an XSS could also swap or fake a bookmark and capture
   the password:
   - every value goes through `esc()` before it reaches `innerHTML`;
   - values placed inside `onclick="..."` must be strictly validated, because escaping is not
     enough there (`VALID_ID` card numbers, integer product ids, regex-checked keys);
   - third-party data (`tcgplayer.json`, the CSV, saved states, the collection, `#tcgimport`
     payloads) is validated on load.
4. **The Content-Security-Policy `<meta>` in `index.html`** limits scripts to this site, network
   requests to this site and the Worker, and images to the three listed hosts. Add a host there if
   you add one. A frame-buster stops the page from running inside another site's frame.
5. **The Worker** (`worker/optcg-state.js`, local only):
   - it is password-protected (constant-time compare, a 1 s delay on a wrong password, no password
     in URLs);
   - reading (`read`, `versions`) needs no password, because the files are public in the repo
     anyway; writing (`commit`) needs it. The old one-file actions (save / load / exists / list)
     were removed on 2026-12-01: they wrote without the "first save wins" check;
   - when GitHub refuses its token (expired, revoked, missing permission) it says so in plain words
     (`TOKEN_PROBLEM`), and the page shows that message (the Collection box status, save errors);
   - it writes only `saved_states/<name>.json` (names `[A-Za-z0-9_-]{1,64}`), never `default`, and
     each write only if GitHub still has the version the page started from;
   - it removes only a deck file (a rename or Delete deck; never `default`, `collection` or
     `receiving`), only at the exact version the page loaded, and for a rename only after the new
     name was written in the same call (`ifSaved`);
   - it accepts requests only from the site's origin, and requests of at most 512 KB;
   - it never returns GitHub error details to the browser.

   `PASSWORD` must be long, random and not reused anywhere. `GITHUB_TOKEN` must be a fine-grained
   token for this repo only, with Contents read/write only and an expiry date.
6. **The nightly job:**
   - it is triggered only by `schedule` and `workflow_dispatch`, so it never runs code from
     untrusted pull requests;
   - its actions are pinned to commit SHAs;
   - it uses only the Python standard library;
   - it commits only the listed data paths;
   - fetched data is only parsed, never executed.
7. **No secrets live in the repo.** The Worker's secrets live only in Cloudflare.
8. **The mobile site** (`mobile.js`, §16) follows the same rules: it is served from this site
   (CSP `'self'`), escapes everything with `esc()`, and puts only validated card ids, product ids,
   purchase keys and deck names inside `onclick`.
   **localStorage holds exactly two things**, both harmless and per device: the Desktop / Mobile
   choice (`optcg-view`) and the unsaved-changes draft (`optcg-draft`, §14: the working deck,
   collection and orders, which are public in the repo anyway). Never the password. Other
   `*.github.io` pages of the account can read and write that storage, so a draft is validated
   like any saved file before it's restored (`cleanOrg`, `cleanManual`, `cleanPurchases`, …) and
   only restored when the files it was made from are unchanged.
9. **The save password stays in page memory** (§5 Password memory): never in localStorage,
   sessionStorage, cookies or a URL. The password box's form must keep `preventDefault()` first and
   `method="post"`. Saving it in a password manager is the user's choice and lives in that manager,
   not in the site.

## 10. Scraper monitoring (every parser that depends on someone else's page structure)

- **Nightly scrapers** report through `scripts/scraper_status.py`:
  - `cards`: official card list (series menu, card blocks, field sanity: more than 3% of cards
    missing category, name, color, block or type means broken);
  - `optcgjson`: the promo supplement;
  - `rules`: the PDF link and a text sanity check (needs "Comprehensive Rules" and at least 50
    numbered rules);
  - `block_exceptions`: needs sections with card links and at least one section that grants a
    block;
  - `prices`: needs tcgcsv groups and products with a card `Number`.
- **Broken vs failed:**
  - `broken`: the source was reachable but its structure changed, so the scraper must be
    rewritten. The message names the function to fix.
  - `failed`: couldn't update, usually the network.

  Either way the **last good data is kept**.
- **Where a failure shows:**
  - red `::error` annotations on the Actions run (and in GitHub's failure e-mail);
  - a 🛑 section in the run summary;
  - the "Scraper health" step's table, which runs every night and fails the job if anything isn't
    `ok`;
  - the site's red banner (`status-banner.js`). A `broken` state is shown at once; a `failed` one
    after it has lasted more than a day.
- **The bookmarklet** (local `tools/tcgplayer-import.js`) checks TCGplayer's page itself:
  - not logged in → asks the user to log in;
  - no `.orderWrap` blocks, no readable order numbers, or no readable product ids or prices → a
    red "TCGplayer's page has changed" box saying nothing was imported and the bookmark must be
    rewritten;
  - some items unreadable → a yellow warning.

  The site's import preview also flags items without a product id. After editing the bookmarklet,
  it has to be reinstalled (`python3 tools/build_bookmarklet.py`).
- **Adding a new scraper:** call `report(name, ok, message, broken=..., fix_hint=...)` and add
  its name to `NAMES` in `scraper_status.py`.

## 11. Layout, market value and the value graph

- **Layout** (the box names are listed in the comment at the top of `index.html`'s body):
  - under the Change Log: the **loaded deck banner** (§14);
  - left column: **Set Aside**, then **Table**;
  - middle: the **Card List box** (search + Main Card List, 750px scroll; collapsible), then the
    **Collection box** (full width; its table scrolls at 500px; collapsible);
  - right column: **Deck**, then **In the mail**;
  - under the three columns, full page width: the **Market value box** (collapsible): deck movers,
    the graph, then card movers (see "The graph" below).
  - **Column widths** (`.sidebar`): left `clamp(280px, 30vw, 420px)`, right `clamp(260px, 28vw,
    390px)`, the middle takes the rest: 420 / 390px from about a 1400px-wide window (50% wider than
    the old 280 / 260), narrower below that so the card list keeps room; one column under 1100px.
- **Deck box buttons:** a compact group above the deck list (Copy OPTCGSim, View Alt Art,
  Shopping list: Deck). Load Deck and every save live in the Change Log (§14).
  - "Shopping list: Deck" appears only when the deck has cards that aren't owned or in the mail.
  - "Shopping list: Deck + Table" lives in the Table box and appears only when the Table adds
    something to buy (`updateShopButtons()`).
- **Import help / paste:** a small link in the Collection box. Normal imports open the popup by
  themselves through the bookmark's `#tcgimport`.
- **Market value** (`priceOf()`, `stdPrice()`): a recorded version is priced at its own TCGplayer
  market price; a card without a version at the standard version (`defaultVersion()`). The
  Collection box shows the collection's total. **A deck's value** (`deckValue()`, `entryValue()`):
  copies of ours (allocated from the collection) at the versions we have, the rest at the standard
  version (since 2026-12-01; before, everything at standard, so an owned alt art counted as the
  cheap printing). The nightly deck lines use the same rule (`deck_value()`).
- **The Deck box also breaks that value down** (`deckBreakdown()`; owned at their versions, the rest
  at standard-version prices, so the parts add up to the total):
  - **Owned (from collection):** allocated copies, at the versions we have.
  - **In the mail:** this deck's cards on their way: the copies it claimed (§12), then copies no deck
    has claimed, capped at what the deck still needs ("(N claimed)" when some are).
  - **Missing (following up):** only when some are logged as missing from an order.
  - **Still to buy ≈** value − owned − in the mail − missing: roughly what the shopping list would
    cost.
  - **✓ 100% Sourced** (green, since 2026-12-18) replaces Still to buy when nothing is left to buy and
    nothing is logged missing: every card is ours or in the mail (the tooltip says how many are on the
    way). The phone's deck value line shows the same in place of "to buy ≈".
- **In-the-mail highlight** (since 2026-12-18): a Deck row with copies on their way for this deck
  (`deckEntryStatus()`'s `inMail`, the same count as the In the mail line: its claimed copies, then
  unclaimed ones it needs) gets a purple tint and left bar (`.in-mail`, the site's mail color `#c792ea`),
  a tooltip with the count, and "· N in the mail" for unclaimed copies (`mailFree`; claimed ones already
  read "N claimed from the mail"). A row that also has "use mine" gets a split green / purple bar. The
  In the mail line carries a purple key. Missing copies aren't highlighted. On the phone's Deck screen:
  a purple bar and "N in the mail" on the row (`.m-inmail`, `.m-mail`).
- **Collection table** (hand-built, no library): the columns are image, Qty, MktVal (one card),
  Card Name (the version), Card Number, Color, MktVal_tot (MktVal × Qty), and an unlabeled column
  of + / − / ↩ buttons.
  - **Sorting:** click a header to sort and click again to flip (`collSort`; default card number;
    numbers start high-first). A missing price counts as the lowest value, so MktVal or
    MktVal_tot low-to-high lists those cards first.
  - **Missing prices:** a subtle "⚠ N without a price" link beside the search shows only those
    cards (`collMissingOnly`); clicking it again shows everything.
  - **Search** filters on name, number and color.
  - **Scrolling:** no pages; the table scrolls in a 500px box with the header pinned.
- **Hover preview:** entries in Set Aside, Deck, In the mail and Table carry `data-hover-id` /
  `data-hover-pid`. Hovering shows the card image and market price (`hoverPreview()`).
- **Value history:** `scripts/market_value.py` runs nightly after the price sync and appends to
  `data/market_value.csv` (`date,series,value,cards`).
- **Per-version price history:** the same run writes `data/card_prices.csv` (`date,card,pid,price,owned`):
  one row per version in the collection (`owned` = copies in the house; a copy without a version has
  an empty `pid`, priced at the standard version), per version still coming (in the mail or missing),
  per version a saved deck uses from the collection, and for every card in a saved deck's Deck both
  its standard price (empty `pid`) and that night's standard printing. Two versions of one card
  (standard and an alt art) are separate rows with their own prices. `price` is empty when TCGplayer
  has none.
  - **Why the empty-`pid` row for deck cards:** the standard version is the cheapest standard
    printing, and it switches between printings (1–7 of ~390 deck cards a day in Nov–Dec 2026, some
    back and forth). Tracking it by product id would break a deck card's history at every switch;
    the standard-price row follows it unbroken, exactly as `deck_value()` prices the deck.
  - **Dated by the prices' own date** (`tcgplayer.json` `updated`), not the run date, so a night
    without new TCGplayer prices rewrites that date instead of adding a flat day. (`market_value.csv`
    stays dated by the run.) Same-day re-runs replace the day's rows; history is kept forever
    (about 25 KB a night: the Market page loads the whole file, so revisit after a year or two).
  - For each date, owned × price adds up to the Collection value.
- **Holdings** (`data/holdings.json`, rewritten nightly): the tracked cards' names, colors and standard
  version; the tracked versions' names, sets and art type (`alt` = `VARIANT_WORDS`); `owned` as
  `[card, pid|null, copies]`; and each saved deck's `items` as `[card, pid|null, copies, ours]`
  (`deck_parts()`: copies from the collection at their versions, `ours` true, null = version not
  specified; the rest at the standard price, null pid, `ours` false; the same split `deck_value()`
  prices) with its Leader. For each date, a deck's items × `card_prices.csv` add up to its value.
- **Market index** (`data/market_index.csv`: `date,group,index,value,products,up,down,median_pct`):
  every TCGplayer One Piece single, one copy each, price-weighted, chained day to day over versions
  priced on both days, starting at 100. Groups: All, Standard, Alt art, each color, Multicolor (from
  `data/cards.csv`). `market_snapshot.json` keeps the previous day's prices for the chaining (a
  same-day re-run chains from the day before again); `market_movers.json` holds the day's top 20
  risers and fallers among versions worth $1+ on both days.
- **Order and failures:** `main()` writes `market_value.csv` first, then the price history, market
  files and holdings inside their own error handling: a failure there is reported (status banner)
  but never costs the value graph its point. A collection or receiving file that exists but can't
  be read fails the step instead of being taken as empty.
- **Nightly commit:** the workflow adds only the listed files that exist (warning about missing
  ones), since `git add` with a missing path adds nothing at all.
- **Backfill:** `python3 scripts/market_value.py --backfill` replays every `tcgplayer.json` in git
  history (oldest first, with that commit's saved states for the owned counts), tracking today's
  versions on every past day. Run locally (CI checks out one commit). It was run on 2026-12-05: history
  starts 2026-11-27. Re-running it is safe: it only rewrites each replayed date's rows.
- **Market page** (`market.html`, linked from the page header, the phone's home screen and
  `rotation.html`): static, reads only those files. Holdings are valued as they are now against past
  prices (price return: buying or selling doesn't move it; the value graph shows that).
  - **Filter row** (sticky, scopes everything): window 1D / 7D / 30D / 90D / All (the start is the last
    price day on or before then; a note says when history is shorter), Portfolio (Collection,
    Everything we track at 1 copy each, or a saved deck) and Cards worth (any / $1+ / $5+ / $20+, for
    the movers lists and the Cards table, so pennies don't top the % lists).
  - **Tiles:** value now with the change in $ and %, vs the OPTCG market (points), up / down / unchanged
    versions, momentum, volatility.
  - **Chart:** the portfolio, the OPTCG market and the alt-art market indexed to 100 at the window's
    start; one axis, legend, end labels unless they collide, crosshair tooltip (arrow keys work),
    "Show as a table". Colors (dataviz palette, dark steps, validated on `#121a2b`): blue portfolio,
    orange market, aqua alt-art market.
  - **Top gainers / losers** (8 each, by %), **Sleeves** (group by Deck: each saved deck; or the
    portfolio by Color, Set or Art), **Cards** (one row per version, sortable, searchable, first 300),
    **The whole OPTCG market** (each index group plus the day's risers / fallers, ★ on ones we own),
    Rows priced at the standard price read "(standard price)" in a deck and "(version not specified)"
    in the collection; grouped by set they go under their standard printing's set. "Everything we
    track" leaves out deck cards' standard-price rows (the standard printing's row is there).
    and a "How these are worked out" box.
  - **Metrics:** change = now vs the window's start; a basket's index is chained day to day over the
    positions priced on both days (`basket()`), so it matches the $ / % change when every position has
    prices throughout. Momentum = least-squares slope of ln(price) over the last 14 days, as % per week
    (≥ 3 prices over ≥ 3 days). Volatility = standard deviation of daily log changes in the window
    (gaps scaled by √days), % per day (≥ 3 prices). Changes are rounded before the ▲ / ▼ is chosen.
  - Series: `Collection` (collection.json + arrived purchases from receiving.json), plus one per
    saved deck with cards (not `default`, `collection` or `receiving`), using the same pricing as
    the page (a deck's copies of ours at their versions, the rest standard).
  - `TCGPlayer Total Spend` (`total_spend()`, from the first nightly run after 2026-12-08; no earlier
    rows, never backfilled): what we've paid TCGplayer, i.e. every purchase line in receiving.json (all
    imported orders) that isn't `removed`, unit price × copies, the same figure as "$ paid" in the
    Collection box; `cards` = copies bought. It only goes up as orders come in; it drops only when a line
    is marked cancelled / refunded (money back). The name has spaces, so it can never clash with a saved
    deck's file name. Rows per night are ordered Collection, spend, then the decks A–Z.
  - Re-running on the same day replaces that day's rows. History is kept forever.
  - A new saved deck simply starts a new series. **A renamed deck** keeps its line: its file lists
    its earlier names (`renamedFrom`), and the graph joins their history to it (on the rename night
    the current name's point wins). **A deleted deck** leaves the legend (only when the saved decks
    are known, not on the site's-copy fallback); its rows stay in the CSV.
- **Deck list changes** (since 2026-12-18, `deck_changes_update()` in `market_value.py`, step 1b, after
  `market_value.csv`): each night every saved deck's card list (card numbers, alt-art ids as their card,
  the Leader included; `deck_list()`) is compared with `data/deck_changes.json`'s `lists` (the last
  run's), and a deck whose list differs gets `{date, deck, diff: {card: ±copies}}` in `changes`, dated
  like `market_value.csv` (the run date), so the mark sits on the first point with the new list. Only
  the list counts: using our copies, other versions or claiming from the mail is not a change. A
  same-day re-run nets into that day's entry; a new deck gets none (its line just starts); a renamed
  deck is compared with its `renamedFrom` list; a deck file that can't be read keeps its last list. A
  failure here is reported but doesn't stop the price-history step. The 11 changes from 2026-11-30 to
  2026-12-08 were seeded once from git history (each nightly commit's saved states; marks only, no
  value rows touched).
  - **On the graph:** that point of the deck's own line is a larger diamond outlined in light
    (`#e8eef8`; per-point `marker` arrays, so it shows / hides and colors with the line), and the hover
    adds "◆ card list changed (the step is the list, not prices)" with the cards in / out (4 a side,
    then "+N more"; on a phone only the counts: "in 6 · out 6 cards"; `listChangeText()`). The note
    under the graph explains the ◆ while any deck has one. A deck mover whose list changed on the last
    night reads "◆ list changed" in the movers scanner, with the cards in its tooltip
    (`marketData.decks[].listChange`). Read in `buildMarketData()` (`marketData.listChanges`, under the
    deck's current name like its line).
- **The graph:** Plotly's **basic** bundle, pinned (`plotly.js-basic-dist-min@2.35.2`) with an SRI
  hash. It's loaded on demand from cdn.jsdelivr.net, which is allowed in the CSP `script-src`.
  The view starts at the last 3 months; drag or zoom for older data.
- **Two $ scales** (since 2026-12-08): `LEFT_AXIS` (Collection and `SPEND_SERIES` = TCGPlayer Total
  Spend) on the left y-axis, every deck on the right one (`yaxis2`, no grid of its own), so the decks
  aren't flattened under the Collection's hundreds of dollars. Scale titles on desktop only (no room on
  a phone; the note under the graph says which is which). Both are heavier (width 4, 8px points outlined: gold on the Collection, light on spend). The spend line is a dashed gold line, straight from point to point
  like the decks (until 2026-12-18 a step line, `shape: 'hv'`: held flat to the night of a change, then a
  short drop into the point, partly under the point and in a dash gap, so it looked like it missed it). Neither left-scale series is ever a mover; both are
  in the data table's Decks view and pass the "deck still exists" filter.
- **Which lines show** (`PLOT_SHOWN`, next to `renderValuePlot()`): the graph always opens with
  Collection, TCGPlayer Total Spend, karoo and 2UPERFREAK (since 2026-12-07; spend since 2026-12-08; an entry is a series name, any capitals, or a
  Leader's card number: any deck it leads), plus the day's **top movers** below. Every other deck
  starts hidden (`visible: 'legendonly'`): greyed in the legend, click to show it, double-click to
  show only that one. Not remembered: each page load starts the same way. Many saved decks are
  typical lists for Leaders we expect to play against (see "Tracked decks" in §14), so most start
  hidden.
- **Market data** (`loadMarketData()`, loaded once, after the saved files): `market_value.csv`,
  `card_prices.csv` and `holdings.json` worked into one stats row per deck (`marketData.decks`) and per
  card version (`marketData.cards`) by `histStats()`: now, day-over-day $ / % (last two dates), the
  few-days window $ / % (cards, `CARD_MOVER_DAYS`), 7-day $ / % (vs the last date at least 7 days back,
  or the first date when the history is shorter), 7-day high / low, and **Vol/wk** (standard deviation
  of the daily log changes over the last `VOL_DAYS` = 7 days, a g-day gap scaled by √g, × √7; needs 3+
  values). The movers, the graph's highlighted decks and the data table all read these rows
  (`rankMovers()`, `deckMovers()`, `cardMovers()`). The graph is drawn by `drawValuePlot()` (Plotly.react),
  which can be re-run: the deck switch, the box moving to / from the phone screen, unfolding the box.
- **% / $ switches** (`modeSwitch()`, `moverMode`, `setMoverMode()`): one in the header of each movers
  section (Deck movers, Our cards). It ranks that section's gainers and losers by percentage or by dollar
  change; the deck switch also changes which decks the graph highlights and their legend badges. Not
  remembered.
- **Data table** (`renderMarketTable()`, `#mtable`, folded at first, under the card movers): Decks
  (every series incl. the Collection: value, Day $ / %, 7d $ / %, Vol/wk, 7d high / low, days) or Our
  cards (every tracked version: own, price, Day $ / %, 3d $ / %, 7d %, Vol/wk), sortable headers
  (blanks last), a search, scrolling in a 420px frame with the first column pinned. Header tooltips give
  the dates.
- **Top movers (decks)**: the `PLOT_MOVERS` (3) decks that gained the most and the 3 that lost the
  most, in %, between the last two dates of `market_value.csv` (decks with a point on both; the
  Collection is left out, since buying moves it). They're shown on the graph with a ▲ / ▼ and the
  change at the start of their legend name and hover, triangle markers, losers dotted; ordered after
  the always-shown lines. Above the graph, a scanner (`renderDeckMovers()`, `#value-movers`): Top
  gainers | Top losers, each with the value then → now, $ and % change (the ranking one in bold). Fewer than 3 went up (or down)
  → fewer rows.
- **Card movers** (`renderCardMovers()`, `#card-movers`, under the graph): picture tiles of the
  `CARD_MOVER_N` (5) biggest gainers and losers among our tracked versions (`data/card_prices.csv`,
  names from `data/holdings.json`), latest price date vs the last price date at least
  `CARD_MOVER_DAYS` (3) before it, worth $1+ on either day. A deck card's standard-price row (no pid)
  is skipped when its standard printing's row is there. Each tile: picture (click to enlarge), % and
  $ change, then → now, name, set, standard / alt art and "★ we own N".
- **Graph height:** Plotly never draws a legend taller than the graph area, so the graph grows with a
  long legend (`plotH` ≥ legend + 64px). On a phone (box under 600px wide) the graph is 300px, the legend
  2 columns, and it doesn't pan or zoom (a swipe scrolls the page; a tap shows the values).
- **Hover box:** `x unified`, styled like the site (`layout.hoverlabel`: `#1a2438` background, light
  text). Without it Plotly draws a white box, since the page background it would use is see-through.
- **The legend:** its own strip under the date axis (`yref: 'container'`, the bottom margin grows
  with it and the plot div grows by the same amount, so the graph area stays the same size), in
  up to 6 columns of ~170px (`entrywidth` fraction), 10px type, never scrolling (`maxheight`).
  Order: Collection, the shown decks, then the rest A–Z. Underscores show as spaces; a name longer
  than its column is shortened, keeping a trailing card number ("Donquixote Ros… OP12-061"), and
  the hover shows it in full (`meta`).

## 12. Deck allocations (cards used from the collection)

- **Deck entries** are `{id, qty, alloc?, mail?}` (`mail`: claims on the mail, below). `alloc` is `{ "<pid>" | "none": n }`: the copies that
  came **from the collection**, by version. Copies added from the main card list aren't allocated
  and are unlimited (the deck rules only warn).
- **Available** (a Collection column next to Qty) = owned − allocations of every **other** saved deck
  − the current deck's working allocations (`availableFor()`). "+Deck" in the Collection table works
  only while Available > 0. A negative Available (more allocated than owned) is shown in red and
  never silently fixed.
- **Adding and removing:**
  - **+Deck** on a Collection row: if the deck already has card-list copies of that card, one of
    them becomes the owned copy; otherwise a new copy is added.
  - **−Deck** takes an owned copy back out.
  - **Clicking a Deck entry** removes card-list copies first, owned copies last.
- **"use mine ×N" on a Deck row:** shown (with a green highlight) when the row has card-list copies
  and the collection has free copies of that card number. It converts one copy per click through the
  same accounting, and asks which version if several are free.
- **"Use mine for all ×N"** (Deck box button, `useMineAll()`; "Use ours for all" on the phone's Deck
  screen): every row's "use mine" at once, shown only while some row has one (N = their total,
  `useMineTotal()`). A card whose free copies are all one version is filled straight away; for a
  card with free copies of several versions the "use mine" chooser asks, one copy at a time ("<card>:
  which version goes in the deck? (N more to place · M more cards after this)", each version with how
  many are free and its price), until it's full or one version is left (then the rest fill
  themselves). **Skip this card** leaves its copies as cards to get; Cancel stops there and keeps
  what's done. Each copy is the same change as one "use mine" click (`addFromCollection(…, {quiet})`,
  rendered once at the end).
- **"un-allocate" on a Deck row** (`unallocate()`; "Un-allocate one" on the touch card sheet and the
  phone's deck card): the reverse. Shown on every row with copies from the collection. One owned
  copy per click stops being used in this deck: the card stays in the deck as a card-list copy (a
  card to get), and the Change Log shows "Deck: 1 fewer of <card> from the collection". With copies
  of several versions in the row it asks which (version, how many here, market price), so an
  expensive alt art can be freed and a standard copy kept. (By hand, moving a card from Deck A to
  Deck B is: load A, un-allocate, Save changes, load B, "use mine"; "reassign…" does it in one step.)
- **"reassign…" on a Deck row** (`reassignCard()`, saved decks only; "Reassign…" on the touch card
  sheet and the phone's deck card): moves one of our copies from the loaded deck to another saved
  deck. Asks which version if the row uses several, then which deck (`pickReassignTarget()`):
  "Decks with this card" first, those that still need it first ("needs 2 (cards to get there)"),
  then "Other decks (adds a copy there)". The copy is released here at once (it stays as a card to
  get) and recorded in `reassigns` ([{num, v, to}], one per copy); `otherDecksAlloc()` counts it as
  used, so it can't be "used mine" again here meanwhile. **One Change Log line** per card, version
  and deck: 'Reassigned 1x <card> from "A" to "B"' (the card's other lines compare as if the copy
  were still here); its undo makes the copy ours here again (`undoReassign()`), and undoing the
  card's own lines (`restoreOrgCard()`) drops its reassignments too. **Save changes** never asks
  "update or new deck?" (the copy must leave A's file), writes A as usual, and only if A was
  written, writes each B (`withReassigned()`: one of B's card-list copies of the card becomes ours,
  or a copy is added), up to 5 files per Worker call. B changed by someone else meanwhile: B isn't
  written, and the message says the copy is free now (load B, use mine). Loading another deck or
  Undo all drops pending reassignments.
- **"Claim from mail ×N"** (Deck box button, `claimFromMailAll()`; "Claim from mail" on the phone's
  Deck screen; added 2026-12-02): one button for the whole deck, no per-row buttons. Every card-list
  copy (not ours, not claimed) whose card has a copy on its way that no deck has claimed becomes a
  **claimed** copy, without asking which version (In the mail lines before Missing ones, earliest
  expected first; `comingLinesFor()`). Shown only while something can be claimed (`claimMailTotal()`).
  - **Stored** in the deck file as `mail: {"<purchase line key>": n}` on the deck entry, counted within
    `qty` after `alloc` (`cleanDeck()` caps it). `filled(d)` = ours + claimed; card-list copies =
    `qty − filled`, which is what "use mine", +Deck and reassign work on.
  - **One deck per copy:** `freeMail()` = each line's copies minus every deck's claims (saved decks from
    their files, the loaded deck from the working list). Another deck's "In the mail" and Claim
    button only see free copies, so the same copies are never counted for two decks.
  - **Settling** (`settleClaims()`, run by `cleanDeck()` on every deck read and by `settleAllClaims()`
    from `collectionChanged()`): a claimed line that **arrived** becomes `alloc` of that version, with no step
    needed. A partly checked-in line passes the copies that didn't come to its `-m` line. A **removed**
    (cancelled / refunded) line drops the claim, so it's a card to get again. An unknown key (receiving not
    loaded) is kept. Both sides of the Change Log comparison are settled, so an arrival is not a deck change.
    The file keeps the old claim until the deck is next saved; the nightly `deck_value()` reads
    `receiving.json` and prices claims on arrived lines at their version the same way.
  - **Change Log:** "Deck: claimed 4x <card> from the mail" / "Deck: 2 fewer of <card> claimed from the
    mail"; undo is the card's usual restore. Clicking a Deck row removes card-list copies first, then
    claimed, then ours; `trimClaims()` (in `renderDeck()`) drops claims beyond a row's qty however it
    shrank.
  - **Shown:** "· N claimed from the mail" on the Deck row; "· for <deck> ×N" on In the mail and Missing
    lines (`claimNote()`); "(N claimed)" after the Deck box's In the mail value.
  - **Save as a new deck:** like allocations, the new deck only keeps claims no saved deck holds
    (`withFreeAllocs()`).
  - Not shown in the per-deck Collection columns or `allocWarnings()`; the Table can't claim.
- **Persistence:** only in each deck's own file (`alloc` on its deck entries). Saving a deck never
  touches the collection file. Other decks' allocations (`savedDecksAlloc()`, for Available and the
  columns) come from the deck files as loaded from GitHub or last saved here. (Until 2026-11-30
  `collection.json` also kept a copy, `allocations`; it was dropped when the files were split.)
  - **Columns:** the Collection table shows one column per saved deck with allocations, plus the
    loaded deck (from the working deck), labeled `name*` while it differs from its saved file.
  - **Save as a new deck** keeps the loaded deck's file as it is, so the copies it uses stay
    with it: the new deck only gets copies that are still free (`withFreeAllocs()`), and the
    others stay in it as cards to get. The page says how many.

## 13. Art grouping (scripts/art_fingerprints.py, nightly)

- **Why images:** TCGplayer names can't tell same-art reprints from new arts. For example, Nami
  OP01-016's ST-31 printing is a different drawing, while Bonney ST02-007's "Winner" promo is the
  same drawing on a tinted background.
- **Method:** OpenCV **ORB keypoint matching** on the illustration area of each 400px TCGplayer
  image (`ART_BOX`). Left out: the frame's top band, the counter strip and the text box.
  TCGplayer's "SAMPLE" watermark band (`SAMPLE_BAND`) is masked, because those shared elements
  made different arts look alike.
  - Keypoints are matched between two printings, and RANSAC fits one upright move + zoom that
    most matches agree on (`estimateAffinePartial2D`). Each pair stores
    `[agreeing matches, zoom, rotation]`.
  - **Same picture** when either:
    - there are at least `STRONG_INLIERS` (40) agreeing matches, whatever the transform. Every such
      pair with odd geometry was the same picture: tilted product photos (Winner Pack Vol. 1, up
      to 24°), Box Toppers (the drawing at half size), a close-up crop; or
    - there are `MIN_INLIERS` (20) to 39 agreeing matches **and** a clean transform: rotation
      within `MAX_ROTATION` (3°) and zoom within `ZOOM_RANGE` (0.55–1.8). At these counts, odd
      geometry is coincidence.
  - **Always separate:** **Manga** versions (a reused figure on a manga background, its own style
    and price). The check is name-based: an edge is never drawn between a printing named "Manga"
    and one that isn't.
  - Only printings of the same card number are compared; groups are single-linkage.
  - Whole-image hashes (dHash, edge hashes) and an edge-correlation check after alignment were
    tried and rejected: recolours, stamps and full-art framing beat the hashes, and the
    correlation scored "similar pose" as high as "same drawing".
- **Rule:** same illustration = same art, including recolours, tinted "Winner" backgrounds, silver
  or monochrome "Anniversary" treatments, black-and-white "Parallel" versions, stamps, full art and
  Celebration / Championship packs.
- **How it was calibrated:** aligned overlays. Warp one image onto the other with the fitted
  transform and view them as a red/cyan overlay; the same drawing lines up everywhere.
  - An earlier rule, "at least 85 matches", was set from hand labels made by eye, and two of those
    labels were wrong. LittleOars ST22-013's B&W Parallel looked like a different composition but
    overlays exactly. As a result the 85 rule split many Winner / Tournament / Celebration
    variants into separate tiles.
  - Spot checks: Nami OP01-016, Bonney ST02-007, Robin OP18-031, Law ST03-008, Luffy P-001,
    Shirahoshi OP03-116, Okiku OP01-035, plus ~70 sampled pairs across the whole score range.
- **Caches** (commit them; the first full run takes ~15 minutes, nightly runs take seconds):
  - `data/art_pairs.json`: `[matches, zoom, rotation]` per compared pair. Each pair is computed
    once, so changing the thresholds needs no recompute (older plain-number entries are recomputed).
  - `data/art_fingerprints.json`: a small hash per product, used to spot TCGplayer's placeholder
    picture (the same hash on 5 or more card numbers). Products with no image (TCGplayer answers
    403) or a placeholder are stored as `missing:<date>` / `placeholder:<date>`, are re-checked
    every 7 days, and fold in automatically once a real image appears.
- **The nightly job** installs pinned `numpy==2.5.5` and `opencv-python-headless==5.1.0.95`. It
  reports through `scraper_status` as `art`.
- **Re-verifying after a change:** render contact sheets (one row per group) for heavily
  reprinted cards, plus aligned overlays for pairs near the thresholds, and look at them.

## 14. Changes box, "Save changes" and the saved files

**The model:** the Changes box is the single, live statement of what the page would write to the
repo. "Save changes" writes exactly that, unless someone else saved one of those files since this
page loaded it, in which case the first save wins.

- **The files** (`saved_states/`, read and written through the Worker, §9):

  | File | Changes box column | Holds |
  |---|---|---|
  | `<deck>.json` | Card Organization | `{version: 2, deck, table, setAside, renamedFrom?}` of one saved deck (§5 Load Deck) |
  | `collection.json` | Collection | owned cards (manual changes) and the trade record (§17) |
  | `receiving.json` | Receiving | TCGplayer orders: purchase lines + imported order keys |
  | `default.json` | none | the default filters; never written by the page |

  The page keeps each as `{sha, state}` as last loaded or saved (`sharedFiles`, and `orgBase` for
  the loaded deck). The sha is GitHub's blob sha, the file's version.
- **Tracked decks:** many saved decks aren't decks we play but "typical" lists for Leaders we
  expect to face (e.g. `Buggy_OP09-042`, `Saint_Gunko_OP18-060`, named "<Leader> <Leader's card
  number>"). They're ordinary deck files with no copies from the collection, so they don't touch
  Available or add Collection columns; they do show in Load Deck and as (hidden) graph lines.
  Sixteen were added on 2026-12-01 from a JSON of `{"<name>": "<OPTCGSim list>"}`, read with the
  page's own `parseDeckList()` / `deckWarnings()` / `cleanOrg()` and committed straight to the
  repo (never overwriting an existing deck); the same can be done again for a new JSON.
- **Loading the saved files** (`loadSharedFiles()`, at page load and on Reload): every file with
  its sha, straight from GitHub (no Pages delay), through `readFiles()`: one Worker `versions`
  call lists the files, then `read` calls of at most `READ_BATCH` (20) names each, side by side.
  Each Worker call costs one GitHub request per file it reads, and Cloudflare's free plan allows
  50 per call, so a single "read everything" call would break at about 48 saved files; batches
  never need more than 20, however many decks are saved. If the Worker
  can't be reached, the page falls back to the site's copy of default / collection / receiving and
  works out each sha itself (`gitBlobSha()`), so saving stays safe: a stale copy only makes that
  file's save count as "someone else changed it". The Collection box then says it's showing the
  site's copy, and the saved decks aren't known (Load Deck still works, file by file). A file that
  fails to load is never treated as empty (`collectionLoadError`, see §5). Every Worker call gives
  up after 15 s (45 s for a save, `workerCall()`), so a hung Worker can't freeze the page.
- **Card Organization rule** (`takeOut()`): a card (card number) is in at most one of Deck, Table
  and Set Aside. Adding it to one removes it from the others: +Table on a deck card moves **all**
  its copies to the Table (as many Table copies as the deck had); +Deck on a Table row moves it to
  the Deck with all its Table copies (`tableToDeck()`; +Deck on the card itself adds one copy);
  × (set aside) removes it from the Deck and the Table. Alt-art **upgrades** (Table
  entries with a `pid`) are exempt: they're notes about which art to buy and stay next to the deck
  copies; only Set Aside removes them. Plain removals work as before.
- **Loaded deck banner** (`#deck-banner`, `renderDeckBanner()`, under the Change Log): "LOADED
  DECK", the name (gold), the Leader's picture, "Leader: OP18-021 Franky · Green/Purple · 50/50
  cards", and **Rename…** and **Load Deck**. A new deck shows "New deck (not saved yet: Save changes
  asks for its name)" and no Rename. **Rename…** (`renameDeck()`, `askDeckName()`): letters,
  numbers, `_` and `-` (spaces become `_`), not reserved, not another deck's name, and not the
  same name in other capitals (deck names are compared without capitals, and the Worker refuses two
  names differing only in capitals in one call). Like every change it's a Change Log line until
  Save changes; the banner and the "Deck: …" chips show the new name with "(renamed)". Loading a
  deck or Undo all drops it. Rename needs a saved deck with a known sha.
- **Delete deck…** (the banner's red button, saved decks only; `askDeleteDeck()`, `#delete-modal`):
  asks first ('Deleting "<deck>". Are you sure?' No / Yes, delete it). Yes sets `pendingDelete`: the
  Change Log's Card Organization column shows 'Delete deck "<deck>"' (and, if its cards have other
  unsaved changes, '…and the unsaved changes to its cards, dropped with it'); the banner says
  "(deleted when you click Save changes)" with **Keep it** in place of Rename / Delete. Clicking the
  line (or Keep it) keeps the deck. **Save changes** sends `{name, delete: true, base}` (no write;
  the Worker removes the file only at that exact version): done → the deck's file is gone and a new
  blank deck is loaded ("✓ Saved: deleted deck "<deck>""); someone saved it meanwhile → not
  deleted, the page shows their version. Pending reassignments still go to their decks. Rename is
  refused while a delete is pending. Its value-graph history stays (as a hidden line).
- **The Change Log** (`#changes-box`, full width above the three columns) is always visible, in
  one of three looks (`renderChanges()`):
  - **Intro** (class `intro`, nothing unsaved): "Change Log", what's loaded, and what you can do
    (Load Deck, start a new deck, update the collection, update receiving), with a Load Deck button.
  - **Change log** (anything unsaved): "Unsaved changes (N)" with Load Deck, Undo all, 🔒 Lock and
    Save changes in the header, and the three columns below.
  - **"✓ Saved: deck "karoo" · Collection"** (class `clean`, `flashSaved(what)`): what was just
    saved, for `SAVED_FLASH_MS` (6 s), then the intro again.

  The three columns are each a **diff between the page and the file** (never a history, never
  stored):
  - **Card Organization · <deck name or "new deck">** (`orgChanges()`, vs `orgBase`): per card
    number, if it was in exactly one place and is now in exactly one other, one purple line
    "<card> (Nx) moved from Deck to Table" ("(2x → 4x)" when the copies changed on the way);
    otherwise Deck +/− (with "(n from the collection)"), Table +N / −N (copies), Set Aside +/−,
    and upgrade lines. A rename adds 'Deck renamed: "old" → "new"' (undo keeps the old name);
    reassignments add 'Reassigned 1x … from "A" to "B"'; a delete shows only 'Delete deck "…"'.
    **Nothing unsaved without a line:** if a card's saved details differ but none of those lines
    describe it, it still gets one: "Deck: <card>: our copies are now 1 Alternate Art (were 1
    standard)" when the versions of ours changed with the same count, or "<card>: another
    printing of the card (same copies)" when only its id did. (Checked 2026-12-01 for every
    operation on the page: each one shows a line, and undoing its lines leaves nothing unsaved.)
  - **Collection** (`collectionChanges()`): owned +/− per card and version, and one "Trade: gave …;
    got … · we paid $…" line per trade not saved yet (its cards are left out of the per-version lines,
    so undoing the line takes the whole trade back out, `undoTrade()`).
  - **Receiving** (`receivingChanges()`; first `settleReceiving()`: a line that's back exactly as
    saved except its `changedAt`, e.g. Arrived then ↩, gets its saved `changedAt` back, so it's not
    "unsaved"): one "Imported from TCGplayer" line per order, Arrived,
    Back to In the mail, Removed, and for orders that came short: Checked in (some copies missing),
    Missing, Arrived after all, Refunded (was missing), and one note line per order.

  Filters, search and sort are never saved, so they never appear. On phones the columns stack.
  `renderChanges()` runs through `scheduleChanges()`.
- **Undo** (`undoChange()`, `undoAll()`): every line is clickable (struck through with "↶ undo"
  on hover, a ↶ on touch screens) and puts that piece back the way the saved file has it, so the
  line disappears. Nothing is saved.
  - Card Organization lines restore the whole card (`restoreOrgCard()`): its Deck copies (with
    their collection copies), Table and Set Aside placement as saved, plus its saved upgrades when
    it comes back from Set Aside. Upgrade lines restore just that upgrade.
  - Collection lines restore that version's count; Arrived / Back to In the mail / Removed restore
    that purchase line; an Imported line takes the order back out and forgets it (the bookmark
    offers it again).
  - **Undo all** (asks first) restores all three columns.
- **"Save changes"** (`saveAllChanges()`) is the **only** save button on the page (the 🔒 Lock
  button sits next to it). **Ctrl+S** (⌘S on a Mac) does the same, unless a pop-up is open:
  - **Card Organization changed, no saved deck loaded:** the button reads **"Save changes and
    create new deck"** and asks for a name (`askNewDeckName()`: not empty, not reserved, not an
    existing deck; spaces become `_`).
  - **Card Organization changed, a saved deck loaded:** a pop-up (`askSaveMode()`) offers
    **Update "<deck>"**, **Save as a new deck** (asks for a name; see §12 for its allocations) or
    Cancel.
  - **Deck renamed** (`pendingRename`): no pop-up. The commit writes the deck under the new name
    (`base: null`) and asks the Worker to remove the old file (`{name, delete: true, base,
    ifSaved: <new name>}`), which it does only if the new file was written and the old one is still
    the version loaded here. New name taken meanwhile: nothing changes, the rename stays to retry.
    Old file changed meanwhile: the deck is saved under the new name and the old one is kept with
    the other person's changes (both exist; the message says so). A Worker from before 2026-12-01
    refuses the call ("bad files"): nothing is saved and the message says to update the Worker or
    undo the rename line.
  - Then one Worker `commit` sends every changed file with the sha it started from (`null` for a
    new deck). GitHub refuses a write when the file's sha changed, so **each file saves only if
    nobody else saved it in the meantime**. Files are independent: Ana's new deck saves even if
    Jacob just saved the collection.
  - **A refused file** (conflict): the message lists exactly which of your change lines were not
    saved, then that file is reloaded from GitHub and shown (`refreshFromGitHub()`), so your
    changes to it are gone, and the other files are saved. A refused **new** deck (someone just
    created that name) keeps your changes and asks you to save again with another name.
  - Other failures (network, old Worker) save nothing and keep everything.
- **Shopping list check** (`changedOnGitHub()`): opening either shopping list asks the Worker for
  the current shas. If the collection, receiving or any deck changed since the page loaded them,
  a pop-up says the list might be wrong: save your deck changes, reload, and check allocations
  before ordering.
- **Leaving the page** warns while any of the three columns has changes.
- **The Worker** (`worker/optcg-state.js`): `read` / `versions` (no password), `commit` (password;
  since 2026-12-01 it can also remove a deck's file: rename and Delete deck, see Save changes
  above). Nothing else (the old one-file actions were removed 2026-12-01). A refused GitHub token
  comes back as a plain message saying to renew it. It is pasted into Cloudflare by hand.
- **Unsaved-changes draft** (`draftNow()`, `offerDraft()`): unsaved changes live in page memory,
  and a phone can close the home-screen app in the background with no "leave page?" warning. So
  while anything is unsaved, a copy is kept in this browser's localStorage (`optcg-draft`, written
  0.8 s after each change and at once when the page is hidden or closed): the working Deck / Table
  / Set Aside with any rename, delete and reassignments, the collection, the orders, each with the
  sha of the file it was made from, and the Change Log lines. Never the password. When the page
  opens and finds a draft, it lists its lines and asks "Restore them?" (Cancel throws it away). A
  part whose file was saved since (by this device before it closed, or by someone else) is not
  restored, since that would undo the save, and a message lists what was left out. A page only
  removes a draft it wrote (when it's clean again: saved or undone), so a second open tab doesn't
  wipe another tab's draft. (Two tabs with unsaved changes share one draft: the last to write wins.)
- **Copies in use** (`usedCopyNote()`, `decksUsing()`, `allocWarnings()`): taking a copy out of
  the collection when every copy of that version is used in a deck (− in the Collection box, ↩
  back to the mail, lowering a count in the +Own picker) asks first, naming the decks ("every copy
  you own is used in a deck (green-bonney ×1). Remove one anyway?"). A deck that uses more copies
  of a version than the collection has left for it (this, a refund, Specify versions moving copies
  off "version not specified", …) gets a red line in its Deck box warnings (and the phone's): "this
  deck uses 2 of ours, but the collection has only 1 left for it. Un-allocate one here, or add the
  missing copy back." 

## 15. Phones and touch screens

Phones get the **mobile site** (§16) automatically. This section is the desktop page on a phone
(after "Desktop site"), in a narrow window, or on a tablet. Everything below lives in CSS media queries plus a few small helpers (`mq()`, `touchUI()`), so wider
screens with a mouse keep the desktop layout unchanged.

- **Phones** (`max-width: 700px`):
  - **Filters** (block, card type, card functions, fine tuning, Archetypes) are folded behind a
    "Filters ▾" button (`toggleFilters()`, `body.filters-open`).
  - **One column:** search, card list and Collection first, then Set Aside / Table, then
    Deck / In the mail, then the Market value box.
  - **No boxes scroll inside the page.** Panels grow with the page. The card list renders in pages
    of 40 (`PHONE_PAGE`, "Show 40 more"); a new search, filter or sort starts again from the first
    page, while adding to the deck keeps your place.
  - **Bottom tab bar** (`#phone-nav`, `phoneGo()`): Cards · Collection · Table · Deck · Changes. The
    tab for the section on screen is highlighted. Changes jumps to the Change Log and shows the unsaved count. A floating
    **Save changes (N)** (`#phone-save`) appears whenever something is unsaved and calls
    `saveAllChanges()`.
  - **Collection:** the table rows restyle into stacked entries (td classes `c-img`, `c-name`, `c-mv`,
    …, with `data-l` labels), and a **Sort menu** (`#coll-sort`, `setCollSort()`) replaces the
    column headers. It shares `collSort` with the headers.
  - **Pop-ups** fill the screen, with their title and Close button pinned at the top.
  - **Text fields** use 16px, so iPhones don't zoom in on focus.
- **Touch screens** (`hover: none` / `pointer: coarse`):
  - **Bigger tap targets** for card, list and collection buttons.
  - **Tapping a Deck / Set Aside / Table / In the mail entry** opens the **card sheet** (image,
    market price, actions: − 1 / + 1, Back to the card list, +Deck / Remove from Table, Alts),
    instead of acting at once. A tap while scrolling must not remove a card. This is done by a
    capture-phase click listener, so the entries' own click handlers stay as they are.
  - **Hover previews** (alt-art strip, card preview) are off; the Alts button and the card sheet
    cover them.
- **Testing:** desktop Chrome won't make a window narrower than about 500px. To see a real 390px
  phone viewport, load the page into 390×844 iframes on a wider wrapper page (a test copy with the
  frame-buster off and the data embedded, served from disk).

## 16. Mobile site (phones)

Built 2026-11-30 from `ai_guidance/MOBILE_PLAN.md`. A separate, app-like experience on phones:
`mobile.js` (screens) and `mobile.css`, running on `index.html`'s main script (same data, Change
Log, undo, first-change password, Save changes, first save wins). Only the screens are new.

- **Which site** (inline script in `<head>`, before anything paints): phones (the screen's short
  side is under 600px) get the mobile site, tablets and computers the desktop site. The quiet
  "Desktop site" link (mobile home) and "Mobile site" link (desktop header, shown on touch screens
  and narrow windows) switch without reloading (`switchSite()`) and remember the choice on that
  device (`localStorage` `optcg-view`). `?view=mobile` / `?view=desktop` forces one. Mobile =
  `<html class="m-on">`: the desktop layout is hidden (`body > *` except `#m-app`, the pop-ups and
  the scraper banner) but keeps rendering, so switching shows it up to date. The value graph (and
  Plotly) waits until the desktop site is shown (`valuePlotPending`).
- **Screens** (URL hash, so the phone's Back button works; ‹ in the top bar goes back):
  - **Home** `#/`: big buttons (Collection, **Enter a trade** (§17; opens the trade pop-up, its line
    says how many trades are recorded or what's entered and not accepted yet), Receiving, Deck, Market
    value, and **Deck Lab** (§18.10; opens `deck-lab.html` on top, on the loaded deck)) with a count each; quieter links to Past trades, Market, Rules & Regulations and Rotation (they open in
    their own window, so the app keeps its place); "Refresh" and "Desktop site" at the bottom.
  - **Collection** `#/collection`: "Our cards" = one compact row per card number (copies, number,
    color, versions, value of our copies), search (name, number, color) and a sort menu. "Add a
    card" = search every card (2+ letters, first 50 matches) to add one bought at a show. Tapping a
    row opens it: each version we own with its picture, price and − / + (`mOwnStep()`), what's in
    the mail and which decks use it, **+ Add a copy** (`ownCard()`: the version picker when there
    are several) and All arts.
  - **Receiving** `#/receiving`: **Missing** on top when an order came short (by order, with the
    note, Arrived per line, Check in… and Add / Edit the note; open a line for Refunded). Then In
    the mail by order: **Arrived** on every line, **All arrived** and **Some missing…** (the
    check-in pop-up, §5) per order; tapping a line shows its picture, prices and "Cancelled or
    refunded". **Arrived recently** (last 10 with a date) has ↩ (that exact line back to In the
    mail, or to Missing if it was missing, asks first). **Missing history** folds open at the end.
    The home screen's Receiving button shows the missing count.
    On top: **By order / By card** and a **search** box, the same as the desktop's (`mailMatcher()`,
    `comingSummary()`, `comingByCard()`, shared with index.html). The search filters every list on
    the screen and shows the still-coming summary; All arrived is hidden while searching. By card
    (`mComingByCardHTML()`) lists each card + version still coming across orders; tapping one shows
    its picture, market price and each order line with Arrived.
  - **Deck** `#/deck`: mostly viewing and tweaking. With nothing loaded, "Pick a deck" (Leader
    picture, Leader, count; no "new deck": decks are built on the desktop site). Then the deck's
    Leader, count, legality (warnings fold open), value split, and Deck / Table / Set Aside tabs,
    with Rename (§14) and Change next to the name. Tapping a card: its picture, collection / mail
    counts, − / + copies, Use ours, Move to Table, Set aside, Alt arts. Table rows show their copies;
    tapping one: − / + copies, + Deck (all its copies), Remove. Below: shopping lists, View deck,
    Alt arts in the deck, Copy for OPTCGSim.
  - **Market value** `#/market` (home's 4th block, added 2026-12-07; its line shows the Collection's
    value and change since the day before, `mMarketStat()`): the desktop's Market value box itself,
    moved into `#m-head` while the screen is open (`mShowValuePanel()`) and back under the desktop
    columns when it closes or the site switches (`mParkValuePanel()`, before `mHead()` empties
    `#m-head`), so both sites share one set of code (§11). mobile.css lays it out for the phone: compact
    deck movers (the then → now column hidden), bigger % / $ switches, the graph full width, the card
    movers as sideways swipe strips (scroll snap, ~2 tiles per screen), the data table scrolling both
    ways. The graph (and Plotly) load the first time the screen opens, once the saved files are in
    (`mMarketKick()`).
  - **Changes** `#/changes`: the Change Log's three sections stacked; tap a line to undo it; Undo
    all; 🔒 Lock while a password is remembered.
- **Password**: the desktop's soft login (§5 Password memory), unchanged on phones. The password box
  sits near the top so the keyboard doesn't cover it, and Face ID can fill it once it's saved in
  the Passwords app. In the home-screen app, leaving (home screen, lock, another app) only pauses
  the page, so the password usually survives a short trip away; after 30 minutes away the first tap
  back logs out. iOS may also close the app in the background at any time, which logs out too.
- **Save bar**: thin, at the bottom, only while something is unsaved ("N unsaved changes ›" opens
  Changes, and a small Save), then "✓ Saved: …" for a few seconds.
- **Rendering**: `mobileRender()` re-renders the current screen at the end of every
  `renderChanges()` (and from `setSaving()`). Controls that must keep focus (search, sort) live in
  `#m-head` and are built once per screen; the list in `#m-body` is rebuilt. Opened rows are kept in
  `mOpen`. Pop-ups are the desktop ones (they fill the screen on phones).
- **Home-screen web app** (Safari: Share → Add to Home Screen → Open as Web App; how we use it):
  `manifest.json`, the `apple-mobile-web-app-*` metas, `icons/`, `viewport-fit=cover` with a
  see-through status bar. The top bar, save bar, page and pop-ups pad for the status bar and home
  indicator with `env(safe-area-inset-*)`. There's no address bar, Back or reload button, so: ‹
  goes back, other pages open in their own window, and **coming back to the app** after a minute
  or more asks GitHub (one `versions` call, `mCheckForUpdates()`) whether anything was saved
  elsewhere. With nothing unsaved the latest loads at once (the loaded deck too) with "↻ Updated:
  …" in the bar; with unsaved changes they're kept and a note names the files that changed (saving
  them would be refused) with "Discard my changes and load the latest". "Refresh" on the home screen
  loads the latest on demand.
- **Not on phones:** importing TCGplayer orders (desktop only), starting a deck from scratch, and
  the filters / card list. Two people sorting at the same time still means first save wins per file
  (see MOBILE_PLAN.md for the adjustment-based idea, not built).
- **Testing:** the Node page harness with `mobile.js` appended (routing, screens, saving, coming
  back to the app with two pages), and 390×844 screenshots through the iframe wrapper (§15) with
  `?view=mobile`.

## 17. Trades (card shows)

Added 2026-12-19. Jacob and Ana swap cards at a show: cards we own go out, cards we want come in, and
cash makes up the difference. One pop-up serves both sites (`#trade-modal`, `openTrade()` in
`index.html`): the Collection box's **Enter a trade** on the desktop, the home screen's **Enter a trade**
block on the phone. **Past trades** (`#trades-modal`, `openTrades()`) is the record.

- **Two sides:** **Outflow · we give** (red) and **Inflow · we get** (green), side by side; stacked when
  the window is under 600px wide (a phone held upright). A phone held sideways (under 520px tall) keeps
  them side by side, fills the screen clear of the notch (`env(safe-area-inset-*)`), drops the help
  line and pins the cash row in one line at the bottom (`.tr-foot`, sticky everywhere).
  - Each side lists its cards (picture, card, version and set, market price each and the line's total,
    − / + copies, ×) with the side's copies and value in its header, and a search under it (2+ letters).
  - **Outflow** searches only our collection, by version (`ownedMap()` keys, so an old "version not
    specified" copy stored under an alt-art id comes out of that exact entry). Never more copies than we
    have; a copy used in a deck asks first (`usedCopyNote()`, "Trade it anyway?").
  - **Inflow** searches every card; a card with several TCGplayer versions shows them (picture, set,
    price) to pick one, so an alt art goes in as that alt art. A card TCGplayer doesn't sell goes in
    with no version.
- **Calculate cash flow** (`calcTradeCash()`): value in − value out at TCGplayer market prices
  (`priceOf()`: a version at its own price, no version at the standard version). Positive: we pay
  them; negative: they pay us. It sets **We pay them / They pay us** and the amount, and says "At
  market prices a fair trade means we pay them $0.53 ($31.28 − $30.75)". The amount stays editable (a
  round number, or a straight swap at $0); the line then says how far the cash is from market. Changing
  the cards afterwards says to calculate again. Cards with no market price count as $0, with a warning.
- **Accept trade** (`acceptTrade()`; confirms with the full list and the cash) **saves at once** (the
  owner's choice): it adds the trade to `collection.json`'s `trades`, takes the Outflow copies out of
  the collection and puts the Inflow ones in as manual changes (`owned`: a copy that came from an order
  goes negative there, which is what "qty can be negative" is for), then runs `saveAllChanges()` (the
  password box if needed; other unsaved changes save with it; first save wins). Then:
  - **saved:** the pop-up shows "✓ Trade saved" with the trade and empties for the next one;
  - **not saved** (password cancelled, network): it stays a Change Log line ("Trade: …") and the
    pop-up says so; Accept again replaces it (same `tradeKey`, never counted twice), or Save changes;
  - **refused** (someone else saved the collection first): the usual "NOT saved" message, the page
    shows their collection, and the trade stays filled in to accept again.
- **Stored** in `collection.json`, so the record and the collection change are one file, one commit:
  `trades: [{key, date, at, out: [{id, pid?, qty, price}], in: [...], cash, fair, note?}]` (`key`
  `t-…`, `price` = one copy's market price that day or null, `cash` = what we paid, negative = they
  paid us, `fair` = value in − value out that day, `note` = "With / where", ≤ 200 characters, public,
  `reverses` = on a deletion, the key of the trade it deleted).
  Validated on every load and draft restore (`cleanTrades()`); the draft (`optcg-draft`) carries it.
  The record never changes the counts by itself: a trade's cards are already in `owned`.
- **Delete a trade** (button in the trade pop-up and in Past trades; `#trade-del-modal`,
  `openTradeDelete()`, `deleteSelectedTrades()`; asked for by the owner as "the most responsible way"):
  a list of the saved trades that still count, each with a checkbox (when, note, gave, got, cash).
  **OK: delete N trades** enters each one's **reverse trade** (`reverseOf()`: Outflow and Inflow swapped
  at the deleted trade's prices, the cash turned around, `reverses` = its key, note "Deletes the trade
  of …") and saves at once, like Accept; then Past trades opens. Nothing is erased: the deleted trade
  stays in the record, marked.
  - Not listed: deletions, trades already deleted, and trades not saved yet (undo those from the Change
    Log; the dialog says so).
  - A trade whose Inflow cards the collection no longer has (traded on, sold) is greyed out with the
    reason (`tradeDelShort()`, checked again for the picked trades together); copies a deck uses ask
    first (`usedCopyNote()`).
  - Not saved / refused: as for Accept (a "Trade deleted (the one of …)" Change Log line that undoes, or
    pick again).
- **Past trades:** newest first: when, the note, Gave / Got with pictures, versions and that day's
  prices, the cash, what market prices said, the **net for us that day** (value in − value out − cash
  paid) and what both sides are worth today. A header adds up all trades (cards given / got, cash paid
  / received). A trade not saved yet is marked. A deleted trade is dimmed and struck through ("deleted
  <date> (reversed)"); its deletion is a dashed entry ("Deletion", Gave back / Got back, the cash turned
  around). Totals and counts (`activeTrades()`: the header, the desktop's "Past trades (N)", the phone's
  home block) leave out both.
- **Not in the value graph's spend line** (the owner's choice): TCGPlayer Total Spend stays TCGplayer
  orders only. The Collection line moves with the trade's cards, like any other collection change. The
  nightly `market_value.py` reads only `owned` and ignores `trades`.
- **Not built:** editing a saved trade (delete it and enter it again), per-card prices other than
  TCGplayer market, and keeping a half-entered trade through the phone app being closed (it lives in page
  memory until Accept; the owner is fine re-entering it).
- **Testing:** a headless Chrome driven over the DevTools protocol (Node 24's built-in WebSocket) at
  1400×900, 390×844 and 844×390, with `workerCall` and `getPassword` replaced in the page by stubs, so
  nothing reaches GitHub: Accept saved, refused, and not saved then accepted again, plus undo from the
  Change Log; Delete a trade saved, not saved then undone, and a trade whose card is gone greyed out.

## 18. Deck Lab (`deck-lab.html`): card interactions, deck metrics, packages

Added 2026-12-19/20. A desktop page (it wants a big monitor) that shows how a deck's cards interact,
where the deck is strong and weak, which legal cards would fit, and which groups of Standard cards
("packages") work together. It reads only static files; nothing is saved. The design lens: Bandai
balances by Leader and treats some *pairs* of cards as the unit of balance (banned pairs), so links
between cards, including negative ones, are the main object, not single cards. Anything that looks like
a stat budget is labeled "inferred from card data"; every strength is a heuristic, not a measured win rate.
Every card id, name and quote shown comes from `data/cards.csv` (through `data/card_effects.json`).

**Files**

| Path | What it is |
|---|---|
| `deck-lab.html` | The page: Deck, Seed, Packages and Draft views, dashboard panels (field, matchup, swaps, metrics), side panel. Loads `deck-list.js`, `deck-lab-engine.js`, `deck-lab-meta.js`, `deck-lab-phone.js`, `status-banner.js`. |
| `deck-lab-meta.js` | Ban-list checks, matchups, the field score, the objective J, swaps and the drafter (§18.6–18.9). UMD: `window.DeckLabMeta`, `require()` in Node. |
| `deck-lab-phone.js` | The phone layout (§18.10): six tabs on the page's own state. |
| `scripts/update_ban_list.py` → `data/ban_list.json` | Nightly: the official banned / restricted / banned-pair list. |
| `scripts/update_meta.py` → `data/meta_stats.json` | Nightly: Leader shares, results and Leader-vs-Leader match results from the Limitless TCG API. |
| `data/meta_field.json` | Hand-maintained default field ("Our locals"). |
| `scripts/test_deck_lab_meta.js` | `node --test`: fast radar = `DL.metrics`, ban checks, matchup antisymmetry, removal limits, measured / Wilson / shrinking, Leader ranking, swaps and drafts (legal, 50 cards, deterministic). |
| `deck-lab-engine.js` | Edges, chains, clusters, PageRank, probability helpers, metrics. UMD: `window.DeckLab` in the page, `require()` in Node. A line-for-line port of `scripts/build_edges.py`'s `build()`. |
| `deck-list.js` | The OPTCGSim deck-list line format (`DECK_LINE`, `parseDeckLines()`), shared with `index.html`'s Paste deck list. |
| `scripts/parse_effects.py` → `data/card_effects.json` | Nightly: card text → abilities (the IR below). |
| `scripts/build_edges.py` | The **reference** edge builder (Python). Prints a saved deck's edges: `python3 scripts/build_edges.py Zoro`. Pool-wide edges (~400k) aren't written by default. |
| `scripts/build_packages.py` → `data/packages.json` | Nightly: packages and families of Standard cards. |
| `ai_guidance/known_packages.json` | Hand-maintained packages the owner knows (recall check). The builder never writes it. |
| `scripts/test_parse_effects.py` | Parser tests on named cards; also checks every clause's span is exact source text. |
| `scripts/test_deck_lab_engine.js` | `node --test`: hypergeometric helpers (exact values from Python's `math.comb`), DON!!/draw schedule, metrics, Leader deck rules. |
| `scripts/test_edges_parity.py` | Python `build()` vs the JS port on every saved deck plus focus builds: type, ends, weight (±0.0015), formula parts, explanation, quotes and order must match. |
| `ai_guidance/DECK_OPTIMIZATION_NOTES.md` | Out of scope for now: notes for a later deck optimizer. |

**Why the browser computes the edges (owner's decision, option A).** Pool-wide edges are ~150 MB, so the
page builds them from `card_effects.json` (~2.8 MB, ~320 KB gzipped) with the JS port: a deck in ~0.1 s,
a focus build (one card against the whole pool) in under a second. Python stays the reference; the parity
test keeps the two identical (a deliberate one-number change made it report 2,736 differences). **Change
an edge rule in both files and run the parity test.**

**Phones.** First a desktop-only feature (owner, 2026-12-19); since 2026-12-20 phones (≤ 700px) get their own
layout (§18.10), linked from the mobile site's home screen.

### 18.1 The parser (`parse_effects.py`)

A phrase grammar, not a guesser:
- The working text is the card text with the same length (so offsets are source offsets): `K.O.` →
  `K_O_`; dots, colons and commas inside `[names]` and `{types}` → `_`; reminder text in parentheses is
  blanked; a Unicode minus → `-`.
- **Abilities** split at header markers (`[On Play]`, `[When Attacking]`, `[Activate: Main]`,
  `[DON!! x2]`, …). A marker starts an ability only at the start, after `.` or `)`, or right after another
  header; keyword markers (`[Rush]`, `[Blocker]`) never chain into the next one.
- **Clauses**: 96 ordered `PATTERNS` (effects), 46 `CONDITIONS`, 17 `WHEN_EVENTS`. Matches are resolved
  by list order (priority), then length, without overlap. Text before a `:` in an ability is its cost.
  `If X,` is a condition; compound conditions split on `, and you/your/there…` (not after "you").
- **Filters** (`parse_filter()`): up to N, owner, category, rested/active, `types` (+`types_all`),
  `type_includes` (`type includes "X"` / `type including "X"`), names / `not_names`, cost and power
  ranges, colors (never read inside quotes, `{types}` or `[names]`: "Red-Haired Pirates" isn't red),
  `[Trigger]`, no counter, attribute (`<Slash>` and `＜Slash＞`), multicolor, `alt` (an alternative
  cost), and `any`: alternatives ("X card or Y card", "X or up to 1 Y", "[Name] or a card with …"). A
  trailing cost/power limit with no quantifier of its own covers both alternatives.
- **Never invent text**: every clause keeps its exact source span (`q`, `at`); text no pattern covers goes
  to `unparsed` and the page marks it red. `conf` = classified share of the card's text.
- **Deck rules** ("Under the rules of this game, …"): DON!! deck size, "only {X} type cards", cost caps,
  extra names (`aliases`), and "any number of this card" (`any_copies`).
- **Roles** (`roles`): removal, searcher, engine (draw, free play, DON!!, restand), finisher (Rush, Double
  Attack, Banish, Unblockable, 9000+ power, trashing opposing Life), blocker, counter (2000 Counter or a
  Counter Event), body.
- **Tokens**: each ability *produces* and *consumes* game-state tokens: `opp_char_rested`,
  `opp_power_down`, `opp_cost_down`, `opp_char_removed`, `life_plus/minus/low/high`, `don_added`,
  `don_returned`, `don_given`, `don_count`, `own_don_active`, `own_char_active`, `cards_in_trash`,
  `trash_count`, `hand_fodder`, `free_play`, `searched`, `keyword_granted`, `cost_reduction`,
  `own_char_ko`, … (`TOKENS` in the script).
- **Safety**: atomic write; refuses to write below 95% of the CSV's base cards or of the last file; no
  run date in the file, so it changes only when the cards do. Prints coverage and the top 20 unparsed
  phrases (the to-do list for new patterns). Coverage on 2026-12-20: 94.7% of effect text, 85% of cards
  fully parsed.

**IR shape** (`card_effects.json` → `cards[id]`): `id, name, cat, colors, types, cost, power, counter,
life, blocks, attr, keywords, aliases, any_copies, roles, conf, has_trigger, unparsed[{f,q,at}]` and
`abilities[{f: e|t, timing[], q, at, gates{don, once_per_turn}, conditions[], costs[], effects[],
keywords[], produces[], consumes[]}]`; each clause is `{k, q, at, f (filter), n, …}`.

### 18.2 Edges

Typed, directed (A does something B uses) and explainable. Each edge stores `t, a, b, w, c: [base, spec,
overlap], why, qa, qb` (the two quoted clauses) and `measured: null` (reserved for simulations).

| Type | Base | Meaning |
|---|---|---|
| state | 1.0 | A produces a game state B consumes (Camie rests a Character → Megalo K.O.s rested ones) |
| cheat | 1.0 | A plays B for free (hand, trash, deck or Life) |
| leader | 0.8 | the Leader's text covers the card, or the card's condition needs this Leader |
| tutor | 0.7 | A searches for B, or adds it back from the trash |
| enable | 0.6 | A grants a keyword / DON!! / a restand / a lower cost that B has a use for |
| fuel | 0.5 | A pays a cost B asks for (the right fodder, DON!!, a K.O. that sets off [On K.O.]) |
| named | 0.5 | B's text names A or A's {Type}, and no stronger positive edge explains the pair |
| anti | −0.6 | they work against each other: Life adders vs low-Life conditions, shared fodder, "cannot", a Leader condition that's never met, a cost 8+ Character vs "3+ Characters" conditions |

- **weight** = base × spec × overlap; edges under |0.12| are dropped.
- **spec**: a filter matching n ≤ 4 pool cards = 1, else max(0.35, 1 − 0.15·log₂(n/4)); a name = 1.
- **overlap**: for opponent-Character filters, the share of the producer's range (over every Character)
  also in the consumer's range; untyped trash producers count 0.5.
- **Pairs no legal Leader could run together get no edge** (some Leader's colors meet both cards').
- **In a deck**: × √(copies A × copies B) ÷ 4, copies capped at 4, a Leader counts as 4.
- **Chains** (combo lines): paths of 2–3 positive non-named edges; score = geometric mean weight ×
  (1 + 0.25 per extra step).

### 18.3 Metrics (each formula is also in the page's tooltips)

Rules used (`data/rules/comprehensive_rules.txt`): 5-1-2 (50 cards, 10 DON!!, 4 copies, colors),
5-2-1-6 (opening 5), 6-3-1 (no draw on the first player's turn 1), 6-4-1 (2 DON!! a turn, 1 on the first
player's first turn), 6-5-5-2 (+1000 per given DON!!), 7-1-4-1 (an attack wins at ≥ power).

- **Cards seen by turn t** = 5 + (first ? t − 1 : t). **DON!! by turn t** = min(cap, first ? 2t − 1 : 2t),
  cap = 10 or the Leader's DON!! deck size.
- **Hypergeometric** `hyperPmf / hyperAtLeast` (log-factorials); `atLeastOneFrac` interpolates a
  fractional K (copies + searcher outs); `probBoth` = 1 − P(no A) − P(no B) + P(neither).
- **Curve vs DON!!**: copies per cost and the first turn each cost is playable, going first / second.
  **Attack thresholds**: DON!! each body needs to hit a 5000 Leader, or to force 1k / 2k / 4k counter
  (needs 5000 + k).
- **Defense**: 2000 / 1000 counters, Counter Events, total counter, Blockers, Life; expected counter in
  hand by turn = total × cards seen ÷ deck size. **Triggers**: count, expected in Life = Life × triggers ÷ 50.
- **Consistency**: per searcher clause P(≥1 hit) = 1 − C(49−K, N)/C(49, N); the most-linked pieces'
  odds in the opening hand and by turn 3. **Combo assembly**: P(both ends of a chain seen) by turns 2–5,
  searchers adding copies × P(hit) ÷ their number of possible hits as extra outs.
- **Removal coverage**: copies that reach each opposing cost 0–10 per kind (K.O., bounce, bottom, to
  Life, trash, rest, freeze, power −, cost −), with play cost, DON!! cost, gate, rested-only, power cap.
- **Stat efficiency** ("vanilla test", inferred): a Character's power percentile among every Character
  with the same cost and counter (ties count half), with the bucket median.
- **Radar (0–100)**, raw value ÷ full marks (`RADAR_FULL`, set near the top of the 29 saved decks in Dec
  2026, so a typical deck sits mid-range): Early pressure (copies of cost ≤ 4 Characters, Rush ×2; 36),
  Defense (counter in thousands + 1.5 per Blocker; 80), Removal reach (per copy, best reach cost ≤ N ÷ 10,
  rest/freeze half; 18), Card advantage (draws + searches + trash-to-hand − hand trashed; 44), Consistency
  (Σ searcher copies × P(hit) + 4-of non-searchers ÷ 8; 15), Reach/finish (Rush, Double Attack, Banish,
  Unblockable, Life trashing; 14), Resilience ([On K.O.], play/add from trash, protection; 24).
- **Possible additions** (ghost nodes on the graph): legal cards in the Leader's colors allowed by its deck
  rules and the ban list, ranked by Σ deck-weighted links into the deck as a 4-of (anti subtracted) + 0.5 if
  it helps the weakest radar axis. Never ranked by price. (The separate "additions" and "cut candidates"
  lists were replaced by Swaps, §18.8.)
- **Legality**: 50 cards, 1 Leader, colors, 4 copies (unless "any number"), the Leader's deck rules,
  Standard (Blocks 2, 3, 4, 5, X; every printing's block plus unexpired official exceptions, as on the
  Utility Cards page), and the official ban list (§18.7).

### 18.4 Seed mode

Pick 1–3 cards. The page builds focus edges from the seeds to every legal compatible card, keeps the 24
strongest partners, sizes nodes by personalized PageRank from the seeds, and draws a backbone (every link
touching a seed + each card's 2 strongest; the side panel lists all). Leaders are ranked by Leader links
into the cluster − conditions they can't meet + their color share of the cluster. Exploration only.

### 18.5 Packages (`build_packages.py`, nightly, deterministic)

1. **Atoms**: Standard-legal cards (Leaders are scored, not clustered).
2. **Hooks**: a {Type}, `"type includes"` string or [name] counts only if some card's text refers to it.
   A shared hook weighs 1 / log₂(1 + cards with it).
3. **Affinity** = Σ edge weights (both directions, anti subtracts) + 0.6 × shared-hook weight, only for
   color-compatible pairs; each card keeps its 12 strongest pairs. Both parts are stored (`affinity`,
   pairs inside a family).
4. **Louvain** by hand, resolution γ = 12 (about 20-card packages; size isn't capped: 5–81). Families:
   a second run at γ = 4.
5. **Stability**: 8 more runs on shuffled node orders (fixed seeds); share of linked member pairs kept together.
6. **Overlap**: a card also fits a package when its affinity into it ≥ 0.6 × its home affinity.
   **Fringe**: personalized PageRank (local push) from the members; the 10 best outsiders.
7. **Scores**: cohesion (inside ÷ (inside + outside)), self-sufficiency (members fed by a non-named link
   from another member), depth (members with ≥ 2 inside neighbors ÷ 12), color fit, Leader support (best
   Leader: color fit + 4 × (Leader links − anti) ÷ size, ÷ 2), rotation risk (share legal only via Block 2),
   role coverage (of 6 roles), strength = cohesion × (½+½ self) × (½+½ depth) × (½+½ Leader).
8. **Names**: colors + the two most distinctive hooks + the most common link kind.
9. **Validation**: a known package is found when one package holds ≥ half its core. 6/6 on 2026-12-20
   (Sky Island and Thriller Bark are two packages on the owner's call: "all yellow is one mass Trigger
   package"). The Fish-Man rest-then-K.O. line is a *mechanic* that spans several green types, so Camie and
   Megalo land in neighboring packages.
10. **Ids** (`assign_ids()`): a package is named after its anchor card, the member with the most affinity
    inside it (`core[0]`), e.g. `OP17-080` for Elbaph, so `deck-lab.html#pk=OP17-080` survives new sets.
    A package that shares at least half its members (Jaccard ≥ 0.5) with one in the last file keeps that
    id even if its anchor changed (best matches first, one to one); a family is `F-` + its biggest
    package's id. In a test rebuild with the resolution nudged, 88–90 of 99 ids survived.
11. Refuses to write if the package count falls below 60% of the last file; rewrites only on change. ~10 s.

**Package Explorer** (the Packages view): the map (bubbles: area = cards, fill = colors, gold ring = a
known package, grouped by family), a package's layered flow (sources → payoffs: Eades cycle breaking,
longest-path layers squeezed to 5 columns, back-links dashed), the deck overlay (white rings = share of
the loaded deck's copies), the card view (home package, also fits, near, strongest partners with the
links / hooks split, links inside the package), and a sortable table of every package (the phone view).

### 18.6 The field and matchups (`deck-lab-meta.js`, `data/meta_stats.json`)

Added 2026-12-20, so Deck Lab can answer "against the Leaders I actually face".

- **Measured results** (`scripts/update_meta.py`, nightly): the Limitless TCG public API
  (`https://play.limitlesstcg.com/api`, docs at docs.limitlesstcg.com; tournament data needs no key; 50 calls
  per 5 minutes). One Piece events of the last 35 days with 16+ players, Standard: per Leader the decks, top
  8s, event wins, match record; per Leader pair the match results (mirrors, byes and unknown decks left
  out). Only totals per event are stored, never player names. Most events are online (sim) tournaments, so
  it's the online meta, not your locals. **Other meta sites** (oplaytcg.com, onepiece.gg, exburst.dev)
  disallow AI / research bots in their robots.txt: don't scrape them.
- **Shown with uncertainty**: a matchup is W–L with an 80% Wilson range; for rankings it's shrunk toward
  50% by 10 pseudo-games (`DM.shrunk`: (w + 5) ÷ (n + 10)).
- **The field** = saved decks (tracked lists) with weights: how often you face each. Defaults:
  `data/meta_field.json` ("Our locals": Spandam 35, Saint Gunko 35, three red Luffy lists 10 each) or
  "Online meta" (each saved deck's Leader share in `meta_stats.json`, 2%+). The page keeps one field **per
  "your deck"** in that browser's `localStorage` (`deckLab.field.v1`; drafts share the key `(draft)`), so each
  player weights their own: Ana's Karoo and Jacob's Franky face red aggro differently. Nothing is saved
  to the repo. A meta Leader with no saved list can't be a field opponent: paste one on the Utility Cards page.
- **Card-text matchup** (descriptive, not a prediction):
  - *Key cards* of a deck: its 8 Characters with the highest weight = copies ÷ 4 × (0.6 + min(2, positive
    links) + 0.4 finisher + 0.3 engine + 0.3 Blocker + 0.25 if cost ≥ 7).
  - *Answers*: for each of their key cards, P(you've seen a card that removes it by turn 4, going first:
    8 cards) = `atLeastOneFrac(50, Σ copies × fit, 8)`. Fit per removal effect: K.O. / bounce / bottom /
    trash 1, to Life 0.9, rest / freeze 0.45, power − 0.25, cost − 0.2; × 0.5 rested only, × 0.4 Trigger only,
    × 0.5 [On K.O.], × 0.8 [When Attacking], × 0.75 another condition, × 0.8 DON!! x2+; the source's cost
    × 1 (≤ 5), 0.6 (6–7), 0.35 (8+); × the target's protection ("cannot be removed / K.O.'d by effects /
    rested": 0.15, 0.5 if gated; "would be K.O.'d … instead": 0.6). Removal whose ability needs a Leader
    condition the deck's Leader doesn't meet (`DL.leaderOk`) counts 0; a power limit written as a
    condition ("if that Character has 5000 power or less, K.O. it") is read as one.
  - *Exposure*: the same, their removal against your key cards. **Edge** = answers − exposure (−1…1,
    antisymmetric). *Race* (pressure (Early pressure + Reach) ÷ 2 vs Defense, radar points + 10) is shown,
    not scored.
- **Honesty check (2026-12-20)**: against 53 measured Leader matchups with 15+ games, the card-text edge
  did not predict results (r ≈ −0.1, sign right 25 of 53), nor did any radar axis or a ridge fit
  (leave-one-out r < 0). The measured matchups do vary (sd ≈ 0.06–0.11 beyond binomial noise). So the
  page shows measured results first and calls the card-text part "what your cards can deal with".
- **Field score** = Σ weight × focus × edge ÷ Σ weight × focus, focus = 1 + 2 × max(0, 0.5 − shrunk measured
  win rate): matchups you lose in real games count more.

### 18.7 Ban list (`data/ban_list.json`)

`scripts/update_ban_list.py` reads the official "Cards with Active Restrictions" section
(`en.onepiece-cardgame.com/news/restriction.html`: an `<h4>` per category, one two-item `<ul>` per banned
pair) every night. On 2026-12-20 (effective 2026-11-27): 6 banned, 0 restricted, 5 banned pairs (OP07-115 +
EB04-058; OP11-040 + OP11-067; OP11-040 + OP08-069; EB05-001 + OP13-001; EB05-001 + OP01-002). Alt arts are
included, so ids are base card numbers. The page checks banned cards, restricted copies and banned pairs
(the Leader counts: most pairs are Leader + card), and leaves banned cards and pair partners out of
additions, swaps and drafts.

### 18.8 Swaps and the score J

- **J** = 1.0 × links + 1.0 × balance + 0.5 × field + 0.6 × curve fit + 0.6 × composition fit + 0.3 × stats:
  - *links*: well-connected share = Σ copies × (1 − e^(−links ÷ 1.64)) ÷ 50, ÷ 0.6 (the saved decks'
    median). A card's links here are Σ positive edges × copies A × copies B ÷ 16 (a product: the chance of
    drawing both; with the graph's √, spreading into 2-ofs always scored higher). The cap stops the
    drafter from building one dense knot (it did: synergy 4× any real deck).
  - *balance*: (mean radar + weakest axis) ÷ 200. *curve / composition fit*: 1 − ½ Σ |share − typical| over
    costs 0–1, 2 … 8+ (typical 0.298, 0.106, 0.088, 0.128, 0.15, 0.08, 0.047, 0.102) and over Characters with
    0 / 1000 / 2000 counter, Events, Stages (0.261, 0.373, 0.159, 0.168, 0.039), both the 29 saved decks'
    averages. *stats*: mean power percentile − 0.5. *field*: §18.6, at half weight because it's card text.
- **Swaps**: the 12 cards whose loss costs J least × the 40 cards (legal, colors, Leader rules, ban list,
  copies left) whose extra copy adds most; moves "−n X, +n Y" with n = min(2, …) and all copies; ranked by
  ΔJ, each added card once. A plan = the best move, then the best on the result (3 steps). "Try" applies
  moves to the page's copy only (Undo all, Copy list in OPTCGSim form); nothing is saved. The universe for
  links: the deck, the 150 candidates linking most into it and every candidate with removal (~0.6 s).
- **Honesty check**: replaying the 24 cuts in `data/deck_changes.json`, the cut ranking was at chance
  (mean percentile 0.50). Swaps are leads to test; the page says so.
- "own N, need M" next to an added card comes from `data/holdings.json`, information only (never ranks).

### 18.9 The drafter

The Draft view ranks legal Leaders by **measured** results against the draft field (Σ weight × shrunk win
rate; Leaders with < 50% of the field's weight covered by 10+ games are folded away as thin data) and lists
the online meta. **Draft** (any Leader, also from a package's Leader list) = `DM.draft()`: greedy (add the
card, 4 copies, that raises J most until 50) then local search (the best swap, copy counts included, up to
30 times). Deterministic. 3–7 s on desktop, run in 40 ms slices with progress. The result shows how it was
built (each card's reason), J against the saved lists with that Leader (higher by construction: it says
the draft fits the heuristics, not that it wins), Copy list. Not saved. The optimizer plan this starts is
in `ai_guidance/DECK_OPTIMIZATION_NOTES.md`.

### 18.10 Phones (`deck-lab-phone.js`)

At ≤ 700px (`matchMedia`, live) the desktop layout is hidden (`body.ph-on`) and an app-like one shows, in the
mobile site's style: a top bar (‹ back to `index.html`, deck picker), the status line, and six tabs:
- **Deck**: legality and ban list, radar, defense tiles, curve with first playable turns, searchers, combo
  odds; a draft's summary and build steps when one is shown.
- **Field**: measured vs the field, then a card per opponent: measured % with an 80% range band, a weight
  stepper (± 5), answers / theirs / edge, "Why" (both key-card lists with their answers).
- **Swaps**: computed only when this tab is open (a few seconds on a phone): J parts, the best swaps (Try),
  the plan, Undo all / Copy list.
- **Cards**: the deck as a picture grid; a card opens an ego graph (it in the middle, its 8 strongest
  partners around, line color = the strongest link's type, width = weight, dashed = works against), its
  links with quotes and its card text; tap a partner to move to it.
- **Packs**: what the deck draws on, card search → home package, a package as top-to-bottom steps
  (sources → payoffs, cards in your deck highlighted, tap for text), its Leaders with Draft.
- **Draft**: Leaders by measured results against the draft field, search, Draft (10–20 s on a phone).
The mobile site's home screen has a "Deck Lab" block (opens on top, on the loaded deck).
