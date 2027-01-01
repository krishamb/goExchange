/* Apply Myself run (added 2026-12-28). The Apply Myself page (pipeline/am_cards.py) hands its list to the first job's
 * window. On each job generic.js fills the form as usual; the APPLICANT does the human check, reads it over and presses the
 * site's own Submit button; when the site confirms (or the applicant presses "Sent, next") the next job opens in the same tab.
 * Nothing is ever submitted, ticked or solved here: this file only shows where the run is and opens the next page.
 * A page belongs to the run when it is the current job's own page, a page the run already reached in this tab, or one that the
 * current job's site led to (application systems often sit on another host). Only this browser holds the list. */
function AKF_AMRUN(L) {
'use strict';
const S = L.S, W = L.W || window, clean = L.clean || (s => String(s || '').replace(/\s+/g, ' ').trim());
let TOP = true; try { TOP = window.top === window.self; } catch (e) { TOP = false; }
if (!TOP) return;
const QK = 'amq', DONE = 'done', LOG = 'runlog', FLAG = 'akf_am', SUB = 'akf_am_sub', STALE = 12 * 3600 * 1000, NEXT_S = 6;
const OK_RX = /thank(s| you)( so much| very much)?[^.!?\n]{0,25} for (applying|your (application|submission)|submitting)|\bapplication (was |has been |is |now )*(successfully )?(submitted|sent|received|complete)\b|successfully (applied|submitted)|you(['’]ve| have) (successfully )?applied|we(['’]ve| have) (received|got) your application/i;
const SUBMIT_RX = /\b(submit|send|finish|complete)\b/i;
const base = u => { try { const x = new URL(u); return x.hostname.toLowerCase() + x.pathname.replace(/\/(apply|application)?\/?$/i, '').toLowerCase(); } catch (e) { return ''; } };
const host = u => { try { return new URL(u).hostname.toLowerCase(); } catch (e) { return ''; } };
const ss = (k, v) => { try { if (v === undefined) return sessionStorage.getItem(k); sessionStorage.setItem(k, String(v)); } catch (e) {} return null; };
const doneMap = () => S.get(DONE, {}) || {};

function parse(b) {
  try {
    const d = JSON.parse(decodeURIComponent(escape(atob(String(b).replace(/-/g, '+').replace(/_/g, '/')))));
    const items = (d.items || []).filter(x => x && /^https?:\/\//i.test(x.u) && x.id).slice(0, 300)
      .map(x => ({ id: String(x.id).slice(0, 40), c: String(x.c || '').slice(0, 80), t: String(x.t || '').slice(0, 140), u: String(x.u), w: String(x.w || '').slice(0, 220),
        ...(x.y ? { y: String(x.y).slice(0, 80) } : {}),
        ...(x.z ? { z: String(x.z).slice(0, 80) } : {}),
        ...(x.v ? { v: String(x.v).slice(0, 1500) } : {}), ...(x.v2 ? { v2: String(x.v2).slice(0, 1500) } : {}),
        ...(Array.isArray(x.p) ? { p: x.p.slice(0, 4).map(t => String(t).slice(0, 80)), pd: String(x.pd || '').slice(0, 10), iv: !!x.iv, s: !!x.s } : {}) }));
    return items.length ? { run: Date.now().toString(36), items, i: 0, res: {}, at: Date.now() } : null;
  } catch (e) { return null; }
}
async function read() {   // the list from the Apply Myself page: in this window's name, or asked of the page that opened it. Never in the address: the employer's analytics would log it
  const n = String(W.name || '').match(/^akam:([A-Za-z0-9_-]+)$/), mark = /^#akam$/.test(location.hash);
  if (n) try { W.name = ''; } catch (e) {}
  if (mark) try { history.replaceState(history.state, '', location.pathname + location.search); } catch (e) {}
  if (n) return parse(n[1]);
  if (!mark || !W.opener) return null;
  return await new Promise(res => {
    const f = e => { if (e.source === W.opener && e.data && typeof e.data.akamq === 'string') { W.removeEventListener('message', f); res(parse(e.data.akamq)); } };
    W.addEventListener('message', f); try { W.opener.postMessage({ akam: 'need' }, '*'); } catch (e) {}
    setTimeout(() => { W.removeEventListener('message', f); res(null); }, 4000);
  });
}
(async () => {
let q = await read();
if (q) {   // a new list: jobs already sent from this browser are ticked on the list page and passed over
  const d = doneMap(), sent = q.items.filter(x => d['am:' + x.id]);
  for (const x of sent) { try { if (W.opener) W.opener.postMessage({ akam: 'sent', id: x.id }, '*'); } catch (e) {} }
  const first = q.items[0].id; q.items = q.items.filter(x => !d['am:' + x.id]); q.res = {};
  if (!q.items.length) return;
  S.set(QK, q); ss(FLAG, q.run);
  if (q.items[0].id !== first) { location.href = q.items[0].u; return; }
}
else { q = S.get(QK, null); if (!q || q.over || !q.items || !q.items[q.i] || Date.now() - (q.at || 0) > STALE) return; }

function mine() {
  const x = q.items[q.i]; if (!x) return false;
  if (ss(FLAG) === q.run) return true;
  const ref = host(document.referrer);
  if (base(location.href) === base(x.u) || (ref && ref !== location.hostname.toLowerCase() && (ref === host(x.u) || ref === q.host))) { ss(FLAG, q.run); return true; }
  return false;
}
if (!mine()) return;
if (q.host !== location.hostname.toLowerCase()) { q.host = location.hostname.toLowerCase(); q.at = Date.now(); S.set(QK, q); }

// ---------- the box ----------
const el = (tag, css, text) => { const e = document.createElement(tag); if (css) e.style.cssText = css; if (text != null) e.textContent = text; return e; };
const box = el('div', 'all:initial;position:fixed;right:14px;bottom:14px;z-index:2147483646;width:300px;box-sizing:border-box;padding:12px 14px;border-radius:10px;background:#0f172a;color:#e2e8f0;font:13px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.35)');
box.id = 'akf-amrun'; box.setAttribute('role', 'region'); box.setAttribute('aria-label', 'Apply Myself run');
const head = el('div', 'font:600 12px system-ui,sans-serif;color:#94a3b8'), title = el('div', 'font:600 14px/1.35 system-ui,sans-serif;margin-top:4px'), co = el('div', ''), why = el('div', 'margin-top:6px;color:#cbd5e1'), note = el('div', 'margin-top:6px;color:#86efac;font-weight:600'), row = el('div', 'display:flex;flex-wrap:wrap;gap:6px;margin-top:10px');
note.setAttribute('role', 'status'); [head, title, co, why, note, row].forEach(x => box.appendChild(x));
function buttons(list) {
  row.textContent = '';
  for (const [t, fn, main] of list) { const b = el('button', 'all:initial;cursor:pointer;padding:6px 11px;border-radius:7px;font:600 12.5px system-ui,sans-serif;' + (main ? 'background:#22c55e;color:#052e16' : 'background:#334155;color:#e2e8f0'), t); b.type = 'button'; b.onclick = fn; row.appendChild(b); }
}
const count = s => Object.values(q.res).filter(x => x === s).length;
let timer = 0, left = 0, gone = false;
function attach() { if (!box.isConnected) (document.body || document.documentElement).appendChild(box); }   // some sites replace the whole page after Submit
function show() {
  const x = q.items[q.i];
  head.textContent = `Apply Myself run: ${q.i + 1} of ${q.items.length}`; title.textContent = x.t; co.textContent = x.c; why.textContent = x.w ? 'Needs you: ' + x.w : ''; note.textContent = '';
  buttons([['Sent, next', () => next('sent'), true], ['Skip', () => next('skipped')], ['Stop', stop]]);
  attach();
}
function stop() { q.over = 'stopped'; S.set(QK, q); finish('Run stopped.'); }
function finish(t) {
  gone = true; clearInterval(timer);
  head.textContent = 'Apply Myself run'; title.textContent = t; co.textContent = `${count('sent')} sent, ${count('skipped')} skipped, ${q.items.length - Object.keys(q.res).length} not opened.`; why.textContent = 'Press Start on the Apply Myself page to go on with the rest.'; note.textContent = '';
  buttons([['Close', () => box.remove()]]);
}
function next(how) {
  if (gone) return; gone = true; clearInterval(timer);
  const x = q.items[q.i]; q.res[x.id] = how;
  if (how === 'sent') { const d = doneMap(); d['am:' + x.id] = Date.now(); S.set(DONE, d); }
  const g = S.get(LOG, []) || []; g.push({ at: new Date().toISOString(), run: 'Apply Myself', n: q.i + 1, company: x.c, title: x.t, url: x.u, result: how === 'sent' ? 'SUBMITTED (by you)' : 'SKIPPED by you', detail: '' }); S.set(LOG, g.slice(-4000));
  try { if (W.opener) W.opener.postMessage({ akam: how, id: x.id }, '*'); } catch (e) {}
  const d = doneMap(); do { q.i += 1; } while (q.items[q.i] && d['am:' + q.items[q.i].id]);   // sent in an earlier run: passed over
  q.at = Date.now(); q.host = '';
  if (!q.items[q.i]) { q.over = 'done'; q.i = q.items.length - 1; S.set(QK, q); return finish('That was the last one.'); }
  S.set(QK, q); ss(SUB, 0); note.textContent = 'Opening the next job...'; buttons([]); location.href = q.items[q.i].u;
}
// ---------- the site's own confirmation ----------
let subAt = Number(ss(SUB) || 0);
const fields = () => { let n = 0; for (const f of document.querySelectorAll('input:not([type="hidden"]):not([type="search"]):not([type="checkbox"]):not([type="radio"]), textarea, select')) { if (f.closest('#akf-gpanel')) continue; const r = f.getBoundingClientRect(); if (r.width > 20 && r.height > 8) n += 1; } return n; };   // an application form still on the page
document.addEventListener('click', e => {   // the applicant's own click on the site's submit button
  if (!e.isTrusted) return;
  const p = (e.composedPath && e.composedPath()) || [e.target]; if (p.includes(box)) return;
  const b = p.find(n => n && n.nodeType === 1 && n.matches && n.matches('button, input[type="submit"], input[type="button"], a, [role="button"]'));
  const t = b ? clean(b.value || b.innerText || b.textContent || b.getAttribute('aria-label') || '') : '';
  if (SUBMIT_RX.test(t) || (/\bapply\b/i.test(t) && fields() > 1)) { subAt = Date.now(); ss(SUB, subAt); }   // "Apply" on the posting itself only opens the form
}, true);
function words() {   // what a person can read on the page (a script's own text, which often holds "thank you for applying", does not count), web components included
  const out = [(document.body && document.body.innerText) || ''];
  const walk = (root, n) => { if (n < 6) for (const e of root.querySelectorAll('*')) if (e.shadowRoot) { for (const k of e.shadowRoot.children) if (!/^(style|script|template|link)$/i.test(k.tagName)) out.push(k.innerText || ''); walk(e.shadowRoot, n + 1); } };
  try { walk(document, 0); } catch (e) {}
  const t = out.join('\n'); return box.isConnected ? t.split(box.innerText).join(' ') : t;
}
const fresh = () => subAt && Date.now() - subAt < 10 * 60000;
const before = !fresh() && OK_RX.test(words());   // the phrase is in the posting itself: it proves nothing on this page
function confirmed() { return !!fresh() && !before && fields() < 2 && OK_RX.test(words()); }
let held = false;
function countdown() {
  left = NEXT_S; clearInterval(timer);
  buttons([['Next now', () => next('sent'), true], ['Stay here', () => { held = true; clearInterval(timer); show(); watch(); }]]);
  const say = () => { attach(); note.textContent = `The site confirms it. Next job in ${left} s.`; }; say();
  timer = setInterval(() => { left -= 1; if (left <= 0) next('sent'); else say(); }, 1000);
}
function watch() { clearInterval(timer); timer = setInterval(() => { if (gone) return clearInterval(timer); if (!held && confirmed()) countdown(); else attach(); }, 1000); }
show(); watch();
window.__AKF_AMRUN = { state: () => q, next, confirmed };
})().catch(e => { try { console.warn('apply myself run:', e); } catch (x) {} });
}
