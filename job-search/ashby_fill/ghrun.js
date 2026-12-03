/* Greenhouse Click Run (added 2026-12-03; applicant: "Why are you not applying to greenhouse Jobs like before ?" / "Too many
 * greenhouse jobs I have to apply manually"). The cloud Greenhouse bot (tools/apply.py) cannot run until the private files
 * lost in the 2026-11-28 container reset come back, so the applicant's own Chrome does it, exactly like the Ashby / Lever
 * Click Run: the run page (pipeline/rows_gh_clickrun.py, contact-free) hands the list over in the URL hash (#akfgh=...);
 * each job opens as Greenhouse's hosted application form (boards.greenhouse.io/embed/job_app?for=<board>&token=<id>, which
 * never redirects to a company site), generic.js fills it with the same rules and the resume kept in this browser, and the
 * form is SUBMITTED ONLY when no required field is left and no question is waiting for the applicant. A CAPTCHA or an email
 * security code pauses for the applicant (3 min, desktop notification), then the run moves on. Random 5-50 s before each
 * submission (the run page can set its own pace); one job per page load; never the same job twice (the 'done' map). */
function AKF_GHRUN(L) {
'use strict';
const S = L.S, sleep = L.sleep, clean = L.clean || (s => String(s || '').replace(/\s+/g, ' ').trim());
let TOP = true; try { TOP = window.top === window.self; } catch (e) { TOP = false; }
if (!TOP || !/(^|\.)greenhouse\.io$/.test(location.hostname)) return;
const QK = 'ghq', DONE = 'done';
const PACE = [5000, 50000], CAPTCHA_WAIT = 3 * 60000, STUCK = 4 * 60000;
const OK_RX = /thank you for (applying|your application|your interest)|application (has been |was )?(successfully )?(submitted|received)|we('|’)ve received your application|successfully submitted|your application is (now )?complete/i;
const CLOSED_RX = /no longer (open|accepting|available)|job (is )?(closed|not found)|position (has been )?(filled|closed)|page you('|’)re looking for|couldn('|’)t find|does not exist|404/i;
const ERR_RX = /(this field is required|can('|’)t be blank|is required|please (complete|fill|select|enter)|there (was|were) (an )?errors?)/i;

function jobId(u) { const m = String(u || '').match(/[?&](?:token|gh_jid)=(\d{5,})|\/jobs\/(\d{5,})/); return m ? (m[1] || m[2]) : null; }
const pageId = jobId(location.href);
const doneMap = () => S.get(DONE, {}) || {};
const markDone = id => { const d = doneMap(); d['gh' + id] = Date.now(); S.set(DONE, d); };
const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); const cs = getComputedStyle(el); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none'; };
const txt = el => clean((el && (el.innerText || el.textContent)) || '');

function readHash() {
  const m = location.hash.match(/akfgh=([A-Za-z0-9_\-]+)/);
  if (!m) return null;
  history.replaceState(null, '', location.pathname + location.search);
  try {
    const d = JSON.parse(decodeURIComponent(escape(atob(m[1].replace(/-/g, '+').replace(/_/g, '/')))));
    const items = (d.items || []).filter(x => x && /^https:\/\/(boards|job-boards)(\.eu)?\.greenhouse\.io\//.test(x.u) && jobId(x.u))
      .map(x => ({ c: String(x.c || '').slice(0, 80), t: String(x.t || '').slice(0, 120), u: String(x.u), id: jobId(x.u) }));
    if (!items.length) return null;
    const pace = Array.isArray(d.pace) && d.pace.length === 2 ? d.pace.map(Number).map(x => Math.max(1000, Math.min(300000, x || 0))) : null;
    return { name: String(d.name || 'Greenhouse').slice(0, 60), items, i: 0, results: {}, pace, started: Date.now() };
  } catch (e) { return null; }
}
// ---------- panel ----------
function panel() {
  let p = document.getElementById('akf-ghpanel'); if (p) return p;
  p = document.createElement('div'); p.id = 'akf-ghpanel';
  p.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:2147483647;width:360px;max-height:55vh;overflow:auto;background:#fff;color:#111;border:2px solid #2f855a;border-radius:10px;padding:10px;font:13px/1.4 system-ui,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.25)';
  p.innerHTML = '<div style="font-weight:700;margin-bottom:6px">Greenhouse Click Run · v' + L.VERSION + '</div><div id="akf-ghstatus" style="white-space:pre-wrap"></div><div id="akf-ghbtns" style="margin-top:8px;display:flex;flex-wrap:wrap;gap:6px"></div>';
  document.body.appendChild(p); return p;
}
function status(t) { panel(); document.getElementById('akf-ghstatus').textContent = t; }
function buttons(list) {
  panel(); const b = document.getElementById('akf-ghbtns'); b.textContent = '';
  for (const [label, fn] of list) { const x = document.createElement('button'); x.type = 'button'; x.textContent = label; x.style.cssText = 'padding:4px 8px;border:1px solid #2f855a;border-radius:6px;background:#f0fff4;cursor:pointer'; x.onclick = fn; b.appendChild(x); }
}
const LABEL = { submitted: 'SUBMITTED', unconfirmed: 'clicked Submit, no confirmation', needs: 'needs you', captcha: 'CAPTCHA / security code - not submitted', closed: 'job closed',
  stuck: 'stuck - skipped', already: 'already submitted earlier', skipped: 'skipped by you', error: 'error' };
function counts(q) { const c = {}; Object.values(q.results || {}).forEach(x => { c[x.status] = (c[x.status] || 0) + 1; }); return Object.entries(c).map(([k, v]) => `${v} ${LABEL[k] || k}`).join('\n'); }
function summaryText(q) {
  const lines = [`Greenhouse Click Run "${q.name}" (${q.items.length} jobs) ${q.done ? 'finished' : q.stopped ? 'stopped' : 'so far'}:`];
  for (const x of q.items) { const r = (q.results || {})[x.id] || { status: 'not started' }; lines.push(`${r.status}${r.why ? ' (' + r.why.slice(0, 80) + ')' : ''} | ${x.c} | ${x.t} | ${x.u}`); }
  return lines.join('\n');
}
function copySummary() { const q = S.get(QK, null); if (!q) return; const t = summaryText(q); try { navigator.clipboard.writeText(t).then(() => alert('Summary copied. Paste it into the chat.'), () => prompt('Copy this summary:', t)); } catch (e) { prompt('Copy this summary:', t); } }
function controls(q, extra) {
  const b = (extra || []).slice();
  if (!q.done && !q.stopped) b.push(['Stop', () => { const x = S.get(QK, q); x.stopped = 'by you'; S.set(QK, x); status('Stopped. ' + counts(x)); controls(x); }]);
  b.push(['Copy summary', copySummary]);
  if (q.done || q.stopped) b.push(['Clear', () => { S.set(QK, null); status('Cleared.'); buttons([]); }]);
  buttons(b);
}
// ---------- one job ----------
function form() { return document.querySelector('#application_form, form#application-form, form[action*="applications"], form[class*="application"], #application form, form') }
function submitButton(f) {
  const scope = f || document;
  const cands = [...scope.querySelectorAll('button, input[type=submit], input[type=button]')].filter(vis);
  return cands.find(b => /^(submit( application)?|apply|send application)$/i.test(clean(b.value || txt(b)))) || cands.find(b => b.type === 'submit' && /submit/i.test(clean(b.value || txt(b))));
}
function requiredLeft(f) {
  const left = [];
  for (const el of (f || document).querySelectorAll('input, select, textarea')) {
    if (el.type === 'hidden' || el.disabled) continue;
    const req = el.required || el.getAttribute('aria-required') === 'true';
    if (!req) continue;
    if (el.type === 'radio' || el.type === 'checkbox') { if (el.name && (f || document).querySelector(`input[name="${CSS.escape(el.name)}"]:checked`)) continue; }
    else if (el.type === 'file') { if (el.files && el.files.length) continue; }
    else if (clean(el.value)) continue;
    if (!vis(el) && el.type !== 'file' && el.type !== 'radio' && el.type !== 'checkbox') continue;
    const lab = (el.labels && el.labels[0] && txt(el.labels[0])) || el.getAttribute('aria-label') || el.name || 'a required field';
    left.push(lab.slice(0, 80));
  }
  return [...new Set(left)];
}
function challenge() {   // a visible CAPTCHA challenge or an email security-code box
  const fr = [...document.querySelectorAll('iframe[src*="recaptcha"][src*="bframe"], iframe[src*="hcaptcha"], iframe[src*="challenges.cloudflare"]')].find(vis);
  if (fr) return 'CAPTCHA';
  const code = [...document.querySelectorAll('input')].find(i => vis(i) && /security code|verification code|enter the code/i.test(((i.labels && i.labels[0] && txt(i.labels[0])) || i.getAttribute('aria-label') || i.placeholder || '')));
  return code ? 'email security code' : '';
}
function codeInputs() {   // the security-code box (one input, or one box per character)
  const all = [...document.querySelectorAll('input')].filter(i => vis(i) && i.type !== 'hidden' && i.type !== 'file');
  const lab = i => ((i.labels && i.labels[0] && txt(i.labels[0])) || i.getAttribute('aria-label') || i.placeholder || i.name || i.id || '');
  const one = all.filter(i => /security|verification|code/i.test(lab(i)) && !/zip|postal|country|area/i.test(lab(i)));
  if (one.length) return one;
  return all.filter(i => Number(i.maxLength) === 1);
}
function setVal(el, v) {
  try { el.focus(); } catch (e) {}
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  set.call(el, v);
  el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true }));
  try { el.blur(); } catch (e) {}
}
async function waitResult(ms) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    await sleep(1000);
    const body = document.body ? document.body.innerText || '' : '';
    if (OK_RX.test(body) || /\/confirmation\b/.test(location.pathname)) return { status: 'submitted', why: (body.match(OK_RX) || ['confirmation page'])[0] };
    const ch = challenge(); if (ch) return { status: 'challenge', why: ch };
  }
  return null;
}
async function applyHere(q, item) {
  status(`Job ${q.i + 1} of ${q.items.length}\n${item.c} - ${item.t}\nFilling...`);
  if (doneMap()['gh' + item.id]) return { status: 'already' };
  for (let i = 0; i < 20 && !form(); i++) await sleep(500);
  const body = document.body ? document.body.innerText || '' : '';
  const f = form();
  if (!f || (!f.querySelector('input') && CLOSED_RX.test(body))) return { status: 'closed', why: (body.match(CLOSED_RX) || ['no application form'])[0] };
  const G = window.__AKF_GENERIC;
  if (!G || typeof G.fill !== 'function') return { status: 'error', why: 'the form filler did not load' };
  let rep = null;
  for (let i = 0; i < 3; i++) { rep = (await G.fill({ manual: true })) || rep; await sleep(1500); }   // the resume upload can add fields: fill again (a question the rules do not answer may stay empty only if it is optional)
  const last = window.__AKF_GLAST || {};
  const left = [...new Set((last.left || []).concat(requiredLeft(f)))];
  if (last.resume && /not set up|yourself/i.test(last.resume)) return { status: 'needs', why: 'resume: ' + last.resume };
  if (left.length) return { status: 'needs', why: 'required: ' + left.slice(0, 4).join('; ') };
  const btn = submitButton(f);
  if (!btn) return { status: 'needs', why: 'no Submit button found' };
  const [pMin, pMax] = q.pace || PACE; const ms = Math.round(pMin + Math.random() * (pMax - pMin)); const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    if (S.get(QK, q).stopped) return { status: 'skipped', why: 'stopped by you' };
    status(`Job ${q.i + 1} of ${q.items.length}\n${item.c} - ${item.t}\nForm complete. Submitting in ${Math.ceil((ms - (Date.now() - t0)) / 1000)} s (random ${Math.round(pMin / 1000)}-${Math.round(pMax / 1000)} s)`);
    await sleep(1000);
  }
  if (requiredLeft(f).length) return { status: 'needs', why: 'a required field emptied before submitting' };
  btn.click();
  let res = await waitResult(45000);
  if (res && res.status === 'challenge' && /code/.test(res.why)) {   // Greenhouse emailed a security code: read it from the Gmail tab (gmailcode.js)
    const req = { at: Date.now(), company: item.c, id: item.id };
    S.set('ghcode_req', req);
    const t1 = Date.now(); let code = null;
    while (Date.now() - t1 < 160000 && !code) {
      status(`Job ${q.i + 1} of ${q.items.length}\n${item.c} - ${item.t}\nSecurity code: reading it from your Gmail tab (${Math.round((Date.now() - t1) / 1000)} s; keep one Gmail tab open in this Chrome)...`);
      await sleep(2000);
      const c = S.get('ghcode', null); if (c && c.req === req.at && c.code) code = c.code;
    }
    S.set('ghcode_req', null);
    const box = codeInputs();
    if (code && box.length) {
      if (box.length > 1 && box.every(x => Number(x.maxLength) === 1)) box.forEach((x, i) => setVal(x, code[i] || ''));
      else setVal(box[0], code);
      await sleep(1200);
      const b2 = submitButton(form()) || btn;
      if (b2 && b2.isConnected) b2.click();
      const r2 = await waitResult(45000);
      if (r2 && r2.status === 'submitted') return Object.assign(r2, { why: r2.why + ' (security code from Gmail)' });
      res = r2 && r2.status === 'challenge' ? r2 : { status: 'challenge', why: 'email security code (the code from Gmail was not accepted)' };
    } else res = { status: 'challenge', why: code ? 'email security code (no code box found)' : 'email security code (no code in Gmail within 2.5 min: is a Gmail tab open?)' };
  }
  if (res && res.status === 'challenge') {
    L.notify && L.notify(`Greenhouse ${item.c}: ${res.why} - finish it and click Submit (3 min)`);
    status(`Job ${q.i + 1} of ${q.items.length}\n${item.c} - ${item.t}\n${res.why.toUpperCase()}: complete it and click Submit. Waiting up to 3 min...`);
    const t1 = Date.now(); let ok = null;
    while (Date.now() - t1 < CAPTCHA_WAIT && !ok) { await sleep(2000); const b = document.body.innerText || ''; if (OK_RX.test(b) || /\/confirmation\b/.test(location.pathname)) ok = { status: 'submitted', why: 'after your check', by: 'you' }; }
    return ok || { status: 'captcha', why: res.why };
  }
  if (res) return res;
  const b2 = document.body.innerText || '';
  if (ERR_RX.test(b2) && requiredLeft(f).length) return { status: 'needs', why: 'the form reported: ' + (b2.match(ERR_RX) || [''])[0] };
  return { status: 'unconfirmed', why: 'clicked Submit, no confirmation within 45 s' };
}
function next(q) {
  q = S.get(QK, q);
  if (q.stopped) { status('Stopped.\n' + counts(q)); controls(q); return; }
  q.i += 1; S.set(QK, q);
  if (q.i >= q.items.length) { q.done = true; S.set(QK, q); status(`Finished: ${q.items.length} jobs\n${counts(q)}\n\nPress "Copy summary" and paste it into the chat.`); controls(q); L.notify && L.notify('Greenhouse Click Run finished'); return; }
  setTimeout(() => { location.href = q.items[q.i].u; }, 1500 + Math.floor(Math.random() * 2500));
}
async function step(q) {
  const item = q.items[q.i];
  controls(q, [['Skip this job', () => { const x = S.get(QK, q); x.results = x.results || {}; x.results[item.id] = { status: 'skipped', at: Date.now() }; S.set(QK, x); next(x); }]]);
  let res;
  const guard = sleep(STUCK).then(() => ({ status: 'stuck', why: 'no result in 4 minutes' }));
  try { res = await Promise.race([applyHere(q, item), guard]); } catch (e) { res = { status: 'error', why: String(e && e.message || e).slice(0, 120) }; }
  q = S.get(QK, q);
  if (q.results && q.results[item.id] && q.results[item.id].status === 'skipped') return;
  q.results = q.results || {}; q.results[item.id] = Object.assign({ at: Date.now() }, res);
  if (res.status === 'submitted') markDone(item.id);
  S.set(QK, q);
  status(`Job ${q.i + 1} of ${q.items.length}: ${LABEL[res.status] || res.status}${res.why ? ' (' + res.why.slice(0, 90) + ')' : ''}\n${item.c} - ${item.t}`);
  await sleep(2500);
  next(q);
}
// ---------- entry ----------
const hq = readHash();
if (hq) {
  const n = hq.items.length;
  const ok = confirm(`Greenhouse Click Run (filler v${L.VERSION}): ${n} application${n > 1 ? 's' : ''}.\n\nEach form is filled with your rules and SUBMITTED only when no required field is left; CAPTCHAs and email codes wait 3 min for you, then the run moves on. Random 5-50 s before each submission.\n\n` +
    hq.items.slice(0, 15).map(x => `• ${x.c} - ${x.t}`).join('\n') + (n > 15 ? `\n...and ${n - 15} more` : '') + '\n\nStart?');
  if (ok) S.set(QK, hq);
}
const q = S.get(QK, null);
if (q && !q.done && !q.stopped && q.items && q.items[q.i]) {
  if (pageId && pageId === q.items[q.i].id) { sleep(2500).then(() => step(S.get(QK, q))); }
  else if (hq) location.href = q.items[q.i].u;
}
}
