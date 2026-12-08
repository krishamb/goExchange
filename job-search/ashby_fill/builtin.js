/* Built In Click Run (added 2026-12-03; applicant: "Please apply to all the builtin platform jobs ... Why can't you apply
 * automatically"). Built In only lists jobs: its Apply button (/job/<slug>/<id>?handler=ApplyRedirect) sends a SIGNED-IN
 * visitor to the employer's own posting (signed out it only answers ?applyRequired=true). So this runs in the applicant's own
 * Chrome, where they are signed in to Built In, never from the cloud.
 * - The run page (pipeline/rows_bi_clickrun.py, contact-free) hands the list over in the URL hash (#akfbi=...). This tab is the
 *   CONTROLLER: it opens each job's Apply link in ONE second tab (window name "akf-bichild"), one job at a time.
 * - When the second tab lands on an Ashby or Lever posting, core.js (biLanding) turns it into a one-job auto batch: the
 *   usual filler fills it and submits ONLY when every required question is answered by the rules, pauses on CAPTCHAs, paced.
 * - A Greenhouse posting becomes a one-job Greenhouse Click Run (ghrun.js: submitted only when complete, security codes from
 *   the Gmail tab). Any other site (Workday, iCIMS, company pages ...) is recorded with its employer link and the run moves
 *   on; the generic filler still fills those forms but never submits them. Signed out of Built In -> the run pauses.
 * - "Copy summary" gives the applicant the results and the employer links to paste back into the chat.
 * 2026-12-08 (applicant: "Built in does not populate"): Built In no longer needs a sign-in. Its Apply link sends a visitor
 *   it does not recognise to ?applyRequired=true, a First name / Last name / Email form ("Continue") that saves the visitor
 *   (?handler=HandleSaveNewUser) and only then opens the employer's page. The second tab answers that form once from the
 *   filler (name from the rules, email from Setup in this browser), the same request Built In's own Continue button sends,
 *   then follows the Apply link in the same tab. Each job now opens in its own tab ("akf-bichild:<job>"): a submitted job's
 *   tab closes, every other job's tab stays open with its form filled (the generic filler) for the applicant to finish. */
function AKF_BUILTIN(L) {
'use strict';
const S = L.S, sleep = L.sleep;
let TOP = true; try { TOP = window.top === window.self; } catch (e) { TOP = false; }
if (!TOP) return;
const QK = 'biq', HK = 'bihop', CHILD = 'akf-bichild', JOB_RX = /^https:\/\/(www\.)?builtin\.com\/job\/[^/?#]+\/(\d{4,})\/?$/;
const HOP_WAIT = 40000, ATS_WAIT = 9 * 60000;   // no landing report in 40 s: a site the filler does not run on; an Ashby / Lever job gets 9 min

// ---------- a job's tab: answer Built In's name / email step, or report what Built In showed instead of an employer page ----------
let OPENED = false; try { OPENED = !!window.opener; } catch (e) { OPENED = true; }
const NM = String(window.name || '');
async function identify(h) {   // Built In's ?applyRequired=true form: first name, last name, email -> HandleSaveNewUser, then the Apply link again
  const NAME = String((L.R && L.R.PROFILE && L.R.PROFILE.name) || '').replace(/\s+/g, ' ').trim();
  const first = NAME.split(' ')[0] || '', last = NAME.split(' ').slice(1).join(' '), email = String((L.me() || {}).email || '').trim();
  const put = (sel, v) => { try { const e = document.querySelector(sel); if (!e || !v) return; if (L.setValue) L.setValue(e, v); else e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); } catch (x) {} };
  const fillVisible = () => { put('#first-name', first); put('#last-name', last); put('#user-email', email); };   // so the form shows what to send
  const stop = (why, msg) => { const x = S.get(HK, h); if (x.id !== h.id) return; x.state = 'identity'; x.why = why; x.msg = msg; x.url = location.href.split('#')[0]; x.host = location.hostname; S.set(HK, x); };
  if (!first || !last || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { await sleep(800); fillVisible(); return stop('noid', 'Built In asks for your name and email before it shows the employer link, and the filler has no email saved in this browser yet: open any Ashby job page, save your email in the filler\'s "Setup (once)", then press Resume'); }
  if (h.idTried) { await sleep(800); fillVisible(); return stop('idfail', 'Built In still asks for your name and email: the form in the job\'s tab is filled; press Continue there once, close the extra tab Built In opens, then press Resume here'); }
  h.idTried = 1; h.at = Date.now(); S.set(HK, h);
  try {
    const r = await fetch(new URL('?handler=HandleSaveNewUser', location.href).toString(), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ firstName: first, lastName: last, email }), credentials: 'same-origin' });
    let j = null; try { j = await r.json(); } catch (e) {}
    if (j && j.status === 'success') {
      try { localStorage.setItem('profile', JSON.stringify({ firstName: first, lastName: last, email, subjectId: (j.user && j.user.subjectId) || '' })); } catch (e) {}   // as Built In's own Continue does
      const x = S.get(HK, h); if (x.id === h.id) { x.at = Date.now(); x.idOk = 1; S.set(HK, x); }
      location.replace(location.pathname + '?handler=ApplyRedirect');   // the Apply link again, now as a known visitor, in this tab
      return;
    }
    await sleep(500); fillVisible();
    return stop('idfail', 'Built In did not take the name / email (' + ((j && j.errors && Object.values(j.errors).filter(Boolean).join(', ')) || ('HTTP ' + r.status)) + '): check the form in the job\'s tab, press Continue there, close the extra tab it opens, then press Resume here');
  } catch (e) { await sleep(500); fillVisible(); return stop('idfail', 'Built In\'s name / email step failed (' + ((e && e.message) || e) + '): press Continue in the job\'s tab, close the extra tab it opens, then press Resume here'); }
}
if (NM.startsWith(CHILD) || (OPENED && (S.get(HK, null) || {}).state === 'hop')) {
  const h = S.get(HK, null);
  // only the CURRENT job's tab reports (a job tab left open for the applicant keeps its own name and never answers for another job)
  if (h && h.state === 'hop' && Date.now() - h.at < 90000 && (!NM.startsWith(CHILD) || NM === CHILD || NM === CHILD + ':' + h.id)) {
    const html = document.documentElement.innerHTML || '';
    if (/[?&]applyRequired=true/.test(location.search) || /"isApplyIdentityRequired":true/.test(html)) { identify(h); return; }
    if (/\/(auth|login|signin)\b/i.test(location.pathname)) h.state = 'signin';
    else if (/"isEasyApply":true/.test(html)) h.state = 'easyapply';
    else h.state = 'builtin';
    h.url = location.href.split('#')[0]; h.host = location.hostname; S.set(HK, h);
  }
  return;
}

// ---------- the controller tab ----------
let child = null, running = false;
const now = () => Date.now();
function readHash() {
  const m = location.hash.match(/akfbi=([A-Za-z0-9_\-]+)/);
  if (!m) return null;
  history.replaceState(null, '', location.pathname + location.search);
  try {
    const d = JSON.parse(decodeURIComponent(escape(atob(m[1].replace(/-/g, '+').replace(/_/g, '/')))));
    const items = (d.items || []).filter(x => x && JOB_RX.test(String(x.u || '').split('?')[0]))
      .map(x => { const u = String(x.u).split('?')[0].replace(/\/$/, ''); return { c: String(x.c || '').slice(0, 80), t: String(x.t || '').slice(0, 120), u, id: 'bi' + u.match(JOB_RX)[2] }; });
    if (!items.length) return null;
    const pace = Array.isArray(d.pace) && d.pace.length === 2 ? d.pace.map(Number).map(x => Math.max(1000, Math.min(300000, x || 0))) : null;
    return { name: String(d.name || 'Built In').slice(0, 60), items, i: 0, results: {}, pace, started: now() };
  } catch (e) { return null; }
}
function el(tag, attrs, text) { const e = document.createElement(tag); Object.assign(e, attrs || {}); if (text != null) e.textContent = text; return e; }
function panel() {
  let p = document.getElementById('akf-bipanel');
  if (p) return p;
  p = el('div', { id: 'akf-bipanel' });
  p.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:2147483647;width:360px;max-height:60vh;overflow:auto;background:#fff;color:#111;border:2px solid #2b6cb0;border-radius:10px;padding:10px;font:13px/1.4 system-ui,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.25)';
  p.appendChild(el('div', { id: 'akf-bititle' }, 'Built In Click Run · v' + L.VERSION));
  p.firstChild.style.cssText = 'font-weight:700;margin-bottom:6px';
  p.appendChild(el('div', { id: 'akf-bistatus' }));
  p.lastChild.style.cssText = 'white-space:pre-wrap';
  p.appendChild(el('div', { id: 'akf-bibtns' }));
  p.lastChild.style.cssText = 'margin-top:8px;display:flex;flex-wrap:wrap;gap:6px';
  document.body.appendChild(p);
  return p;
}
function status(t) { panel(); document.getElementById('akf-bistatus').textContent = t; }
function buttons(list) {
  panel(); const b = document.getElementById('akf-bibtns'); b.textContent = '';
  for (const [label, fn] of list) { const x = el('button', { type: 'button' }, label); x.style.cssText = 'padding:4px 8px;border:1px solid #2b6cb0;border-radius:6px;background:#ebf4ff;cursor:pointer'; x.onclick = fn; b.appendChild(x); }
}
const LABEL = { submitted: 'SUBMITTED', unconfirmed: 'clicked Submit, no confirmation', needs: 'needs you (unanswered question)', captcha: 'CAPTCHA - not submitted',
  blocked: 'blocked by the site', closed: 'job closed', stuck: 'stuck - skipped', already: 'already submitted earlier', external: 'other site - employer link recorded',
  unknown: 'other site (filler not active there)', easyapply: 'Built In Easy Apply - apply yourself', builtin: 'no employer link on Built In', skipped: 'skipped by you' };
function summaryText(q) {
  const r = q.items.map(x => Object.assign({ c: x.c, t: x.t, u: x.u }, (q.results || {})[x.id] || { status: 'not started' }));
  const lines = [`Built In Click Run "${q.name}" (${r.length} jobs) ${q.done ? 'finished' : q.stopped ? 'stopped' : 'so far'}:`];
  for (const x of r) lines.push(`${x.status} | ${x.c} | ${x.t} | ${x.url || '-'} | ${x.u}`);
  return lines.join('\n');
}
function counts(q) { const c = {}; Object.values(q.results || {}).forEach(x => { c[x.status] = (c[x.status] || 0) + 1; }); return Object.entries(c).map(([k, v]) => `${v} ${LABEL[k] || k}`).join('\n'); }
function copySummary() {
  const q = S.get(QK, null); if (!q) return;
  const t = summaryText(q);
  try { navigator.clipboard.writeText(t).then(() => alert('Summary copied. Paste it into the chat.'), () => prompt('Copy this summary:', t)); } catch (e) { prompt('Copy this summary:', t); }
}
function show(q) {
  const cur = q.items[q.i];
  status(`${q.done ? 'Finished' : q.stopped ? 'Stopped: ' + q.stopped : q.paused ? 'PAUSED: ' + q.paused : 'Running'} - job ${Math.min(q.i + 1, q.items.length)} of ${q.items.length}` +
    (cur && !q.done ? `\n${cur.c} - ${cur.t}` : '') + (Object.keys(q.results || {}).length ? `\n\n${counts(q)}` : '') +
    (q.done ? '' : '\n\nKeep this tab open; applications open in the second tab.'));
  const b = [];
  if (!q.done && !q.stopped) b.push(q.paused || !running ? ['Resume', () => resume()] : ['Pause', () => { const x = S.get(QK, q); x.paused = 'by you'; S.set(QK, x); }]);
  if (!q.done && !q.stopped) b.push(['Skip this job', () => { const x = S.get(QK, q); x.skip = x.i; S.set(QK, x); }]);
  if (!q.done && !q.stopped) b.push(['Stop', () => { const x = S.get(QK, q); x.stopped = 'by you'; S.set(QK, x); show(x); }]);
  b.push(['Copy summary', copySummary]);
  if (q.done || q.stopped) b.push(['Clear', () => { S.set(QK, null); status('Cleared.'); buttons([]); }]);
  buttons(b);
}
function openChild(url, id) {   // each job in its own tab (a Resume of the same job reuses that job's tab)
  child = window.open(url, CHILD + ':' + id);
  return !!child;
}
function closeChild() { try { if (child && !child.closed) child.close(); } catch (e) {} }
function record(q, item, res) { q.results = q.results || {}; q.results[item.id] = Object.assign({ c: item.c, t: item.t, u: item.u, at: now() }, res); }
async function resume() {
  const q = S.get(QK, null); if (!q || q.done || q.stopped) return;
  q.paused = null; S.set(QK, q);
  if (!running) loop();
}
async function loop() {
  running = true;
  try {
    for (;;) {
      let q = S.get(QK, null);
      if (!q || q.done || q.stopped || q.paused) { if (q) show(q); break; }
      if (q.i >= q.items.length) { q.done = true; S.set(QK, q); show(q); L.notify && L.notify(`Built In Click Run finished: ${counts(q).replace(/\n/g, ', ')}`); break; }
      const item = q.items[q.i];
      const hop = { id: item.id, i: q.i, c: item.c, t: item.t, at: now(), state: 'hop', pace: q.pace || null };
      S.set(HK, hop); show(q);
      if (!openChild(item.u + '?handler=ApplyRedirect', item.id)) { q.paused = 'Chrome blocked the job\'s tab: click the pop-up icon in the address bar, choose "Always allow pop-ups from builtin.com", then Resume'; S.set(QK, q); show(q); break; }
      let res = null; const t0 = now(); let landedAt = 0;
      while (!res) {
        await sleep(1000);
        const x = S.get(QK, q);
        if (x.stopped || x.paused) { q = x; break; }
        if (x.skip === q.i) { res = { status: 'skipped' }; x.skip = null; S.set(QK, x); break; }
        let h = S.get(HK, hop);
        if (h.id !== item.id) h = hop;
        if (h.state === 'signin') { q = S.get(QK, q); q.paused = 'Built In asks you to sign in: sign in to Built In in the job\'s tab, then press Resume'; S.set(QK, q); break; }
        if (h.state === 'identity') { q = S.get(QK, q); q.paused = h.msg || 'Built In asks for your name and email in the job\'s tab: fill it, press Continue, close the extra tab it opens, then press Resume'; S.set(QK, q); break; }
        if (h.state === 'easyapply' || h.state === 'builtin') { res = { status: h.state, url: h.url }; break; }
        if (h.state === 'external') { await sleep(2500); res = { status: 'external', url: h.url, host: h.host }; break; }
        if (h.state === 'result') { res = Object.assign({ url: h.url }, h.res || { status: 'already' }); break; }
        if (h.state === 'ats') {
          if (!landedAt) landedAt = now();
          const qq = S.get(h.kind === 'greenhouse' ? 'ghq' : 'queue', null);
          if (qq && qq.bi === item.id && (qq.done || qq.stopped)) { const r = Object.values(qq.results || {})[0] || { status: 'unknown', why: 'no result recorded' }; res = Object.assign({}, r, { url: h.url }); break; }
          if (now() - landedAt > ATS_WAIT) { res = { status: 'stuck', url: h.url, why: 'no result in 9 minutes' }; break; }
          continue;
        }
        if (h.state === 'hop' && now() - t0 > HOP_WAIT) { res = { status: 'unknown', why: 'the Apply link led to a site the filler does not run on' }; break; }
        try { if (child && child.closed) { q = S.get(QK, q); q.paused = 'the job\'s tab was closed: press Resume to reopen it'; S.set(QK, q); break; } } catch (e) {}
      }
      if (!res) { show(S.get(QK, q)); break; }   // paused or stopped
      q = S.get(QK, q); record(q, item, res); q.i += 1; S.set(QK, q); show(q);
      if (/^(submitted|already)$/.test(res.status)) closeChild();   // done: close its tab; every other job's tab stays open (filled form / employer page) for you
      child = null;
      const gap = 3000 + Math.floor(Math.random() * 4000);   // a few seconds between Built In requests
      await sleep(gap);
    }
  } finally { running = false; const q = S.get(QK, null); if (q) show(q); }
}

const hq = readHash();
if (hq) {
  const n = hq.items.length;
  const ok = confirm(`Built In Click Run (filler v${L.VERSION}): ${n} Built In job${n > 1 ? 's' : ''}.\n\nThis tab stays open and opens each job's Apply link in its own tab, one at a time. When Built In asks for your name and email, the filler answers it (email from Setup).\n` +
    `- Ashby / Lever / Greenhouse: filled and SUBMITTED automatically, only when every required question is answered by your rules (Greenhouse security codes are read from your Gmail tab); a submitted job's tab closes.\n- Other sites: the form is filled where the filler runs and the tab STAYS OPEN for you to check and submit; the employer link is recorded.\n\n` +
    hq.items.slice(0, 15).map(x => `• ${x.c} - ${x.t}`).join('\n') + (n > 15 ? `\n...and ${n - 15} more` : '') + '\n\nStart?');
  if (ok) { S.set(QK, hq); loop(); }
} else {
  const q = S.get(QK, null);
  if (q && !q.done && !q.stopped) { q.paused = q.paused || 'this tab was reloaded'; S.set(QK, q); show(q); }
  else if (q) show(q);
}
}
