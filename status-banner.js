/* Shows a red banner at the top of the page while a nightly scraper is broken or failing.
   Reads data/scraper-status.json (written by scripts/scraper_status.py in the nightly job).
   "broken" = the source page changed structure and the scraper must be rewritten (always shown);
   "failed" = could not update, usually temporary (shown once it has lasted more than a day). */
(async () => {
  let data;
  try {
    const res = await fetch('data/scraper-status.json', { cache: 'no-cache' });
    if (!res.ok) return;
    data = await res.json();
  } catch (e) { return; }
  const today = new Date().toISOString().slice(0, 10);
  const daysSince = d => (/^\d{4}-\d{2}-\d{2}$/.test(d || '') ? (new Date(today) - new Date(d)) / 86400000 : 0);
  const bad = Object.values((data && data.scrapers) || {}).filter(e =>
    e && (e.state === 'broken' || (e.state === 'failed' && daysSince(e.since) >= 1)));
  if (!bad.length) return;

  const box = document.createElement('div');
  box.setAttribute('role', 'alert');
  box.style.cssText = 'background:#3a1214;border:2px solid #f85149;color:#ffdcd7;border-radius:10px;' +
    'padding:10px 14px;margin:0 0 14px;font:14px/1.45 system-ui,sans-serif;';
  const head = document.createElement('div');
  head.style.cssText = 'font-weight:700;color:#ff7b72;margin-bottom:4px;';
  head.textContent = bad.some(e => e.state === 'broken')
    ? '🛑 A data source changed and its scraper needs to be rewritten'
    : '⚠️ The nightly update has been failing';
  box.appendChild(head);
  bad.forEach(e => {
    const line = document.createElement('div');
    line.textContent = `${e.state === 'broken' ? 'BROKEN' : 'FAILING'}: ${e.name || 'unknown source'} (since ${e.since || '?'}). ` +
      `${e.message || ''} Showing the last good data${e.lastOk ? ' from ' + e.lastOk : ''}.`;
    box.appendChild(line);
  });
  const foot = document.createElement('div');
  foot.style.cssText = 'margin-top:4px;color:#ffb4ac;font-size:0.9em;';
  foot.textContent = 'Details are in the latest "Update Cards CSV and Rules" run on GitHub Actions.';
  box.appendChild(foot);
  document.body.insertBefore(box, document.body.firstChild);
})();
