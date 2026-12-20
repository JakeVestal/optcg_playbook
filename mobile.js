// ---------- Mobile site (phones). See ai_guidance/PROJECT_GUIDE.md §16 and MOBILE_PLAN.md.
// A home screen with the tasks (Collection, Enter a trade, Receiving, Deck, Market value), a focused screen for each, and
// Changes. Everything runs on index.html's main script, loaded before this file: the same data, the
// Change Log and its undo, the first-change password and Save changes. Only the screens are new here.
// On when <html> has the class m-on: set in index.html's <head> for phones (the screen's short side
// is under 600px), or by the "Mobile site" / "Desktop site" links, remembered on that device.
// Screens are routed by the URL hash, so the phone's Back button works:
//   #/  home    #/collection    #/receiving    #/deck    #/market    #/changes
// Rows are compact; tapping one opens it (pictures, prices, actions). Pop-ups (version picker,
// shopping list, alt arts, Load Deck...) are the desktop ones, which fill the screen on phones.
// Made to work as a home-screen web app (Safari: Share > Add to Home Screen > Open as Web App), which
// has no address bar, Back or reload button: ‹ goes back, other pages (Market, Rules, Rotation) open on top
// in their own window so the app keeps its place and unsaved changes, and coming back to the app
// checks GitHub for anything saved elsewhere ("Coming back to the app" below).
// Styles: mobile.css. Every card id / purchase key put inside onclick="..." is validated by the main
// script (VALID_ID, cleanPurchases) and escaped, like on the desktop site.

const M_TITLES = { '': 'OPTCG Utility Cards', collection: 'Collection', receiving: 'Receiving', deck: 'Deck', market: 'Market value', changes: 'Changes' };
let mReady = false, mScreen = null, mDepth = 0;
let mOpen = new Set();          // rows opened by a tap: 'c:OP01-016' (collection), 'd:<id>' (deck), 'r:<purchase key>'...
let mCollMode = 'ours';         // Collection: 'ours' = the cards we own | 'all' = search every card (to add one)
let mCollSort = 'num';
let mMailView = 'orders';      // Receiving: 'orders' = by order (with Arrived) | 'cards' = still coming, added up by card
let mDeckTab = 'deck';          // Deck screen: 'deck' | 'table' | 'setAside'
let mDeckPicker = false;        // Deck screen: choosing another deck
let mDecks = null, mDecksLoading = false;   // the saved decks for the picker (null = not loaded yet)
const mEl = id => document.getElementById(id);

// "Desktop site" / "Mobile site": switch without reloading (unsaved changes and the password stay).
function switchSite(v) {
  try { localStorage.setItem('optcg-view', v); } catch (e) { /* storage blocked: just this time */ }
  document.documentElement.classList.toggle('m-on', v === 'mobile');
  if (v === 'mobile') mStart();
  else {
    if (location.hash.startsWith('#/')) history.replaceState(null, '', location.pathname + location.search);
    mParkValuePanel();
    render(); refreshTypesList();
    if (valuePlotPending) { valuePlotPending = false; renderValuePlot(); } else drawValuePlot();
  }
  if (window.scrollTo) window.scrollTo(0, 0);
}

function mStart() {
  if (!mReady) {
    mReady = true;
    const app = document.createElement('div');
    app.id = 'm-app';
    app.innerHTML = '<header class="m-top" id="m-top"></header>' +
      '<main class="m-main"><div id="m-head"></div><div id="m-body"><p class="m-note">Loading…</p></div></main>' +
      '<div class="m-savebar" id="m-savebar" hidden></div>';
    document.body.appendChild(app);
    window.addEventListener('hashchange', mRoute);
  }
  mScreen = null;
  mRoute();
}

// ---------- Routing
function mRouteKey() {
  const h = location.hash || '';
  const k = h.startsWith('#/') ? h.slice(2).split(/[/?]/)[0] : '';
  return Object.prototype.hasOwnProperty.call(M_TITLES, k) ? k : '';
}
function mRoute() {
  if (!mReady || !mobileSite()) return;
  const key = mRouteKey();
  if (key !== mScreen) {
    mScreen = key;
    if (!key) mDepth = 0;
    mOpen = new Set();
    mDeckPicker = false;
    mParkValuePanel();   // before mHead() empties #m-head
    mEl('m-top').innerHTML = key
      ? `<button class="m-back" onclick="mBack()" aria-label="Back">‹</button><h2>${M_TITLES[key]}</h2>`
      : `<h1>${M_TITLES['']}</h1>`;
    mHead();
    if (window.scrollTo) window.scrollTo(0, 0);
    if (key === 'deck' && mNoDeck()) { mDecks = null; mLoadDecks(); }
  }
  mobileRender();
}
function mGo(key) {
  if (key === mScreen) return;
  mDepth++;
  location.hash = '#/' + key;
}
// ‹ goes back where you came from (like the phone's Back button), or home when the page was opened
// straight on a screen.
function mBack() { if (mDepth > 0) history.back(); else location.replace('#/'); }

// Controls that stay put while the list under them re-renders (so typing isn't interrupted).
function mHead() {
  const h = mEl('m-head');
  if (mScreen === 'market') { mShowValuePanel(h); return; }
  if (mScreen === 'receiving') {
    h.innerHTML = `<div class="m-seg" id="m-mail-seg" role="tablist">` +
        `<button data-v="orders" onclick="mSetMailView('orders')">By order</button>` +
        `<button data-v="cards" onclick="mSetMailView('cards')">By card</button></div>` +
      `<input id="m-mail-search" class="m-input" type="search" autocomplete="off" autocapitalize="off" spellcheck="false" oninput="mobileRender()"` +
      ` placeholder="Search: name, number, set, date" aria-label="Search the cards in the mail">`;
    mSetMailView(mMailView, true);
    return;
  }
  if (mScreen !== 'collection') { h.innerHTML = ''; return; }
  h.innerHTML = `<div class="m-seg" id="m-coll-seg" role="tablist">` +
      `<button data-v="ours" onclick="mSetCollMode('ours')">Our cards</button>` +
      `<button data-v="all" onclick="mSetCollMode('all')">Add a card</button></div>` +
    `<input id="m-search" class="m-input" type="search" autocomplete="off" autocapitalize="off" spellcheck="false" oninput="mobileRender()" aria-label="Search">` +
    `<select id="m-sort" class="m-input" aria-label="Sort" onchange="mCollSort = this.value; mobileRender()">` +
      `<option value="num">Sort: card number</option><option value="name">Sort: name</option>` +
      `<option value="value">Sort: value, highest first</option><option value="qty">Sort: how many</option>` +
      `<option value="color">Sort: color</option></select>`;
  mCollHead();
}
function mCollHead() {
  document.querySelectorAll('#m-coll-seg button').forEach(b => b.classList.toggle('on', b.dataset.v === mCollMode));
  mEl('m-search').placeholder = mCollMode === 'all' ? 'Any card: name or number' : 'Search our cards: name, number, color';
  mEl('m-sort').style.display = mCollMode === 'all' ? 'none' : '';
  mEl('m-sort').value = mCollSort;
}
function mSetMailView(v, quiet) {
  mMailView = v;
  document.querySelectorAll('#m-mail-seg button').forEach(b => b.classList.toggle('on', b.dataset.v === v));
  if (!quiet) { mOpen = new Set(); mobileRender(); }
}
function mSetCollMode(m) {
  mCollMode = m;
  mOpen = new Set();
  mCollHead();
  mobileRender();
  if (m === 'all') mEl('m-search').focus();
}

// ---------- Rendering: the current screen, after every change (called at the end of the main
// script's renderChanges(), which runs after every change).
function mobileRender() {
  if (!mReady || !mobileSite() || mScreen === null || !pageReady) return;
  // the "saved elsewhere" note only matters while something is unsaved; after that, catch up
  if (mStale.length && !savingAll && !mUnsaved()) { mStale = []; mCheckForUpdates(); }
  const html = mScreen === 'collection' ? mCollectionHTML() : mScreen === 'receiving' ? mReceivingHTML()
    : mScreen === 'deck' ? mDeckHTML() : mScreen === 'changes' ? mChangesHTML() : mScreen === 'market' ? (mMarketKick(), mStatusHTML()) : mHomeHTML();
  mEl('m-body').innerHTML = html;
  mSaveBar();
}
// ---------- Market value: the desktop's Market value box itself (deck movers with the % / $ switch, the
// graph, card movers, data table) moves into #m-head while this screen is open, so both sites share one
// set of code; mobile.css lays it out for the phone (card tiles in sideways swipe strips). It goes back
// under the desktop columns when the screen closes. The graph (and Plotly) load the first time it opens.
function mShowValuePanel(h) {
  const p = mEl('value-panel');
  if (!p) { h.innerHTML = ''; return; }
  h.innerHTML = '';
  p.classList.remove('collapsed');
  h.appendChild(p);
  if (!mMarketKick() && marketData) { renderMarketBox(); drawValuePlot(); }   // re-laid out for the phone's width
}
// the first time the screen opens (once the saved files are in: they say which decks exist)
function mMarketKick() {
  if (!pageReady || !valuePlotPending) return false;
  valuePlotPending = false;
  renderValuePlot();
  return true;
}
function mParkValuePanel() {
  const p = mEl('value-panel'), cols = document.querySelector('body > .sidebar');
  if (p && cols && p.parentNode !== document.body) cols.after(p);
}
// the home block's line: the Collection's value and its change since the day before
function mMarketStat() {
  if (!marketData) { if (pageReady && !marketLoading) loadMarketData().then(() => mobileRender()); return 'Loading…'; }
  const c = marketData.decks.find(r => r.n === 'Collection');
  if (!c || c.now == null) return 'Deck movers, the value graph, card movers';
  return `Collection ${money(c.now)}` + (c.dayAbs != null && Math.abs(c.dayAbs) >= 0.005
    ? ` · <span class="${c.dayAbs > 0 ? 'up' : 'down'}">${c.dayAbs > 0 ? '▲' : '▼'} ${esc(moneySigned(c.dayAbs))}</span> since ${esc(shortDay(marketData.deckDays.prev))}` : '');
}
function mToggle(key) {
  if (mOpen.has(key)) mOpen.delete(key); else mOpen.add(key);
  mobileRender();
}

// One compact row. Tapping its text opens it (detail() = the HTML shown under it); `after` = buttons
// at the end of the row (e.g. Arrived). title is plain text; sub and right are HTML.
function mRow(key, { qty = '', title, sub = '', right = '', after = '', cls = '' }, detail) {
  const open = mOpen.has(key);
  return `<div class="m-item${open ? ' open' : ''}${cls ? ' ' + cls : ''}"><div class="m-row">` +
    `<button class="m-tap" onclick="mToggle('${esc(key)}')" aria-expanded="${open}">` +
    `<span class="m-qty">${qty}</span>` +
    `<span class="m-txt"><span class="m-name">${esc(title)}</span>${sub ? `<span class="m-sub">${sub}</span>` : ''}</span>` +
    (right ? `<span class="m-right">${right}</span>` : '') + `</button>${after}</div>` +
    (open ? `<div class="m-detail">${detail()}</div>` : '') + `</div>`;
}
const mCard = num => cardById(mainIdByBase[num]) || cardById(num) || ((window.cardVariants || {})[num] || [])[0] || null;
const mColors = c => (c && c.colors || '').split('|').filter(Boolean).join('/');
const mCat = c => (c && c.category ? c.category.charAt(0) + c.category.slice(1).toLowerCase() : '');
const mPlural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
// A card picture; tapping it shows it big. pid = a TCGplayer version (its own picture), otherwise
// the card's standard picture.
function mPic(num, pid, cls = 'm-pic') {
  if (pid) return `<img class="${cls}" src="${tcgImg(pid)}" alt="" loading="lazy" onclick="openModal('${tcgImg(pid, true)}')">`;
  const id = mainIdByBase[num] || num;
  return `<img class="${cls}" src="${proxyImg(id)}" alt="" loading="lazy" onerror="this.onerror=null;this.src='${officialImg(id)}'" onclick="openModal(this.src)">`;
}
function mStatusHTML() {
  if (mStale.length) return `<div class="m-warn">Saved elsewhere since you loaded it: ${esc(mStale.join(', '))}. ` +
    `If you save now, your changes to ${mStale.length > 1 ? 'those' : 'it'} will be refused (the first save wins) and listed. ` +
    `<button onclick="mLoadLatest()">Discard my changes and load the latest</button></div>`;
  if (collectionLoadError) return `<div class="m-warn">Couldn't load the shared collection (${esc(collectionLoadError)}). Saving is paused until it loads. ` +
    `<button onclick="reloadCollection()">Reload</button></div>`;
  return serviceDown ? `<div class="m-note">Couldn't reach the save service, so this is the site's copy (it can be a minute behind a save).</div>` : '';
}
const mMainCount = () => deck.filter(d => !isLeader(cardById(d.id))).reduce((s, d) => s + d.qty, 0);
const mNoDeck = () => isDefaultName(currentStateName) && !deck.length && !table.length && !setAside.size;

// ---------- Home: the four blocks (Collection, Receiving, Deck, Market value), then quieter links
function mHomeHTML() {
  const copies = Object.values(ownedMap()).reduce((s, q) => s + q, 0);
  const cv = tcgData ? collectionValue() : null;
  const mailN = inTheMail().reduce((s, p) => s + p.qty, 0), missN = missingLines().reduce((s, p) => s + p.qty, 0);
  const fresh = isDefaultName(currentStateName), nTrades = activeTrades().length;
  const task = (key, title, sub, stat) => `<button class="m-task" onclick="mGo('${key}')">` +
    `<span class="m-task-text"><span class="m-task-title">${title}</span><span class="m-task-sub">${sub}</span>` +
    `<span class="m-task-stat">${stat}</span></span><span class="m-chev" aria-hidden="true">›</span></button>`;
  return mStatusHTML() + `<div class="m-tasks">` +
    task('collection', 'Collection', 'Check what we own, add a card', `${mPlural(copies, 'card')}${cv ? ' · ' + money(cv.total) : ''}`) +
    mTradeTask() +
    task('receiving', 'Receiving', 'Mark cards that arrived', (mailN ? `${mailN} in the mail` : 'Nothing in the mail') +
      (missN ? ` · <span class="m-miss">${missN} missing</span>` : '')) +
    task('deck', 'Deck', 'View and tweak a deck', mNoDeck() ? 'Pick a deck'
      : `${fresh ? 'New deck' : esc(currentStateName)} · ${mMainCount()}/50`) +
    task('market', 'Market value', 'Gainers, losers and the value graph', mMarketStat()) + mDeckLabTask() + `</div>` +
    `<div class="m-links">` +
    `<div><a href="#" onclick="openTrades(); return false;">Past trades${nTrades ? ` (${nTrades})` : ''}</a></div>` +
    `<div><a href="market.html" target="_blank" rel="noopener">Market</a> · <a href="rules.html" target="_blank" rel="noopener">Rules &amp; Regulations</a> · <a href="rotation.html" target="_blank" rel="noopener">Rotation</a></div></div>` +
    `<div class="m-foot"><a href="#" onclick="mLoadLatest(); return false;" title="Load the latest from GitHub">Refresh</a> · ` +
    `<a href="#" onclick="switchSite('desktop'); return false;">Desktop site</a></div>`;
}

// Deck Lab (deck-lab.html, §18): its own page with a phone layout; opens on top like Market, on the loaded deck
function mDeckLabTask() {
  const name = !isDefaultName(currentStateName) && /^[A-Za-z0-9_-]{1,64}$/.test(currentStateName) ? currentStateName : '';
  return `<a class="m-task" href="deck-lab.html${name ? '#deck=' + encodeURIComponent(name) : ''}" target="_blank" rel="noopener">` +
    `<span class="m-task-text"><span class="m-task-title">Deck Lab</span><span class="m-task-sub">Matchups, swaps and drafts</span>` +
    `<span class="m-task-stat">${name ? esc(name) + ' vs your field' : 'Pick a deck there'}</span></span><span class="m-chev" aria-hidden="true">›</span></a>`;
}

// "Enter a trade" opens the trade pop-up (index.html: Outflow / Inflow side by side, cash, Accept), the
// same one as the desktop's; it fills the screen, upright or sideways.
function mTradeTask() {
  const n = activeTrades().length, open = tradeCopies(tradeDraft.out) + tradeCopies(tradeDraft.in);
  const stat = open ? `${mPlural(open, 'card')} entered, not accepted yet` : n ? `${mPlural(n, 'trade')} recorded` : 'Cards out, cards in, cash';
  return `<button class="m-task" onclick="openTrade()"><span class="m-task-text"><span class="m-task-title">Enter a trade</span>` +
    `<span class="m-task-sub">Swap cards at a show: works out the cash</span><span class="m-task-stat">${stat}</span></span>` +
    `<span class="m-chev" aria-hidden="true">›</span></button>`;
}

// ---------- Collection: our cards (one row per card number), or every card, to add one
function mCollectionHTML() {
  const q = (mEl('m-search').value || '').trim().toLowerCase();
  return mStatusHTML() + (mCollMode === 'all' ? mAllCardsHTML(q) : mOurCardsHTML(q));
}
function mOurCardsHTML(q) {
  const groups = new Map();
  Object.entries(ownedMap()).forEach(([k, qty]) => {
    const { id, pid } = splitKey(k), num = baseId(id);
    const g = groups.get(num) || { num, qty: 0, value: 0, priced: 0, vers: new Set() };
    g.qty += qty;
    g.vers.add(pid || 'none');
    const p = tcgData ? priceOf(num, pid) : null;
    if (p != null) { g.value += p * qty; g.priced += qty; }
    groups.set(num, g);
  });
  const all = [...groups.values()].map(g => { const c = mCard(g.num); return { ...g, card: c, name: c ? c.name : g.num, colors: mColors(c) }; });
  const copies = all.reduce((s, r) => s + r.qty, 0), cv = tcgData ? collectionValue() : null;
  const rows = q ? all.filter(r => `${r.num} ${r.name} ${r.colors}`.toLowerCase().includes(q)) : all;
  const colorRank = r => { const cs = r.colors.split('/').filter(Boolean);
    return cs.length ? Math.min(...cs.map(c => { const i = COLOR_ORDER.indexOf(c); return i < 0 ? 99 : i; })) + (cs.length > 1 ? 0.5 : 0) : 100; };
  rows.sort({
    num: (a, b) => a.num.localeCompare(b.num),
    name: (a, b) => a.name.localeCompare(b.name) || a.num.localeCompare(b.num),
    value: (a, b) => b.value - a.value || a.num.localeCompare(b.num),
    qty: (a, b) => b.qty - a.qty || a.num.localeCompare(b.num),
    color: (a, b) => colorRank(a) - colorRank(b) || a.colors.localeCompare(b.colors) || a.num.localeCompare(b.num),
  }[mCollSort] || ((a, b) => a.num.localeCompare(b.num)));
  const sum = `<div class="m-sum">${mPlural(copies, 'card')} · ${all.length} different${cv ? ` · ${money(cv.total)}` : ''}` +
    (q ? ` <span class="meta">· ${rows.length} match${rows.length === 1 ? '' : 'es'}</span>` : '') + `</div>`;
  const list = rows.map(r => mRow('c:' + r.num, {
    qty: `${r.qty}×`, title: r.name,
    sub: `${esc(r.num)} · ${esc(r.colors || '—')}${r.vers.size > 1 ? ` · ${r.vers.size} versions` : r.vers.has('none') ? ' · version not set' : ''}`,
    right: r.priced ? money(r.value) : tcgData ? '—' : '' }, () => mCardDetail(r.num))).join('');
  const none = !all.length ? '<p class="m-note">The collection is empty. Add a card with "Add a card" above.</p>'
    : !rows.length ? '<p class="m-note">None of our cards match.</p>' : '';
  const searchAll = q ? `<button class="m-wide" onclick="mSetCollMode('all')">Not here? Look for "${esc(q)}" in every card</button>` : '';
  return sum + `<div class="m-list">${list}</div>` + none + searchAll;
}
function mAllCardsHTML(q) {
  if (q.length < 2) return '<p class="m-note">Type a card\'s name or number to find any card, then tap it to add it to the collection (for example, a card you just bought at a show).</p>';
  const counts = byCard(ownedMap());
  const hits = allCards.filter(c => `${c.id} ${c.name}`.toLowerCase().includes(q))
    .sort((a, b) => (b.id.toLowerCase().startsWith(q) - a.id.toLowerCase().startsWith(q)) || a.id.localeCompare(b.id));
  const LIMIT = 50;
  return `<div class="m-sum">${mPlural(hits.length, 'card')} found${hits.length > LIMIT ? ` <span class="meta">· showing ${LIMIT}: keep typing to narrow it down</span>` : ''}</div>` +
    `<div class="m-list">` + hits.slice(0, LIMIT).map(c => {
      const num = baseId(c.id), n = counts[num] || 0;
      return mRow('a:' + num, { qty: n ? `${n}×` : '', title: c.name, cls: n ? 'owned' : '',
        sub: `${esc(num)} · ${esc(mColors(c) || '—')} · ${esc(mCat(c))}${n ? ' · <span class="m-mine">we have it</span>' : ''}`,
        right: tcgData ? money(stdPrice(num)) : '' }, () => mCardDetail(num));
    }).join('') + `</div>` + (hits.length ? '' : '<p class="m-note">No card matches.</p>');
}
// An opened card (Collection): each version we own with its picture, price and − / +; what's in the
// mail and in decks; "Add a copy" (asks which version when the card has several).
function mCardDetail(num) {
  const have = ownedByVersion(num);
  const mailN = Object.values(mailByVersion(num)).reduce((s, n) => s + n, 0);
  const vers = Object.entries(have).sort(([a], [b]) => (a === 'none') - (b === 'none') || Number(a) - Number(b)).map(([v, n]) => {
    const pid = v === 'none' ? null : Number(v), info = pid && tcgByPid.get(pid);
    const price = tcgData ? priceOf(num, pid) : null;
    return `<div class="m-ver">${mPic(num, pid)}<div class="m-ver-txt"><div>${esc(pid ? versionName(num, pid) : 'Version not set')}</div>` +
      `<div class="meta">${info ? esc(info.abbr) + ' · ' : ''}${tcgData ? money(price) + (pid ? '' : ' (standard version)') : ''}</div></div>` +
      `<div class="m-step"><button onclick="mOwnStep('${esc(num)}', '${v}', -1)" aria-label="One fewer">−</button><b>${n}</b>` +
      `<button onclick="mOwnStep('${esc(num)}', '${v}', 1)" aria-label="One more">+</button></div></div>`;
  }).join('');
  const use = mDeckUse(num);
  const facts = [mailN ? `${mailN} in the mail` : '', use.length ? 'in decks: ' + use.map(([d, n]) => `${esc(d)} ${n}`).join(', ') : ''].filter(Boolean);
  const arts = altCount(num);
  return (vers || `<div class="m-ver">${mPic(num, null)}<div class="m-ver-txt meta">Not in the collection yet.</div></div>`) +
    (facts.length ? `<div class="m-facts">${facts.join(' · ')}</div>` : '') +
    `<div class="m-acts"><button class="m-primary" onclick="ownCard('${esc(mainIdByBase[num] || num)}')">+ Add a copy</button>` +
    (arts ? `<button onclick="viewCardArts('${esc(mainIdByBase[num] || num)}')">All ${arts + 1} arts</button>` : '') + `</div>`;
}
// − / + on one version of an opened card. v = a TCGplayer product id, or 'none' (version not set).
function mOwnStep(num, v, delta) {
  if (delta < 0 && !((ownedByVersion(num)[v] || 0) > 0)) return;
  if (v === 'none') { adjustUnspecified(num, delta); collectionChanged([num]); return; }
  const pid = Number(v);
  const key = Object.keys(ownedMap()).find(k => { const s = splitKey(k); return s.pid === pid && baseId(s.id) === num; }) || verKey(num, pid);
  ownedStep(key, delta);
}
// Copies of this card that decks use from the collection: [[deck, copies]] (the loaded deck as it is now).
function mDeckUse(num) {
  const out = [];
  const add = (label, m) => { const n = Object.entries(m).filter(([k]) => splitKey(k).id === num).reduce((s, [, q]) => s + q, 0); if (n) out.push([label, n]); };
  Object.keys(sharedFiles.decks).filter(n => n !== currentStateName).sort().forEach(n => add(n, deckAllocMap(sharedFiles.decks[n].state.deck)));
  add(isDefaultName(currentStateName) ? 'new deck' : currentStateName, workingAlloc());
  return out;
}

// ---------- Receiving: Missing (an order came short: follow up), In the mail by order with Arrived
// and "Some missing…", recently arrived lines (they can go back), and the missing history
const mGroups = lines => { const g = new Map(); lines.forEach(p => { const k = groupOf(p); if (!g.has(k)) g.set(k, []); g.get(k).push(p); }); return g; };
// The search (mailMatcher(), shared with the desktop site) filters every list on the screen; By card
// adds up what's still coming (In the mail + Missing) across orders (comingByCard()).
function mReceivingHTML() {
  const match = mailMatcher(mEl('m-mail-search') ? mEl('m-mail-search').value : '');
  const keep = ls => (match ? ls.filter(match) : ls);
  let h = mStatusHTML();
  if (match || mMailView === 'cards') {
    const coming = keep(stillComing()), sum = comingSummary(coming);
    h += `<p class="m-note">${sum.n ? esc(comingSummaryText(sum)) + (sum.miss ? ` · <span class="m-miss">${sum.miss} missing</span>` : '')
      : (match ? 'Nothing still coming matches the search.' : 'Nothing still coming.')}</p>`;
    if (mMailView === 'cards') return h + mComingByCardHTML(coming);
  }
  h += mMissingHTML(keep);
  const lines = keep(inTheMail()), groups = mGroups(lines);
  const n = lines.reduce((s, p) => s + p.qty, 0);
  h += `<h3 class="m-h">In the mail <span class="meta">${mPlural(n, 'card')}${groups.size ? ` · ${mPlural(groups.size, 'order')}` : ''}</span></h3>`;
  if (!lines.length) h += match ? '<p class="m-note">No cards in the mail match the search.</p>'
    : '<p class="m-note">Nothing in the mail. TCGplayer orders show up here once they are imported on the desktop site.</p>';
  else if (!match) h += '<p class="m-note">Tap Arrived as cards come in. An order came short? Tap Some missing… and count what arrived.</p>';
  groups.forEach((ls, order) => {
    const cnt = ls.reduce((s, p) => s + p.qty, 0), first = ls[0];
    h += `<div class="m-order"><div class="m-order-head"><span>${esc(fmtDate(first.date) || 'Order')}` +
      `${first.est ? ` · est. ${esc(fmtDate(first.est))}` : ''} · ${mPlural(cnt, 'card')}</span><span class="m-order-btns">` +
      `<button class="m-small" onclick="openCheckIn('${esc(order)}')">Some missing…</button>` +
      (ls.length > 1 && !match ? `<button class="m-arrived" onclick="markOrderArrived('${esc(order)}')">All arrived</button>` : '') + `</span></div>` +
      `<div class="m-list">` + ls.map(p => mRow('r:' + p.key, {
        qty: `${p.qty}×`, title: versionName(p.id, p.pid) || p.id,
        sub: `${esc(p.id)}${p.price != null ? ' · paid ' + money(p.price) : ''}`,
        after: `<button class="m-arrived" onclick="markArrived('${esc(p.key)}')">Arrived</button>` }, () => mPurchaseDetail(p))).join('') + `</div></div>`;
  });
  const recent = keep(purchases.filter(p => p.arrived && !p.removed && p.changedAt))
    .sort((a, b) => b.changedAt.localeCompare(a.changedAt)).slice(0, 10);
  if (recent.length) {
    h += `<h3 class="m-h">Arrived recently</h3><div class="m-list">` + recent.map(p => mRow('r:' + p.key, {
      qty: `${p.qty}×`, title: versionName(p.id, p.pid) || p.id,
      sub: `${esc(p.id)} · arrived ${esc(mDay(p.changedAt))}${p.missingAt ? ' (was missing)' : ''}`,
      after: `<button class="m-icon" onclick="mBackToMail('${esc(p.key)}')" aria-label="Not here yet" title="Not here yet: back to ${p.missingAt ? 'Missing' : 'In the mail'}">↩</button>` },
      () => mPurchaseDetail(p))).join('') + `</div>`;
  }
  const hist = keep(missingHistory());
  if (hist.length) {
    const open = mOpen.has('mh');
    h += `<button class="m-warnline m-histline" onclick="mToggle('mh')" aria-expanded="${open}">Missing history (${hist.length}) ${open ? '▴' : '▾'}</button>` +
      (open ? `<ul class="m-hist">` + hist.map(p => `<li>${p.qty}× ${esc(p.id)} ${esc(versionName(p.id, p.pid))}<br><span class="meta">order of ${esc(fmtDate(p.date) || '?')} · ` +
        `missing ${esc(fmtDate(p.missingAt))} → ${p.arrived ? 'arrived' : 'refunded'}${p.changedAt ? ' ' + esc(mDay(p.changedAt)) : ''}</span>` +
        (p.note ? `<br><span class="meta">📝 ${esc(p.note)}</span>` : '') + `</li>`).join('') + `</ul>` : '');
  }
  return h;
}
// By card: one row per card + version still coming; tapping it shows the picture and each order line
// (with Arrived).
function mComingByCardHTML(lines) {
  const rows = comingByCard(lines);
  if (!rows.length) return '';
  return `<div class="m-list">` + rows.map(r => mRow('k:' + verKey(r.id, r.pid), {
    qty: `${r.n}×`, title: versionName(r.id, r.pid) || r.id,
    sub: `${esc(r.id)}${r.miss ? ` · <span class="m-miss">${r.miss} missing</span>` : ''} · ${esc(comingRowFacts(r))}` },
    () => `<div class="m-ver">${mPic(baseId(r.id), r.pid, 'm-pic m-pic-big')}<div class="m-ver-txt">` +
      `<div>${esc(versionName(r.id, r.pid))}</div>` +
      (tcgData ? `<div class="meta">market ${money(priceOf(baseId(r.id), r.pid))}</div>` : '') +
      r.lines.map(p => `<div class="meta">${p.qty}× · order of ${esc(fmtDate(p.date) || '?')}` +
        (p.missingAt ? ` · <span class="m-miss">missing</span>` : p.est ? ` · est. ${esc(fmtDate(p.est))}` : '') +
        `${p.price != null ? ` · paid ${money(p.price)}` : ''}</div>` +
        `<div class="m-acts"><button class="m-arrived" onclick="markArrived('${esc(p.key)}')">Arrived</button></div>`).join('') +
      `</div></div>`)).join('') + `</div>`;
}
const mDay = iso => new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
// Missing: open follow-ups, by order (on top, since they need doing)
function mMissingHTML(keep = ls => ls) {
  const miss = keep(missingLines());
  if (!miss.length) return '';
  const n = miss.reduce((s, p) => s + p.qty, 0);
  let h = `<h3 class="m-h m-h-miss">Missing <span class="meta">${mPlural(n, 'card')} · follow up with the seller</span></h3>`;
  mGroups(miss).forEach((ls, g) => {
    const note = (ls.find(p => p.note) || {}).note;
    h += `<div class="m-order m-missing"><div class="m-order-head"><span>Order of ${esc(fmtDate(ls[0].date) || '?')} · missing since ${esc(fmtDate(ls[0].missingAt))}</span>` +
      `<button class="m-small" onclick="openCheckIn('${esc(g)}', 'missing')">Check in…</button></div>` +
      (note ? `<div class="m-missnote">📝 ${esc(note)}</div>` : '') +
      `<div class="m-list">` + ls.map(p => mRow('x:' + p.key, {
        qty: `${p.qty}×`, title: versionName(p.id, p.pid) || p.id,
        sub: `${esc(p.id)}${p.price != null ? ' · paid ' + money(p.price) : ''}`,
        after: `<button class="m-arrived" onclick="markArrived('${esc(p.key)}')">Arrived</button>` }, () => mPurchaseDetail(p))).join('') + `</div>` +
      `<div class="m-acts"><button onclick="editMissingNote('${esc(g)}')">${note ? 'Edit the note' : 'Add a note'}</button></div></div>`;
  });
  return h;
}
function mPurchaseDetail(p) {
  const missing = p.missingAt && !p.arrived && !p.removed;
  return `<div class="m-ver">${mPic(baseId(p.id), p.pid, 'm-pic m-pic-big')}<div class="m-ver-txt">` +
    `<div>${esc(versionName(p.id, p.pid))}</div>` +
    `<div class="meta">Ordered ${esc(fmtDate(p.date) || '—')}${p.est ? ` · est. ${esc(fmtDate(p.est))}` : ''}</div>` +
    (p.missingAt ? `<div class="meta">Logged missing ${esc(fmtDate(p.missingAt))}</div>` : '') +
    `<div class="meta">${p.qty}× · paid ${money(p.price)} each${tcgData ? ` · market ${money(priceOf(baseId(p.id), p.pid))}` : ''}</div>` +
    (missing ? `<div class="m-acts"><button onclick="refundMissing('${esc(p.key)}')">Refunded (not coming)</button></div>`
      : p.arrived ? '' : `<div class="m-acts"><button onclick="removePurchase('${esc(p.key)}')">Cancelled or refunded</button></div>`) +
    `</div></div>`;
}
// ↩ on a recently arrived line: it hasn't actually arrived (that exact order line goes back).
function mBackToMail(key) {
  const p = purchases.find(x => x.key === key);
  if (!p || !confirm(`Move ${p.qty}x ${p.id} ${versionName(p.id, p.pid)} back to ${p.missingAt ? 'Missing' : 'In the mail'}?`)) return;
  p.arrived = false;
  p.changedAt = new Date().toISOString();
  collectionChanged([p.id]);
}

// ---------- Deck: pick a saved deck, then view and tweak it (Deck, Table, Set Aside)
function mLoadDecks() {
  if (mDecksLoading) return;
  mDecksLoading = true;
  savedDeckList().then(d => { mDecks = d; }, () => { mDecks = []; })
    .then(() => { mDecksLoading = false; mobileRender(); });
}
function mShowDeckPicker() { mDeckPicker = true; mDecks = null; mLoadDecks(); mobileRender(); }
async function mPickDeck(name) {
  if (name !== currentStateName) await loadNamedState(name);   // asks first if Deck / Table / Set Aside changes would be lost
  if (name === currentStateName) { mDeckPicker = false; mDeckTab = 'deck'; mOpen = new Set(); }
  mobileRender();
}
function mDeckTabSet(t) { mDeckTab = t; mOpen = new Set(); mobileRender(); }
function mDeckHTML() {
  if (mDeckPicker || mNoDeck()) return mDeckPickerHTML();
  const fresh = isDefaultName(currentStateName);
  const lead = deck.find(d => isLeader(cardById(d.id))), lc = lead && cardById(lead.id);
  const main = mMainCount(), w = [...allocWarnings(), ...deckWarnings()];   // copies of ours that are gone, then the rules
  let h = `<div class="m-deckhead">${lc ? mPic(baseId(lc.id), null, 'm-pic') : ''}<div class="m-ver-txt">` +
    `<div class="m-deckname">${fresh ? 'New deck <span class="meta">(not saved yet)</span>' : esc(pendingRename || currentStateName) +
      (pendingRename ? ` <span class="meta">(renamed from "${esc(currentStateName)}", not saved yet)</span>` : '')}</div>` +
    `<div class="meta">${lc ? `${esc(lc.name)} · ${esc(mColors(lc))} · ` : 'No Leader · '}${main}/50</div></div>` +
    `<div class="m-deckbtns">${fresh ? '' : `<button class="m-small" onclick="renameDeck()">Rename</button>`}` +
    `<button class="m-small" onclick="mShowDeckPicker()">Change</button></div></div>`;
  if (deck.length) {
    h += w.length
      ? `<button class="m-warnline" onclick="mToggle('w')" aria-expanded="${mOpen.has('w')}">⚠ ${mPlural(w.length, 'warning')} ${mOpen.has('w') ? '▴' : '▾'}</button>` +
        (mOpen.has('w') ? `<ul class="m-warns">${w.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '')
      : '<div class="m-okline">✓ Tournament legal</div>';
  }
  if (deck.length && tcgData) {
    const dv = deckValue(), bd = deckBreakdown();
    h += `<div class="m-value">Market value ${money(dv.total)}<span class="meta"> · ours ${money(bd.own)} · in the mail ${money(bd.mail)}` +
      `${bd.nMiss ? ` · <span class="m-miss">missing ${money(bd.miss)}</span>` : ''}` +
      (!bd.nBuy && !bd.nMiss ? ` · <span class="m-sourced">✓ 100% Sourced</span>` : ` · to buy ≈ ${money(bd.buy)}`) + `</span></div>`;
  }
  const tabs = [['deck', 'Deck', deck.reduce((s, d) => s + d.qty, 0)], ['table', 'Table', table.length], ['setAside', 'Set Aside', setAside.size]];
  h += `<div class="m-seg">` + tabs.map(([k, label, n]) =>
    `<button class="${mDeckTab === k ? 'on' : ''}" onclick="mDeckTabSet('${k}')">${label} <span class="meta">${n}</span></button>`).join('') + `</div>`;
  h += `<div class="m-list">` + (mDeckTab === 'table' ? mTableRows() : mDeckTab === 'setAside' ? mSetAsideRows() : mDeckRows()) + `</div>`;
  const deckNeed = shoppingNeeds(false).reduce((s, x) => s + x.need, 0);
  const tableAdds = shoppingNeeds(true).reduce((s, x) => s + x.need, 0) > deckNeed || shoppingUpgrades().length > 0;
  const claimN = claimMailTotal();
  const acts = [useMineTotal() ? `<button class="m-primary" onclick="useMineAll()">Use ours for all ×${useMineTotal()}</button>` : '',
    claimN ? `<button class="m-primary" onclick="claimFromMailAll()">Claim from mail ×${claimN}</button>` : '',
    deckNeed ? `<button onclick="openShoppingList(false)">Shopping list</button>` : '',
    tableAdds ? `<button onclick="openShoppingList(true)">Shopping list: Deck + Table</button>` : '',
    deck.length ? `<button onclick="openDeckView()">View deck</button>` : '',
    deck.length ? `<button onclick="viewAltArts()">Alt arts in the deck</button>` : '',
    deck.length ? `<button onclick="copyDeck()">Copy for OPTCGSim</button>` : ''].filter(Boolean);
  return h + (acts.length ? `<div class="m-acts m-deck-acts">${acts.join('')}</div>` : '');
}
function mDeckPickerHTML() {
  const cancel = mDeckPicker && !mNoDeck() ? `<button class="m-small" onclick="mDeckPicker = false; mobileRender()">Cancel</button>` : '';
  if (!mDecks) { mLoadDecks(); return `<div class="m-h-row"><h3 class="m-h">Pick a deck</h3>${cancel}</div><p class="m-note">Loading the decks…</p>`; }
  return `<div class="m-h-row"><h3 class="m-h">Pick a deck</h3>${cancel}</div>` +
    `<div class="m-decks">` + mDecks.map(d => `<button class="deck-choice${d.name === currentStateName ? ' active' : ''}" ` +
      `onclick="mPickDeck('${esc(d.name)}')">${deckChoiceHTML(d.name, d.name, d.info)}</button>`).join('') + `</div>` +
    (mDecks.length ? '' : '<p class="m-note">No saved decks yet.</p>') +
    '<p class="m-note">New decks are built on the desktop site.</p>';
}
const mCost = c => { const n = parseFloat(c && c.cost); return Number.isFinite(n) ? n : 99; };
function mDeckRows() {
  if (!deck.length) return '<p class="m-note">The deck is empty.</p>';
  const sorted = [...deck].sort((a, b) => isLeader(cardById(b.id)) - isLeader(cardById(a.id))
    || mCost(cardById(a.id)) - mCost(cardById(b.id)) || a.id.localeCompare(b.id));
  const status = deckEntryStatus();   // copies in the mail for this deck (as on the desktop Deck box)
  return sorted.map(d => {
    const c = cardById(d.id), lead = isLeader(c), ours = sumAlloc(d), mail = (status.get(d) || {}).inMail || 0;
    return mRow('d:' + d.id, { qty: `${d.qty}×`, title: (lead ? 'Leader: ' : '') + (c ? c.name : d.id), cls: [lead ? 'leader' : '', mail ? 'm-inmail' : ''].filter(Boolean).join(' '),
      sub: `${esc(d.id)}${c && !lead ? ` · ${esc(c.cost || '—')} cost` : ''} · ${esc(mCat(c))}${ours ? ` · <span class="m-mine">${ours} ours</span>` : ''}${mail ? ` · <span class="m-mail">${mail} in the mail</span>` : ''}`,
      right: tcgData ? money(stdPrice(baseId(d.id))) : '' }, () => mDeckCardDetail(d));
  }).join('');
}
function mHaveText(num) {
  const own = byCard(ownedMap())[num] || 0, mail = Object.values(mailByVersion(num)).reduce((s, n) => s + n, 0);
  return `${own} in the collection${mail ? ` · ${mail} in the mail` : ''}`;
}
function mDeckCardDetail(d) {
  const id = d.id, num = baseId(id), mine = useMine(d), arts = altCount(id), ours = sumAlloc(d);
  return `<div class="m-ver">${mPic(num, null, 'm-pic m-pic-big')}<div class="m-ver-txt">` +
    `<div class="meta">${mHaveText(num)}</div>` +
    (ours ? `<div class="meta">${ours} of the ${d.qty} in this deck ${ours === 1 ? 'is' : 'are'} ours</div>` : '') +
    (sumClaims(d) ? `<div class="meta">${sumClaims(d)} claimed from the mail</div>` : '') +
    `<div class="m-step"><span class="meta">Copies</span><button onclick="removeFromDeck('${esc(id)}')" aria-label="One fewer">−</button><b>${d.qty}</b>` +
    `<button onclick="addToDeck('${esc(id)}')" aria-label="One more">+</button></div></div></div>` +
    `<div class="m-acts">` + (mine ? `<button class="m-primary" onclick="useFromCollection('${esc(id)}')">Use ours ×${mine}</button>` : '') +
    (ours ? `<button onclick="unallocate('${esc(id)}')">Un-allocate one</button>` +
      (isDefaultName(currentStateName) ? '' : `<button onclick="reassignCard('${esc(id)}')">Reassign…</button>`) : '') +
    `<button onclick="addToTable('${esc(id)}')">Move to Table</button><button onclick="setAsideCard('${esc(id)}')">Set aside</button>` +
    (arts ? `<button onclick="viewCardArts('${esc(id)}')">Alt arts ×${arts}</button>` : '') + `</div>`;
}
function mTableRows() {
  if (!table.length) return '<p class="m-note">Nothing on the Table (the cards you\'re considering).</p>';
  return table.map(d => {
    const num = baseId(d.id), c = mCard(num);
    return mRow('t:' + d.id + '|' + (d.pid || ''), { qty: d.pid ? undefined : d.qty, title: d.pid ? versionName(num, d.pid) : (c ? c.name : d.id),
      sub: `${esc(num)}${d.pid ? ' · <span class="m-mine">alt-art upgrade</span>' : c ? ` · ${esc(mColors(c))} · ${esc(mCat(c))}` : ''}`,
      right: tcgData ? money(priceOf(num, d.pid)) : '' }, () =>
      `<div class="m-ver">${mPic(num, d.pid, 'm-pic m-pic-big')}<div class="m-ver-txt"><div class="meta">${mHaveText(num)}</div>` +
      (d.pid ? '' : `<div class="m-step"><span class="meta">Copies</span><button onclick="tableAdj('${esc(d.id)}', -1)" aria-label="One fewer"${d.qty <= 1 ? ' disabled' : ''}>−</button>` +
        `<b>${d.qty}</b><button onclick="tableAdj('${esc(d.id)}', 1)" aria-label="One more">+</button></div>`) +
      `<div class="m-acts">${d.pid ? '' : `<button class="m-primary" onclick="tableToDeck('${esc(d.id)}')">+ Deck (all ${d.qty})</button>`}` +
      `<button onclick="removeFromTable('${esc(d.id)}', ${d.pid || 'null'})">Remove</button></div></div></div>`);
  }).join('');
}
function mSetAsideRows() {
  if (!setAside.size) return '<p class="m-note">Nothing set aside.</p>';
  return [...setAside].map(id => {
    const c = cardById(id), num = baseId(id);
    return mRow('s:' + id, { title: c ? c.name : id, sub: `${esc(id)}${c ? ` · ${esc(mColors(c))} · ${esc(mCat(c))}` : ''}` }, () =>
      `<div class="m-ver">${mPic(num, null, 'm-pic m-pic-big')}<div class="m-ver-txt"><div class="meta">${mHaveText(num)}</div>` +
      `<div class="m-acts"><button onclick="addToDeck('${esc(id)}')">+ Deck</button><button onclick="addToTable('${esc(id)}')">+ Table</button>` +
      `<button onclick="restoreCard('${esc(id)}')">Not set aside</button></div></div></div>`);
  }).join('');
}

// ---------- Changes: the Change Log; tap a line to undo it
function mChangesHTML() {
  const n = changeItems.length;
  const lock = rememberedPassword ? `<button onclick="lockPassword()">🔒 Lock (log out: forget the password)</button>` : '';
  if (!n) {
    const saved = Date.now() < savedFlashUntil;
    return `<p class="m-note">${saved ? `✓ Saved${savedWhat.length ? ': ' + esc(savedWhat.join(' · ')) : ''}` : 'Nothing unsaved. Changes you make show up here until you save them.'}</p>` +
      (lock ? `<div class="m-acts">${lock}</div>` : '');
  }
  let i = 0;
  const sec = (title, sub, count) => {
    const items = changeItems.slice(i, i + count).map((it, j) =>
      `<li class="${it.cls}"><button onclick="undoChange(${i + j})">${esc(it.text)}<span class="m-undo-mark" aria-label="undo">↶</span></button></li>`);
    i += count;
    return `<h3 class="m-h">${title}${sub ? ` <span class="meta">· ${esc(sub)}</span>` : ''}</h3>` +
      (count ? `<ul class="m-changes">${items.join('')}</ul>` : '<p class="m-note">No changes</p>');
  };
  return '<p class="m-note">Tap a line to undo it. Nothing is saved until you tap Save.</p>' +
    sec('Card Organization', isDefaultName(currentStateName) ? 'new deck' : pendingRename || currentStateName, changeCounts[0]) +
    sec('Collection', '', changeCounts[1]) + sec('Receiving', '', changeCounts[2]) +
    `<div class="m-acts"><button onclick="undoAll()">Undo all</button>${lock}</div>`;
}

// ---------- The save bar: thin, at the bottom, only while something is unsaved (or just saved)
function mSaveBar() {
  const bar = mEl('m-savebar'), n = changeItems.length;
  const saved = !n && !savingAll && Date.now() < savedFlashUntil;
  const on = n > 0 || savingAll || saved || (mNotice && Date.now() < mNotice.until);
  bar.hidden = !on;
  document.body.classList.toggle('m-bar-on', on);
  if (!on) return;
  if (saved) { bar.innerHTML = `<span class="m-saved">✓ Saved${savedWhat.length ? ': ' + esc(savedWhat.join(' · ')) : ''}</span>`; return; }
  if (!n && !savingAll) { bar.innerHTML = `<span class="m-saved">${esc(mNotice.text)}</span>`; return; }
  const newDeck = changeCounts[0] > 0 && isDefaultName(currentStateName);
  const label = `${mPlural(n, 'unsaved change')}`;
  bar.innerHTML = (mScreen === 'changes' ? `<span class="m-bar-n">${label}</span>` : `<button class="m-bar-n" onclick="mGo('changes')">${label} ›</button>`) +
    `<button class="m-save" onclick="saveAllChanges()"${savingAll ? ' disabled' : ''}>${savingAll ? 'Saving…' : newDeck ? 'Save + name the deck' : 'Save'}</button>`;
}

// ---------- Coming back to the app. A home-screen app stays open in the background for days, so
// when it comes back after a minute or more, one small call asks GitHub whether anything was saved
// elsewhere (by Ana's phone, say). Nothing unsaved here: the latest is loaded right away, with a
// short note in the bar. Unsaved changes here: they're kept, and a note says which files changed
// (saving those would be refused), with a button to drop them and load the latest instead.
let mHiddenAt = 0;
let mStale = [];       // files changed on GitHub while this page has unsaved changes
let mNotice = null;    // { text, until }: a short note in the bar ("↻ Updated: the Collection")
const mUnsaved = () => orgDirty() || collectionDirty() || receivingDirty();
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') { mHiddenAt = Date.now(); return; }
  const away = mHiddenAt ? Date.now() - mHiddenAt : 0;
  mHiddenAt = 0;
  if (away > 60000 && mobileSite() && pageReady && !savingAll) mCheckForUpdates();
});
let mChecking = false;
async function mCheckForUpdates() {
  if (mChecking) return;
  mChecking = true;
  try { await mCheckNow(); } finally { mChecking = false; }
}
async function mCheckNow() {
  const changed = await changedOnGitHub();
  if (!changed) return;                       // offline: try again next time
  if (!changed.length) { if (mStale.length) { mStale = []; mobileRender(); } return; }
  if (mUnsaved()) { mStale = changed; mobileRender(); return; }
  let got;
  try { got = await readFiles(); } catch (e) { return; }
  if (mUnsaved() || savingAll) { mStale = changed; mobileRender(); return; }   // started editing meanwhile
  await mApplyLatest(got);
  mNotice = { text: '↻ Updated: ' + changed.join(', '), until: Date.now() + 5000 };
  setTimeout(mobileRender, 5100);
  mobileRender();
}
// Load the latest of everything (the loaded deck too). got = files already read, or null.
async function mApplyLatest(got) {
  await loadSharedFiles(got);
  mStale = [];
  const name = currentStateName;
  applyOrg(name, isDefaultName(name) ? null : sharedFiles.decks[name] || orgBase, { keepFilters: true });
}
// "Refresh" on the home screen, and the button in the note above.
async function mLoadLatest() {
  if (mUnsaved() && !confirm('Discard your unsaved changes and load the latest from GitHub?')) return;
  await mApplyLatest(null);
  if (collectionLoadError) alert("The shared collection couldn't be loaded (" + collectionLoadError + '). Try again in a minute.');
  mNotice = { text: serviceDown ? "↻ Couldn't reach GitHub: showing the site's copy" : '↻ Up to date', until: Date.now() + 3000 };
  setTimeout(mobileRender, 3100);
  mobileRender();
}

if (mobileSite()) mStart();
