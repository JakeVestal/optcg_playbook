# Mobile site: plan and decisions

Written 2026-11-30. **Built the same day**: see PROJECT_GUIDE.md §16 for how it works now. This file
keeps the plan, the decisions behind it, and what was left for later.

## Goal

On a phone, a focused, app-like experience instead of the desktop page squeezed into one column
(that squeezed layout is what §15 of PROJECT_GUIDE.md describes today). The Utility Cards home
screen asks what you want to do, then takes you to a focused screen for it:

1. **Collection**: check what we own, look up a card's market value, add a card just bought at a
   show, fix counts.
2. **Receiving**: acknowledge that cards arrived (In the mail → Arrived), mark cancelled lines.
3. **Deck**: load or start a deck, change it, see alt arts and prices, shopping list.

Plus the **Change Log** (save / undo) and links to the other pages (Playbooks, Rules, Rotation).
Importing TCGplayer orders stays desktop-only (see "Import on phones").

## Architecture (recommended)

- **One page with phone "screens", not separate HTML pages.** Everything the screens need already
  lives in `index.html`'s script and in memory: the loaded files and their shas, unsaved changes,
  the Change Log, undo, first-save-wins saving, the remembered password. Separate pages would lose
  unsaved changes and the password at every page change, or need all of that state stored
  somewhere. With one page, moving between screens keeps everything.
- **Routing:** the URL hash (`#/collection`, `#/receiving`, `#/deck`, `#/changes`, `#/` = home),
  so the phone's Back button works and a screen can be bookmarked. `body.mobile` plus
  `data-screen="..."` decides what's visible; the desktop layout is hidden on phones, not
  restyled.
- **Step 0, a refactor that makes this clean:** move the inline script into `app.js` (data,
  saving, Change Log, card rules; shared) and keep the desktop rendering in the page; the mobile
  screens get their own renderers (`mobile.js`). The CSP already allows scripts from `'self'`.
  `index.html` is ~3,500 lines, so this also makes both easier to work on. The page tests
  (Node harness) need their loader updated.
- **Switching:** a "Desktop site" link on the phone screens and a "Mobile site" link on desktop,
  remembered on that device (a harmless `localStorage` preference; never data or the password).

## Screens

- **Home:** what's loaded ("Deck: karoo" / "New deck"), three big buttons, a save bar when
  something is unsaved, links to Playbooks / Rules / Rotation.
- **Collection:** search at the top; big rows with picture, name, number, how many we own, market
  value; a sort menu; the total value. Tapping a card opens it: its pictures (art groups) with
  price and how many we own of each, − / + per version. "Add a card I just bought": search any
  card → pick the picture → +1.
- **Receiving:** In the mail grouped by order (date, estimated delivery), a big **Arrived** per
  line and **All arrived** per order, × for cancelled (asks first), and recently arrived lines with
  ↩ (back to In the mail).
- **Deck:** pick a deck (list with each deck's Leader picture and card count) or a new one; the
  deck with its Leader, counts, value breakdown and warnings; tap a card for the card sheet (− / +,
  move to Table / Set Aside, alt arts with prices); add cards by searching (filters cut down to
  search + the Leader's colors); Table and Set Aside as tabs; View Alt Art and the shopping list
  (Send to TCGplayer works on phones).
- **Changes:** the Change Log (three sections stacked), tap a line to undo, Save changes.

## Two people at once (sorting cards together)

Wish (2026-11-30): two phones sorting through cards at the same time, each checking the collection
and adding what's missing. Today's rule, first save wins per file, means the second person's
Collection changes are refused. Feasible fix, collection counts only:

- **Save changes as adjustments, not as the whole file.** "+1 OP13-069 (Manga)" instead of "the
  collection is now this". Count adjustments commute, so they can always be applied on top of
  whatever the other person saved: read the latest `collection.json`, apply my adjustments, write
  with its sha; if GitHub refuses (someone saved in between), read again and re-apply. Nobody's
  work is overwritten or lost.
- **Batch the taps:** collect adjustments for a few seconds (or until the user pauses), then save
  them in one commit, so a sorting session doesn't make hundreds of commits.
- **Show the other person's changes:** refresh the collection every so often (the Worker's
  `versions` call is cheap) so each phone sees what the other just added.
- Can be done in the page alone (the Worker's `read` + `commit` already support it). A Worker
  `adjust` action (apply the adjustments on the server, retry there) would be faster and is an
  optional later step that needs a Worker update.
- Decks and Receiving keep first save wins. Arrived / Removed could use the same idea later.

## What gets reused (no new logic needed)

`loadSharedFiles`, `applyOrg` / `loadNamedState`, the Card Organization rule (`addToDeck`,
`addToTable`, `setAsideCard`, `restoreCard`, `takeOut`), `ownedStep` / `adjustOwned` /
`openOwnPicker`, `markArrived` / `markOrderArrived` / `moveBackToMail` / `removePurchase`,
`orgChanges` / `collectionChanges` / `receivingChanges` and their undo, `saveAllChanges` with
`askSaveMode` / `askNewDeckName`, `askPasswordForEdits`, `changedOnGitHub` / `openShoppingList`,
`cardArts` / `groupedArts`, `priceOf`, `deckBreakdown`, `deckWarnings`. The new work is screens
and rendering. The Worker needs no change.

## Import on phones

Leave it out. The OPTCG import bookmark can technically run on a phone (a bookmark whose address
is the `javascript:` code, opened from the bookmarks menu while on TCGplayer's Order History
page), but setting that up on a phone is fiddly, TCGplayer's phone layout may differ from the
desktop page the bookmark reads, and the import preview is a wide table. Revisit only if it's
missed.

## Rough size

- Step 0 refactor (script into `app.js`, tests updated): medium, mostly mechanical.
- Shell, routing, home screen, Desktop / Mobile switch: small.
- Receiving screen: small. Collection screen: medium. Deck screen: the largest.
- Testing: the Node page tests for routing and screens, 390px screenshots through the iframe
  wrapper (§15), then a real phone.

About two sessions.

## Design decisions (answered 2026-11-30)

1. **How a phone gets it:** automatically on phones, with a small, out-of-the-way "Desktop site" link.
2. **Home:** the three tasks front and center; quieter links to the playbooks and Rules & Regulations.
3. **Collection:** shows only what we own, with the option to search every card and add one (e.g.
   bought at a show).
4. **Deck:** mostly viewing and tweaking a loaded deck.
5. **Saving:** a save bar at the bottom, unobtrusive and not distracting.
6. **Cards:** compact rows; tap one to expand it and see its pictures.
7. **Tablets:** the desktop site, with a link to the mobile site.
8. **Two people at once:** not on this run (it would mean committing every few seconds); one at a
   time, first save wins.

Also: we open the site as a **home-screen web app** on iPhone (Safari → Share → Add to Home Screen →
Open as Web App), so it has to work without an address bar, Back or reload button (§16).

## What changed from the plan

- **No step 0 refactor.** `mobile.js` is a second classic script that uses the main script's
  globals, so the inline script stayed in `index.html`. Moving it to `app.js` is still a good
  cleanup someday; it isn't needed for the mobile site.
- **Coming back to the app** (not in the plan): one cheap check when the app returns to the screen,
  because a home-screen app stays open for days without a reload button.

## Later, maybe

- **Two people sorting at once** (the adjustment-based saving below), if first save wins gets in the
  way in practice.
- **Import on phones** (see "Import on phones").
- Back button closing an open pop-up on Android.
