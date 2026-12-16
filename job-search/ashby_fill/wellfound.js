/* wellfound.js - the Wellfound Click Run (added 2026-12-02), part of the filler userscript; runs only on wellfound.com,
 * in the applicant's own signed-in Chrome (nothing here signs in or handles a password).
 *  - On a Wellfound job list (jobs/home, a search, a role or company page) "Collect this page" scrolls the list, reads
 *    every job link with its company and row, and queues those that pass the applicant's rules: leadership titles
 *    (CTO / Chief Architect / Head of / VP / Director; Settings can widen it to Senior / Staff / Principal), an engineering
 *    or technology domain, no excluded role, and the company gates from the pipeline (never-apply list, rejected or
 *    interviewing companies, 3 roles per company, one role per level, never the same role twice) - wf_data.js.
 *  - "Start" opens each queued job in turn and reads the page: closed, already applied, location (remote in the US or
 *    the SF Bay Area; New York hybrid, or New York in office for leadership titles; no on-site / hybrid elsewhere,
 *    no Eastern-time-only remote), pay (stated maximum >= $180K), job
 *    type (full time). A fit gets Apply, the note to the hiring contact, the other questions answered with the same
 *    rules as the rest of the filler (generic.js), and is sent only when nothing required is left. A CAPTCHA or human
 *    check pauses the run for the applicant. 25-55 s between applications, at most 40 per run (Settings).
 *  - The run log (sent / skipped / needs you, with reasons) stays in this browser: "Copy summary" / "Download log". */
function AKF_WELLFOUND(L) {
'use strict';
if (!/(^|\.)wellfound\.com$/.test(location.hostname)) return;
let IN_FRAME = false; try { IN_FRAME = window.top !== window.self; } catch (e) { IN_FRAME = true; }
if (IN_FRAME) return;
const D = typeof AKF_WF_DATA !== 'undefined' ? AKF_WF_DATA : null;
if (!D) return;
const S = L.S, clean = L.clean, sleep = L.sleep, R = L.R || {};
const PANEL_ID = 'akf-wf-panel', RUN = 'wf_run', DONE = 'wf_done', LOCAL = 'wf_local', CFG = 'wf_cfg';
const DEF = { pace: [25, 55], max: 40, dry: false, lead: true };
const cfg = () => Object.assign({}, DEF, S.get(CFG, null) || {});
const txt = el => clean((el && (el.innerText || el.textContent)) || '');
const bodyText = () => (document.body && document.body.innerText) || '';
function visible(el) {
  try { if (!el || !el.isConnected) return false; const r = el.getBoundingClientRect(), cs = getComputedStyle(el); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none'; } catch (e) { return false; }
}
const rand = (a, b) => Math.round(a + Math.random() * Math.max(0, b - a));

// ---------------- rules (harvest.py / builtin.py / gates.py, exported by pipeline/wf_data.py) ----------------
const RX = {}; for (const k of Object.keys(D.rx)) RX[k] = new RegExp(D.rx[k].src, D.rx[k].i ? 'i' : '');
const NEVER = new RegExp(D.never, 'i');
const SUFFIX = new RegExp(D.suffix, 'g');
const LEVELS = D.levels.map(([n, p]) => [n, new RegExp(p, 'i')]);
const dec = s => { try { return decodeURIComponent(s || ''); } catch (e) { return s || ''; } };
const norm = s => dec(s).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]/g, '');   // fold accents (ŌURA = Oura), as gates.norm does
function key(s) {
  const x = dec(s);
  const k = norm(x.toLowerCase().replace(SUFFIX, ' ').trim().replace(/[\s,]+(usa|u\.s\.a\.?)\s*$/, '')) || norm(x);
  return D.alias[k] || D.alias[norm(x)] || k;
}
const STOP = new Set(['the', 'of', 'and', 'for', 'a', 'an', 'to', 'in', 'remote', 'us', 'usa', '-']);
const words = t => new Set((String(t || '').toLowerCase().match(/[a-z0-9]+/g) || []).filter(w => !STOP.has(w)));
function sameRole(a, b) {
  const wa = words(a), wb = words(b); if (!wa.size || !wb.size) return false;
  let inter = 0; for (const w of wa) if (wb.has(w)) inter++;
  const uni = new Set([...wa, ...wb]).size;
  return (inter === wa.size && inter === wb.size) || inter / Math.max(1, uni) >= 0.8;
}
function level(t) { const s = String(t || '').toLowerCase(); for (const [n, re] of LEVELS) if (re.test(s)) return n; return 'other'; }
function keysOf(company) { return [...new Set([norm(company), key(company)])].filter(Boolean); }
function localRoles(k) {   // roles sent from this browser that the exported data does not know yet
  const loc = (S.get(LOCAL, {}) || {})[k] || [];
  return loc.filter(e => !(D.roles[k] || []).some(r => sameRole(r, e.t))).map(e => e.t);
}
function gate(company, title) {   // '' = allowed, else the reason (gates.allow)
  const blob = `${company} ${title}`;
  if (NEVER.test(blob)) return 'never-apply list';
  if (RX.STAFF.test(company)) return 'staffing / recruiting agency';
  const ks = keysOf(company);
  const nolimit = ks.some(k => D.nolimit.includes(k));
  if (!nolimit) for (const k of ks) if (D.blocked[k]) return D.blocked[k];
  const mine = [...new Set(ks.flatMap(localRoles))];
  const roles = [...new Set(ks.flatMap(k => D.roles[k] || []).concat(mine))];
  if (roles.some(r => sameRole(title, r))) return 'same role already applied / listed';
  if (ks.some(k => (D.nope[k] || []).some(r => sameRole(title, r)))) return 'same role screened out before';
  if (nolimit) return '';
  const n = Math.max(0, ...ks.map(k => D.count[k] || 0)) + mine.length;
  if (n >= D.cap) return `company cap (${D.cap} roles applied / listed)`;
  const lv = level(title);
  if (lv !== 'other' && roles.some(r => level(r) === lv)) return `level '${lv}' already used at this company`;
  return '';
}
function titleWhy(t) {
  const c = cfg();
  if (!t) return 'no title';
  if (RX.NO.test(t)) return 'excluded role (title)';
  if (!RX.ENG.test(t)) return 'not an engineering / technology title';
  if (c.lead ? !RX.LEAD.test(t) : !RX.LEVEL.test(t)) return c.lead ? 'not a CTO / Chief Architect / Head / VP / Director title' : 'level not in scope';
  return '';
}

// ---------------- the job list: links, companies, rows ----------------
function jobIdOf(u) { const m = String(u || '').match(/\/jobs\/(\d{4,})(?=[-/?#]|$)/); return m ? m[1] : ''; }
function jobLinks() {
  const out = [];
  for (const a of document.querySelectorAll('a[href]')) {
    if (a.closest('#' + PANEL_ID)) continue;
    let u; try { u = new URL(a.getAttribute('href'), location.href); } catch (e) { continue; }
    if (!/(^|\.)wellfound\.com$/.test(u.hostname)) continue;
    const id = jobIdOf(u.pathname); if (!id) continue;
    out.push({ id, a, url: u.origin + u.pathname });
  }
  return out;
}
function companyOf(a) {   // the nearest ancestor holding a company link: its first line is the company name
  let el = a.parentElement;
  for (let i = 0; i < 12 && el && el !== document.body; i++, el = el.parentElement) {
    for (const c of el.querySelectorAll('a[href*="/company/"]')) {
      if (jobIdOf(c.getAttribute('href'))) continue;
      const name = (c.innerText || '').split('\n').map(clean).filter(x => x && !/^(view|see|show)\b/i.test(x))[0];
      if (name) return name.slice(0, 80);
      const m = (c.getAttribute('href') || '').match(/\/company\/([^/?#]+)/);
      if (m) return dec(m[1]).replace(/[-_]+/g, ' ').replace(/\b[a-z]/g, x => x.toUpperCase());
    }
  }
  const m = location.pathname.match(/\/company\/([^/?#]+)/);   // a company's own jobs page
  if (m) { const h = document.querySelector('h1'); return (h && txt(h)) || dec(m[1]).replace(/[-_]+/g, ' '); }
  return '';
}
function titleOfLink(a) {
  const first = (a.innerText || '').split('\n').map(clean).filter(Boolean)[0];
  return (first || clean(a.getAttribute('aria-label') || a.getAttribute('title') || '')).slice(0, 140);
}
function rowOf(a, title) {   // the smallest ancestor with more words than the title: location, pay, posted
  let el = a;
  for (let i = 0; i < 6 && el && el !== document.body; i++, el = el.parentElement) {
    const t = clean(el.innerText || '');
    if (t.length > title.length + 8) return t.slice(0, 400);
  }
  return '';
}
async function collectPage(onProgress) {
  const seen = new Map(); let idle = 0, rounds = 0;
  while (idle < 3 && rounds < 150 && seen.size < 1500) {
    rounds++;
    const before = seen.size;
    for (const x of jobLinks()) {
      if (seen.has(x.id)) continue;
      const title = titleOfLink(x.a); if (!title) continue;
      seen.set(x.id, { id: x.id, url: x.url, title, company: companyOf(x.a), row: rowOf(x.a, title) });
    }
    for (const b of document.querySelectorAll('button')) {   // "Show more" / "Load more" buttons (never links: they leave the page)
      if (b.closest('#' + PANEL_ID)) continue;
      if (/^\s*(show|load|see) more( jobs| results| companies)?\s*$/i.test(b.innerText || '') && visible(b)) { try { b.click(); } catch (e) {} }
    }
    window.scrollTo(0, document.documentElement.scrollHeight);
    if (onProgress) onProgress(seen.size, rounds);
    await sleep(1800);
    idle = seen.size === before ? idle + 1 : 0;
  }
  window.scrollTo(0, 0);
  return [...seen.values()];
}

// ---------------- one job page ----------------
const CLOSED = /job listing is no longer available|this job is no longer available|this job is closed|position has been filled|no longer accepting applications|Page not found \(404\)|Oops! Page not found/i;
const HUMAN = /verify (that )?you are (a )?human|are you a robot|press (and|&) hold|complete the security check|unusual traffic|captcha/i;
function captcha() {
  if (document.querySelector('iframe[src*="hcaptcha"], iframe[src*="recaptcha"], iframe[src*="challenges.cloudflare"], iframe[src*="captcha-delivery"], iframe[title*="captcha" i], .h-captcha, .g-recaptcha, .cf-turnstile, [data-hcaptcha-widget-id]')) return true;
  return HUMAN.test(bodyText().slice(0, 3000));
}
function field(b, label, n) {   // "Label\nvalue" / "Label: value" / "Label | value"
  const m = b.match(new RegExp('(?:^|\\n)\\s*' + label + '\\s*(?:[:|]\\s*|\\n\\s*)([^\\n]{1,' + (n || 200) + '})', 'i'));
  return m ? clean(m[1]) : '';
}
function readJob() {
  const b = bodyText(), head = b.slice(0, 1800);
  const h1 = document.querySelector('h1, h2');
  const p = {
    title: h1 ? txt(h1).slice(0, 140) : '',
    pol: (b.match(/Remote work policy\s*(?:[:|]\s*|\n\s*)(In office|Onsite or remote|Remote only|Hybrid)/i) || [])[1] || '',
    hires: field(b, 'Hires remotely in'),
    loc: field(b, 'Locations?'),
    tz: [field(b, '(?:Preferred )?time ?zones?'), field(b, 'Collaboration hours', 120)].join(' '),
    type: field(b, 'Job type', 60),
    head, desc: b.slice(0, 8000)
  };
  const pm = head.match(/\$\s?([\d.,]+)\s?([kKmM])?\s*(?:to|[^\w\s$]{1,4})\s*\$?\s?([\d.,]+)\s?([kKmM])?(?!\s*%)/);   // "$150k – $200k", "$180,000 - $220,000", "$150K to $200K"
  if (pm) { const v = (n, u) => parseFloat(n.replace(/,/g, '')) * (/k/i.test(u || '') ? 1000 : /m/i.test(u || '') ? 1e6 : 1); p.payMax = v(pm[3], pm[4] || pm[2]); p.pay = clean(pm[0]); }
  return p;
}
function placeWhy(p) {
  const where = `${p.loc} ${p.head}`;
  const pol = (p.pol || '').toLowerCase();
  if (RX.BAY.test(where)) return '';
  // 2026-12-16 (applicant: "Go for both NY and SF roles"): New York hybrid counts at any level; New York in office counts for leadership titles
  if (/new york|\bnyc\b|brooklyn|manhattan/i.test(where) && (/hybrid/.test(pol) || (RX.NY_LEAD && RX.NY_LEAD.test(p.title || '')))) return '';
  if (/in office|hybrid/.test(pol)) return `${p.pol} outside the Bay Area${p.loc ? ' (' + p.loc.slice(0, 60) + ')' : ''}`;
  const remote = /remote/.test(pol) || (!pol && /\bremote\b/i.test(p.head));
  if (!remote) return 'location unclear - check it yourself';
  if (p.hires && !/united states|\bus\b|\busa\b|north america|\bamericas\b|everywhere|worldwide|anywhere|global/i.test(p.hires)) return `remote only in ${p.hires.slice(0, 60)}`;
  const tz = p.tz || '';
  if (/eastern|\best\b|\bedt\b|\bet\b/i.test(tz) && !/pacific|\bpst\b|\bpdt\b|\bpt\b|mountain|central|\bcst\b|\bmst\b|any\b|flexible|americas|all us/i.test(tz)) return 'remote on Eastern time only';
  return '';
}
function jobWhy(p) {
  if (/contract|intern|part[- ]?time|temporary|freelance/i.test(p.type || '')) return `job type: ${p.type}`;
  if (p.payMax && p.payMax < 1000) return `hourly pay (${p.pay})`;
  if (p.payMax && p.payMax < 180000) return `pay below the $180K floor (${p.pay})`;
  if (/security clearance|\bts\/sci\b|polygraph/i.test(p.desc)) return 'needs a security clearance';
  if (/\bunpaid\b|equity[- ]only|no (base )?salary|deferred (salary|compensation)|\b1099\b/i.test(p.desc)) return 'unpaid / equity-only / contract pay';
  return '';
}
function buttonsByText(re, root) {
  return [...(root || document).querySelectorAll('button, a[role="button"], a')].filter(b => !b.closest('#' + PANEL_ID) && re.test(clean(b.innerText || b.getAttribute('aria-label') || '')) && visible(b));
}
function modalNow() {   // the apply form: a dialog with a note box, a Send button or an apply-on-website link (never a cookie / promo dialog)
  const cands = [...document.querySelectorAll('[role="dialog"], [aria-modal="true"], .ReactModal__Content')].filter(visible);
  return cands.find(m => m.querySelector('textarea') || buttonsByText(/send application|submit application|apply on (the )?(company )?website/i, m).length) || null;
}
async function waitFor(fn, ms) { const end = Date.now() + ms; while (Date.now() < end) { const v = fn(); if (v) return v; await sleep(400); } return fn(); }
function setText(el, v) {
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  try { el.focus(); } catch (e) {}
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v);
  el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true }));
  try { el.blur(); } catch (e) {}
}
function labelText(el) {
  const id = el.id; let t = '';
  if (id) { const l = document.querySelector(`label[for="${CSS.escape(id)}"]`); if (l) t = txt(l); }
  if (!t) { const l = el.closest('label'); if (l) t = txt(l); }
  if (!t && el.getAttribute('aria-label')) t = clean(el.getAttribute('aria-label'));
  if (!t) { let p = el.parentElement; for (let i = 0; i < 3 && p && !t; i++, p = p.parentElement) { const x = clean((p.innerText || '').replace(el.value || '', '')); if (x && x.length < 200) t = x; } }
  return t;
}
function noteBox(m) {   // the note to the hiring contact, not an employer question (apply.py: the first box unless it asks something)
  const boxes = [...m.querySelectorAll('textarea:not([disabled])')].filter(visible);
  const lab = b => `${labelText(b)} ${b.getAttribute('placeholder') || ''}`;
  return boxes.find(b => /note|message|cover|introduc|about you|anything else|why (are you|do you|you)|interest/i.test(lab(b)))
    || boxes.find(b => !/\?|describe|explain|tell us|walk (me|us) through|what |how |which /i.test(labelText(b))) || null;
}
function noteFor(item, p) {
  const who = (bodyText().match(/Your hiring contact is ([A-Z][\w.'-]+)/) || [])[1];
  const name = clean((R.PROFILE || {}).name || '');
  const why = L.whyFor(item.company || 'your team', item.title, p.desc);
  return `${who ? 'Hi ' + who : 'Hello'},\n\n${why}\n\nI would welcome a conversation.${name ? '\n\n' + name : ''}`;
}
function requiredLeft(m) {   // empty required controls inside the modal (besides what generic.js reports)
  const left = [];
  for (const el of m.querySelectorAll('input, select, textarea')) {
    if (!visible(el) && !(el.type === 'radio' || el.type === 'checkbox')) continue;
    const req = el.required || el.getAttribute('aria-required') === 'true';
    if (!req) continue;
    if (el.type === 'radio' || el.type === 'checkbox') { if (el.name && m.querySelector(`input[name="${CSS.escape(el.name)}"]:checked`)) continue; }
    else if (clean(el.value)) continue;
    left.push(labelText(el).slice(0, 80) || el.name || 'a required field');
  }
  return [...new Set(left)];
}
async function answerRest(m, item, p) {   // the employer's own questions: generic.js with the filler's rules, inside the modal only
  const G = window.__AKF_GENERIC;
  if (!G || typeof G.fill !== 'function') return { left: requiredLeft(m), ask: [], note: 'question filler not loaded' };
  window.__AKF_WF_ROOT = m; window.__AKF_WF_JOB = { title: p.title || item.title, company: item.company, desc: p.desc }; window.__AKF_WF_ALLOW = true;
  try {
    let rep = null;
    for (let i = 0; i < 3 && !rep; i++) { rep = await G.fill({ manual: true, force: true }); if (!rep) await sleep(1500); }
    await sleep(800);
    const last = window.__AKF_GLAST || {};
    return { left: [...new Set((last.left || []).concat(requiredLeft(m)))], ask: last.ask || [], filled: (rep && rep.filled || []).length };
  } finally {
    window.__AKF_WF_ALLOW = false;
    try { const gp = document.getElementById('akf-gpanel'); if (gp) gp.remove(); } catch (e) {}
  }
}
async function applyHere(item, run) {   // -> {s: sent|skip|needs|already|closed|external|captcha|error, why}
  await waitFor(() => bodyText().length > 400 && (buttonsByText(/^apply( now)?$|^applied$|apply on/i).length || CLOSED.test(bodyText())), 15000);
  if (captcha()) return { s: 'captcha', why: 'CAPTCHA / human check on the job page' };
  const b0 = bodyText();
  if (CLOSED.test(b0)) return { s: 'closed', why: 'listing closed' };
  if (buttonsByText(/^applied$/i).length || /\byou applied\b|application sent/i.test(b0.slice(0, 2500))) return { s: 'already', why: 'Wellfound shows it as applied' };
  const p = readJob(); p.title = item.title;   // the list's title already passed; a page heading can be the company name
  const w1 = placeWhy(p); if (w1) return { s: 'skip', why: 'location: ' + w1 };
  const w2 = jobWhy(p); if (w2) return { s: 'skip', why: w2 };
  const applyEls = buttonsByText(/^apply( now)?$/i);
  const offsite = el => { try { return el.tagName === 'A' && el.href && !/(^|\.)wellfound\.com$/.test(new URL(el.href, location.href).hostname); } catch (e) { return false; } };
  const btn = applyEls.find(el => el.tagName === 'BUTTON') || applyEls.find(el => !offsite(el));
  if (!btn && applyEls.some(offsite)) return { s: 'external', why: 'applies on the company website', href: applyEls.find(offsite).href };
  if (!btn) {
    const ext = buttonsByText(/apply on (the )?(company )?website|apply externally/i)[0];
    if (ext) return { s: 'external', why: 'applies on the company website', href: ext.href || '' };
    return { s: 'error', why: 'no Apply button found' };
  }
  btn.click();
  const m = await waitFor(() => modalNow(), 12000);
  if (captcha()) return { s: 'captcha', why: 'CAPTCHA / human check after Apply' };
  if (!m) {
    const ext = buttonsByText(/apply on (the )?(company )?website/i)[0];
    return ext ? { s: 'external', why: 'applies on the company website', href: ext.href || '' } : { s: 'error', why: 'the apply form did not open' };
  }
  const mt = txt(m);
  if (/not accepting applications from your (current )?location|only (hiring|accepting applications) (in|from)|update your location preferences/i.test(mt)) return { s: 'skip', why: 'location restricted by the employer' };
  if (!buttonsByText(/send application|submit application/i, m).length) {
    const ext = buttonsByText(/apply on (the )?(company )?website/i, m)[0];
    if (ext) return { s: 'external', why: 'applies on the company website', href: ext.href || '' };
  }
  const nb = noteBox(m);
  if (nb && !clean(nb.value)) { let v = noteFor(item, p); if (nb.maxLength > 0 && v.length > nb.maxLength) v = v.slice(0, nb.maxLength).trim(); setText(nb, v); await sleep(300); }
  const rest = await answerRest(m, item, p);
  if (rest.left.length) return { s: 'needs', why: 'questions only you can answer: ' + rest.left.slice(0, 4).join('; ') };
  if (rest.ask && rest.ask.length) return { s: 'needs', why: 'questions for you: ' + rest.ask.slice(0, 3).join('; ') };
  if (run.dry) return { s: 'ready', why: 'test mode: filled, not sent' };
  const send = buttonsByText(/^send application$|^submit application$|^send$|^submit$/i, m)[0] || buttonsByText(/send application|submit application/i, m)[0];
  if (!send) return { s: 'error', why: 'no Send application button in the form' };
  if (send.disabled || send.getAttribute('aria-disabled') === 'true') return { s: 'needs', why: 'Send is disabled (a required answer is missing)' };
  send.click();
  const done = await waitFor(() => {
    if (captcha()) return 'captcha';
    const mm = modalNow();
    const err = mm && /this question is required|is required|can't be blank|cannot be blank|please (answer|complete|select|fill)/i.test(txt(mm));
    if (err) return 'err';
    if (!mm || !mm.isConnected || !buttonsByText(/send application|submit application/i, mm).length) return 'ok';
    if (/application (has been )?sent|you applied/i.test(bodyText())) return 'ok';
    return '';
  }, 15000);
  if (done === 'captcha') return { s: 'captcha', why: 'CAPTCHA / human check on Send' };
  if (done === 'err') return { s: 'needs', why: 'Wellfound says a required answer is missing' };
  if (done === 'ok') return { s: 'sent', why: (p.pay ? p.pay + '; ' : '') + (p.pol || '') + (p.loc ? ' ' + p.loc : '') };
  return { s: 'error', why: 'no confirmation after Send (check Applied on Wellfound)' };
}

// ---------------- the run (kept in the filler's storage across page loads) ----------------
const getRun = () => S.get(RUN, null);
const saveRun = r => { r.beat = Date.now(); S.set(RUN, r); };
function record(run, item, res) {
  run.results[item.id] = Object.assign({ at: new Date().toISOString(), company: item.company, title: item.title, url: item.url }, res);
  const done = S.get(DONE, {}) || {}; done[item.id] = res.s; S.set(DONE, done);
  if (res.s === 'sent') {
    run.sent = (run.sent || 0) + 1;
    const loc = S.get(LOCAL, {}) || {};
    for (const k of keysOf(item.company)) { loc[k] = (loc[k] || []).concat([{ t: item.title, at: Date.now() }]); }
    S.set(LOCAL, loc);
  }
}
async function step() {
  const run = getRun();
  if (!run || !run.running || run.paused) { ui(); return; }
  if (Date.now() - (run.beat || 0) > 15 * 60000) { run.paused = 'The run was interrupted (tab closed or asleep). Press Resume to continue.'; saveRun(run); ui(); return; }
  if ((run.sent || 0) >= run.max) return finish(run, `Stopped at the run cap (${run.max} sent). Start again later for more.`);
  const item = run.queue[run.i];
  if (!item) return finish(run, 'Done.');
  ui();
  if (jobIdOf(location.pathname) !== item.id) { await sleep(1500); location.assign(item.url); return; }
  status(`Applying ${run.i + 1} / ${run.queue.length}: ${item.company} - ${item.title}`);
  let res;
  try { res = await applyHere(item, run); } catch (e) { res = { s: 'error', why: 'script error: ' + String(e && e.message || e).slice(0, 120) }; }
  const cur = getRun() || run;   // the applicant may have paused / stopped meanwhile
  if (res.s === 'captcha') {
    cur.paused = 'Wellfound is showing a CAPTCHA / human check. Solve it yourself on this page, then press Resume.';
    saveRun(cur); L.notify('Wellfound: a CAPTCHA needs you'); ui(); return;
  }
  record(cur, item, res);
  cur.errors = res.s === 'error' ? (cur.errors || 0) + 1 : 0;
  cur.i++;
  if (cur.errors >= 3) { cur.paused = 'Three jobs in a row did not look as expected (Wellfound may have changed its pages). Send Claude the log ("Download log"), or press Resume to keep going.'; saveRun(cur); ui(); return; }
  saveRun(cur); ui();
  if (!cur.running || cur.paused) return;
  const until = Date.now() + 1000 * (res.s === 'sent' ? rand(cur.pace[0], cur.pace[1]) : rand(3, 6));   // wall clock: a throttled background tab still moves on
  let beat = Date.now();
  while (Date.now() < until) {
    const r2 = getRun(); if (!r2 || !r2.running || r2.paused) { ui(); return; }
    status(`${res.s.toUpperCase()}: ${item.company} - ${item.title}. Next in ${Math.ceil((until - Date.now()) / 1000)}s ...`);
    if (Date.now() - beat > 20000) { saveRun(r2); beat = Date.now(); }
    await sleep(1000);
  }
  step();
}
function finish(run, msg) {
  run.running = false; run.paused = ''; run.finished = new Date().toISOString(); run.msg = msg; saveRun(run);
  L.notify(`Wellfound run finished: ${counts(run).sent || 0} sent`); ui(); status(msg + ' ' + countLine(run));
}
function counts(run) { const c = {}; for (const r of Object.values(run.results || {})) c[r.s] = (c[r.s] || 0) + 1; return c; }
function countLine(run) { const c = counts(run); return Object.entries(c).map(([k, v]) => `${k} ${v}`).join(', ') || 'nothing processed yet'; }
function summaryText(run) {
  const lines = [`Wellfound run ${run.created} (${countLine(run)})`];
  for (const s of ['sent', 'needs', 'external', 'ready', 'error', 'skip', 'already', 'closed']) {
    const rs = Object.values(run.results || {}).filter(r => r.s === s);
    if (!rs.length) continue;
    lines.push('', s.toUpperCase());
    for (const r of rs) lines.push(`- ${r.company} | ${r.title} | ${r.url}${r.href ? ' | ' + r.href : ''}${s === 'sent' ? '' : ' | ' + r.why}`);
  }
  return lines.join('\n');
}

// ---------------- panel ----------------
function ui() {
  let p = document.getElementById(PANEL_ID);
  if (!p) {
    p = document.createElement('div'); p.id = PANEL_ID;
    p.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:2147483646;width:330px;max-height:70vh;overflow:auto;background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:12px;padding:10px 12px;font:13px/1.4 system-ui,sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.35)';
    p.innerHTML = '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px"><b>Wellfound Click Run</b><span id="akf-wf-min" style="cursor:pointer;color:#94a3b8">hide</span></div><div id="akf-wf-status" style="white-space:pre-wrap;margin:6px 0"></div><div id="akf-wf-btns" style="display:flex;flex-wrap:wrap;gap:6px"></div><details id="akf-wf-set" style="margin-top:8px"><summary style="cursor:pointer;color:#94a3b8">Settings</summary><div id="akf-wf-setbody" style="margin-top:6px"></div></details>';
    document.documentElement.appendChild(p);
    p.querySelector('#akf-wf-min').onclick = () => { const b = p.querySelector('#akf-wf-btns'), s = p.querySelector('#akf-wf-status'), d = p.querySelector('#akf-wf-set'); const hide = b.style.display !== 'none'; for (const x of [b, s, d]) x.style.display = hide ? 'none' : ''; p.querySelector('#akf-wf-min').textContent = hide ? 'show' : 'hide'; };
    settingsUi(p);
  }
  const run = getRun(), list = !jobIdOf(location.pathname);
  const btns = [];
  if (run && run.running && !run.paused) {
    btns.push(['Pause', () => { const r = getRun(); r.paused = 'Paused. Press Resume to continue.'; saveRun(r); ui(); }]);
    btns.push(['Stop', () => { const r = getRun(); r.running = false; r.paused = ''; r.msg = 'Stopped.'; saveRun(r); ui(); }]);
  } else if (run && run.running && run.paused) {
    status(run.paused + '\n' + countLine(run));
    btns.push(['Resume', () => { const r = getRun(); r.paused = ''; saveRun(r); step(); }, true]);
    btns.push(['Stop', () => { const r = getRun(); r.running = false; r.paused = ''; r.msg = 'Stopped.'; saveRun(r); ui(); }]);
  } else {
    const q = (run && !run.running && run.queue) ? run.queue.slice(run.i || 0) : [];
    if (list) btns.push(['Collect this page', collectUi, true]);
    if (run && run.pending && run.pending.length) btns.push([`Start (${run.pending.length})`, startRun, true]);
    else if (q.length && run && !run.finished) btns.push([`Start (${q.length})`, startRun, true]);
    if (!list && !(run && run.running)) status(run && run.msg ? run.msg + ' ' + countLine(run) : 'Open a Wellfound job list (jobs home or a search), then press "Collect this page".');
    else if (list && !(run && (run.pending || []).length)) status(run && run.msg ? run.msg + ' ' + countLine(run) : 'Set your Wellfound search (CTO / VP / Head / Director, Staff / Principal / Senior engineering and product; Remote US, SF Bay Area or New York), then press "Collect this page". Collect several searches before Start if you like.');
  }
  if (run && Object.keys(run.results || {}).length) {
    btns.push(['Copy summary', () => { try { navigator.clipboard.writeText(summaryText(getRun())); status('Summary copied: paste it to Claude.'); } catch (e) { status('Copy failed: use Download log.'); } }]);
    btns.push(['Download log', () => { const r = getRun(); const blob = new Blob([JSON.stringify(r, null, 1)], { type: 'application/json' }); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `wellfound_run_${(r.created || '').replace(/[:.]/g, '-')}.json`; document.body.appendChild(a); a.click(); a.remove(); }]);
  }
  const box = p.querySelector('#akf-wf-btns'); box.innerHTML = '';
  for (const [label, fn, primary] of btns) {
    const x = document.createElement('button'); x.textContent = label;
    x.style.cssText = `padding:6px 10px;border-radius:8px;border:0;cursor:pointer;font-weight:600;${primary ? 'background:#22c55e;color:#052e16' : 'background:#334155;color:#e2e8f0'}`;
    x.onclick = fn; box.appendChild(x);
  }
  return p;
}
function status(t) { const p = ui.p || document.getElementById(PANEL_ID); if (p) p.querySelector('#akf-wf-status').textContent = t; }
function settingsUi(p) {
  const c = cfg(), b = p.querySelector('#akf-wf-setbody');
  b.innerHTML = `<label>Seconds between applications <input id="akf-wf-p0" type="number" min="10" value="${c.pace[0]}" style="width:52px"> to <input id="akf-wf-p1" type="number" min="10" value="${c.pace[1]}" style="width:52px"></label><br>
<label>Most applications per run <input id="akf-wf-max" type="number" min="1" value="${c.max}" style="width:60px"></label><br>
<label><input id="akf-wf-lead" type="checkbox" ${c.lead ? 'checked' : ''}> Leadership titles only (CTO / Chief Architect / Head / VP / Director)</label><br>
<label><input id="akf-wf-dry" type="checkbox" ${c.dry ? 'checked' : ''}> Test mode: fill but never send</label><br>
<button id="akf-wf-save" style="margin-top:6px;padding:4px 10px;border-radius:8px;border:0;background:#334155;color:#e2e8f0;cursor:pointer">Save settings</button>
<button id="akf-wf-clear" style="margin-top:6px;padding:4px 10px;border-radius:8px;border:0;background:#7f1d1d;color:#fee2e2;cursor:pointer">Clear queue and log</button>`;
  b.querySelector('#akf-wf-save').onclick = () => {
    const n = id => parseInt(b.querySelector(id).value, 10);
    const p0 = Math.max(10, n('#akf-wf-p0') || 25), p1 = Math.max(p0, n('#akf-wf-p1') || 55);
    S.set(CFG, { pace: [p0, p1], max: Math.max(1, n('#akf-wf-max') || 40), lead: b.querySelector('#akf-wf-lead').checked, dry: b.querySelector('#akf-wf-dry').checked });
    status('Settings saved.');
  };
  b.querySelector('#akf-wf-clear').onclick = () => { if (confirm('Clear the Wellfound queue and run log in this browser?')) { S.set(RUN, null); ui(); status('Cleared.'); } };
}
async function collectUi() {
  status('Collecting: scrolling the list ...');
  const found = await collectPage((n, r) => status(`Collecting: ${n} jobs found (scroll ${r}) ...`));
  const done = S.get(DONE, {}) || {};
  let run = getRun();
  if (run && run.finished) { const h = S.get('wf_hist', []) || []; h.push({ created: run.created, finished: run.finished, results: run.results }); S.set('wf_hist', h.slice(-10)); }
  if (!run || run.running || run.finished) run = { created: new Date().toISOString(), queue: [], i: 0, results: {}, pending: [] };
  const have = new Set(run.queue.concat(run.pending || []).map(x => x.id));
  const why = {}, keep = [], pend = run.pending || [];
  for (const x of found) {
    if (have.has(x.id)) continue;
    if (done[x.id]) { why['already handled in an earlier run'] = (why['already handled in an earlier run'] || 0) + 1; continue; }
    const w = titleWhy(x.title) || gate(x.company, x.title)
      || (pend.concat(keep).filter(y => keysOf(y.company).some(k => keysOf(x.company).includes(k))).some(y => sameRole(y.title, x.title) || (level(x.title) !== 'other' && level(y.title) === level(x.title))) ? 'another role at this company in the same level is already queued' : '')
      || ((() => { const ks = keysOf(x.company); const n = pend.concat(keep).filter(y => keysOf(y.company).some(k => ks.includes(k))).length; const prior = Math.max(0, ...ks.map(k => D.count[k] || 0)) + [...new Set(ks.flatMap(localRoles))].length; return !ks.some(k => D.nolimit.includes(k)) && prior + n >= D.cap ? `company cap (${D.cap} roles, counting this queue)` : ''; })());
    if (w) { why[w] = (why[w] || 0) + 1; continue; }
    keep.push(x);
  }
  run.pending = pend.concat(keep);
  saveRun(run);
  const top = Object.entries(why).sort((a, b) => b[1] - a[1]).slice(0, 6).map(([k, v]) => `${v} ${k}`).join('; ');
  ui();
  status(`Found ${found.length} jobs on this page; ${keep.length} pass your rules (queue ${run.pending.length}).${top ? '\nLeft out: ' + top : ''}\nCollect another search, or press Start.`);
}
function startRun() {
  const c = cfg(); let run = getRun();
  if (!run) return;
  if (run.pending && run.pending.length) { run.queue = (run.finished ? [] : run.queue.slice(run.i || 0)).concat(run.pending); run.pending = []; run.i = 0; run.finished = ''; run.msg = ''; }
  run.running = true; run.paused = ''; run.pace = c.pace; run.max = c.max; run.dry = c.dry; run.sent = 0; run.errors = 0;
  saveRun(run);
  try { if (navigator.locks) navigator.locks.request('akf-wf-keepalive', () => new Promise(() => {})); } catch (e) {}
  step();
}

// ---------------- start ----------------
ui();
const run0 = getRun();
if (run0 && run0.running && !run0.paused) {
  try { if (navigator.locks) navigator.locks.request('akf-wf-keepalive', () => new Promise(() => {})); } catch (e) {}
  setTimeout(step, 2500);
}
let lastHref = location.href;
setInterval(() => { if (location.href !== lastHref) { lastHref = location.href; ui(); } }, 1500);   // Wellfound is a single-page app
window.__AKF_WF = { collectPage, applyHere, readJob, placeWhy, jobWhy, titleWhy, gate, key, norm, step, getRun, version: L.VERSION };
}
