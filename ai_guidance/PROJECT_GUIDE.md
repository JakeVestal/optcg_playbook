# OPTCG Playbook — Guide for AI Assistants

Read this before changing anything in this repo.

## 1. What this project is

A static website (GitHub Pages: https://jakevestal.github.io/optcg_playbook/) for a competitive
**One Piece Card Game (OPTCG)** player. It has three jobs:

1. **Utility Cards tool (`index.html`)**: a searchable, filterable card database for finding and
   identifying cards while building **competitive 50-card tournament decks** (plus 1 Leader).
2. **Playbooks (`playbooks/{bonney,zoro,franky,brook,karoo}.html`)**: matchup guides. Each page is written **from
   the point of view of the Leader named in its title**. Each `<h2>` section names an **opponent**
   Leader/deck and gives advice *for the page's Leader* when facing that opponent.
   - Example: the "Rocks D. Xebec" section on `playbooks/franky.html` tells a **Franky player** how
     to play against a **Rocks opponent**. It is not general advice about Rocks, and it is not
     advice for the Rocks player.
3. **Rules page (`rules.html`)**: the official Bandai Comprehensive Rules, rendered from stored
   text, plus a log of rule changes.

There is no build step or framework. Every page is a single hand-written HTML file with inline
CSS and JS. The only live services the page calls are:
- our Cloudflare Worker `optcg-state` (Save/Load State and Save Collection, see §5);
- a community image proxy, `optcg-api.arjunbansal-ai.workers.dev/images/{id}`. If it fails, each
  image falls back to the official `en.onepiece-cardgame.com/images/cardlist/card/{id}.png`.
- TCGplayer's image CDN (shopping list only).

Everything else is a static file that the nightly job refreshes.

## 2. Repository map

| Path | Purpose |
|---|---|
| `index.html` | Utility Cards tool (the main page). Loads `data/cards.csv` at runtime. |
| `playbooks/{bonney,zoro,brook,franky,karoo}.html` | The five Leader playbooks, one page each. |
| `rotation.html` | Reference page: official rotation exceptions (cards from rotated-out blocks that are still legal), rendered from `data/block_exceptions.json`. |
| `status-banner.js` | Loaded by `index.html`, `rotation.html` and `rules.html`. It shows a red banner while `data/scraper-status.json` reports a broken or failing scraper. |
| `rules.html` | **Generated** by `scripts/update_cards.py`. Do not hand-edit it; edit the generator. |
| `data/tcgplayer.json` | TCGplayer products and market prices per card number, built nightly by `scripts/update_prices.py` from tcgcsv.com. |
| `scripts/update_prices.py` | Nightly price sync: tcgcsv.com category 68 (One Piece), all groups, products + prices. |
| `worker/optcg-state.js` (**git-ignored, local only**) | Source of the Cloudflare Worker behind Save/Load State and Save Collection. It is pasted into the Cloudflare dashboard by hand. It is kept on the owner's computer (back it up with `tools/`) and is no longer on GitHub; older versions remain in git history. |
| `data/cards.csv` | **Source of truth for all card data.** |
| `data/rules/comprehensive_rules.{pdf,txt}` | **Source of truth for the official rules.** |
| `data/rules/rule-changes-log.txt` | Append-only log of rule text changes (timestamp, old/new hash, URL). |
| `data/block_exceptions.json` | Official rotation exceptions, refreshed nightly from Bandai's "Overview of Cards Subject to Block Number Updates" page. |
| `data/market_value.csv` | Nightly total market value of the collection and of each saved deck (feeds the graph). |
| `scripts/market_value.py` | Nightly market value calculation. |
| `scripts/art_fingerprints.py` | Nightly art grouping of TCGplayer printings by image (keypoint matching), see §13. |
| `data/art_groups.json`, `data/art_pairs.json`, `data/art_fingerprints.json` | Art groups per card number, plus their caches (§13). |
| `data/card-changes-log.txt` | Append-only log of added/removed/changed cards per nightly run (created on first change). |
| `saved_states/default.json` | Default Utility Cards filter/deck state, auto-loaded on page open. |
| `saved_states/collection.json` | The shared household collection: owned cards per version, imported TCGplayer purchases, and imported order keys. It's the single source of truth, written only by "Save Collection". |
| `tools/` (**git-ignored, local only**) | `tcgplayer-import.js` (the "OPTCG import" bookmarklet) and `build_bookmarklet.py` (it copies the bookmark to the clipboard). These are never committed or served; see §9. |
| `saved_states/<name>.json` | Other saved states, written through the Worker (each save is a commit to `main`). |
| `scripts/scraper_status.py` | Shared health reporting for every scraper (`report()`, `ScraperBroken`). It writes `data/scraper-status.json` plus GitHub `::error` annotations and the run summary. |
| `data/scraper-status.json` | Health of each scraper (`ok` / `failed` / `broken`, since, last OK). It changes only when a status changes. |
| `scripts/update_cards.py` | Nightly updater: cards, then rules, then `rules.html`. |
| `.github/workflows/update-cards.yml` | Runs the updater daily at 06:00 UTC (and on manual dispatch), then commits. |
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
    ADD_DON, ADD_LIFE, STAGE, EVENT, LEADER.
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
  - **Main Card List**: `#main-card-list`, the card tiles under the search bar, in a 1450px-tall
    scrolling box (the search bar is outside it).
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
- **"Include legal cards in rotated-out blocks"** (a toggle under the Block row; saved in states;
  `default.json` turns it on; states without the key count as on):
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
    picture ("cheapest" when there are several); and a quiet "+N other printings" line, with the
    full list (names, sets, prices) on mouse-over.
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
  - `+Table` puts the card on the Table, the list of cards you're considering.
  - `+Own` records owned copies **per version**. A card with several TCGplayer products (alt arts,
    Manga and so on) opens the version picker in "own" mode, which shows a −/+ count per version and
    has no cap; Save records the difference. A card with a single version adds one copy directly.
- **Deck panel:** shows the main-deck count out of 50; the Leader is listed first and isn't
  counted. Clicking an entry removes one copy. "Copy OPTCGSim" copies `NxID` lines, Leader first.
- **Tournament rules are warnings only and never block anything:**
  - exactly 1 Leader;
  - exactly 50 main-deck cards;
  - no more than 4 copies per card number, counting alt arts together;
  - every card shares at least one color with the Leader.
- **Table panel:** cards you're considering, `[{id, qty: 1, pid?}]`. Entries with a `pid` are alt-art
  upgrades and show "(upgrade)". Each entry has +Deck (plain entries only) and remove.
- **Collection panel:** the **one shared household collection**, tracked per card **and version**
  (the version is the TCGplayer product id, `pid`).
  - **Storage:** `saved_states/collection.json`, version 2:
    - `owned: [{id, pid?, qty}]`: manual changes from +Own and −. A missing pid means "version not
      specified". qty can be negative, e.g. a purchased card that was traded away.
    - `purchases: [{key, order, date, est, id, pid, qty, price, arrived, removed, changedAt}]`:
      imported TCGplayer order lines with the **real price paid**. `changedAt` is when `arrived`
      last changed.
    - `orders: [orderKey]`: imported orders, each a one-way hash of the order number.
    - `version`, `updatedAt`.
  - **Derived values:**
    - cards in the house = arrived purchases + manual changes (never below 0);
    - **In the mail** = purchases that are neither arrived nor removed.
  - **Single source of truth:** the collection is **not** part of any saved state, and Save/Load
    State never read or write it. The state name `collection` is reserved.
  - **Loading:** it loads at page load from the site copy, before the default state. "Reload"
    fetches it again.
  - **Saving:** "Save Collection" (password) first reads the latest copy straight from GitHub
    through the Worker, then merges:
    - `owned`: per card + version, mine + theirs − the copy this page loaded;
    - `purchases`: union by key. For the same line, the later `changedAt` decides `arrived`
      (untimed lines: arrived wins); `removed` is final;
    - `orders`: union.

    A file that comes back without `version: 2`, after a version-2 file was loaded, was written by
    an outdated tab, so its `owned` list is ignored. With no local changes, Save just adopts the
    latest copy.
  - **Unsaved changes:** the panel shows "Unsaved changes", and leaving the page asks for
    confirmation.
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
    card counts as 4 wanted, or 1 for a Leader. `P-` promo cards are left out of Mass Entry.
  - **The text block:** it starts in name format (`4 Franky [OP18] 034`). After alt arts are
    chosen it switches to TCGplayer product codes (`{qty}-{productId}`, e.g. `1-712892`).
  - **"Select alt arts":** a step-by-step picker, one card at a time, covering only cards that
    have more than one TCGplayer product. Each version shows its image, set and market price, with
    a −/+ counter capped at the needed total. Copies left unchosen go to the standard version, which
    is a version whose name doesn't flag it as special art, cheapest first. Closing the picker
    discards the choices; only "Done" changes the list. If no card on the list has alt arts, the
    page says so.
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
- **Save/Load State:** password-protected, through the Worker
  `optcg-state.46jwnf9v56.workers.dev`. Every call is a POST with
  `{action: save|load|exists|list, password, name?, state?}` (see `worker/optcg-state.js`).
  **Load State** asks for the password, then shows a picker of the saved states (`list` returns the
  names of the files in `saved_states/`, without `collection`). With an older Worker that has no
  `list` action, it falls back to typing the name. State holds: setAside, deck, table, blocks, colors, cats, tags,
  cost/power/counter filters, hideIn, sortKey, search. Saved states are files at `saved_states/<name>.json` in the public repo. An `owned` key in older
  state files is ignored. The archetype selection
  is deliberately not restored.
- **Password memory** (`getPassword()`): the Worker password is asked for once per tab and kept
  **only in page memory**. Never put it in localStorage, sessionStorage or cookies: that storage is
  shared by every `*.github.io` page of the account. It's forgotten when:
  - the tab is reloaded or closed;
  - 30 minutes pass without a save or load (`PASSWORD_IDLE_MS`);
  - the Worker answers 401;
  - the user clicks **🔒 Lock**, which shows next to Save State and Save Collection while a
    password is remembered.
- **Loaded-state chip:** after a successful Load or Save State with any name except `default`, the
  Deck and Table headers show "State: <name>" (`currentStateName`, the sanitized name the Worker
  stores). Loading or saving `default` clears it. A failed load keeps the current name.
- **Default state:** on load, the page fetches `saved_states/default.json` from
  the same origin and applies it before the first render. It's special: it's how the page opens for
  everyone, so it's never suggested as a save name, and every save to it asks first through
  `confirmChangeDefault()`, which explains what it does. `isDefaultName()` matches it the way the
  Worker sanitizes names, so "Default" or " default " count too and are saved as `default`. (Added
  after the default was saved over by accident on 2026-11-29; that deck is now
  `Green-Purple_Robin`.)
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

## 6. Playbook pages: content rules

- Structure: an `<h1>` with the Leader's color, name and card id (e.g. "Green Jewelry Bonney
  Playbook (OP07-019)"), then a `.general` box ("Your
  plan"), then one `.matchup` block per opponent. Each block has an `<h2>` naming the opponent, a
  `.card-row` of the opponent's key cards (proxy images with labels), and these fields: Win
  condition, Effect KO, Key turn, Disrupt, Your plan, Priority targets, and Nasty tricks, plus
  optional `.swing` and `.note` boxes.
- **All advice must be from the perspective of the page's Leader**, and must use that Leader's real
  card text and engine. Example: Franky's +3000 counter on Stages in hand.
- Card ids, names and effects mentioned in a playbook must match `data/cards.csv`. Check them
  against the CSV and do not rely on memory, because OPTCG cards change often.
- Rules claims must agree with `data/rules/comprehensive_rules.txt`.
- Keep the nav bar consistent on every page: Utility Cards, all the other playbooks, Rotation and Rules. Each page leaves out its own link. When you add
  a playbook, update the nav in **every** page **and** in the `rules.html` template inside
  `update_cards.py`.

## 7. Nightly pipeline: invariants

1. Runs daily at 06:00 UTC on GitHub Actions (Python 3.12 + poppler), with a 30-minute job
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

## 8. Working conventions

- Plain HTML, CSS and vanilla JS only, with no dependencies. Keep each page self-contained.
- The site is dark-themed. Reuse each page's existing CSS variables.
- Pages are served from GitHub Pages, so use relative paths (`../` from inside `playbooks/`).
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
   - it writes only `saved_states/<sanitized-name>.json`;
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
  - left column: **Set Aside**, then **Table**;
  - middle: search, **Main Card List** (750px scroll), **Collection box** (full width; its table
    scrolls at 500px), then the **Market value** graph;
  - right column: **Deck**, then **In the mail**.
- **Deck box buttons:** a compact group above the deck list (Save State, Load State, Lock, Copy
  OPTCGSim, View Alt Art, Shopping list: Deck).
  - "Shopping list: Deck" appears only when the deck has cards that aren't owned or in the mail.
  - "Shopping list: Deck + Table" lives in the Table box and appears only when the Table adds
    something to buy (`updateShopButtons()`).
- **Import help / paste:** a small link in the Collection box. Normal imports open the popup by
  themselves through the bookmark's `#tcgimport`.
- **Market value** (`priceOf()`, `stdPrice()`): a recorded version is priced at its own TCGplayer
  market price; a card without a version at the standard version (`defaultVersion()`). The
  Collection box shows the collection's total; the Deck box shows the deck's (standard versions).
- **The Deck box also breaks that value down** (`deckBreakdown()`, all at standard-version prices,
  so the three add up to the total):
  - **Owned (from collection):** allocated copies.
  - **In the mail:** this deck's cards on their way, capped at what the deck still needs.
  - **Still to buy ≈** value − owned − in the mail: roughly what the shopping list would cost.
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
  - Series: `Collection`, plus one per saved state with a deck (not `default` or `collection`),
    using the same pricing as the page.
  - Re-running on the same day replaces that day's rows. History is kept forever.
  - A new saved state simply starts a new series.
- **The graph:** Plotly's **basic** bundle, pinned (`plotly.js-basic-dist-min@2.35.2`) with an SRI
  hash. It's loaded on demand from cdn.jsdelivr.net, which is allowed in the CSP `script-src`.
  The view starts at the last 3 months; drag or zoom for older data.

## 12. Deck allocations (cards used from the collection)

- **Deck entries** are `{id, qty, alloc?}`. `alloc` is `{ "<pid>" | "none": n }`: the copies that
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
- **Persistence:**
  - **The state file:** a saved state stores its deck with `alloc`.
  - **The collection file:** Save State also records the deck's allocations in
    `collection.json` → `allocations: { stateName: { "num|pid": n } }` (`recordAllocations()`, which
    saves the collection quietly with the same password).
  - **Columns:** the Collection table shows one column per saved deck with allocations, plus the
    current deck while it has unsaved allocations (labeled `name*`).
- **Merge:** per deck, this page's change wins if it changed that deck's allocation; otherwise the
  other copy's. A collection file saved by an older page (no `allocations` key) keeps the existing
  allocations.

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

## 14. Changes box and "Save changes"

- **The Changes box** (`#changes-box`) is a full-width box above the three columns. It lists
  everything unsaved, as a **diff against the last load or save** rather than a running history,
  so an undone edit disappears from it.
  - **Only visible when it matters:** hidden (class `off`, also set in the HTML so it never flashes
    on load) while nothing has changed. After a successful save (`flashSaved()`, called by Save
    changes, Save State and Save Collection) it shows "✓ Everything is saved" for
    `SAVED_FLASH_MS` (6 s), then hides again. On phones the Changes tab hides with it.
  - **Collection** (vs `collectionBase`): owned +/− per card and version; "Arrived" / "Back to In
    the mail" / "Removed"; unsaved TCGplayer imports; deck allocation updates.
  - **State "name"** (vs `stateBase`): Deck +/− per card and copies taken from the collection;
    Table and Set Aside additions and removals; which filters changed.
  - **Not counted as changes:** search text and sort order.
- **When `stateBase` is set** (`markStateSaved()`): after the default state is applied at page
  load, after Load State, and after Save State.
- **`renderChanges()`** runs through `scheduleChanges()`, which is called by `render()`,
  `collectionChanged()` and each panel's render function.
- **"Save changes"** (`saveAllChanges()`, one remembered password):
  1. If the state changed, save it under `currentStateName`. If that's `default`,
     `confirmChangeDefault()` asks first: OK changes the default; Cancel asks for a new name
     (`askSaveName()`) and saves there instead, and cancelling that saves nothing.
  2. Record its deck allocations (`recordAllocations`), which also saves the collection.
  3. Save the collection if it's still dirty.
- **Leaving the page** warns when the collection or the state has unsaved changes.
- **Individual save buttons:** "Save State" (Deck box) and "Save Collection" (Collection box) only
  appear while their part has unsaved changes. Save State's name prompt (`askSaveName()`)
  suggests the loaded state's name, or nothing when that's `default`.
- **State names:** letters, numbers, `_` and `-` only. The Worker turns anything else (spaces
  too) into `_`.

## 15. Phones and touch screens

Everything below lives in CSS media queries plus a few small helpers (`mq()`, `touchUI()`), so wider
screens with a mouse keep the desktop layout unchanged.

- **Phones** (`max-width: 700px`):
  - **Filters** (block, card type, card functions, fine tuning, Archetypes) are folded behind a
    "Filters ▾" button (`toggleFilters()`, `body.filters-open`).
  - **One column:** search, card list, Collection and the graph first, then Set Aside / Table, then
    Deck / In the mail.
  - **No boxes scroll inside the page.** Panels grow with the page. The card list renders in pages
    of 40 (`PHONE_PAGE`, "Show 40 more"); a new search, filter or sort starts again from the first
    page, while adding to the deck keeps your place.
  - **Bottom tab bar** (`#phone-nav`, `phoneGo()`): Cards · Collection · Table · Deck · Changes. The
    tab for the section on screen is highlighted. Changes only shows while something is unsaved,
    with the count. A floating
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

