// Deck lists in OPTCGSim form, shared by index.html (Paste deck list…) and deck-lab.html.
// One card per line: "4xOP15-083", "4x OP15-083", "4 OP15-083 Spoil", "OP15-083 x4", or a bare
// "OP15-083" (1 copy). Alt-art ids (OP15-083_p1) keep their suffix here; the caller folds them onto
// the card. Blank lines and "//" / "#" comments are skipped.
const DECK_LINE = /^(?:(\d{1,2})\s*[x×*]?\s*)?([A-Z]{1,4}\d{0,3}-\d{1,4}(?:_[PR]\d{1,2})?)(?![\w-])(?:\s*[x×*]\s*(\d{1,2})\b)?/i;
// -> { entries: [{id, n}], bad: [line text] }. isValid(id) rejects ids the caller won't accept.
function parseDeckLines(text, isValid) {
  const entries = [], bad = [];
  String(text || '').split(/\r?\n/).forEach(raw => {
    const line = raw.trim();
    if (!line || /^(\/\/|#)/.test(line)) return;
    const m = line.match(DECK_LINE);
    const n = m ? Number(m[1] || m[3] || 1) : 0;
    const id = m ? m[2].toUpperCase().replace(/_([PR])(\d+)$/, (_, a, d) => `_${a.toLowerCase()}${d}`) : '';
    if (!m || (isValid && !isValid(id)) || !(n > 0)) { bad.push(line.slice(0, 60)); return; }
    entries.push({ id, n });
  });
  return { entries, bad };
}
