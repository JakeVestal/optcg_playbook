// Deck Lab on phones (PROJECT_GUIDE.md §18.10). On when the screen is 700px wide or less: the desktop
// layout (graph, tables, hover tips) is hidden and this app-like layout shows instead, in the mobile
// site's style. Six tabs: Deck (health), Field (matchups), Swaps, Cards (one card and its partners),
// Packs (packages) and Draft. It runs on deck-lab.html's main script, loaded before this file: the same
// data, deck, field, swaps and drafter; only the screens are new. Swaps are worked out only when the Swaps
// tab is open (they take a few seconds on a phone). Every id put in a data-* attribute is validated
// (VALID_ID / DECK_NAME / PK_ID) and escaped, like on the desktop page.
'use strict';
const PH_MQ = window.matchMedia('(max-width: 700px)');
const PH_TABS = [['health', 'Deck'], ['field', 'Field'], ['swaps', 'Swaps'], ['cards', 'Cards'], ['packs', 'Packs'], ['draft', 'Draft']];
let phTab = 'health', phCard = null, phPk = null, phPkQ = '', phLastDraft = null, phMounted = false;
const phOpen = new Set();
const phOn = () => PH_MQ.matches;
const phEl = id => document.getElementById(id);

function phMount() {
  document.body.classList.toggle('ph-on', phOn());
  if (!phOn() || phMounted) return;
  phMounted = true;
  const app = document.createElement('div');
  app.id = 'ph';
  app.innerHTML = '<header class="ph-top"><a class="ph-back" href="index.html" title="Back to the Utility Cards site">‹</a><h1>Deck Lab</h1>' +
    '<select id="ph-deck" aria-label="Deck"></select></header><div id="ph-status" class="ph-status"></div><main id="ph-body"></main>' +
    `<nav class="ph-tabs">${PH_TABS.map(([k, l]) => `<button data-phtab="${k}">${l}</button>`).join('')}</nav>`;
  document.body.appendChild(app);
  // the desktop status line (progress of a draft, load errors) shows under the header
  new MutationObserver(() => { phEl('ph-status').textContent = $('status').textContent; }).observe($('status'), { childList: true, characterData: true, subtree: true });
  phEl('ph-status').textContent = $('status').textContent;
}
function phBoot() { phMount(); phRender(); }
PH_MQ.addEventListener('change', () => { phMount(); if (!phOn() && view === 'deck' && M) { nodes = []; buildGraph(); renderSide(); renderDash(); } phRender(); });
// swaps are slow on a phone: only with the Swaps tab open
window.phWantsSwaps = () => !phOn() || phTab === 'swaps';

function phRender() {
  if (!phOn() || !phMounted || !IR) return;
  if (deck.draft && deck.draft !== phLastDraft) { phLastDraft = deck.draft; phTab = 'health'; phCard = null; }
  const sel = phEl('ph-deck');
  const cur = deck.draft ? '(draft)' : deck.base ? deck.base.name : deck.name;
  sel.innerHTML = '<option value="">(pick a deck)</option>' + (deck.draft ? `<option value="(draft)">Draft: ${esc(IR[deck.draft.leader].name)}</option>` : '') +
    (!deck.name && !deck.draft && Object.keys(deck.qty).length ? '<option value="(pasted)">Pasted deck</option>' : '') +
    NAMES.map(n => `<option value="${esc(n)}">${esc(deckLabel(n))}</option>`).join('');
  sel.value = deck.draft ? '(draft)' : (cur || (Object.keys(deck.qty).length ? '(pasted)' : ''));
  document.querySelectorAll('#ph .ph-tabs button').forEach(b => b.classList.toggle('on', b.dataset.phtab === phTab));
  const body = phEl('ph-body');
  const f = { health: phHealth, field: phField, swaps: phSwaps, cards: phCards, packs: phPacks, draft: phDraft }[phTab];
  body.innerHTML = f ? f() : '';
}
const phNote = t => `<p class="m-note">${t}</p>`;
const phNeedDeck = () => !Object.keys(deck.qty).length ? phNote('Pick a deck at the top (or paste a list on the desktop site).') : !deck.leader ? phNote('This list has no Leader.') : '';

// ---------------------------------------------------------------- Deck (health)
function phHealth() {
  const need = phNeedDeck();
  if (need || !M) return need || phNote('Loading…');
  const L = IR[deck.leader];
  const warn = [...DL.legality(IR, deck.qty, deck.leader, format), ...DM.banWarnings(BAN, deck.qty, IR)];
  const n = Object.keys(deck.qty).filter(i => i !== deck.leader).reduce((s, i) => s + deck.qty[i], 0);
  const c = M.counters;
  let h = editsHTML() + phDraftCard();
  h += `<div class="ph-card ph-leader"><img src="${proxyImg(deck.leader)}" data-fallback="${officialImg(deck.leader)}" alt="" onclick="openModal(this.src)">` +
    `<div><div class="ph-title">${esc(deck.draft ? 'Draft' : deckLabel(deck.name) || 'Pasted deck')}</div><div class="meta">${esc(L.name)} ${esc(deck.leader)} · ${esc(L.colors.join('/'))} · ${L.life || 0} Life</div>` +
    `<div>${n}/50 · ${warn.length ? `<span class="warn">${warn.length} problem${warn.length === 1 ? '' : 's'}</span>` : '<span class="ok">legal ✓</span>'} <span class="meta">${format === 'standard' ? 'Standard' : 'Extra'}${BAN ? ', ban list ' + esc(BAN.effective || '') : ''}</span></div></div></div>`;
  if (warn.length) h += `<ul class="ph-list">${warn.map(w => `<li class="warn">${esc(w)}</li>`).join('')}</ul>`;
  const axes = Object.keys(M.radar);
  const weakest = axes.reduce((a, b) => M.radar[a] <= M.radar[b] ? a : b);
  h += `<h3 class="m-h">Strengths and weaknesses</h3><div class="ph-card">${phRadar(M.radar)}<p class="meta">Weakest: <b>${esc(weakest)}</b>. 100 ≈ the strongest of the saved decks on that axis; heuristics from card text.</p>` +
    `<details><summary>How each axis is worked out</summary><ul class="ph-list">${axes.map(a => `<li><b>${esc(a)} ${M.radar[a]}</b><div class="meta">${esc(DL.RADAR_HELP[a])}</div></li>`).join('')}</ul></details></div>`;
  const tiles = [['2k counters', c.c2000], ['1k counters', c.c1000], ['Counter Events', c.events], ['Total counter', (c.total / 1000).toFixed(0) + 'k'], ['Blockers', c.blockers], ['Triggers', M.triggers.count]];
  h += `<h3 class="m-h">Defense</h3><div class="ph-tiles">${tiles.map(([l, v]) => `<div class="ph-tile"><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join('')}</div>`;
  h += `<h3 class="m-h">Curve <span class="meta">(first turn playable: going first / second)</span></h3><div class="ph-card">${phCurve()}</div>`;
  const srch = M.searchers.flatMap(s => s.hits.map(x => ({ id: s.id, copies: s.copies, ...x }))).sort((a, b) => b.p - a.p).slice(0, 4);
  if (srch.length) h += `<h3 class="m-h">Searchers</h3><ul class="ph-list">${srch.map(s => `<li><span class="ids" data-phcard="${esc(s.id)}">${esc(IR[s.id].name)}</span> ×${s.copies} <span class="meta">looks at ${s.look}, ${s.K} hits in the deck</span> <b>${pct(s.p)}</b></li>`).join('')}</ul>`;
  const combos = chainList.slice(0, 3).map(ch => { const o = DL.comboOdds(IR, deck.qty, ch.cards[0], ch.cards[ch.cards.length - 1], edges); const t = k => o.find(x => x.t === k); return { ch, t3: t(3), t4: t(4) }; });
  if (combos.length) h += `<h3 class="m-h">Combo lines <span class="meta">(both ends seen by T3 / T4, going first)</span></h3><ul class="ph-list">${combos.map(x => `<li>${x.ch.cards.map(i => `<span class="ids" data-phcard="${esc(i)}">${esc(IR[i].name)}</span>`).join(' → ')} <b>${pct(x.t3.first)} / ${pct(x.t4.first)}</b></li>`).join('')}</ul>`;
  return h;
}
function phDraftCard() {
  const d = deck.draft;
  if (!d) return '';
  const adds = d.steps.filter(s => !s.swap), sw = d.steps.filter(s => s.swap);
  return `<div class="ph-card ph-draft"><div class="ph-title">Draft for ${esc(IR[d.leader].name)} <span class="meta">not saved</span></div>` +
    `<p class="meta">Score J ${d.obj.J.toFixed(2)}${d.compare.length ? `; saved lists with this Leader: ${d.compare.map(c => `${esc(deckLabel(c.name))} ${c.obj.J.toFixed(2)}`).join(', ')}` : ''}. The drafter maximizes J, so a higher J is expected: a starting point to test, not a proven list.</p>` +
    `<p><button data-copy="1">Copy list</button> <button data-phtab="draft">Draft another</button></p>` +
    `<details><summary>How it was built (${adds.length} cards, then ${sw.length} swap${sw.length === 1 ? '' : 's'})</summary><ol class="steps">${adds.map(s => `<li><b>+${s.n} <span class="ids" data-phcard="${esc(s.id)}">${esc(IR[s.id].name)}</span></b> <span class="meta">cost ${IR[s.id].cost ?? '—'}</span>${ownHTML(s.id, deck.qty[s.id] || s.n)}<div class="why">${s.why.slice(0, 2).map(x => esc(x.text)).join('<br>')}</div></li>`).join('')}</ol>` +
    (sw.length ? `<ul class="ph-list">${sw.map(s => `<li>−${s.n} ${esc(IR[s.cut].name)} → +${s.n} ${esc(IR[s.add].name)}</li>`).join('')}</ul>` : '') + `</details></div>`;
}
function phRadar(r) {
  const axes = Object.keys(r), n = axes.length, cx = 180, cy = 150, R = 95;
  const pt = (k, v) => [cx + R * v / 100 * Math.sin(2 * Math.PI * k / n), cy - R * v / 100 * Math.cos(2 * Math.PI * k / n)];
  const rings = [25, 50, 75, 100].map(v => `<polygon points="${axes.map((_, k) => pt(k, v).join(',')).join(' ')}" fill="none" stroke="#223049"></polygon>`).join('');
  const poly = `<polygon points="${axes.map((a, k) => pt(k, r[a]).join(',')).join(' ')}" fill="rgba(51,140,237,0.25)" stroke="#338ced" stroke-width="2"></polygon>`;
  const labels = axes.map((a, k) => { const [x, y] = pt(k, 118); return `<text x="${x}" y="${y}" text-anchor="${Math.abs(x - cx) < 10 ? 'middle' : x > cx ? 'start' : 'end'}" dominant-baseline="middle" class="ph-ax">${esc(a.replace(' / finish', ''))} <tspan class="ph-axv">${r[a]}</tspan></text>`; }).join('');
  return `<svg viewBox="-34 0 428 300" width="100%" role="img" aria-label="Radar of seven deck axes">${rings}${poly}${labels}</svg>`;
}
function phCurve() {
  const costs = [...Array(11).keys()], max = Math.max(1, ...costs.map(c => M.curveCounts[c] || 0));
  const first = (c, f) => { for (let t = 1; t <= 10; t++) if (DL.donBy(t, f, M.rules.donCap) >= c) return t; return '—'; };
  const bw = 30, h = 90;
  return `<svg viewBox="0 0 ${11 * bw + 4} ${h + 34}" width="100%" role="img" aria-label="Cards by cost">` + costs.map((c, k) => {
    const v = M.curveCounts[c] || 0, bh = v / max * (h - 16);
    return `<rect x="${k * bw + 3}" y="${h - bh}" width="${bw - 6}" height="${bh}" rx="3" fill="#338ced"></rect>` + (v ? `<text x="${k * bw + bw / 2}" y="${h - bh - 3}" text-anchor="middle" class="ph-v">${v}</text>` : '') +
      `<text x="${k * bw + bw / 2}" y="${h + 13}" text-anchor="middle">${c}</text><text x="${k * bw + bw / 2}" y="${h + 27}" text-anchor="middle" class="ph-small">${first(c, true)}/${first(c, false)}</text>`;
  }).join('') + '</svg>';
}

// ---------------------------------------------------------------- Field (matchups)
function phField() {
  const need = phNeedDeck();
  if (need) return need;
  if (!fieldRes) return phNote('Working out the matchups…');
  const W = fieldRes.rows.reduce((s, r) => s + r.w, 0) || 1;
  let h = `<div class="ph-card"><div class="ph-title">${esc(IR[deck.leader].name)} vs your field</div><div>Measured (weighted): ${fieldMeasured()}</div>` +
    `<p class="meta">Measured = real results between the two Leaders in Limitless events${META ? ` (${META.n_events} events, ${META.from} to ${META.to})` : ''}, many players' lists. “Answers” = card text: the chance you've seen a card that removes their key cards by turn 4, and theirs for yours. Your weights are kept on this phone, per deck.</p></div>`;
  h += fieldRes.rows.slice().sort((a, b) => b.w - a.w).map(r => {
    const L = IR[r.leader], m = r.meas, open = phOpen.has('m:' + r.name);
    const band = m ? `<svg class="ph-band" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect x="0" y="4" width="100" height="2" fill="#223049"></rect><rect x="${(m.lo * 100).toFixed(1)}" y="2" width="${((m.hi - m.lo) * 100).toFixed(1)}" height="6" rx="2" fill="rgba(51,140,237,0.45)"></rect><line x1="50" y1="0" x2="50" y2="10" stroke="#8b9bb4" stroke-width="0.6"></line><circle cx="${(m.rate * 100).toFixed(1)}" cy="5" r="2.6" fill="#e8eef8"></circle></svg>` : '';
    return `<div class="ph-card ph-opp"><div class="ph-row"><img class="mini" src="${proxyImg(r.leader)}" data-fallback="${officialImg(r.leader)}" alt=""><div class="ph-grow"><div class="ph-title">${esc(deckLabel(r.name))}</div><div class="meta">${esc(L ? L.name : '')} · ${pct(r.w / W)} of the field</div></div>` +
      `<div class="ph-step"><button data-phw="${esc(r.name)}" data-d="-5" aria-label="Less often">−</button><b>${r.w}</b><button data-phw="${esc(r.name)}" data-d="5" aria-label="More often">+</button></div></div>` +
      `<div class="ph-row ph-meas"><div class="ph-big ${m && m.n >= 10 ? (m.lo > 0.5 ? 'ok' : m.hi < 0.5 ? 'warn' : '') : ''}">${m ? pct(m.rate) : '—'}</div><div class="ph-grow">${m ? `${band}<div class="meta">${m.w}–${m.l}${m.t ? '–' + m.t : ''} · 80% range ${pct(m.lo)}–${pct(m.hi)}</div>` : '<div class="meta">No measured games between these Leaders.</div>'}</div></div>` +
      `<div class="ph-row meta">Your answers <b>${pct(r.m.answers.score)}</b> · theirs <b>${pct(r.m.exposure.score)}</b> · edge ${signed(r.m.edge)}</div>` +
      `<div class="ph-row"><button data-phopen="m:${esc(r.name)}">${open ? 'Hide' : 'Why'}</button> <button data-fdel="${esc(r.name)}">Remove</button></div>` +
      (open ? phMatchDetail(r) : '') + `</div>`;
  }).join('');
  const others = NAMES.filter(n => !fieldRes.rows.some(r => r.name === n));
  h += `<div class="ph-card"><label>Add an opponent <select id="ph-f-add"><option value="">(a saved deck)</option>${others.map(n => `<option value="${esc(n)}">${esc(deckLabel(n))}</option>`).join('')}</select></label>` +
    `<p><button data-preset="locals">Our locals</button> <button data-preset="online">Online meta</button></p></div>`;
  return h;
}
function phMatchDetail(r) {
  const list = (rows, mine) => `<ul class="ph-list">${rows.map(x => `<li><span class="ids" data-phcard="${esc(x.id)}">${esc(IR[x.id].name)}</span> <span class="meta">cost ${x.cost} · ${x.power}</span>${x.prot.length ? ' <span class="warn">protected</span>' : ''} <b class="${x.p < 0.3 ? 'warn' : x.p > 0.6 ? 'ok' : ''}">${pct(x.p)}</b>` +
    `<div class="why">${x.by.slice(0, 3).map(b => `${esc(IR[b.id].name)} ×${b.copies} ${esc(DL.REMOVAL[b.kind] || b.kind)}`).join(', ') || `<span class="warn">${mine ? 'they have' : 'you have'} no answer</span>`}</div></li>`).join('')}</ul>`;
  return `<h4>Their key cards: can you deal with them?</h4>${list(r.m.answers.rows, false)}<h4>Your key cards: can they?</h4>${list(r.m.exposure.rows, true)}` +
    `<p class="meta">Pressure vs defense: you ${r.m.race.mine.toFixed(2)}, them ${r.m.race.theirs.toFixed(2)} (shown, not scored).</p>`;
}

// ---------------------------------------------------------------- Swaps
function phSwaps() {
  const need = phNeedDeck();
  if (need) return need;
  if (!swapRes) {
    if (fieldRes && !phSwapsPending) { phSwapsPending = true; setTimeout(() => refreshMeta().then(() => { phSwapsPending = false; }), 30); }
    return editsHTML() + phNote('Trying swaps… (a few seconds on a phone)');
  }
  const P = swapRes.base.parts;
  let h = editsHTML() + `<div class="ph-tiles">${[['Links', P.syn], ['Balance', P.bal], ['Field', P.field], ['Curve', P.curve], ['Mix', P.comp], ['Score J', swapRes.base.J]].map(([l, v]) => `<div class="ph-tile"><b>${v.toFixed(2)}</b><span>${l}</span></div>`).join('')}</div>`;
  const card = (m, k, base, plan) => {
    const why = DM.explainDelta(LAB, base, m.after);
    return `<div class="ph-card"><div><b>−${m.n} <span class="ids" data-phcard="${esc(m.cut)}">${esc(IR[m.cut].name)}</span></b></div><div><b>+${m.n} <span class="ids" data-phcard="${esc(m.add)}">${esc(IR[m.add].name)}</span></b> <span class="meta">${esc(m.add)}</span>${ownHTML(m.add, (deck.qty[m.add] || 0) + m.n)}</div>` +
      `<div class="why">${why.map(x => esc(x.text)).join('<br>')}</div><div class="ph-row"><b class="ok">${signed(m.dJ)}</b>${plan ? '' : ` <button data-try="${k}">Try</button>`}</div></div>`;
  };
  h += `<h3 class="m-h">Best single swaps</h3>` + (swapRes.moves.slice(0, 6).map((m, k) => card(m, k, swapRes.base, false)).join('') || phNote('No swap raises the score.'));
  if (swapRes.plan.length) h += `<h3 class="m-h">A ${swapRes.plan.length}-step plan</h3>` + swapRes.plan.map((m, k) => card(m, k, k ? swapRes.plan[k - 1].after : swapRes.base, true)).join('') + `<p><button data-tryplan="1">Try the plan</button></p>`;
  h += phNote('Legal cards in the Leader\'s colors and rules, ban list applied, never ranked by price. Leads to test, not verdicts: against 24 recorded cuts the cut ranking did no better than chance.');
  return h;
}
let phSwapsPending = false;

// ---------------------------------------------------------------- Cards (one card and its partners)
function phCards() {
  const need = phNeedDeck();
  if (need) return need;
  if (phCard && IR[phCard]) return phFocus(phCard);
  const ids = Object.keys(deck.qty).sort((a, b) => (IR[a].cat === 'LEADER' ? -1 : 0) - (IR[b].cat === 'LEADER' ? -1 : 0) || (IR[a].cost || 0) - (IR[b].cost || 0) || (a < b ? -1 : 1));
  return phNote('Tap a card: its strongest partners in the deck, and why they link.') +
    `<div class="ph-grid">${ids.map(i => `<button class="ph-cardbtn" data-phcard="${esc(i)}"><img src="${proxyImg(i)}" data-fallback="${officialImg(i)}" alt="" loading="lazy"><span class="ph-q">×${deck.qty[i]}</span><span class="ph-n">${esc(IR[i].name)}</span></button>`).join('')}</div>`;
}
function phFocus(id) {
  const c = IR[id];
  const inDeck = !!deck.qty[id];
  const ls = inDeck ? deckLinks().filter(l => l.e.a === id || l.e.b === id) : [];
  const by = new Map();
  for (const l of ls) {
    const o = l.e.a === id ? l.e.b : l.e.a;
    const x = by.get(o) || { id: o, w: 0, top: null };
    x.w += l.w;
    if (!x.top || Math.abs(l.w) > Math.abs(x.top.w)) x.top = l;
    by.set(o, x);
  }
  const part = [...by.values()].sort((a, b) => Math.abs(b.w) - Math.abs(a.w) || (a.id < b.id ? -1 : 1)).slice(0, 8);
  // the ego graph: the card in the middle, its partners around it; line = strongest link's type, width = weight
  const W = 360, H = 330, cx = W / 2, cy = H / 2 - 6, R = 118;
  const col = i => CARD_COLOR[(IR[i].colors || [])[0]] || '#6b7280';
  const short = s => s.length > 15 ? s.slice(0, 14) + '…' : s;
  const pos = part.map((p, k) => { const a = -Math.PI / 2 + 2 * Math.PI * k / Math.max(1, part.length); return [cx + R * Math.cos(a), cy + R * Math.sin(a) * 0.92]; });
  const maxW = Math.max(0.01, ...part.map(p => Math.abs(p.w)));
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(c.name)} and its strongest partners">`;
  part.forEach((p, k) => {
    const t = p.top.e.t;
    svg += `<line x1="${cx}" y1="${cy}" x2="${pos[k][0].toFixed(1)}" y2="${pos[k][1].toFixed(1)}" stroke="${TYPE_COLOR[t]}" stroke-width="${(1.5 + 4 * Math.abs(p.w) / maxW).toFixed(1)}"${p.w < 0 ? ' stroke-dasharray="6 4"' : ''} opacity="0.9"></line>`;
  });
  part.forEach((p, k) => {
    const [x, y] = pos[k];
    svg += `<g class="ph-node" data-phcard="${esc(p.id)}"><circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="17" fill="${col(p.id)}" stroke="#121a2b" stroke-width="3"></circle>` +
      `<text x="${x.toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="middle" class="ph-nq">${deck.qty[p.id] || ''}</text>` +
      `<text x="${x.toFixed(1)}" y="${(y + 31).toFixed(1)}" text-anchor="middle" class="ph-nl">${esc(short(IR[p.id].name))}</text></g>`;
  });
  svg += `<circle cx="${cx}" cy="${cy}" r="26" fill="${col(id)}" stroke="#f4a261" stroke-width="3"></circle><text x="${cx}" y="${cy + 5}" text-anchor="middle" class="ph-nq">${deck.qty[id] || ''}</text>` +
    `<text x="${cx}" y="${cy + 44}" text-anchor="middle" class="ph-nl ph-nc">${esc(short(c.name))}</text></svg>`;
  const types = [...new Set(part.map(p => p.top.e.t))];
  const p = CURVE.percentile(c);
  return `<p><button data-phcard="">‹ All cards</button></p>` +
    `<div class="ph-card ph-leader"><img src="${proxyImg(id)}" data-fallback="${officialImg(id)}" alt="" onclick="openModal(this.src)"><div><div class="ph-title">${esc(c.name)}</div>` +
    `<div class="meta">${esc(id)} · ${esc(c.cat)} · ${esc((c.colors || []).join('/'))}${c.cost != null ? ' · cost ' + c.cost : ''}${c.power != null ? ' · ' + c.power : ''}${c.counter ? ' · +' + c.counter + ' counter' : ''}${inDeck ? ' · ×' + deck.qty[id] + ' in the deck' : ''}</div>` +
    `<div class="meta">Roles: ${esc((c.roles || []).join(', ') || '—')}${p ? ` · stats ${pct(p.pct)} percentile for its cost` : ''}</div></div></div>` +
    (part.length ? `<div class="ph-card">${svg}<div class="ph-legend">${types.map(t => `<span><i style="background:${TYPE_COLOR[t]}"></i>${t}</span>`).join('')}${part.some(x => x.w < 0) ? '<span><i class="dash"></i>works against</span>' : ''}</div><p class="meta">Tap a partner to move to it. Line width = link weight in this deck.</p></div>` : phNote(inDeck ? 'No links to other cards in this deck.' : 'Not in this deck.')) +
    (ls.length ? `<h3 class="m-h">${ls.length} link${ls.length === 1 ? '' : 's'}</h3>` + ls.sort((a, b) => Math.abs(b.w) - Math.abs(a.w)).slice(0, 12).map(l => edgeHTML(l.e, l.w, true)).join('') : '') +
    `<h3 class="m-h">Card text</h3>${cardTextHTML(c)}`;
}

// ---------------------------------------------------------------- Packs
function phPacks() {
  if (!PK) { loadPackages().then(r => { if (r) $('status').textContent = `${PK.packages.length} packages of Standard cards`; phRender(); }); return phNote('Loading packages…'); }
  if (phPk && PK.byId.has(phPk)) return phPackage(PK.byId.get(phPk));
  let h = `<div class="ph-card"><label>Find a card <input id="ph-pk-q" value="${esc(phPkQ)}" placeholder="name or number (2+ letters)" autocomplete="off"></label><div id="ph-pk-hits">${phPkHits()}</div></div>`;
  if (Object.keys(deck.qty).length) {
    const top = PK.packages.map(p => [p, deckShare(p)]).filter(x => x[1] > 0).sort((a, b) => b[1] - a[1]).slice(0, 6);
    h += `<h3 class="m-h">${esc(deck.draft ? 'The draft' : deckLabel(deck.name) || 'This deck')} draws on</h3><ul class="ph-list">${top.map(([p, s]) => `<li><button class="ph-link" data-phpk="${esc(p.id)}">${esc(shortName(p))}</button> <b>${pct(s)}</b><div class="ph-bar"><i style="width:${(s * 100).toFixed(0)}%"></i></div></li>`).join('') || '<li class="meta">None of its cards are in a package.</li>'}</ul>`;
  }
  const best = PK.packages.slice().sort((a, b) => b.scores.strength - a.scores.strength).slice(0, 12);
  h += `<h3 class="m-h">Strongest packages</h3><ul class="ph-list">${best.map(p => `<li><button class="ph-link" data-phpk="${esc(p.id)}">${esc(shortName(p))}</button>${p.known ? '<span class="badge">known</span>' : ''} <span class="meta">${esc(p.colors.join('/'))} · ${p.size} cards · strength ${p.scores.strength.toFixed(2)}</span></li>`).join('')}</ul>`;
  return h;
}
function phPkHits() {
  const q = phPkQ.trim().toLowerCase();
  if (q.length < 2 || !PK) return '';
  const hits = Object.keys(IR).filter(i => PK.home.has(i) && (i.toLowerCase().includes(q) || IR[i].name.toLowerCase().includes(q))).slice(0, 12);
  return hits.map(i => `<button class="ph-link" data-phpk="${esc(PK.home.get(i))}">${esc(IR[i].name)} <span class="meta">${esc(i)} → ${esc(shortName(PK.byId.get(PK.home.get(i))))}</span></button>`).join('') || '<span class="meta">No card in a package matches.</span>';
}
function phPackage(p) {
  const F = pkFlowOf(p);
  const s = p.scores;
  const inDeck = i => deck.qty[i] ? ' ph-in' : '';
  return `<p><button data-phpk="">‹ Packages</button></p><div class="ph-card"><div class="ph-title">${esc(shortName(p))}${p.known ? '<span class="badge">known</span>' : ''}</div><div class="meta">${esc(p.name)} · ${pkTag(p.id)}</div>` +
    `<div class="meta">${p.size} cards · strength ${s.strength.toFixed(2)} · cohesion ${s.cohesion.toFixed(2)} · stability ${s.stability.toFixed(2)}${hasDeck() ? ` · ${pct(deckShare(p))} of your deck` : ''}</div></div>` +
    `<h3 class="m-h">From sources to payoffs</h3>` + F.cols.map((col, k) => `<div class="ph-layer"><div class="meta">Step ${k + 1}</div><div class="ph-chips">${col.map(i => `<button class="ph-chip${inDeck(i)}" data-phopen="pc:${esc(i)}">${esc(IR[i].name)} <small>${esc(i)}</small></button>`).join('')}</div>` +
      col.filter(i => phOpen.has('pc:' + i)).map(i => `<div class="ph-card">${cardTextHTML(IR[i])}</div>`).join('') + `</div>`).join('') +
    phNote('Highlighted = in your deck. Tap a card for its text.') +
    `<h3 class="m-h">Leaders</h3><ul class="ph-list">${p.leaders.slice(0, 6).map(l => `<li><img class="mini" src="${proxyImg(l.id)}" data-fallback="${officialImg(l.id)}" alt="">${esc(IR[l.id] ? IR[l.id].name : l.id)} <span class="meta">${esc(l.id)}</span>${pkLeaderMeta(l.id)} <button data-draft="${esc(l.id)}">Draft</button></li>`).join('') || '<li class="meta">No Leader plays half of it.</li>'}</ul>` +
    (p.fringe.length ? `<h3 class="m-h">Cards to look at next</h3><div class="ph-chips">${p.fringe.map(f => `<span class="ph-chip">${esc(IR[f.id] ? IR[f.id].name : f.id)}</span>`).join('')}</div>` : '');
}

// ---------------------------------------------------------------- Draft
function phDraft() {
  if (draftJob) return `<div class="ph-card"><div class="ph-title">Drafting for ${esc(IR[draftJob.L].name)}…</div><p class="meta">Adding the best card, 4 copies at a time, then trying swaps. About 10–20 seconds on a phone.</p></div>`;
  const fl = [];
  for (const f of getField('(draft)')) { const q = DECKQ.get(f.deck) || FALLBACK[f.deck]; const L = q ? leaderOfQty(Object.fromEntries(Object.keys(q).map(i => [String(i).replace(/_[pr]\d+$/, ''), 1]))) : null; if (L) fl.push({ deck: f.deck, w: f.w, leader: L }); }
  const ok = new Set(draftLeaders());
  const rank = DM.leadersVsField(META, fl).filter(x => ok.has(x.id) && x.coverage >= 0.5).slice(0, 10);
  return phNote('Leaders ranked by <b>measured</b> results against your draft field (Limitless events). Draft builds a 50-card list from the card links, balance, curve and the field\'s card-text answers: a starting point to test, not a proven list.') +
    rank.map(x => `<div class="ph-card ph-row"><img class="mini" src="${proxyImg(x.id)}" data-fallback="${officialImg(x.id)}" alt=""><div class="ph-grow"><div class="ph-title">${esc(IR[x.id] ? IR[x.id].name : x.name)}</div>` +
      `<div class="meta">${esc(x.id)} · ${esc((IR[x.id] ? IR[x.id].colors : []).join('/'))} · ${x.games} games · played ${pct(x.share)}</div></div><div class="ph-big">${pct(x.score)}</div><button data-draft="${esc(x.id)}">Draft</button></div>`).join('') +
    `<div class="ph-card"><label>Any legal Leader <input id="ph-draft-q" placeholder="name or number (2+ letters)" autocomplete="off"></label><div id="ph-draft-hits"></div></div>`;
}

// ---------------------------------------------------------------- events (phone only)
document.addEventListener('click', ev => {
  if (!phOn() || !ev.target.closest || !ev.target.closest('#ph')) return;
  const t = ev.target.closest('[data-phtab], [data-phcard], [data-phpk], [data-phopen], [data-phw], .ids[data-ids]');
  if (!t) return;
  if (t.dataset.phtab) { phTab = t.dataset.phtab; if (phTab !== 'cards') phCard = null; phRender(); window.scrollTo(0, 0); ev.stopPropagation(); return; }
  if (t.dataset.phcard !== undefined) {
    const id = t.dataset.phcard;
    phCard = id && VALID_ID.test(id) && IR[id] ? id : null;
    phTab = 'cards'; phRender(); window.scrollTo(0, 0); ev.stopPropagation(); return;
  }
  if (t.dataset.phpk !== undefined) { phPk = t.dataset.phpk && PK_ID.test(t.dataset.phpk) ? t.dataset.phpk : null; phRender(); window.scrollTo(0, 0); ev.stopPropagation(); return; }
  if (t.dataset.phopen) { const k = t.dataset.phopen; phOpen.has(k) ? phOpen.delete(k) : phOpen.add(k); phRender(); ev.stopPropagation(); return; }
  if (t.dataset.phw) { const d = +t.dataset.d || 0; setField(getField().map(f => f.deck === t.dataset.phw ? { ...f, w: Math.max(0, Math.min(1000, f.w + d)) } : f).filter(f => f.w > 0)); ev.stopPropagation(); return; }
  if (t.dataset.ids && VALID_ID.test(t.dataset.ids) && IR[t.dataset.ids]) { phCard = t.dataset.ids; phTab = 'cards'; phRender(); window.scrollTo(0, 0); ev.stopPropagation(); }
}, true);
document.addEventListener('change', ev => {
  if (!phOn()) return;
  const t = ev.target;
  if (t.id === 'ph-deck') {
    const n = t.value;
    if (NAMES.includes(n)) { nodes = []; location.hash = 'deck=' + n; loadSaved(n); phCard = null; }
    return;
  }
  if (t.id === 'ph-f-add' && NAMES.includes(t.value)) setField([...getField(), { deck: t.value, w: 10 }]);
});
document.addEventListener('input', ev => {
  if (!phOn()) return;
  if (ev.target.id === 'ph-pk-q') { phPkQ = ev.target.value; phEl('ph-pk-hits').innerHTML = phPkHits(); return; }
  if (ev.target.id === 'ph-draft-q') {
    const q = ev.target.value.trim().toLowerCase();
    const hits = q.length < 2 ? [] : draftLeaders().filter(i => i.toLowerCase().includes(q) || IR[i].name.toLowerCase().includes(q)).slice(0, 12);
    phEl('ph-draft-hits').innerHTML = hits.map(i => `<button class="ph-link" data-draft="${esc(i)}">${esc(IR[i].name)} <span class="meta">${esc(i)} · ${esc(IR[i].colors.join('/'))}</span></button>`).join('');
  }
});
