/* Ashby + Lever application filler (core). Runs in the applicant's own browser on jobs.ashbyhq.com and jobs.lever.co.
 * - Attaches the applicant's resume (picked once, kept only in this browser) and answers the form with the same rules
 *   as job-search/tools/apply.py (exported to rules.js; email/phone/street come from the one-time setup, never the repo).
 * - AI-use questions about this application are answered Yes (the applicant's answer, 2026-10-07); a certification that
 *   no AI was used, or that the applicant personally filled the form, is never ticked. Never guesses a question it has
 *   no rule for, never ticks disclosures. Consent / agreement / 'my answers are true and accurate' boxes are ticked
 *   (the applicant's instruction, 2026-10-08).
 * - v.12: a run page can carry per-job answers written ahead of time for each posting (item.a, keyed by Ashby's field
 *   path); they are tried first, the rules are the fallback, and the run log says why any question stayed unanswered.
 * - Fill mode: fills and stops; the applicant reviews and clicks Submit.
 * - Batch mode (userscript only): the applicant confirms the list once. Ashby (since 2026-12-30): each form is filled and saved,
 *   the applicant reads it over and presses Submit Application, and the next job opens once Ashby has accepted it. Lever: a form
 *   is submitted only when every required question was answered by the rules and no captcha challenge is shown. Anything else is
 *   left for the applicant. A spam rejection is recorded and never retried; two in a row stop the batch.
 * - v.21: every other ATS (SmartRecruiters, iCIMS, Workable, BambooHR, Greenhouse, Jobvite, Oracle ...) is filled by generic.js
 *   (AKF_GENERIC, called at the end of this file with these helpers): fill only, the applicant reviews and submits.
 * Requires AKF_RULES (rules.js). Optional: GM_getValue/GM_setValue (Tampermonkey), window.__AKF (bookmarklet setup). */
(function () {
'use strict';
const CORE_SITE = /(^|\.)jobs\.(ashbyhq\.com|lever\.co)$/.test(location.hostname);
let IN_FRAME = false; try { IN_FRAME = window.top !== window.self; } catch (e) { IN_FRAME = true; }
if (CORE_SITE && IN_FRAME) return;   // Ashby / Lever: the top window only, as before (embedded iCIMS / Greenhouse forms need frames)
if (window.__AKF_LOADED) { try { window.__AKF_LOADED.run({ manual: true }); } catch (e) {} return; }
const R = AKF_RULES;
const VERSION = '2027-01-02.1';
const SITE = /(^|\.)jobs\.lever\.co$/.test(location.hostname) ? 'lever' : 'ashby';
// Timers run in a Web Worker: Chrome throttles a background tab's own timers (to once a minute after 5 minutes hidden),
// a worker's timers keep their pace, so a run in a background tab / behind other windows keeps going at full speed.
const sleep = (() => {
  let w = null, seq = 0; const cbs = {};
  try {
    if (!CORE_SITE) throw 0;   // other sites: plain timers (no blob worker for their content-security policy to report)
    w = new Worker(URL.createObjectURL(new Blob(['onmessage=e=>setTimeout(()=>postMessage(e.data.id),e.data.ms)'], { type: 'text/javascript' })));
    w.onmessage = e => { const f = cbs[e.data]; delete cbs[e.data]; if (f) f(); };
    w.onerror = () => { w = null; };
  } catch (e) { w = null; }
  return ms => new Promise(r => {
    if (!w) return setTimeout(r, ms);
    const id = ++seq; cbs[id] = r;
    setTimeout(() => { if (cbs[id]) { delete cbs[id]; r(); } }, ms + 2000);   // fallback if the worker is blocked
    w.postMessage({ id, ms });
  });
})();
function keepAlive() {   // a held Web Lock keeps Chrome from freezing / discarding this tab while a batch runs
  try { if (navigator.locks && !keepAlive.on) { keepAlive.on = true; navigator.locks.request('akf-keepalive', () => new Promise(() => {})); } } catch (e) {}
}
function notify(text) {   // a desktop notification when the applicant is needed (captcha), even with the tab in the background
  try { if (typeof GM_notification === 'function') GM_notification({ title: 'Job filler', text, timeout: 60000 }); } catch (e) {}
}
const clean = s => (s || '').replace(/\s+/g, ' ').replace(/[✱*]/g, '').trim();
const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// ---------------- storage (Tampermonkey storage when available, else this site's localStorage) ----------------
const HAS_GM = typeof GM_getValue === 'function' && typeof GM_setValue === 'function';
const W = (typeof unsafeWindow !== 'undefined' && unsafeWindow) || window;   // the page window (for window.opener)
const S = {
  get(k, d) {
    try {
      if (HAS_GM) { const v = GM_getValue(k); return v === undefined ? d : v; }
      const v = localStorage.getItem('akf_' + k); return v == null ? d : JSON.parse(v);
    } catch (e) { return d; }
  },
  set(k, v) {
    try { if (HAS_GM) GM_setValue(k, v); else localStorage.setItem('akf_' + k, JSON.stringify(v)); return true; }
    catch (e) { return false; }
  },
};
// bookmarklet setup: the helper page puts the applicant's details into the bookmarklet itself
if (window.__AKF && typeof window.__AKF === 'object') {
  const cur = S.get('me', {});
  for (const k of ['email', 'phone', 'street', 'zip']) if (window.__AKF[k]) cur[k] = String(window.__AKF[k]);
  S.set('me', cur);
}
const me = () => S.get('me', {});
const today = (plusDays = 0, yy = false) => {
  const d = new Date(Date.now() + plusDays * 86400000);
  const mm = String(d.getMonth() + 1).padStart(2, '0'), dd = String(d.getDate()).padStart(2, '0');
  return `${mm}/${dd}/${yy ? String(d.getFullYear()).slice(2) : d.getFullYear()}`;
};
const startIn = () => { const w = new Date(Date.now() + 14 * 86400000).getDay(); return 14 + (w === 6 ? 2 : w === 0 ? 1 : 0); };   // the start date on forms: two weeks from today, never a weekend day
const dateAs = (n, f) => { const d = new Date(Date.now() + n * 86400000), p = x => String(x).padStart(2, '0'), M = 'January February March April May June July August September October November December'.split(' '); return f.replace(/[mdyYB]/g, c => c === 'm' ? p(d.getMonth() + 1) : c === 'd' ? p(d.getDate()) : c === 'Y' ? d.getFullYear() : c === 'y' ? p(d.getFullYear() % 100) : M[d.getMonth()]); };
function sub(v) {
  if (Array.isArray(v)) return v.map(sub);
  if (typeof v !== 'string') return v;
  const m = me();
  if (v.includes('{{date:') || v.includes('{{start}}')) v = v.replace(/\{\{start\}\}/g, () => today(startIn())).replace(/\{\{date:(\d+):([^}]+)\}\}/g, (_, n, f) => dateAs(+n, f));
  return v.replace(/\{\{(email|phone|street|zip|today)\}\}/g, (_, k) => k === 'today' ? today(0, true) : (m[k] || '')).replace(/^\s*,\s*/, '').replace(/^\s*santa clara,[^0-9]*?,\s*(?=santa clara,)/i, '');   // no street saved: the city line starts without a stray comma
}
const P = new Proxy({}, { get: (_, k) => (['email', 'phone', 'street', 'zip'].includes(k) ? me()[k] || '' : R.PROFILE[k] || '') });

// ---------------- rules (same order and matching as apply.py's pick) ----------------
const compile = rules => rules.map(([p, v]) => [new RegExp(p), /[A-Z]/.test(p.replace(/\\./g, '')), v]);
const TEXT = compile(R.TEXT_RULES), CHOICE = compile(R.CHOICE_RULES);
// work authorization FIRST (applicant 2026-12-18 ~10:05 PM PT: U.S. citizen, authorized to work in the US for any employer, no
// sponsorship of any kind now or in the future, status "U.S. Citizen"): tools/apply.py's WORKAUTH_TEXT / WORKAUTH_CHOICE, which
// build.py exports as AKF_AUTH on every build (no private data, so also with --reuse-rules). They are tried before every other
// rule: the exported AKF_RULES above can be older than apply.py (they were from 2026-10-30 and answered "Are you a U.S. Person
// (...)?" No, "Is your work authorization subject to an expiration date?" Yes, "Are you a dual citizen?" Yes ...).
const AUTH = (typeof AKF_AUTH !== 'undefined' && AKF_AUTH) || { TEXT_RULES: [], CHOICE_RULES: [] };
const AUTH_TEXT = compile(AUTH.TEXT_RULES), AUTH_CHOICE = compile(AUTH.CHOICE_RULES);
const rx = (p, f) => new RegExp(p, f || '');
const PERSONAL_Q = rx(...R.PERSONAL_Q), TECH_Q = rx(...R.TECH_Q), NOT_MINE = rx(...R.NOT_MINE);
const NO_TECH = rx(...R.NO_TECH), TECH_WORK = rx(...R.TECH_WORK), TECH_ASKS = rx(...R.TECH_ASKS);   // 2026-12-28: when a trading-systems paragraph is no answer
const TECH_BANK = R.TECH_BANK.map(([p, v]) => [new RegExp(p), v]);
const STACK_TRUE = rx(R.STACK_TRUE, 'i'), ENV_TRUE = rx(R.ENV_TRUE, 'i'), OPTION_TRUE = rx(R.OPTION_TRUE, 'i');
const HEAR_BAD = rx(R.HEAR_BAD, 'i'), HEAR_Q = rx(R.HEAR_Q, 'i');
const JOB = { why: '', why2: '', whyFor: new Map(), listed: '', textRules: [], choiceRules: [], bay: false, ny: false, pay: 0 };
// 2026-12-31: special hyphens ("non\u2011compete"), special spaces and invisible characters, as tools/apply.py _PLAIN: the rules only know "-" and " "
const plain = s => (s || '').replace(/[\u2010-\u2013\u2212\uFE63\uFF0D]/g, '-').replace(/[\u00A0\u2002\u2003\u2007\u2009\u202F]/g, ' ').replace(/[\u00AD\u200B-\u200D\u2060\uFEFF]/g, '');
// 2026-12-31: the employer's own name is no topic. Tested with the names of 7,300 followed boards: a name like Zip drew the zip code, Superpower a blank, Citizen the citizenship (about 130
// names). neutral() puts a name in its place that no rule knows (as tools/apply.py neutral / own_names / _named: keep both alike).
const NAME_WORDS = rx('^(?:' + R.NAME_WORDS + ')$'), NAME_TAIL = rx(R.NAME_TAIL, 'i'), NAME_PAST = rx(R.NAME_PAST, 'i'), NAME_BEFORE = rx(R.NAME_BEFORE, 'i'), NAME_AFTER = rx('^' + R.NAME_AFTER, 'i'), NAME_VERB = rx('^' + R.NAME_VERB, 'i');
const escRx = s => s.replace(/[.*+?^${}()|[\]\\\/-]/g, '\\$&');
function ownNames(co) {   // the ways a form writes this employer's name, longest first: 'Citizen Health, Inc.' -> Citizen Health, Inc. / Citizen Health / Citizen
  const out = []; let n = (co || '').replace(/%20|_+/g, ' ').trim();
  while (n.length > 1 && !out.includes(n)) { out.push(n); n = n.replace(NAME_TAIL, '').replace(/^[ ,]+|[ ,]+$/g, ''); }
  for (const y of out.slice()) { const x = y.replace(/\.(?:ai|com|io|co|xyz|app|dev)$/i, ''); if (x.length > 1 && !out.includes(x)) out.push(x); }
  return out;
}
const jobNames = () => [...new Set(ownNames(JOB.company).concat(ownNames(JOB.listed)))];   // as the page names the employer, and as our own list does
function neutral(label) {   // a name of one word is replaced only where the sentence uses it as a name: 'Zip code', 'Remote or hybrid', 'current salary' stay
  if (NAME_PAST.test((JOB.company || '') + ' | ' + (JOB.listed || ''))) return label;   // a former employer: here the name decides ("have you worked for ... before?" is a Yes)
  for (const n of jobNames()) {
    const one = !/\s/.test(n); let out = '', at = 0;
    for (const m of label.matchAll(new RegExp('(?<![\\w.\\-])' + escRx(n) + '(?![\\w\\-])', 'g'))) {
      const b = label.slice(0, m.index), a = label.slice(m.index + n.length);
      if (one && (NAME_AFTER.test(a) || !(NAME_BEFORE.test(b) || (/(?:^|[.?!:;\n])\s*$/.test(b) && NAME_VERB.test(a)) || /^['\u2019]s\b/.test(a)))) continue;
      out += label.slice(at, m.index) + 'Acmera'; at = m.index + n.length;
    }
    label = out + label.slice(at);
  }
  return label;
}
function named(src) {   // was this rule written for this very employer? (its name stands in the pattern and is not an ordinary word)
  const p = src.replace(/\\(.)/g, '$1').toLowerCase();
  return jobNames().some(n => n.length > 2 && rx('(?<![a-z0-9])' + escRx(n.toLowerCase()) + '(?![a-z0-9])').test(p) && !NAME_WORDS.test(n.toLowerCase()) && !NAME_PAST.test(n));
}
function ruleFor(label, kind) {   // the raw value of the first rule that knows this question (may hold {{email}} ...), undefined when none does; generic.js uses it too
  label = plain(label);
  const rules = kind === 'text' ? JOB.textRules.concat(AUTH_TEXT, TEXT) : JOB.choiceRules.concat(AUTH_CHOICE, CHOICE);
  const first = t => { const l = t.toLowerCase(); return rules.findIndex(([re, upper]) => re.test(l) || (upper && re.test(t))); };
  let i = first(label); const bare = neutral(label);
  if (bare !== label) { const j = first(bare); if (j !== i && !(i >= 0 && named(rules[i][0].source))) i = j; }
  return i < 0 ? undefined : rules[i][2];
}
function whyText(q) {   // "why us": this job's own text; a second such question on the same form gets the other text, not the same paragraph again
  if (!JOB.why || !JOB.why2 || !q) return JOB.why;
  if (/\b(?:message|note)\b/i.test(q) && !/\bwhy\b/i.test(q)) return JOB.why2;   // a message to the hiring team: what I bring; "why us" keeps its own text
  const k = (normQ(q) || q).toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();   // the same question always gets the same text (second pass, repeated look-ups)
  if (!JOB.whyFor.has(k)) JOB.whyFor.set(k, JOB.whyFor.size);
  return JOB.whyFor.get(k) % 2 ? JOB.why2 : JOB.why;
}
// a length the question itself sets ("in 2-3 sentences", "max 100 words"): the answer ends after a whole sentence within it (tools/apply.py asked_len / fit_ask, the same tests)
const LEN_NUM = { one: 1, a: 1, single: 1, two: 2, three: 3, four: 4, five: 5, six: 6, 'a couple of': 2, 'a couple': 2, 'a few': 4, few: 4 };
function askedLen(q) {
  const l = plain(q || '').toLowerCase();
  for (const [src, kind] of [[R.LEN_S, 's'], [R.LEN_W, 'w']]) for (const m of l.matchAll(rx(src, 'g'))) {
    if (/(?:at least|minimum(?: of)?|min\.?(?: of)?|more than|over)\s*$/.test(l.slice(0, m.index)) || /^\s*(?:minimum|or more|at least|\+)/.test(l.slice(m.index + m[0].length))) continue;
    const n = Math.max(...m.slice(1, 3).filter(Boolean).map(x => LEN_NUM[x] || +x));
    return [kind === 'w' && m[3].startsWith('char') ? 'c' : kind, n];
  }
  return null;
}
function fitAsk(q, v) {
  if (typeof v !== 'string' || v.length <= 140) return v;
  const a = askedLen(q); if (!a) return v;
  const [kind, n] = a, ends = [];
  for (const m of v.matchAll(rx(R.SENT_END, 'g'))) { const e = m.index + m[0].length; if (!rx(R.SENT_ABBR, 'i').test(v.slice(0, e).replace(/["')\]]+$/, ''))) ends.push(e); }
  const good = ends.filter((e, i) => kind === 's' ? i < n : kind === 'w' ? v.slice(0, e).split(/\s+/).filter(Boolean).length <= n : e <= n);
  return good.length ? v.slice(0, good[good.length - 1]).trim() : v;
}
function pick(label, kind) {
  const v = ruleFor(label, kind);
  if (v === undefined) return null;
  if (JOB.why && typeof v === 'string' && v === R.WHY_US) return fitAsk(label, whyText(kind === 'text' ? label : ''));
  return fitAsk(label, payFit(label, sub(v)));
}
// 2026-12-31: what the applicant wants to earn stays inside the pay range the job states (tools/apply.py pay_top, pay_fit, the same tests). JOB.pay = top of that range, 0 = not stated.
const PAY_N = String.raw`(\d{1,3}(?:,\d{3})+|\d{5,6}|\d{2,3}(?:\.\d+)?)(?:\.\d\d)? ?([kK]\b)?`;
const PAY_R = new RegExp(String.raw`(\$|\busd) ?` + PAY_N + String.raw`(?: ?usd\b)?(?: ?(?:/|per |a )(?:yr|year|annum)\b)? ?(?:-|to|and|through) ?(?:(?:us ?)?\$ ?|usd ?)?` + PAY_N + String.raw`|()\b` + PAY_N + String.raw`(?: ?usd\b)? ?(?:-|to) ?` + PAY_N + String.raw`(?= ?(?:usd|per year|annually|/ ?(?:yr|year))\b)`, 'gi');
function payTop(text) {   // the highest yearly pay a text states as a range, 0 when it states none
  const t = String(text || '').replace(/[\u2010-\u2015\u2212]/g, '-').slice(0, 80000).replace(/\s+/g, ' '); let best = 0;
  for (const m of t.matchAll(PAY_R)) {
    const [a, ak, b, bk] = m[1] !== undefined ? m.slice(2, 6) : m.slice(7, 11);
    let lo = +a.replace(/,/g, ''), hi = +b.replace(/,/g, '');
    if (ak || (bk && lo < 1000)) lo *= 1000;
    if (bk || (ak && hi < 1000)) hi *= 1000;
    if (lo >= 60000 && lo <= hi && hi <= 900000 && hi <= lo * 3) best = Math.max(best, Math.trunc(hi));
  }
  return best;
}
function postingPay() {   // the posting's own text without its form: the answer options of a pay question are no posted range
  let h = '';
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) { try { for (const x of [].concat(JSON.parse(s.textContent))) { if (!x) continue; h += ' ' + String(x.description || '').replace(/<[^>]+>/g, ' ').replace(/&(mdash|ndash|#821[12]);/g, '-').replace(/&(nbsp|#160);/g, ' '); const w = x.baseSalary && x.baseSalary.value; if (w && /year/i.test(w.unitText || '') && w.minValue && w.maxValue) h += ` $${w.minValue} - $${w.maxValue}`; } } catch (_) { /* not JSON */ } }
  try { const b = document.body.cloneNode(true); b.querySelectorAll('form,select,fieldset,textarea,script,style,[role="listbox"],[role="radiogroup"],.ashby-application-form-container').forEach(x => x.remove()); h += ' ' + b.textContent.slice(0, 80000); } catch (_) { /* no body yet */ }
  return h;
}
const money = n => '$' + n.toLocaleString('en-US');
function payFit(q, v) {
  const top = (/\be\.?g\b|example|format|such as/i.test(q || '') ? 0 : payTop(q)) || JOB.pay || 0;
  if (!(top >= 60000 && top < 325000)) return v;
  const lo = top >= 260000 ? 250000 : Math.min(top, 250000), hi = top >= 260000 ? top : lo, rng = hi > lo ? `${money(lo)} - ${money(hi)}` : money(hi);
  if (typeof v === 'string') {
    const s = v.trim(), mo = n => money(Math.floor(Math.floor(n / 12) / 100) * 100);
    if (['200000', '250000', '325000'].includes(s) && /salary|compensation|\bpay\b|\bctc\b|remuneration|earn|\brate\b|\bbase\b/i.test(q || '')) return String(Math.min(+s, hi));
    if (s.startsWith('$21,000 - $27,000 per month')) return `${mo(lo)}${hi > lo ? ' - ' + mo(hi) : ''} per month (about ${rng} per year)`;
    return v.replace(/(USD ?)?\$?250,000 - \$?325,000/g, (_, u) => u ? 'USD ' + rng.replace(/\$/g, '') : rng);
  }
  if (Array.isArray(v) && v.some(x => typeof x === 'string' && x.startsWith('__PAY__'))) {
    const over = x => { const b = numBand(x, true); return !!b && b[0] >= 1000 && b[0] > top; };
    return [hi > lo ? `__PAY__${lo}-${hi}` : `__PAY__${hi - 5000}-${hi}`, ...v.filter(x => !x.startsWith('__PAY__') && !over(x))];
  }
  return v;
}
// options a work-authorization / citizenship question never takes (tools/apply.py sponsor_claim / status_claim, the same tests):
// 'Yes, but I will need sponsorship', 'H-1B / OPT', 'Permanent Resident', 'Non-U.S. citizen', 'Visa holder', 'not authorized to work'.
// Used here for Ashby / Lever radios, menus and lists, and by generic.js (mask) on every other ATS.
const AUTH_LBL = /authori[sz]|sponsor|\bvisa\b|immigration|work permit|right to work|eligib\w* to work|citizenship|legally (able|eligible|permitted|allowed)/i;
const STATUS_LBL = /authori[sz]|sponsor|\bvisa\b|immigration|work permit|right to work|eligib\w* to work|citizen|legally (able|eligible|permitted|allowed)|u\.?s\.? person|permanent resident|export|work status/i;
function sponsorClaim(t) {
  const s = (t || '').toLowerCase();
  if (/^\s*no\b|\b(do|does|will|would|shall)( not|n.?t)\b.{0,25}\b(need|require)|\bnever\b.{0,25}\b(need|require)|\bnot (need|require)|\bwithout\b|\bno (visa |employer |company |immigration )?sponsorship|\bnot (currently )?(on|hold\w*|hav\w*) (a |an |any )?(temporary|visa|h-?1)|\bnot required\b|\bnot applicable\b|^\s*n\/?a\b/.test(s)) return false;
  if (/\b(need|needs|needing|require|requires|requiring|may need|may require|would need|would require|with)\b.{0,30}\bsponsor|\bsponsorship (is )?(needed|required)\b/.test(s)) return true;
  return /\b(h-?1b?|f-?1|opt(?![-\s]?(?:in|out)\b)|stem opt|cpt|tn|l-?1|e-?3|j-?1|o-?1|h-?4)\b/.test(s) && !/citizen|green card|permanent/.test(s);
}
function statusClaim(t) {
  const s = (t || '').toLowerCase();
  if (/\bnon[- ]?(u\.?\s?s\.?[- ]?|us[- ]|united states |american )?citizen|\bnot (a |an )?(u\.?\s?s\.?|us|united states|american) (citizen|person|national)\b|\bforeign (national|citizen|person)\b|\bnot (legally |currently |yet )?(authori[sz]ed|eligible|permitted) to work\b|\b(un|not )able to (legally |lawfully )?work\b/.test(s)) return true;
  if (/^\s*(no|n\/?a|na|none)\b|\bnot applicable\b|\bcitizen|\b(not|never|don'?t|do not|does not|without)\b/.test(s)) return false;
  return /\bgreen card|\bpermanent resident|\blawful permanent|\b(refugee|asylee|asylum)\b|\bvisa holder|\b(on|hold\w*|have|with) (a |an )?(valid )?(work |employment |temporary |student |dependent )?visas?\b|\bwork visa\b|\btemporary\b|\bead\b|employment authori[sz]ation (card|document)|\b(tps|daca)\b/.test(s);
}
const authBad = (t, q) => !!t && ((AUTH_LBL.test(q || '') && sponsorClaim(t)) || (STATUS_LBL.test(q || '') && statusClaim(t)));
// 2026-12-31 (apply.py mask_hear, the same tests): never "Yes, I am local" for an office outside the Bay Area, never "I would relocate" for a place other than New York
const COMMUTE_CLAIM = rx(R.COMMUTE_CLAIM, 'i'), RELOC_CLAIM = rx(R.RELOC_CLAIM, 'i'), CLAIM_NEG = rx(R.CLAIM_NEG, 'i'), BAY_LBL = rx(R.BAY_LBL, 'i'), NY_LBL = rx(R.NY_LBL, 'i'), OTHERP = rx(R.OTHERP, 'i'), NOMOVE = rx(R.NOMOVE, 'i');
function placeBad(t, q) {
  if (!t || CLAIM_NEG.test(t)) return false;
  const l = q || '', bay = BAY_LBL.test(l) || BAY_LBL.test(t), ny = NY_LBL.test(l) || NY_LBL.test(t);
  if (COMMUTE_CLAIM.test(t)) return !bay && (!JOB.bay || NY_LBL.test(l) || OTHERP.test(l));
  return RELOC_CLAIM.test(t) && !ny && !BAY_LBL.test(l) && OTHERP.test(l + ' ' + t);
}
// 2026-12-31 (apply.py mask_hear, the same test): "Outside the United States" is never picked for a question about where the applicant is now
const ARB = rx(R.ARB, 'i');   // 2027-01-01: binding arbitration and waivers of legal rights are never accepted for the applicant
const COMMIT = rx(R.COMMIT, 'i');   // a candidate NDA, paying money back, a minimum stay, biometric data, likeness, monitoring
const ESIGN = rx(R.ESIGN, 'i');   // 2027-01-01: a box the form itself calls a signature: the applicant's own
const OUT_US = rx(R.OUT_US, 'i'), OUT_Q = rx(R.OUT_Q, 'i'), NOW_Q = rx(R.NOW_Q, 'i'), AWAY = rx(R.AWAY, 'i'), HERE = rx(R.HERE, 'i');
const outBad = (t, q) => !!t && ((OUT_US.test(t) && OUT_Q.test(q || '')) || (AWAY.test(t) && NOW_Q.test(q || '') && !HERE.test(t) && !CLAIM_NEG.test(t)));   // nor another state, city or country ("US - Texas" begins with "US")
const YEARS_OF = R.YEARS_OF.map(([p, n]) => [rx(p), n]);
function yearsKnown(q) {   // years the applicant has in the subject this question names, null when they are not on file
  const l = (q || '').toLowerCase();
  if (/\b(?:ai|ml|llms?|machine learning|gen-?ai|generative|agentic|rag)\b/.test(l)) return 3;
  const y = YEARS_OF.find(([re]) => re.test(l)); return y ? y[1] : null;
}
function yesBands(texts, q) {   // 'Yes, 5+ years' / 'Yes, 1-4 years' / 'No': the options whose band does not hold the years on file
  const yb = texts.filter(t => t && /^\s*yes\b.*\d/i.test(t)).map(t => [t, numBand(t)]).filter(x => x[1]);
  if (yb.length < 2 || !yb.some(([t]) => /\b(?:years?|yrs?)\b/i.test(t))) return new Set();
  const n = yearsKnown(q); return new Set(yb.filter(([, b]) => n === null || !(b[0] <= n + 0.5 && n + 0.5 <= b[1])).map(x => x[0]));
}
const authMask = (texts, q) => { const wrong = yesBands(texts, q); return texts.map(t => authBad(t, q) || placeBad(t, q) || outBad(t, q) || wrong.has(t) || (t && (ARB.test(t) || ESIGN.test(t)) && !CLAIM_NEG.test(t)) ? '' : t); };   // 2027-01-01: nor "I agree to the arbitration agreement" or a signature in a list of boxes
const EXP_Q = /^(?:do|have|are) you\b.{0,80}\b(?:experienced?|worked|expertise|background|proficien\w*|familiar\w*|used|hands-on)\b/i;
function yearsPref(q, texts) {   // "Do you have experience with C++?" over a list of ranges (None / 1-5 years / 10+ years): the band of the years on file
  if (!EXP_Q.test(q) || texts.filter(t => t && numBand(t)).length < 2) return null;
  const n = yearsKnown(q); return n ? ['__YEARS__' + n] : null;
}
function techAnswer(label) {
  let l = plain(label).toLowerCase();
  if (PERSONAL_Q.test(l) || !TECH_Q.test(l)) return null;
  if (NO_TECH.test(l)) return null;   // other fields, tastes, ratings: left to the applicant
  if (/^\s*if (yes|so|applicable|other)\b/.test(l)) {
    if (/government|clearance|relative|referr|sponsor|visa|previous(ly)? (employ|work)|worked (for|at)|non-?compete|convict/.test(l)) return 'N/A';   // technical follow-ups are answered (applicant, 2026-10-08)
    l = l.replace(/^\s*if (yes|so|applicable)[,:]?\s*/, '');
  }
  const count = re => (l.match(new RegExp(re.source, 'g')) || []).length;
  const hits = TECH_BANK.map((b, i) => [count(b[0]), i, b]).filter(x => x[0] > 0).sort((a, b) => b[0] - a[0] || a[1] - b[1]).slice(0, 2).map(x => x[2][1]);
  if (!hits.length && !(TECH_WORK.test(l) && TECH_ASKS.test(l))) return null;   // the general paragraph only for open questions about engineering work
  let ans = hits.length ? hits.join(' ') : R.TECH_DEFAULT;
  return ans;   // applicant (2026-10-08): Yes to all technical questions - no 'rather than X' disclaimer
}
function category(title, desc) {
  const t = (title || '') + ' ' + (desc || ''); let best = ['platform', 0];
  for (const [c, p] of R.CATS) { const n = (t.match(new RegExp(p, 'gi')) || []).length; if (n > best[1]) best = [c, n]; }
  return best[0];
}
function whyFor(company, title, desc) {
  const cat = category(title, desc); const co = (company || 'your team').trim();
  return `I want to join ${co} as ${title} because ${R.WHY_BY_CAT[cat] || R.WHY_BY_CAT.platform}. ` +
    'I still write critical-path code in Python, Go, Rust and C++, I measure what I build, and I am based in Santa Clara, CA with no sponsorship needed.';
}
function coverText(company, title, desc) {
  const cat = category(title, desc); company = company || 'your team';
  return `Dear ${company} Hiring Team,\n\nI am applying for the ${title} role. I bring the combination this position needs: the ability to design the architecture, build the critical software and lead engineering through delivery. Across 25+ years in financial technology, distributed systems and, most recently, agentic AI and open-model inference, I have worked where performance, correctness and trust are non-negotiable.\n\n${R.PARA[cat] || R.PARA.platform}\n\nI still write critical-path Python, Rust, C++ and Go, I use agentic engineering practices daily, and I measure what I build. I am based in Santa Clara, CA, fully authorized to work in the United States with no sponsorship required, open to remote, hybrid or relocation, and available to start immediately.\n\nI would welcome the chance to discuss how I can contribute to ${company}.\n\nSincerely,\nAmbarish Krishnamurthy\n${P.email} | ${P.phone} | ${P.linkedin}`;
}
// an option that says the applicant lives or is based somewhere they are not (they live in Santa Clara, California): never picked (apply.py place_claim)
const LIVE_IN = /\b(?:i(?:['’]m| am| have been)?|am|are|is) (?:currently |already |now )?(?:live|living|reside|residing|based|located)\b.{0,25}?\b(?:in|near|within|around|to)\b(.{2,60})/i;
const HOME_PLACE = /san francisco|bay area|\bsf\b|silicon valley|santa clara|san jose|palo alto|mountain view|sunnyvale|california|\bca\b|\busa?\b|\bu\.s\.?|united states|america|pacific|west coast|\bpst\b|remote|commut|one of (these|the)\b|\b(this|the) (area|city|location|region|office|country|state)\b/i;
function placeClaim(t) {
  const s = (t || '').toLowerCase();
  if (/\b(live|living|based) locally\b/.test(s) && !/\b(not|don.?t|never)\b/.test(s)) return true;
  if (/\b(require|need)\b.{0,20}\brelocation (support|assistance|package)/.test(s) && !/\b(not|don.?t|no)\b/.test(s)) return true;
  const m = s.match(LIVE_IN);
  return !!(m && !/\b(not|don.?t|never|outside|elsewhere)\b/.test(s.slice(0, m.index + m[0].length)) && !HOME_PLACE.test(m[0]));
}
// option text t satisfies preference pref (apply.py _match): equal, leading phrase, or (loose) whole-word
function match(t, pref, strict) {
  const tl = (t || '').toLowerCase().trim(), pl = (pref || '').toLowerCase().trim();
  if (!tl || !pl || placeClaim(tl)) return false;
  if ((pl === 'hybrid' || pl === 'remote') && /^no\b/.test(tl)) return false;   // 'No, I can only work hybrid' is a refusal, not the answer 'Hybrid'
  if (pl.includes('relocat') && NOMOVE.test(tl) && !NOMOVE.test(pl)) return false;   // 2026-12-31: 'I am not local and not willing to relocate' holds the words 'willing to relocate'
  if (tl !== pl && /^(?:male|man)$/.test(pl) && /\btrans|\bcis|non-?binary|\bgender ?(?:queer|fluid|non)|two-?spirit|intersex|\b(?:bi|a)gender/.test(tl) && !(tl.startsWith(pl) && /\binclu|\bcis/.test(tl))) return false;   // 2026-12-29: 'Man' never picks 'Trans man' (apply.py _match)
  if (/^he\b/.test(pl) && /\b(?:they|them|she|her|hers|ze|xe|ey)\b/.test(tl)) return false;   // 'He / Him' never picks 'He / Him and They / Them'
  if (tl === pl || new RegExp('^' + esc(pl) + "($|[\\s,./:;()\\-'])").test(tl)) return true;
  if (strict) return false;
  return pl.length >= 3 && new RegExp('(^|[^a-z0-9])' + esc(pl) + '($|[^a-z0-9])').test(tl);
}
// 2026-12-28: a menu of ranges ('3-5 years', '10+', 'Less than 1 year', '$180k - $220k'): the band that holds the number. tools/apply.py num_band / band_index, the same tests.
function numBand(t, money) {
  const s = String(t || '').toLowerCase().replace(/[\u2010-\u2015\u2212]/g, '-');
  if (money && /\b(hour|hourly|hr|month|monthly|week|weekly|day|daily)\b|\/ ?h/.test(s)) return null;
  if (!money && /^\s*(none|no experience|zero|n\/a|not applicable)\b/.test(s)) return [0, 0];
  let v = [...s.matchAll(/(\d[\d,]*(?:\.\d+)?)\s*(k\b)?/g)].map(m => +m[1].replace(/,/g, '') * (m[2] ? 1000 : 1));
  if (money) v = v.map(x => x < 1000 ? x * 1000 : x);
  if (!v.length || v.length > 2) return null;
  if (v.length === 2) return v[1] >= v[0] && /-|\bto\b|\band\b|~/.test(s) ? [v[0], v[1]] : null;
  if (/\b(less|fewer|under|below|up to)\b|^\s*</.test(s)) return [0, /up to/.test(s) ? v[0] : v[0] - 0.01];
  if (/\+|\bor (more|above|over|higher|greater)\b|\b(more|greater|over|above|at least|minimum)\b|^\s*>|\band (above|up|over)\b/.test(s)) return [v[0], 1e9];
  return [v[0], v[0] + (money ? 0 : 0.99)];
}
function bandIndex(texts, token) {   // '__YEARS__6': the narrowest range that holds 6, else the highest one below it; '__PAY__250000-325000': the range that shares most with it
  const money = token.startsWith('__PAY__'), B = [], one = texts.filter(Boolean).length < 2;
  texts.forEach((t, i) => { const b = t && numBand(t, money); if (b) B.push([i, b]); });
  if (!B.length) return -1;
  const top = L => L.length ? L.reduce((a, b) => (b[0] > a[0] || (b[0] === a[0] && b[1] > a[1])) ? b : a)[2] : -1;
  if (money) {
    const [lo, hi] = token.slice(7).split('-').map(Number), shared = B.filter(([, b]) => Math.min(b[1], hi) >= Math.max(b[0], lo)).map(([i, b]) => [Math.min(b[1], hi) - Math.max(b[0], lo), -b[0], i]);
    if (shared.length) return top(shared);
    return one ? -1 : top(B.filter(([, b]) => b[1] < lo && b[1] >= 180000).map(([i, b]) => [b[1], i, i]));
  }
  const n = Number(token.slice(9)) + 0.5, inside = B.filter(([, b]) => b[0] <= n && n <= b[1]).map(([i, b]) => [-(Math.min(b[1], 100) - b[0]), -i, i]);
  if (inside.length) return top(inside);
  return one ? -1 : top(B.filter(([, b]) => b[1] > 0 && b[1] < n).map(([i, b]) => [b[1], i, i]));
}
const typedPref = prefs => prefs.find(p => typeof p === 'string' && !p.startsWith('__')) || '';   // what may be typed into a list to narrow it: never a token
function bestIndex(texts, prefs) {
  for (const pv of prefs) {
    if (typeof pv !== 'string') continue;
    if (/^__(YEARS|PAY)__/.test(pv)) { const b = bandIndex(texts, pv); if (b >= 0) return b; continue; }
    let i = texts.findIndex(t => t && t.toLowerCase().trim() === pv.toLowerCase().trim()); if (i >= 0) return i;
    for (const strict of [true, false]) { i = texts.findIndex(t => t && match(t, pv, strict)); if (i >= 0) return i; }
  }
  return -1;
}

// "Select all that apply" (tools/apply.py tick_set, the same tests): the indexes of the options that are true for the applicant; [] = none is known: leave the question open;
// null = another kind of question (source, race, one answer): the caller goes on as before
const TICKS = (R.TICKS || []).map(t => [rx(t[0], 'i'), t[1] ? rx(t[1], 'i') : null, rx(t[2], 'i'), t[3] ? rx(t[3], 'i') : null, t[4]]);
const TICK_NEG = rx(R.TICK_NEG, 'i'), TICK_SKIP = rx(R.TICK_SKIP, 'i'), TICK_Q = rx(R.TICK_Q, 'i'), NOTPROD = rx(R.NOTPROD, 'i'), PRODQ = rx(R.PRODQ, 'i'), TICK_LEAVE = rx(R.TICK_LEAVE, 'i'), TICK_FEW = rx(R.TICK_FEW, 'i'), TICK_BEST = rx(R.TICK_BEST, 'i'), TICK_ORDER = (R.TICK_ORDER || []).map(p => rx(p, 'i')), STACK_FALSE = rx(R.STACK_FALSE, 'i');
function tickSet(q, opts) {
  const ql = plain(q || '').toLowerCase(), O = opts.map(o => plain(o || '').toLowerCase().trim());
  if (O.length < 2 || TICK_SKIP.test(ql) || O.filter(Boolean).every(o => /^(?:yes|no)\b/.test(o))) return null;
  if (TICK_LEAVE.test(ql)) return [];
  const few = ql.match(TICK_FEW), n = few ? Math.max(...few.slice(1).filter(Boolean).map(x => ({ two: 2, three: 3, four: 4, five: 5 })[x] || +x)) : 0;
  if (n === 1) return null;
  const cut = ks => {   // "select up to 3": the strongest first
    if (!n || ks.length <= n) return ks;
    const rank = k => { const r = TICK_ORDER.findIndex(p => p.test(O[k])); return r < 0 ? 99 : r; };
    return [...ks].sort((a, b) => rank(a) - rank(b) || a - b).slice(0, n).sort((a, b) => a - b);
  };
  const prod = PRODQ.test(ql);
  const trueOnes = (tt, tf) => O.map((o, i) => i).filter(i => O[i] && tt.test(O[i]) && !(tf && tf.test(O[i])) && (!TICK_NEG.test(O[i]) || O[i].includes('all of the above')) && !(prod && NOTPROD.test(O[i])));
  const w = pick(q, 'choice');
  if (Array.isArray(w) && w[0] === '__MULTI__') {
    const ks = [];
    for (const p of w.slice(1)) { const k = bestIndex(opts, [String(p)]); if (k >= 0 && !ks.includes(k)) ks.push(k); }
    return cut(ks);
  }
  if (Array.isArray(w) && w[0] === '__ASK__') return [];   // a rule that leaves the question to the applicant is final
  for (const [tq, to, tt, tf, how] of TICKS) {
    if (!tq.test(ql) || (to && O.filter(o => to.test(o)).length < 2)) continue;
    if (how === 'none') { const k = O.findIndex(o => /^(?:none|no\b|n\/?a\b|not applicable|i (?:do not|don'?t) (?:have|hold))/.test(o)); return k >= 0 ? [k] : []; }
    const ks = trueOnes(tt, tf);
    if (how === 'all' && O.some((o, i) => o && !ks.includes(i) && !(tf && tf.test(o)))) return [];
    return cut(ks);
  }
  if (!TICK_Q.test(ql)) return null;
  let ks = trueOnes(STACK_TRUE, STACK_FALSE);
  if (/\blanguages?\b/.test(ql) && /\bexperts?\b|\bexpertise\b|\bstrongest\b|\bprimary\b|\bbest\b|\bdeep\w*\b/.test(ql)) { const best = ks.filter(k => TICK_BEST.test(O[k])); if (best.length) ks = best; }
  if (!ks.length && /\benvironments?\b|\bbest describes?\b|\bcompan\w+|\borgani[sz]ation|\bcultures?\b|\bsettings?\b/.test(ql)) ks = trueOnes(ENV_TRUE, STACK_FALSE);
  return ks.length ? cut(ks) : null;
}

// ---------------- DOM helpers ----------------
// Ashby saves every answer to its server by itself, one call per field (ApiSetFormValue); Submit only names the saved form,
// so an answer Ashby never saved is EMPTY on its side however ticked it looks on screen. A click is saved at once; typed text
// is saved the moment the field loses focus (Tab / click elsewhere), otherwise 0.5 s later by a timer that Chrome slows in a
// window that is not in front - and in such a window the browser sends the page no focus / blur events at all. So every field
// gets what a person's Tab gives it (focus in, the value, Tab, focus out), and Submit waits until Ashby has saved them all.
let LAST_EDIT = 0, EDITS_FOR = '';
const EDITS = {};   // field path -> when this filler last changed it
const pathOfEl = el => { const h = el && el.closest && el.closest('[data-field-path]'); return (h && h.getAttribute('data-field-path')) || (el && /^_systemfield_/.test(el.id || '') ? el.id : ''); };
function edited(el) { LAST_EDIT = Date.now(); const p = pathOfEl(el); if (p) EDITS[p] = LAST_EDIT; }
function unedit(el) { const p = pathOfEl(el); if (p) delete EDITS[p]; }
function fire(el, type, bubbles) { try { el.dispatchEvent(new FocusEvent(type, { bubbles })); } catch (e) {} }
function touch(el) {   // focus the field like a person; when the browser sends no focus events (window not in front), send them
  if (!el) return;
  let got = false; const h = () => { got = true; };
  try { el.addEventListener('focusin', h, true); el.focus(); } catch (e) {} finally { try { el.removeEventListener('focusin', h, true); } catch (e) {} }
  if (!got) { fire(el, 'focus', false); fire(el, 'focusin', true); }
}
function leave(el, tab = true) {   // Tab out of the field: Ashby saves it the moment it loses focus
  if (!el) return;
  if (tab) for (const t of ['keydown', 'keyup']) { try { el.dispatchEvent(new KeyboardEvent(t, { key: 'Tab', code: 'Tab', keyCode: 9, which: 9, bubbles: true, cancelable: true })); } catch (e) {} }
  let got = false; const h = () => { got = true; };
  try { el.addEventListener('focusout', h, true); if (document.activeElement === el) el.blur(); } catch (e) {} finally { try { el.removeEventListener('focusout', h, true); } catch (e) {} }
  if (!got) { fire(el, 'blur', false); fire(el, 'focusout', true); }
}
function hover(el) {   // the pointer arriving over it first, as a real mouse does before a click (lists highlight the item on hover)
  for (const t of ['pointerover', 'pointerenter', 'mouseover', 'mouseenter', 'pointermove', 'mousemove']) {
    try { const E = t.startsWith('pointer') && typeof PointerEvent === 'function' ? PointerEvent : MouseEvent; el.dispatchEvent(new E(t, { bubbles: !/enter$/.test(t), cancelable: true, button: 0 })); } catch (e) {}
  }
}
const MARK = /__[A-Z]{3,}__/;   // a rule's internal token (__ASK__, __PAY__...) is never typed into a form, whatever the rules return
function setValue(el, v) {
  if (MARK.test(String(v))) return;
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const desc = Object.getOwnPropertyDescriptor(proto, 'value');
  touch(el); edited(el);
  desc.set.call(el, v);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
}
// Ashby's saves, watched from inside the page (a userscript cannot see the page's own requests): each save's field path,
// start time and outcome go on <html data-akf-saves> for settleSaves() below.
const SAVE_HOOK = `(() => { if (window.__akfSaves) return; const st = window.__akfSaves = { pend: 0, n: 0, last: 0, ok: {}, bad: {} };
  const put = () => { try { document.documentElement.setAttribute('data-akf-saves', JSON.stringify(st)); } catch (e) {} };
  const of = window.fetch;
  window.fetch = function (u, o) {
    let path = null; try { const b = o && o.body; if (typeof b === 'string' && b.indexOf('ApiSetFormValue') >= 0) path = JSON.parse(b).variables.path; } catch (e) {}
    const p = of.apply(this, arguments);
    if (path == null) return p;
    const t0 = Date.now(); st.pend++; st.n++; st.last = t0; put();
    const done = (ok, why) => { st.pend--; st.last = Date.now(); if (ok) { if (!(st.ok[path] > t0)) st.ok[path] = t0; delete st.bad[path]; } else st.bad[path] = String(why || 'failed').slice(0, 80); put(); };
    p.then(r => { if (!r.ok) return done(false, 'HTTP ' + r.status); r.clone().json().then(j => done(!(j && j.errors && j.errors.length), j && j.errors && j.errors[0] && j.errors[0].message), () => done(true)); }, e => done(false, e && e.message));
    return p;
  };
  put();
})();`;
function hookSaves() {
  if (SITE !== 'ashby' || document.documentElement.hasAttribute('data-akf-saves')) return;
  try { if (typeof GM_addElement === 'function') GM_addElement('script', { textContent: SAVE_HOOK }); } catch (e) {}
  if (document.documentElement.hasAttribute('data-akf-saves')) return;
  try {   // the page's CSP admits scripts that carry its nonce
    const s = document.createElement('script'); const n = [...document.scripts].map(x => x.nonce).find(Boolean);
    if (n) s.nonce = n;
    s.textContent = SAVE_HOOK; (document.head || document.documentElement).appendChild(s); s.remove();
  } catch (e) {}
}
const savesNow = () => { try { return JSON.parse(document.documentElement.getAttribute('data-akf-saves') || 'null'); } catch (e) { return null; } };
function unsaved() {   // fields this filler changed that Ashby has not confirmed saving since (null: saves cannot be watched here)
  const s = savesNow(); if (!s) return null;
  return Object.keys(EDITS).filter(p => s.bad[p] || !(s.ok[p] >= EDITS[p] - 20));
}
async function settleSaves(ms = 15000) {   // until every change is saved (or failed), at most ms
  const t0 = Date.now(); let u = unsaved();
  while (Date.now() - t0 < ms) {
    const s = savesNow(); u = unsaved();
    if (!s || !s.n) { if (Date.now() - LAST_EDIT > 2500) return null; }   // not watchable (Lever / the page refused the hook / a form that saves nothing per field): a quiet pause
    else if (!s.pend && u.every(p => s.bad[p])) return u;
    await sleep(250);
  }
  return u;
}
function press(el) {   // never throws: a failed synthetic event must not cost the answer (the plain click still runs)
  hover(el);
  for (const t of ['pointerdown', 'mousedown', 'pointerup', 'mouseup']) {
    try { const E = t.startsWith('pointer') && typeof PointerEvent === 'function' ? PointerEvent : MouseEvent; el.dispatchEvent(new E(t, { bubbles: true, cancelable: true, button: 0, buttons: t.endsWith('down') ? 1 : 0 })); } catch (e) {}
  }
  try { el.click(); } catch (e) {}
}
const visible = el => !!(el && (el.offsetParent || el.getClientRects().length));
function labelOf(input) {
  const l = input.id && document.querySelector('label[for="' + CSS.escape(input.id) + '"]');
  if (l && clean(l.innerText)) return clean(l.innerText);
  const c = input.closest('label'); if (c && clean(c.innerText)) return clean(c.innerText);
  let p = input.parentElement;
  for (let i = 0; i < 4 && p; i++) { const t = clean(p.innerText); if (t && t.length < 300) return t; p = p.parentElement; }
  return input.name || '';
}
const ENTRY_SEL = SITE === 'lever'
  ? '#application-form .application-question, form[action*="apply"] .application-question, .application-additional, .eeo-section .application-question'
  : '.ashby-application-form-field-entry, fieldset.ashby-application-form-input-checkbox-group, fieldset[class*="fieldEntry"]';
function entries() {
  return [...document.querySelectorAll(ENTRY_SEL)]
    .filter((e, i, a) => visible(e) && !a.some(o => o !== e && o.contains(e)));
}
const GENERIC_LABEL = /^(?:please )?(?:choose|select|pick|specify|indicate|check|tick|mark|answer|respond)(?: (?:one|an?|any|all|the|that|apply|applies|from|of|below|following|options?|answers?|response|list|best|appropriate|correct|most|single|here|if|applicable|dropdown|menu|to|your))*[\s:.?*✱]*$/i;
function titleOf(e) {
  if (SITE === 'lever') {
    const t = e.querySelector('.application-label, .text, label, legend, h4');
    const s = t ? clean(t.innerText) : clean((e.innerText || '').split('\n')[0]);
    if (GENERIC_LABEL.test(s)) {   // the question itself stands in the card's heading ("How did you hear about us?" / "Please choose from the following:")
      const c = e.closest('.section') && e.closest('.section').querySelector('h4[data-qa="card-name"], h4'), h = c ? clean(c.innerText) : '';
      if (h && !s.includes(h)) return h + ' ' + s;
    }
    return s;
  }
  const t = e.querySelector('.ashby-application-form-question-title, label, legend');
  return t ? clean(t.innerText) : '';
}
function descOf(e) {
  const d = e.querySelector(SITE === 'lever' ? '.application-question-description, .description' : '.ashby-application-form-question-description');
  return d ? clean(d.innerText) : '';
}
function isRequired(e) {
  if (SITE === 'lever') {
    const t = e.querySelector('.application-label, label');
    return !!e.querySelector('.required') || !!(t && /✱/.test(t.innerText || '')) || !!e.querySelector('[required], [aria-required="true"]');
  }
  const t = e.querySelector('.ashby-application-form-question-title, label, legend');
  return !!(t && (/_required_/.test(t.className) || /[*✱]\s*$/.test(t.innerText || ''))) || !!e.querySelector('[required], [aria-required="true"]');
}
async function waitFor(fn, ms = 8000, step = 200) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { try { const v = fn(); if (v && !(Array.isArray(v) && !v.length)) return v; } catch (e) {} await sleep(step); }
  return null;
}
const optionsNow = () => [...document.querySelectorAll('[role="option"]')].filter(visible);

// ---------------- files ----------------
function b64ToFile(f) {
  const bin = atob(f.b64); const u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  return new File([u], f.name, { type: f.type || 'application/pdf' });
}
function resumeFor(title) {
  const exec = /\b(CTO|Chief (Technology|AI|Executive|Product|Information)|VP|SVP|EVP|Vice President|Head of|Director|Manager|TLM)\b/i.test(title || '') && !/\bArchitect/i.test(title || '');
  return (exec && S.get('resume_exec')) || S.get('resume_main') || S.get('resume_exec');
}
// Ashby's own file box (names from its page script, 2026-12-30): one "file-item" with the file's name, and a delete button that appears only when the upload
// and the save are both done. Pages without these names are judged by their words, compared with the words shown BEFORE the upload: most Ashby forms carry the
// fixed heading "Autofill from resume", and reading that as "still busy" had cost 30 seconds on every job since October 8.
const FILE_BOX = '.ashby-application-form-input-file';
function uploadState(box) {   // 'none' | 'running' | 'done'; null: this page does not use the names
  if (SITE !== 'ashby' || !box || !box.querySelector(FILE_BOX)) return null;
  const it = box.querySelector(FILE_BOX + '-item'); return !it ? 'none' : it.querySelector(FILE_BOX + '-item-delete') ? 'done' : 'running';
}
const wordCount = (el, rx) => ((el && el.innerText || '').match(rx) || []).length;
const BUSY_RX = /uploading|parsing|analyzing|autofill(?:ing)? from/ig, UPFAIL_RX = /failed to upload/ig;
function hasResume(input) {   // the file input holds a file, or its entry shows an uploaded file name
  const box = input && (input.closest('.ashby-application-form-field-entry') || input.parentElement);
  const up = uploadState(box); if (up) return up === 'done';
  return !!(input && ((input.files && input.files.length) || (box && /\.(pdf|docx?)\b/i.test(box.innerText || '') && !/uploading|parsing|analyzing/i.test(box.innerText || ''))));
}
async function attach(input, f, entry) {
  const mine = () => entry && document.contains(entry) ? entry : (input.closest('.ashby-application-form-field-entry') || input.parentElement);
  const busy0 = wordCount(mine(), BUSY_RX), fail0 = wordCount(document.body, UPFAIL_RX);
  const dt = new DataTransfer(); dt.items.add(b64ToFile(f));
  input.files = dt.files;
  input.dispatchEvent(new Event('change', { bubbles: true }));
  input.dispatchEvent(new Event('input', { bubbles: true }));
  if (SITE === 'lever') {
    const box = entry || input.closest('.application-question') || input.closest('li') || input.parentElement;
    const ok = await waitFor(() => box && (box.innerText.includes(f.name) || /success|uploaded/i.test(box.innerText)) && !/uploading|parsing/i.test(box.innerText), 15000, 400);
    return !!ok || (!!(input.files && input.files.length) && !/error|fail|too large/i.test(box ? box.innerText : ''));
  }
  const box = entry || input.closest('.ashby-application-form-field-entry') || input.parentElement;
  const res = await waitFor(() => {
    const b = (document.contains(box) ? box : (input.closest('.ashby-application-form-field-entry') || document.querySelector('[data-field-path="_systemfield_resume"]')));
    if (!b || !b.innerText.includes(f.name)) return null;
    const up = uploadState(b); if (up ? up !== 'done' : wordCount(b, BUSY_RX) > busy0) return null;
    return wordCount(document.body, UPFAIL_RX) > fail0 ? 'failed' : 'ok';   // Ashby keeps showing the name of a file that did not upload, next to a notice
  }, 45000, 250);
  if (res === 'failed') await sleep(2000);   // the next try comes after a moment
  return res === 'ok';
}

// ---------------- answering one question ----------------
const AI_TEXT = /ai policy|use of ai|ai assistance|ai tools? (in|during)|without (the use of )?ai|ai agent|are you an ai|automated (agent|applicant|submission)|(did|have) you use(d)? (any )?ai|(prepared|submitted|written|generated|completed).{0,40}\b(ai|artificial intelligence)\b/i;
// "Tell us about your experience building AI agents" asks about the applicant's work, not about how this form was filled in, so the
// normal rules answer it (2026-12-28: "ai agent" / "use of ai" alone had sent every such question to "For you" and stopped the run).
// Anything that names this application, an interview, a policy, a certification or "are you an AI agent" stays with AI_TEXT.
const AI_WORK = /\b(?:experiences?|buil[dt]|building|develop(?:ed|ing)?|design(?:ed|ing)?|shipp?(?:ed|ing)?|deploy(?:ed|ing|ment)?|work(?:ed|ing)? (?:with|on)|led|scal(?:ed|ing)|architect(?:ed|ing)?|projects?|production|evaluat(?:e|ed|ing)|orchestrat\w*|workflows?|day[- ]to[- ]day|daily|coding|engineering|(?:in|at) (?:your )?(?:current |last |daily )?(?:work|job|role|team))\b/i;
const AI_FORM = /\b(?:applications?|apply|applying|applicants?|submission|submit(?:ted|ting)?|submitting|this form|interviews?|assessments?|take[- ]home|hiring|recruit\w*|polic(?:y|ies)|certif\w*|attest\w*|confirm|acknowledge|agree|on (?:my|your) behalf|respond yes|instructions?|cover letter|resume|answers?|responses?)\b|\b(?:are|if) you(?:['’]re| are)? (?:an?|any) (?:ai|llm|bot|automated)\b/i;
const AI_USE = { test: q => AI_TEXT.test(q) && !(AI_WORK.test(q) && !AI_FORM.test(q)) };
const AI_YES = /^Yes\. I used AI tools/;   // the applicant's own AI-use disclosure (TEXT_RULES); nothing else answers an AI question
// Open "why / tell me / describe" questions in their many wordings (applicant 2026-12-13: "fill up any Why questions in the box
// ... Why this job, Tell me about, Describe"; Filevine asked "In 2-3 sentences, why does this specific role at Filevine interest
// you?" and the run stopped there). normQ drops a length instruction ("In 2-3 sentences,", "Briefly,") and reads "tell me" as
// "tell us", so the rules get a second look; what is still open falls to WHY_Q (-> this job's why text) or BRING_Q (-> the
// what-I-bring paragraph). Questions about leaving, pay, visas or relocation never take these answers.
function normQ(q) {
  let s = (q || '').replace(/[\s*✱:]+$/, '');
  for (let i = 0; i < 2; i++) s = s
    .replace(/^\s*(?:(?:in|using|with|within)\s+)?(?:a few|a couple of|one|two|three|four|five|\d+)(?:\s*(?:-|–|to|or)\s*(?:\d+|two|three|four|five|six))?\s+(?:short\s+)?(?:sentences?|words?|lines?|paragraphs?)(?:\s+or\s+(?:less|fewer))?\s*(?:max(?:imum)?)?\s*[,:.\-–]?\s*/i, '')
    .replace(/^\s*(?:briefly|please|kindly|in your own words|in brief|in short|optional)\s*[,:\-–]?\s*/i, '');
  return s.replace(/\btell me\b/ig, 'tell us').trim();
}
const WHY_NOT = /\b(?:leav(?:e|ing)|left|quit|resign|laid off|let go|terminat|fired|gaps?|salary|compensation|pay|visa|sponsor|relocat|commut|why not)\b/i;
const WHY_Q = /^why\b|\bwhy\b.{0,80}\b(?:interest|excit|appeal|attract|draw|want|apply|join|work (?:at|for|with|here)|this (?:role|position|job|opportunit|team|company))|\bwhat (?:about|excites|interests|attracts|draws|appeals to|motivates|inspires)\b.{0,60}\b(?:you|role|position|company|team|opportunit|mission|product)|\bwhat (?:makes|made|led|drew|draws|attracted|attracts|brought|brings|prompted|inspired|convinced|motivated) you\b.{0,40}\b(?:apply|interest|excit|want|join|consider|here|us|this)|\b(?:interest|excite|appeal)s? you (?:about|in|most|the most)\b|\breasons? (?:for|why) (?:you(?:'re| are) )?(?:apply|interest)|\bmotivat\w* (?:you )?to (?:apply|join)|\bdrawn to\b/i;
const BRING_Q = /\bwhat (?:would|will|do|can) you (?:bring|contribute|add)\b|\bwhy (?:should|would) we hire\b|\bmakes? you (?:a |an )?(?:good|great|strong|ideal|right|qualified) (?:fit|candidate|match)\b|\bqualif(?:y|ies|ied) you\b|\bwhat (?:makes|sets) you (?:exceptional|unique|stand out|apart|different)\b|\bhow (?:does|do|will|would) your (?:experience|background|skills) (?:fit|match|align|prepare|make)\b/i;
// 2026-12-29: employers that ask for application answers written without AI ("Please don't use AI to answer any of the questions as part of your application"): every written answer
// is then left to the applicant. The same tests as pipeline/gates.py no_ai_asked; company statements ("we don't use AI to review applications") do not count.
const NAI = '(?:AI|A\\.I\\.|LLMs?|ChatGPT|GPT|[Aa]rtificial [Ii]ntelligence)';
const NAI_RX = ["\\b(?:[Dd]o(?: not|n['’]?t)|DO NOT|DON['’]?T|[Nn]ot to|[Rr]efrain from|[Aa]void)\\b[^.!?]{0,50}\\b" + NAI + "\\b[^.!?]{0,110}",
  "\\b(?:[Ww]ithout|WITHOUT)\\b[^.!?]{0,40}\\b" + NAI + "\\b[^.!?]{0,60}",
  "\\b" + NAI + "\\b[^.!?]{0,110}\\b(?:disqualif\\w+|not be (?:considered|accepted)|not (?:permitted|allowed|accepted)|prohibited)\\b"].map(x => new RegExp(x, 'g'));
const NAI_USE = /\b(?:us(?:e|es|ed|ing)|rel(?:y|ying)|generated?|written|writ(?:e|ing)|submit\w*|assist\w*|help|answer\w*)\b/i;
const NAI_MAT = /\b(?:your|the|this|their|our|an|in) (?:\w+ ){0,2}applications?\b|\bcover letters?\b|\banswers? to\b|\banswer (?:any|these|the|our|all)\b|\b(?:application|these|following|three|two|screening) (?:\w+ )?questions\b|\bapplication (?:materials?|answers?|responses?|questions?)\b|\bwrite prose\b|\bapplying\b|\b(?:or|and|,) answers\b/i;
const NAI_CO = /\b(?:we|our team|the company)\b(?! (?:do )?(?:ask|request|require|expect|kindly|encourage))[^.!?]{0,25}$|\b(?:reviewed?|screened|assessed|evaluated?)\b[^.!?]{0,20}$|\bwhen $|\binterviews?\b[^.!?]{0,30}$/i;
const NAI_JUST = /^\W*\w+(?:['’]t| not)?\W+(?:just|only|simply|merely|need|have to|be)\b/i;
function noAiAsked(t) {
  t = String(t || '');
  for (const rx of NAI_RX) {
    rx.lastIndex = 0;
    for (let m; (m = rx.exec(t));) {
      const s = m[0], w = t.slice(Math.max(0, m.index - 150), m.index + s.length + 40), pre = t.slice(Math.max(0, m.index - 60), m.index);
      if (!NAI_USE.test(pre + s) || NAI_CO.test(pre) || NAI_JUST.test(s)) continue;
      if (/\b(?:background|expertise|experience|degree|knowledge)\b|\bto (?:review|assess|screen|evaluate|decide|make)\b/i.test(s) || !NAI_MAT.test(w)) continue;
      if (/\b(?:interviews?|conversations?|calls?|live)\b/i.test(s) && !NAI_MAT.test(s)) continue;
      return true;
    }
  }
  const o = t.match(/\bwrite your own (?:\w+ )?answers\b/i);
  return !!(o && /\bAI\b|LLM|GPT/.test(t.slice(Math.max(0, o.index - 300), o.index + o[0].length + 300)));
}
function postingText() {   // Ashby's application tab shows only the form: the description sits in the page's JobPosting data
  let h = '';
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) { try { const d = JSON.parse(s.textContent); for (const x of (Array.isArray(d) ? d : [d])) if (x && x.description) h += ' ' + x.description; } catch (_) { /* not JSON */ } }
  let t = ''; try { t = h ? new DOMParser().parseFromString(h.replace(/<\/(p|li|h\d|div)>|<br[^>]*>/gi, ' $&'), 'text/html').body.textContent : ''; } catch (_) { t = h.replace(/<[^>]+>/g, ' '); }
  return clean(t) + ' ' + clean(document.body.innerText).slice(0, 40000);
}
function openAnswer(q) {
  const qn = normQ(q); if (!qn) return null;
  let v = qn !== q ? pick(qn, 'text') : null;
  if (v != null) return v;
  const qb = neutral(plain(qn));   // the employer's name ("Citizen") is no topic here either
  if (WHY_NOT.test(qb) || PERSONAL_Q.test(qb.toLowerCase())) return null;
  if (BRING_Q.test(qb)) return JOB.own && JOB.why2 ? JOB.why2 : sub(R.WHY_US);
  if (WHY_Q.test(qb) || /\bwhy (?:us|acmera)\b/i.test(qb)) return whyText(qn) || whyFor(JOB.company, JOB.title, JOB.desc);
  return null;
}
// a question the employer asks bots NOT to answer (Apollo GraphQL: "If you're a human, please answer - if you're a bot, don't"):
// a human check, so the filler never answers it and never auto-submits that form; the run page shows the answer for the applicant to paste
const BOT_ASK = /\bif you(?:['’]re| are) (?:a |an )?(?:bot|robot|ai\b|a\.i\.|llm|(?:large )?language model|automated|machine|chatgpt|gpt)|\bbots?(?: (?:and|or) ai)?,? (?:please )?(?:do not|don['’]?t|should not|shouldn['’]?t|must not|need not) (?:answer|respond|reply|fill|complete)|\b(?:ai|llm)s?(?: agents?)? (?:should|must) (?:not answer|leave)|\bhumans? only\b|\bonly (?:a )?humans? (?:should|can|may|will) (?:answer|respond)/i;
const OWN_WORDS = 'your own words (no AI): ';   // short: the run page shows 60 characters of each open question
const DISCLOSE = /non-?compete|non-?solicit|financial interest|conflict of interest|relatives?\b|related to|family member|government official|convicted|felony|i am (currently )?subject to|i (currently )?hold|i have (a|an) (current|existing|ongoing)|i (was|have been) (previously )?(employed|terminated)|debarred|sanction|export/i;
const ACK = /agree|acknowledge|consent|certify|confirm|privacy|terms|policy|accurate|true|^accept$|i accept|i have read|\b(allow|permit|authori[sz]e)\b.{0,60}\b(process|store|collect|retain|keep|use|handle)\w*\b.{0,60}\b(data|information|details)\b|\bprocess(ing)?( of)? (my|your) (personal )?(data|information|details)\b/i;
const PERSONAL_CERT = /personally (completed|filled|prepared|written|wrote) (out )?(this|the|my) (application|form)|completed (this|the) application (myself|personally|on my own)/i;
const BAY_OFFICE = [/santa clara/i, /san jose|sunnyvale|mountain view|palo alto|menlo park|cupertino|redwood city|san mateo/i, /san francisco|bay area|south san francisco|oakland/i, /remote.{0,15}(us|united states)|united states.{0,10}remote/i, /remote/i];

function numberFrom(q, v) {   // a number-only box takes no words (2026-12-29: "$250,000 - $325,000 (negotiable ...)" left an Ashby salary box empty and the run skipped the job): the figure alone, '' when the answer holds none
  const s = clean(String(v == null ? '' : v)), n = s.replace(/[$,\s]/g, '').replace(/(usd|\+)$/i, '');
  if (/^-?\d+(\.\d+)?$/.test(n)) return n;
  const pay = s.match(/^(?:usd|us)?\s*\$?\s?(\d{1,3}(?:,\d{3})+|\d{5,7})\b/i); if (pay) return pay[1].replace(/,/g, '');
  if (/notice period|how soon|when (can|could) you (start|join)|availab\w* to start/i.test(q)) { if (/\bdays?\b/i.test(q)) return '14'; if (/\bweeks?\b/i.test(q)) return '2'; }   // the applicant can start within two weeks
  if (/\bdays\b/i.test(q) && /\b(office|on-?site|in[- ]person)\b/i.test(q)) { const d = s.match(/^\d\s*-\s*(\d)\b/); if (d) return d[1]; }   // "3-4 days a week" in a number-only box
  if (/percent|%|\btravel/i.test(q)) { const pc = s.match(/^(?:up to |about |around )?(\d{1,3})\s*%/i); if (pc) return pc[1]; }   // "25%" in a number-only box
  const yrs = /\byears?\b|\byrs\b/i.test(q) && s.match(/^(?:about |around |over |more than |approximately )?(\d{1,2})\s*\+?\s*(?:years?|yrs)\b/i); if (yrs) return yrs[1];
  const ppl = /\b(team|people|reports|engineers|headcount|size|managed)\b/i.test(q) && s.match(/^(?:about |around |over |more than |up to |approximately )?(\d{1,3})\s*\+?\s*(?:engineers|people|reports|developers|members)?\b/i); if (ppl) return ppl[1];
  return '';
}
async function answerText(e, q, input, rep) {
  const path = e.getAttribute('data-field-path') || '';
  const cur = input.value || '';
  let v = null;
  const nm = input.name || '';
  const others = ruleFor(q, 'text') === '__ASK__';   // "your reference's email": an e-mail box, but not the applicant's
  if (path === '_systemfield_name' || (SITE === 'lever' && nm === 'name')) v = P.name;
  else if (path === '_systemfield_email' || (input.type === 'email' && !others) || (SITE === 'lever' && nm === 'email')) v = P.email;
  else if (SITE === 'lever' && nm === 'phone') v = P.phone;
  else if (SITE === 'lever' && nm === 'org') v = P.org;
  else if (SITE === 'lever' && /^urls\[linked/i.test(nm)) v = P.linkedin;
  else if (SITE === 'lever' && /^urls\[git/i.test(nm)) v = P.github;
  else if (SITE === 'lever' && /^urls\[/i.test(nm)) { if (!isRequired(e)) return !!cur.trim(); v = P.linkedin; }
  else if (AI_USE.test(q)) { v = pick(q, 'text'); if (!(typeof v === 'string' && AI_YES.test(v))) { rep.ask.push(q); return false; } }
  else if (!isRequired(e) && /^middle name|pronunciation|favou?rite|like (most|best) about|fun fact|hobb(y|ies)|nickname|^\s*if\s*[\'"“‘]?other\b|^\s*if you (selected|chose|answered|picked)\s*[\'"“‘]?(other|yes)\b|something you built with/i.test(q)) return !!cur.trim();
  else if (/^\s*if you (selected|chose|answered|picked)\s*[\'"“‘]?other\b/i.test(q)) v = 'N/A';
  else {
    const mw = q.replace(/^in \d-\d sentences,? (describe |explain )?/i, '').match(/why (are )?you('re| are)? ?(are )?(interested|excited)( in| about)? (working at|working for|joining|to join|to work at|to work for) ([A-Z][\w&.'\- ]{1,40}?)[\s.?,]*$|why (do )?you want to (work at|join) ([A-Z][\w&.'\- ]{1,40}?)[\s.?,]*$/i);
    if (mw) v = whyText(q) || whyFor((mw[7] || mw[10] || '').trim() || JOB.company, JOB.title, JOB.desc);   // 2026-12-31: this job's own text; it used to be one stock paragraph ("X's mission and the scope of this role ...") for every company
    if (v == null && /cover letter/i.test(q)) v = coverText(JOB.company, JOB.title, JOB.desc);
    if (v == null) v = pick(q, 'text');
    if (v == null && input.placeholder && !/type here/i.test(input.placeholder)) v = pick(input.placeholder, 'text');
    if (v == null && !cur.trim() && JOB.own && /\bwhat do you (?:already )?know about (?:us\b|our (?:company|product|mission|platform|business)|[A-Z])/.test(q)) v = whyText(q);   // only the text written for this job says what the company does
    if (v == null && !cur.trim()) v = openAnswer(q);   // 2026-12-13: why / tell me / describe in other wordings
    if (v == null && !cur.trim()) {
      const req = isRequired(e);
      if (req || !/\b(link|url|website|github|portfolio|profile|handle|twitter|linkedin)\b|^\s*if (yes|so|applicable|other)\b|anything else|additional (info|comments?|notes?|details)|cover letter|message (to|for)|note (to|for)/i.test(q)) {
        v = techAnswer(q); if (v) rep.tech.push(q);
      }
    }
  }
  if (v === '__ASK__') { if (!cur.trim() && isRequired(e)) rep.ask.push(q); return !!cur.trim(); }   // '__ASK__' = the applicant's own answer: named for them, the box stays as it is (2026-12-31: versions .9 to .15 typed the marker itself into the box)
  if (v == null || v === '') return !!cur.trim();
  if (cur.trim() && input.tagName === 'TEXTAREA' && !/cover letter/i.test(q)) return true;
  if (input.type === 'number') { v = numberFrom(q, v); if (!v) { if (isRequired(e) && !cur.trim()) rep.ask.push(q); return !!cur.trim(); } }
  if (typeof v === 'string') v = fitAsk(q + ' ' + descOf(e), v);   // "in 2-3 sentences", "max 100 words"
  if (JOB.noAi && String(v).length > 140) { if (isRequired(e) && !cur.trim()) rep.ask.push(OWN_WORDS + q); return !!cur.trim(); }   // this employer asks for answers written without AI
  if (cur !== v) setValue(input, v);
  leave(input);
  rep.filled.push([q, String(v).slice(0, 60)]); said(rep, q, v);
  return true;
}
async function answerLocation(e, q, input, rep) {
  if (input.value && /santa clara/i.test(input.value)) return true;
  for (const t of ['Santa Clara, California', 'Santa Clara, CA', 'Santa Clara']) {
    setValue(input, t);
    const opt = await waitFor(() => optionsNow().filter(x => /santa clara/i.test(x.innerText)), 12000, 300);
    if (opt) {
      const o = opt.find(x => /santa clara.{0,40}(california|\bca\b|united states|usa)/i.test(x.innerText));
      if (o) {
        edited(input); press(o); await sleep(600);
        if (/santa clara/i.test(input.value) || /santa clara/i.test(e.innerText.replace(q, ''))) { rep.filled.push([q, clean(o.innerText).slice(0, 60)]); leave(input, false); return true; }
      }
    }
  }
  // some forms only list countries (Docker): the applicant is in the United States
  setValue(input, 'United States');
  const us = await waitFor(() => optionsNow().filter(x => /^united states( of america)?$/i.test(clean(x.innerText))), 5000, 300);
  if (us) { edited(input); press(us[0]); await sleep(500); leave(input, false); rep.filled.push([q, 'United States']); return true; }
  setValue(input, ''); leave(input, false); unedit(input);
  return false;
}
async function answerLeverLocation(e, q, input, rep) {
  const sel = document.querySelector('#selected-location, input[name="selectedLocation"]');
  if (input.value && /santa clara/i.test(input.value) && (!sel || sel.value)) return true;
  setValue(input, 'Santa Clara');
  for (const t of ['keydown', 'keypress', 'keyup']) input.dispatchEvent(new KeyboardEvent(t, { key: 'a', bubbles: true }));   // Lever looks places up on key events
  const opt = await waitFor(() => [...document.querySelectorAll('.dropdown-location, .dropdown-results div, [role="option"]')].filter(x => visible(x) && /santa clara/i.test(x.innerText)), 8000, 300);
  const o = opt && opt.find(x => /santa clara.{0,40}(california|\bca\b|united states|usa)/i.test(x.innerText));
  if (o) { press(o); await sleep(500); }
  leave(input, false); rep.filled.push([q, clean(input.value).slice(0, 60) || 'Santa Clara, California']);
  return true;
}
async function pickOption(e, input, opt, text) {   // hover the item, click it, leave the field; true when the list shows it picked
  const want = clean(text).slice(0, 40).toLowerCase();
  const took = () => {
    const v = clean(input.value).toLowerCase();
    if (v && (v.includes(want) || want.includes(v))) return true;
    return [...e.querySelectorAll('[class*="singleValue" i], [class*="selected" i], [class*="chip" i], [class*="tag" i], [class*="value" i]')].some(x => x !== input && !x.contains(input) && clean(x.innerText).toLowerCase().includes(want));
  };
  edited(input); press(opt); await sleep(500);   // no second click when it looks untaken: on a multi-select list it would un-pick it
  leave(input, false);
  return took();
}
async function answerCombo(e, q, input, rep) {
  const cur = clean(input.value);
  if (cur && !/^select|^start typing/i.test(cur)) return true;
  let prefs = pick(q, 'choice') || pick(q + ' ' + descOf(e), 'choice');
  if (prefs && prefs[0] === '__ASK__') { rep.ask.push(q); return false; }
  if (!prefs) return false;
  prefs = prefs.filter(p => typeof p === 'string');
  if (HEAR_Q.test(q)) prefs = prefs.filter(p => !HEAR_BAD.test(p));
  const toggle = e.querySelector('button[class*="toggle"]');
  touch(input); if (toggle) press(toggle); else press(input);
  let opts = await waitFor(optionsNow, 5000, 250) || [];
  let texts = authMask(opts.map(o => clean(o.innerText)).map(t => (HEAR_Q.test(q) && HEAR_BAD.test(t)) ? '' : t), q);
  let i = bestIndex(texts, prefs);
  if (i < 0) {   // long lists render part of their options: type the first preference to filter
    setValue(input, typedPref(prefs).slice(0, 20));
    opts = await waitFor(optionsNow, 5000, 250) || [];
    texts = authMask(opts.map(o => clean(o.innerText)), q); i = bestIndex(texts, prefs);
  }
  if (i < 0) { input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); leave(input, false); unedit(input); rep.options[q] = texts.slice(0, 15); return false; }
  if (!await pickOption(e, input, opts[i], texts[i])) rep.notes.push(`${q.slice(0, 50)}: picked '${texts[i].slice(0, 30)}' but the list did not take it`);
  rep.filled.push([q, texts[i].slice(0, 60)]);
  return true;
}
async function answerYesNo(e, q, rep) {
  const btns = [...e.querySelectorAll('button[data-option], .ashby-application-form-input-yesno button')];
  if (btns.some(b => b.getAttribute('aria-pressed') === 'true')) return true;
  let prefs = pick(q, 'choice') || pick(q + ' ' + descOf(e), 'choice');
  if (prefs && prefs[0] === '__ASK__') { rep.ask.push(q); return false; }
  if (!prefs) return false;
  const texts = btns.map(b => clean(b.innerText));
  const i = bestIndex(texts, prefs);
  if (i < 0) { rep.options[q] = texts; return false; }
  return await pressYesNo(e, q, btns, i, texts, rep);
}
async function pressYesNo(e, q, btns, i, texts, rep) {
  const on = () => btns[i].getAttribute('aria-pressed') === 'true';
  for (let a = 0; a < 3 && !on(); a++) {
    edited(btns[i]);
    if (a === 0) press(btns[i]);
    else if (a === 1) { const inner = btns[i].querySelector('span, div') || btns[i]; press(inner); }
    else { try { btns[i].focus(); btns[i].dispatchEvent(new KeyboardEvent('keydown', { key: ' ', code: 'Space', bubbles: true })); btns[i].dispatchEvent(new KeyboardEvent('keyup', { key: ' ', code: 'Space', bubbles: true })); } catch (x) {} }
    await waitFor(on, 1500, 150);
  }
  if (on()) { leave(btns[i], false); rep.filled.push([q, texts[i]]); return true; }
  rep.notes.push(`${q.slice(0, 50)}: clicked '${texts[i]}' but the page did not take it`);
  return false;
}
async function check(input) {
  if (input.checked) return true;
  const l = input.id && document.querySelector('label[for="' + CSS.escape(input.id) + '"]');
  edited(input); hover(l || input); (l || input).click(); await sleep(150);
  if (!input.checked) { input.click(); await sleep(150); }
  if (input.checked) leave(input, false);
  return input.checked;
}
async function answerRadio(e, q, rep) {
  const radios = [...e.querySelectorAll('input[type="radio"]')];
  if (radios.some(r => r.checked)) return true;
  const opts = radios.map(labelOf);
  const p1 = pick(q, 'choice') || pick(q + ' ' + descOf(e), 'choice'), p2 = pick(opts.join(' '), 'choice');
  if (p1 && p1[0] === '__ASK__') { rep.ask.push(q); return false; }
  let texts = authMask(opts.slice(), q);
  const cands = [p1, p1 && /^yes$/i.test(p1[0]) ? yearsPref(q, texts) : null, p2 && p2[0] !== '__ASK__' ? p2 : null].filter(Boolean);
  if (HEAR_Q.test(q)) texts = texts.map(t => HEAR_BAD.test(t) ? '' : t);
  let i = -1;
  for (const prefs of cands) { i = bestIndex(texts, prefs.filter(p => typeof p === 'string')); if (i >= 0) break; }
  if (i < 0 && texts.length >= 2 && texts.every(t => /,\s*[A-Z]{2}\b|,\s*[A-Z][a-z]+|remote|hybrid/i.test(t))) {   // an office list with no question text: the Bay Area office
    for (const re of BAY_OFFICE) { i = texts.findIndex(t => re.test(t)); if (i >= 0) break; }
  }
  if (i < 0) i = texts.findIndex(t => t && OPTION_TRUE.test(t) && !/\b(not|unable|outside|don't|do not)\b/i.test(t));
  if (i < 0) { rep.options[q] = opts.slice(0, 12); return false; }
  const ok = await check(radios[i]);
  if (ok) rep.filled.push([q, opts[i].slice(0, 60)]);
  return ok;
}
async function answerCheckboxes(e, q, rep) {
  const boxes = [...e.querySelectorAll('input[type="checkbox"]')].filter(b => !b.closest('.ashby-application-form-input-yesno'));
  if (!boxes.length) return false;
  if (boxes.some(b => b.checked)) return true;
  const labs = boxes.map(labelOf);
  if (boxes.length === 1) {
    const t = labs[0] || q;
    if (PERSONAL_CERT.test(t)) { rep.ask.push(t); return false; }
    if (ARB.test(t) || ARB.test(q + ' ' + descOf(e))) { rep.ask.push('Your decision (arbitration or a waiver of legal rights): ' + (t || q).slice(0, 80)); return false; }
    if (COMMIT.test(t) || COMMIT.test(q + ' ' + t)) { rep.ask.push('Your decision: ' + (t || q).slice(0, 100)); return false; }
    if (ESIGN.test(t) || ESIGN.test(q + ' ' + descOf(e))) { rep.ask.push('Your signature: ' + (t || q).slice(0, 90)); return false; }   // 2027-01-01: the form calls this box a signature
    if (!isRequired(e) && /marketing|newsletter|future (job )?opportunit|talent (community|pool)|keep me|stay in touch|text message|\bsms\b|job alerts/i.test(t + ' ' + q)) return false;
    if (DISCLOSE.test(t) && !ACK.test(q)) return false;
    if (ACK.test(t) || ACK.test(q)) { const ok = await check(boxes[0]); if (ok) rep.filled.push([q || t, 'checked']); return ok; }
    return false;
  }
  const isSrc = HEAR_Q.test(q);
  let members = boxes.map((b, i) => [b, labs[i]]);
  if (isSrc) members = members.filter(m => !HEAR_BAD.test(m[1])) || members;
  let ks = isSrc ? null : tickSet(q, members.map(m => m[1])); if (!ks && !isSrc && descOf(e)) ks = tickSet(q + ' ' + descOf(e), members.map(m => m[1]));
  if (ks) {   // "select all that apply": every option that is true for the applicant, nothing else
    const ticked = [];
    for (const k of ks) if (await check(members[k][0])) ticked.push(members[k][1].slice(0, 30));
    if (ticked.length) { rep.filled.push([q, ticked.join(', ')]); return true; }
    rep.options[q] = labs.slice(0, 12); return false;
  }
  let want = pick(q, 'choice') || pick(q + ' ' + descOf(e), 'choice') || (isSrc ? ['LinkedIn', 'Company Website', 'Careers page', 'Job Board', 'Other'] : null);
  if (want && want[0] === '__ASK__') { rep.ask.push(q); return false; }
  if (!want) { rep.options[q] = labs.slice(0, 12); return false; }
  let i = bestIndex(authMask(members.map(m => m[1]), q), want.filter(p => typeof p === 'string'));
  if (i < 0 && isSrc) i = Math.max(0, members.findIndex(m => /other/i.test(m[1])));
  if (i < 0) { rep.options[q] = labs.slice(0, 12); return false; }
  const ok = await check(members[i][0]);
  if (ok) rep.filled.push([q, members[i][1].slice(0, 60)]);
  return ok;
}
async function answerDate(e, q, input, rep) {
  if (input.value) return true;
  const v = /start|available|availability|join|begin|notice/i.test(q) ? today(startIn()) : (/today|date of application|signature|sign/i.test(q) ? today(0) : null);
  if (!v) return false;
  setValue(input, v); input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); leave(input); await sleep(300);
  const ok = !!input.value; if (ok) rep.filled.push([q, v]);
  return ok;
}
async function answerSelect(e, q, sel, rep) {
  if (sel.value) return true;
  const prefs = pick(q, 'choice'); if (!prefs || prefs[0] === '__ASK__') return false;
  const texts = [...sel.options].map(o => clean(o.text));
  const i = bestIndex(authMask(texts, q), prefs); if (i < 0) return false;
  touch(sel); edited(sel); sel.value = sel.options[i].value; sel.dispatchEvent(new Event('change', { bubbles: true })); leave(sel, false);
  rep.filled.push([q, texts[i]]); return true;
}
const TEXT_SEL = 'textarea, input[type="text"]:not([role="combobox"]):not(.ashby-application-form-input-date), input[type="email"], input[type="tel"], input[type="url"], input[type="number"], input:not([type]):not([role="combobox"])';
const OFFICE3_Q = /\b(three|four|five|3|4|5)\s*(\+\s*)?(days?|x)\s*(a|per|each)?\s*week|\b(fully|full[- ]time|100%) (in[- ]office|on[- ]?site|in[- ]person)|in[- ]person (5|five) days/i;
function answered(e) {
  const t = e.querySelector(TEXT_SEL);
  if (t && !clean(t.value)) return false;
  if (e.querySelector('.ashby-application-form-input-yesno')) return [...e.querySelectorAll('button[data-option]')].some(b => b.getAttribute('aria-pressed') === 'true');
  if (e.querySelector('input[type="radio"]')) return [...e.querySelectorAll('input[type="radio"]')].some(r => r.checked);
  if (e.querySelector('input[type="file"]')) { const f = e.querySelector('input[type="file"]'); return (f.files && f.files.length > 0) || /\.(pdf|docx?)\b/i.test(e.innerText); }
  if (e.querySelector('input[role="combobox"]')) { const c = e.querySelector('input[role="combobox"]'); return !!clean(c.value) || !!e.querySelector('[class*="selected"], [class*="chip"], [class*="tag"]'); }
  if (e.querySelector('input[type="checkbox"]')) return [...e.querySelectorAll('input[type="checkbox"]')].some(b => b.checked);
  if (e.querySelector('select')) return !!e.querySelector('select').value;
  if (t) return !!clean(t.value);
  return true;
}

// ---------------- per-job answers (written ahead of time for this exact posting, keyed by Ashby's field path) ----------------
const fieldPath = e => e.getAttribute('data-field-path') || ((e.closest('[data-field-path]') || { getAttribute: () => '' }).getAttribute('data-field-path') || '');
const PLAN_SKIP = /^_systemfield_(name|email|phone|resume|location)$|^_systemfield_eeoc_/;   // contact, resume, location and EEO stay with the setup and the rules
const TRUTHY = /^(yes|true|checked|tick|i agree|agree|i consent|consent|i confirm|confirm|i acknowledge|acknowledge|accept|i accept)\b/i;
async function answerPlanned(e, q, v, rep) {
  const vals = (Array.isArray(v) ? v : [v]).map(x => String(x));
  if (e.querySelector('input[type="file"]')) return false;
  if (e.querySelector('.ashby-application-form-input-yesno')) {
    const btns = [...e.querySelectorAll('button[data-option], .ashby-application-form-input-yesno button')];
    if (btns.some(b => b.getAttribute('aria-pressed') === 'true') && clean((btns.find(b => b.getAttribute('aria-pressed') === 'true') || {}).innerText) === clean(vals[0])) return true;
    const texts = btns.map(b => clean(b.innerText)); const i = bestIndex(texts, vals);
    if (i < 0) { rep.notes.push(`${q.slice(0, 50)}: planned '${vals[0]}' is not an option`); return false; }
    return await pressYesNo(e, q, btns, i, texts, rep);
  }
  const radios = [...e.querySelectorAll('input[type="radio"]')];
  if (radios.length) {
    const opts = radios.map(labelOf); const i = bestIndex(opts, vals);
    if (i < 0) { rep.notes.push(`${q.slice(0, 50)}: planned '${vals[0].slice(0, 30)}' is not an option`); return false; }
    if (radios[i].checked) return true;
    const ok = await check(radios[i]); if (ok) rep.filled.push([q, opts[i].slice(0, 60)]); return ok;
  }
  const boxes = [...e.querySelectorAll('input[type="checkbox"]')].filter(b => !b.closest('.ashby-application-form-input-yesno'));
  if (boxes.length === 1) {
    const t = labelOf(boxes[0]) || q;
    if (ARB.test(t) || ARB.test(q + ' ' + descOf(e))) { rep.ask.push('Your decision (arbitration or a waiver of legal rights): ' + q.slice(0, 80)); return false; }
    if (COMMIT.test(t) || COMMIT.test(q + ' ' + t)) { rep.ask.push('Your decision: ' + (q || t).slice(0, 100)); return false; }
    if (ESIGN.test(t) || ESIGN.test(q)) { rep.ask.push('Your signature: ' + q.slice(0, 90)); return false; }
    if (PERSONAL_CERT.test(t) || PERSONAL_CERT.test(q)) { rep.ask.push(q); return false; }   // never certify that no AI was used
    const isLabel = bestIndex([t, q].map(clean), vals) >= 0;   // the planned value is the box's own text ('I have read and agree to the terms above.')
    if (!TRUTHY.test(vals[0]) && !isLabel) return true;   // planned 'No' on a lone box: leave it unticked
    const ok = await check(boxes[0]); if (ok) rep.filled.push([q, 'checked']); return ok;
  }
  if (boxes.length > 1) {
    const labs = boxes.map(labelOf); const ticked = [];
    for (const want of vals) { const i = bestIndex(labs, [want]); if (i >= 0 && (boxes[i].checked || await check(boxes[i]))) ticked.push(labs[i].slice(0, 30)); }
    if (ticked.length) { rep.filled.push([q, ticked.join(', ')]); return true; }
    rep.notes.push(`${q.slice(0, 50)}: planned '${vals[0].slice(0, 30)}' is not an option`); return false;
  }
  const combo = e.querySelector('input[role="combobox"]');
  if (combo) {
    const cur = clean(combo.value);
    if (cur && bestIndex([cur], vals) === 0) return true;
    const toggle = e.querySelector('button[class*="toggle"]');
    touch(combo); if (toggle) press(toggle); else press(combo);
    let opts = await waitFor(optionsNow, 5000, 250) || [];
    let texts = opts.map(o => clean(o.innerText)); let i = bestIndex(texts, vals);
    if (i < 0) { setValue(combo, vals[0].slice(0, 25)); opts = await waitFor(optionsNow, 5000, 250) || []; texts = opts.map(o => clean(o.innerText)); i = bestIndex(texts, vals); }
    if (i < 0) { try { combo.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); } catch (x) {} leave(combo, false); unedit(combo); rep.notes.push(`${q.slice(0, 50)}: planned '${vals[0].slice(0, 30)}' not in the list`); return false; }
    if (!await pickOption(e, combo, opts[i], texts[i])) rep.notes.push(`${q.slice(0, 50)}: picked '${texts[i].slice(0, 30)}' but the list did not take it`);
    rep.filled.push([q, texts[i].slice(0, 60)]); return true;
  }
  const sel = e.querySelector('select');
  if (sel) {
    const texts = [...sel.options].map(o => clean(o.text)); const i = bestIndex(texts, vals);
    if (i < 0) return false;
    touch(sel); edited(sel); sel.value = sel.options[i].value; sel.dispatchEvent(new Event('change', { bubbles: true })); leave(sel, false); rep.filled.push([q, texts[i]]); return true;
  }
  const date = e.querySelector('.ashby-application-form-input-date, input[placeholder*="date" i]');
  const inp = date || e.querySelector(TEXT_SEL);
  if (inp) {
    if (clean(inp.value) === clean(vals[0])) return true;
    setValue(inp, vals.join(', ')); if (date) { try { inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); } catch (x) {} }
    leave(inp); await sleep(150);
    const ok = !!clean(inp.value); if (ok) rep.filled.push([q, vals.join(', ').slice(0, 60)]); return ok;
  }
  return false;
}

// ---------------- one form ----------------
function jobInfo() {
  const m = location.pathname.match(/^\/([^/]+)\/([0-9a-f-]{36})/i);
  if (SITE === 'lever') {
    const h = document.querySelector('.posting-headline h2, .posting-header h2, h2');
    const parts = document.title.split(/\s+[-–]\s+/);
    return { slug: m && m[1], id: m && m[2], title: clean((h && h.innerText) || parts.slice(1).join(' - ')), company: clean(parts[0] || (m && m[1]) || ''), desc: clean(document.body.innerText).slice(0, 6000) };
  }
  const h1 = document.querySelector('h1');
  const title = clean((h1 && h1.innerText) || document.title.split('@')[0]);
  const company = clean((document.title.split('@')[1] || (m && m[1]) || '').replace(/[-_]+/g, ' '));
  return { slug: m && m[1], id: m && m[2], title, company, desc: clean(document.body.innerText).slice(0, 6000) };
}
async function answerEntry(e, rep) {   // one question: this job's own answer first, then the rules
  const path = e.getAttribute('data-field-path') || '';
  if (/_systemfield_education|_systemfield_resume/.test(path) || e.closest('[class*="education"]')) return;
  const q = titleOf(e) || descOf(e);
  if (BOT_ASK.test(q + ' ' + descOf(e))) { (rep.human = rep.human || []).push(q); return; }   // even a per-job answer is never typed in here
  try {
    const fp = fieldPath(e);
    if (fp && !PLAN_SKIP.test(fp) && Object.prototype.hasOwnProperty.call(JOB.plan, fp) && JOB.plan[fp] !== null && JOB.plan[fp] !== '') {
      if (await answerPlanned(e, q, JOB.plan[fp], rep)) return;   // the per-job answer took; otherwise the rules below get their turn
    }
    const file = e.querySelector('input[type="file"]');
    if (file) {
      if (/cover/i.test(q) && S.get('cover')) { const ok = await attach(file, S.get('cover'), e); if (ok) rep.filled.push([q, S.get('cover').name]); }
      else if (/resume|\bcv\b|curriculum/i.test(q) && !hasResume(file)) { const rf = resumeFor(JOB.title); if (rf && await attach(file, rf, e)) rep.filled.push([q, rf.name]); }
      return;
    }
    if (OFFICE3_Q.test(q + ' ' + descOf(e)) && !JOB.okOffice && !BAY_RX.test(q)) rep.office.push(q);
    if (e.querySelector('.ashby-application-form-input-yesno')) { await answerYesNo(e, q, rep); return; }
    const date = e.querySelector('.ashby-application-form-input-date, input[placeholder*="date" i]');
    if (date) { await answerDate(e, q, date, rep); return; }
    const combo = e.querySelector('input[role="combobox"]');
    if (combo) { if (path === '_systemfield_location' || /location|\bcity\b|where .{0,20}(based|live|located|reside)|intend to work from/i.test(q) && !/country/i.test(q)) await answerLocation(e, q, combo, rep); else await answerCombo(e, q, combo, rep); return; }
    const inp = e.querySelector(TEXT_SEL);
    if (inp && SITE === 'lever' && (inp.name === 'location' || inp.id === 'location-input')) { await answerLeverLocation(e, q, inp, rep); return; }
    if (inp) await answerText(e, q, inp, rep);
    if (e.querySelector('input[type="radio"]')) await answerRadio(e, q, rep);
    else if (e.querySelector('input[type="checkbox"]')) await answerCheckboxes(e, q, rep);
    else { const sel = e.querySelector('select'); if (sel) await answerSelect(e, q, sel, rep); }
  } catch (err) { rep.notes.push(q.slice(0, 50) + ': ' + (err && err.message || err)); }
}
const BAY_RX = /San Francisco|Bay Area|Palo Alto|Menlo Park|Mountain View|Sunnyvale|San Jose|Santa Clara|Redwood City|San Mateo|Oakland|Berkeley(?! Heights)|Cupertino|Foster City|Burlingame|Fremont|Milpitas|Emeryville|Los Gatos|Campbell|Pleasanton|San Ramon|Walnut Creek|Hayward|San Leandro|San Bruno|Millbrae|Daly City|Castro Valley|Redwood Shores|Moffett Field|Half Moon Bay|Mill Valley|Sausalito|Petaluma|Novato|Livermore|Union City|San Rafael|Los Altos|San Carlos|(?:Belmont|Brisbane|Alameda|Concord|Stanford|Danville|Lafayette|Richmond|Saratoga|Newark|Dublin),? (?:CA\b|Calif)/, NY_RX = /New York|\bNYC\b|Manhattan|Brooklyn|New Jersey|Jersey City|Hoboken|\bNY (?:Office|HQ|Metro)|Long Island City|(?:Queens|Bronx|Staten Island),? NY\b/;
function ldPlace() {   // the office as the page's own JobPosting data names it
  const out = [];
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) { try { for (const x of [].concat(JSON.parse(s.textContent))) { if (!x) continue; for (const l of [].concat(x.jobLocation || [])) { const a = (l && l.address) || {}; out.push([l && l.name, a.addressLocality, a.addressRegion].filter(y => typeof y === 'string').join(', ')); } } } catch (_) { /* not JSON */ } }
  return out.filter(Boolean).join('; ');
}
function setPlace(text, known) {   // "I live nearby" is true for the Bay Area only, "I would relocate" for New York only; known = our list's or the page's own place
  const w = known || text;
  JOB.bay = BAY_RX.test(w); JOB.ny = !JOB.bay && NY_RX.test(w);
}
// Per-job rules: earlier applications and interviews at this employer, as the run page knows them from the applications log (item.p = earlier titles, pd = day of the latest one, iv = an
// interview process ran there, s = this same role), and relocation for a non-local candidate (JOB.bay). On a page opened without a run page nothing is known: the applicant answers.
function setJobRules(o = {}) {
  const p = o.prior, known = Array.isArray(p), has = known && p.length > 0, ask = ['__ASK__'], yes = ['Yes', 'yes'], no = ['No', 'no', 'No, I have not', 'I have not applied', 'Never'];
  const c = [[R.PRIOR_IV, !known || o.talked ? ask : no], [R.PRIOR_FIRST, !known ? ask : has ? no : yes], [R.PRIOR_SAME, !known ? ask : o.same ? yes : no]];
  const at = has ? Date.parse(String(o.last || '') + 'T12:00:00') : NaN;
  if (at) for (const [d, rx] of R.PRIOR_SPANS) if (d < Math.floor((Date.now() - at) / 864e5)) c.push([rx, no]);   // "in the last 30 days" when the latest one is older
  c.push([R.PRIOR_APP, !known ? ask : has ? yes : no]);
  JOB.choiceRules = compile((JOB.bay ? R.PLACE_BAY : JOB.ny ? R.PLACE_NY : []).concat(c, [
    ['if you are not (a )?local( candidate)?,? (do|would) you (require|need) relocation|not (a )?local candidate.{0,40}relocation', JOB.bay ? ['No', 'no', 'N/A'] : ['Yes', 'yes']],
  ]));
  JOB.textRules = compile([[R.PRIOR_FOLLOW, !known ? '__ASK__' : has ? 'Yes: ' + p.slice(0, 3).join('; ') + (at ? ` (latest application ${o.last.slice(0, 7)})` : ' (2026)') : 'N/A']]);
}
const jobOpts = item => item ? { prior: item.p, last: item.pd, talked: item.iv, same: item.s, answers: item.a, company: item.c, why: item.w, why2: item.w2, loc: item.l } : {};   // what a run page says about one job
async function fillForm(opts = {}) {
  const rep = { filled: [], ask: [], tech: [], options: {}, missing: [], resume: null, notes: [], office: [], human: [] };
  const info = jobInfo(); Object.assign(JOB, info);
  setPlace(info.desc.slice(0, 1500), [opts.loc, ldPlace()].filter(Boolean).join('; '));
  JOB.okOffice = JOB.bay || (/New York|NYC|Manhattan|Brooklyn/.test(info.desc.slice(0, 1500)) && /hybrid/i.test(info.desc));   // Bay Area on-site / hybrid and NY hybrid are fine (applicant's rules)
  setJobRules(opts);
  JOB.pay = payTop(opts.loc) || payTop(postingPay());
  JOB.listed = opts.company || '';
  JOB.own = !!opts.why;   // texts written ahead of time for this very posting (item.w / item.w2 of a run page)
  JOB.why = opts.why || whyFor(info.company || opts.company, info.title, info.desc); JOB.why2 = opts.why2 || (JOB.own ? '' : sub(R.WHY_US)); JOB.whyFor = new Map();
  JOB.noAi = noAiAsked(postingText());
  JOB.plan = (opts.answers && typeof opts.answers === 'object') ? opts.answers : {};
  if (EDITS_FOR !== location.pathname) { for (const k of Object.keys(EDITS)) delete EDITS[k]; EDITS_FOR = location.pathname; }
  hookSaves();
  if (SITE === 'ashby' && !/\/application/.test(location.pathname)) {   // on the posting: open the application tab
    const a = [...document.querySelectorAll('a, button')].find(x => /^apply( for this job)?$/i.test(clean(x.innerText)) || /\/application$/.test(x.getAttribute('href') || ''));
    if (a) { press(a); await sleep(2500); }
  }
  await waitFor(() => document.querySelector(SITE === 'lever' ? '#application-form, form[action*="apply"] .application-question' : '#_systemfield_name, .ashby-application-form-field-entry'), 15000);
  for (const t of ['Necessary Only', 'Accept All']) { const b = [...document.querySelectorAll('button')].find(x => clean(x.innerText) === t); if (b) { b.click(); break; } }
  // 1) resume first: Ashby may pre-fill from it, so everything else is answered after it
  const resumeInput = () => document.querySelector('#_systemfield_resume') || document.querySelector('input[type="file"][id*="resume"], input[type="file"][name="resume"]');
  const rin = resumeInput() || await waitFor(resumeInput, 6000, 300);
  const rf = resumeFor(info.title);
  if (rin && rf) {   // a real resume can take a while (upload, then Ashby reads it and re-draws the form): wait, and try again if it did not take
    const busy0 = wordCount(document.body, BUSY_RX);
    let ok = hasResume(rin);
    for (let a = 0; a < 3 && !ok; a++) { STEP = 'attaching the resume' + (a ? ` (try ${a + 1})` : ''); ok = await attach(resumeInput() || rin, rf); }
    rep.resume = ok ? rf.name : 'FAILED'; if (!ok) rep.notes.push('resume upload not confirmed');
    await waitFor(() => wordCount(document.body, BUSY_RX) <= busy0, 30000, 300);   // let the page finish reading it before answering
  } else if (rin) { rep.resume = 'NOT SET UP'; rep.notes.push('no resume saved yet: open the panel and choose your resume once'); }
  // 2) every question, twice (answers can reveal follow-up questions)
  const done = new Set();
  for (let pass = 0; pass < 2; pass++) {
    for (const e of entries()) {
      if (done.has(e)) continue; done.add(e); progress(); STEP = 'answering: ' + (titleOf(e) || descOf(e) || '').slice(0, 70);
      await answerEntry(e, rep);
    }
    await sleep(600);
  }
  // 3) repair: every required question still empty (an answer lost while the form re-drew, a slow upload) is answered again
  const empty = () => entries().filter(e => !/_systemfield_education/.test(e.getAttribute('data-field-path') || '') && isRequired(e) && !answered(e));
  for (let round = 0; round < 3; round++) {
    await sleep(round ? 2000 : 800);
    const todo = empty(); if (!todo.length) break;
    STEP = 'answering again: ' + todo.map(e => titleOf(e) || descOf(e)).join('; ').slice(0, 80);
    for (const e of todo) {
      const f = e.querySelector('input[type="file"]');
      if (f && rf && /resume|\bcv\b|curriculum/i.test((titleOf(e) || '') + ' ' + fieldPath(e))) { if (await attach(f, rf, e)) { rep.resume = rf.name; rep.notes = rep.notes.filter(n => !/resume upload not confirmed/.test(n)); } continue; }
      await answerEntry(e, rep);
    }
  }
  if (rep.resume === 'FAILED' && rin && hasResume(resumeInput() || rin)) { rep.resume = rf.name; rep.notes = rep.notes.filter(n => !/resume upload not confirmed/.test(n)); }
  for (const k of ['ask', 'notes', 'tech', 'office', 'human']) rep[k] = [...new Set(rep[k])];
  for (const e of entries()) {
    const path = e.getAttribute('data-field-path') || '';
    if (/_systemfield_education/.test(path)) continue;
    if (isRequired(e) && !answered(e)) rep.missing.push(titleOf(e) || descOf(e) || path);
  }
  if (SITE === 'ashby') touchAll();   // a last focus-out on every typed answer, so Ashby saves them even if you click Submit yourself
  rep.ready = !rep.missing.length && !rep.ask.length && !rep.office.length && !rep.human.length && rep.resume && rep.resume !== 'FAILED' && rep.resume !== 'NOT SET UP';
  return rep;
}

// ---------------- submit (batch mode only, after the applicant confirmed the batch) ----------------
const OK_RX = /thank you for (applying|your application|submitting|your interest)|thanks for applying|application (has been |was |is )?(successfully )?(submitted|received|sent|complete)|we('ve| have) received your application|successfully submitted|you're all set/i;
const onThanks = () => SITE === 'lever' && /\/thanks\/?$/.test(location.pathname);
const SPAM_RX = /submission (is )?(currently )?unavailable|unable to submit|possible spam|flagged as (possible )?spam|pause (your )?(browser extensions|ad ?blockers)|different (network )?connection|unusual activity|could not verify|verify (that )?you are (a )?human/i;
// 2026-12-30: Ashby says in a box of its own what became of an application: accepted (an employer can write its own words there,
// "Your application is in!"), failed ("We couldn't submit your application": its spam check, or an error) or blocked (the
// employer's application limit, which may well begin "Thank you for your interest"). The box decides, never words that any of the
// three may contain. While the form still stands there, nothing was accepted.
const CAPTCHA_FAIL_RX = /problem verifying this submission with captcha/i, UPDATING_RX = /we're updating your (?:application|forms?)\b[\s\S]{0,60}?try again/i;
function ashbyBox() {
  if (SITE !== 'ashby') return null;
  const box = k => [...document.querySelectorAll('.ashby-application-form-' + k + '-container')].find(e => visible(e) && clean(e.innerText));
  const say = e => clean(e.innerText).replace(/^success\s+/i, '').split(/\s*try these steps/i)[0].slice(0, 220);
  let e;
  if ((e = box('blocked-application'))) return { status: 'limit', why: say(e) };
  if ((e = box('failure'))) return { status: /flagged|spam|try these steps|captcha/i.test(e.innerText) ? 'blocked' : 'refused', why: say(e) };
  if ((e = box('success'))) return { status: 'submitted', why: say(e) };
  return null;
}
const okWords = () => ((document.body.innerText || '').match(new RegExp(OK_RX.source, 'gi')) || []).map(x => x.toLowerCase());
const pageBefore = () => ({ ok: new Set(okWords()), spam: SPAM_RX.test(document.body.innerText || '') });
function resultNow(before) {   // -> what the page says about the submission by now; null while it says nothing (before: pageBefore() taken ahead of the click)
  const b = ashbyBox(); if (b) return b;
  const body = document.body.innerText || '';
  if (SITE === 'ashby' && CAPTCHA_FAIL_RX.test(body)) return { status: 'blocked', why: 'Ashby could not run its CAPTCHA check: pause the ad blocker / privacy extensions for jobs.ashbyhq.com' };
  if (onThanks()) return { status: 'submitted', why: 'thank-you page' };
  if (SITE !== 'ashby' || !entries().length) { const w = okWords().find(x => !before.ok.has(x)); if (w) return { status: 'submitted', why: w }; }
  if (!before.spam && SPAM_RX.test(body)) return { status: 'blocked', why: (body.match(SPAM_RX) || [''])[0] };
  return null;
}
function captchaChallenge() {
  return [...document.querySelectorAll('iframe[src*="recaptcha"][src*="bframe"], iframe[src*="hcaptcha"], iframe[title*="challenge" i]')].some(f => { const r = f.getBoundingClientRect(); return r.width > 50 && r.height > 50 && getComputedStyle(f).visibility !== 'hidden'; });
}
let STEP = 'starting';                                // where the current job is (shown in the log if it gets stuck)
// Before Submit every change must be saved on Ashby's side (see 'DOM helpers'): Tab through the answered fields, wait for
// Ashby's saves, and enter once more (as a person would) any answer it did not confirm.
const waitIdle = () => waitFor(() => { const s = savesNow(); return !s || !s.pend; }, 6000, 150);
function entryOf(p) {
  const h = p && document.querySelector('[data-field-path="' + CSS.escape(p) + '"]');
  if (h) return h.matches(ENTRY_SEL) ? h : (h.closest(ENTRY_SEL) || h.querySelector(ENTRY_SEL) || h);
  const el = p && document.getElementById(p); return el ? el.closest(ENTRY_SEL) : null;
}
function touchAll() {   // focus in / out of every typed answer once: Ashby saves a field the moment it loses focus
  for (const e of entries()) for (const el of e.querySelectorAll('input, textarea')) {
    if (/^(checkbox|radio|file|hidden|submit|button)$/i.test(el.type || '') || el.getAttribute('role') === 'combobox' || !clean(el.value)) continue;
    fire(el, 'focus', false); fire(el, 'focusin', true); fire(el, 'blur', false); fire(el, 'focusout', true);
  }
}
async function resync(e, rep) {   // enter one field's answer again so Ashby saves it: re-type text, re-click a choice
  if (!e) return;
  const yes = [...e.querySelectorAll('.ashby-application-form-input-yesno button')];
  const radios = [...e.querySelectorAll('input[type="radio"]')];
  const boxes = [...e.querySelectorAll('input[type="checkbox"]')].filter(b => !b.closest('.ashby-application-form-input-yesno'));
  const combo = e.querySelector('input[role="combobox"]'), txt = e.querySelector(TEXT_SEL);
  if (yes.length >= 2) {
    const i = yes.findIndex(b => b.getAttribute('aria-pressed') === 'true');
    if (i < 0) return answerEntry(e, rep);
    press(yes[i ? 0 : 1]); await waitIdle(); await sleep(300);
    edited(yes[i]); press(yes[i]); await waitFor(() => yes[i].getAttribute('aria-pressed') === 'true', 2000, 150); leave(yes[i], false); await waitIdle(); return;
  }
  if (radios.length) {
    const i = radios.findIndex(r => r.checked);
    if (i < 0) return answerEntry(e, rep);
    if (radios.length > 1) { const j = i ? 0 : 1; edited(radios[j]); (document.querySelector('label[for="' + CSS.escape(radios[j].id || 'x') + '"]') || radios[j]).click(); await waitIdle(); await sleep(200); }
    await check(radios[i]); await waitIdle(); return;
  }
  if (boxes.length) {
    const on = boxes.filter(b => b.checked);
    if (!on.length) return answerEntry(e, rep);
    for (const b of on) { edited(b); (document.querySelector('label[for="' + CSS.escape(b.id || 'x') + '"]') || b).click(); await waitIdle(); await sleep(200); await check(b); await waitIdle(); }
    return;
  }
  if (combo) { if (!clean(combo.value) && !answered(e)) return answerEntry(e, rep); touch(combo); leave(combo, false); return; }   // re-picking the same item sends nothing
  if (txt) { const v = txt.value; if (!clean(v)) return answerEntry(e, rep); setValue(txt, v + ' '); setValue(txt, v); leave(txt); await waitIdle(); return; }
  return answerEntry(e, rep);
}
async function ensureSaved(rep) {   // -> titles of the answers Ashby still has not saved ([] when all saved / not watchable)
  if (SITE !== 'ashby') return [];
  STEP = 'checking Ashby saved every answer'; touchAll();
  let u = await settleSaves(15000);
  if (u && u.length) {
    STEP = 'entering again what Ashby had not saved: ' + u.join(', ').slice(0, 60);
    for (const p of u) await resync(entryOf(p), rep);
    touchAll(); u = await settleSaves(10000);
  }
  return (u || []).map(p => titleOf(entryOf(p) || document.body) || p);
}
const findSubmit = () => (SITE === 'lever' && document.querySelector('#btn-submit, button[data-qa="btn-submit"]')) || [...document.querySelectorAll('button')].find(b => /^submit application$/i.test(clean(b.innerText)) && visible(b));
async function submitForm() {
  let btn = findSubmit();
  if (!btn) return { status: 'error', why: 'no Submit button on the form' };
  const rep2 = { filled: [], ask: [], tech: [], options: {}, missing: [], notes: [], office: [], human: [] };
  const notSaved = await ensureSaved(rep2);
  const before = pageBefore();
  btn.scrollIntoView({ block: 'center' }); await sleep(400);
  STEP = 'clicked Submit, waiting for the confirmation';
  btn.click();
  let t0 = Date.now(), errSince = 0, retried = false, again = 0;
  while (Date.now() - t0 < 90000) {   // never leave before Ashby answers: the confirmation, a block, a captcha, or real field errors
    await sleep(700); progress();
    const secs = Math.round((Date.now() - t0) / 1000);
    status(`Submitted the form - waiting for the confirmation... ${secs} s`);
    const r = resultNow(before); if (r) return Object.assign({ confirmSecs: secs }, r);
    if (SITE === 'ashby' && again < 5 && Date.now() - t0 > 5000 * (again + 1) && UPDATING_RX.test(document.body.innerText || '')) { again++; btn.click(); continue; }   // Ashby was still uploading: it asks to press Submit again
    if (captchaChallenge()) return { status: 'captcha', why: 'a captcha challenge appeared', confirmSecs: secs };
    const busy = !document.contains(btn) || btn.disabled || btn.getAttribute('aria-busy') === 'true' || /submitting|loading|sending/i.test((btn.innerText || '') + ' ' + (btn.className || ''));
    const bad = entries().filter(e => [...e.querySelectorAll('[class*="error" i], [aria-invalid="true"]')].some(x => visible(x) && (x.getAttribute('aria-invalid') === 'true' || clean(x.innerText))));
    if (bad.length && !busy) {   // field errors, and the Submit button usable again: Ashby refused the form
      if (!errSince) errSince = Date.now();
      if (Date.now() - errSince > 4000 && !retried && SITE === 'ashby') {   // once: enter the flagged answers again, let Ashby save them, Submit again
        retried = true; errSince = 0;
        STEP = 'Ashby flagged ' + bad.length + ' field(s): entering them again, then Submit once more';
        status('Ashby flagged: ' + bad.map(e => titleOf(e) || descOf(e)).filter(Boolean).slice(0, 4).join('; ').slice(0, 160) + '\nEntering them again and submitting once more...');
        for (const e of bad) await resync(e, rep2);
        await ensureSaved(rep2);
        btn = findSubmit() || btn; btn.scrollIntoView({ block: 'center' }); await sleep(400);
        STEP = 'clicked Submit again, waiting for the confirmation'; btn.click(); t0 = Date.now();
        continue;
      }
      if (Date.now() - errSince > 4000) return { status: 'needs', why: 'Ashby flagged' + (retried ? ' (after entering them again)' : '') + ': ' + bad.map(e => titleOf(e) || descOf(e)).filter(Boolean).slice(0, 4).join('; ').slice(0, 200) + (notSaved.length ? ' || not saved by Ashby: ' + notSaved.slice(0, 3).join('; ').slice(0, 120) : ''), confirmSecs: secs };
    } else errSince = 0;
  }
  return { status: 'unconfirmed', why: 'clicked Submit, but no confirmation appeared within 90 s - please check this one', confirmSecs: 90 };
}

// ---------------- panel ----------------
let panel;
function ui() {
  if (panel && document.body.contains(panel)) return panel;
  panel = document.createElement('div');
  panel.id = 'akf-panel';
  panel.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:2147483647;width:340px;max-height:70vh;overflow:auto;background:#0f172a;color:#e2e8f0;font:13px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;border-radius:12px;box-shadow:0 10px 30px rgba(0,0,0,.35);padding:12px 14px';
  panel.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px"><b>Ashby filler</b><span style="opacity:.6;font-size:11px">${VERSION}</span></div>
  <div id="akf-status" style="white-space:pre-wrap"></div>
  <div id="akf-btns" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px"></div>
  <details id="akf-setup" style="margin-top:8px"><summary style="cursor:pointer">Setup (once)</summary>
   <div style="display:grid;gap:6px;margin-top:6px">
    <label>Email <input id="akf-email" style="width:100%"></label>
    <label>Phone <input id="akf-phone" style="width:100%"></label>
    <label>Street address (optional) <input id="akf-street" style="width:100%"></label>
    <label>ZIP code (optional) <input id="akf-zip" style="width:100%"></label>
    <label>Resume (architect / engineer roles) <input id="akf-r1" type="file" accept=".pdf,.doc,.docx"></label>
    <label>Executive resume (CTO / VP / Head / Director / Manager) <input id="akf-r2" type="file" accept=".pdf,.doc,.docx"></label>
    <label>Cover letter (optional) <input id="akf-cl" type="file" accept=".pdf,.doc,.docx"></label>
    <label><input id="akf-auto" type="checkbox"> Fill automatically when an application opens</label>
    <button id="akf-save">Save</button><div id="akf-saved" style="opacity:.7"></div></div></details>`;
  panel.querySelectorAll('input:not([type]), input[id^="akf-e"], input[id^="akf-p"], input[id^="akf-s"]').forEach(i => i.style.cssText = 'width:100%;color:#0f172a;border-radius:6px;border:0;padding:4px 6px');
  document.body.appendChild(panel);
  const m = me();
  panel.querySelector('#akf-email').value = m.email || ''; panel.querySelector('#akf-phone').value = m.phone || ''; panel.querySelector('#akf-street').value = m.street || ''; panel.querySelector('#akf-zip').value = m.zip || '';
  panel.querySelector('#akf-auto').checked = !!S.get('autofill', HAS_GM);
  const files = () => ['resume_main', 'resume_exec', 'cover'].map(k => S.get(k)).map((f, i) => `${['Resume', 'Executive resume', 'Cover letter'][i]}: ${f ? f.name : '-'}`).join('\n');
  panel.querySelector('#akf-saved').textContent = files();
  const readFile = inp => new Promise(res => { const f = inp.files && inp.files[0]; if (!f) return res(null); const r = new FileReader(); r.onload = () => res({ name: f.name, type: f.type || 'application/pdf', b64: String(r.result).split(',')[1] }); r.readAsDataURL(f); });
  panel.querySelector('#akf-save').onclick = async () => {
    S.set('me', { email: panel.querySelector('#akf-email').value.trim(), phone: panel.querySelector('#akf-phone').value.trim(), street: panel.querySelector('#akf-street').value.trim(), zip: panel.querySelector('#akf-zip').value.trim() });
    S.set('autofill', panel.querySelector('#akf-auto').checked);
    for (const [id, k] of [['akf-r1', 'resume_main'], ['akf-r2', 'resume_exec'], ['akf-cl', 'cover']]) { const f = await readFile(panel.querySelector('#' + id)); if (f) { if (!S.set(k, f)) alert('Could not save ' + f.name + ' (too large for this browser storage).'); } }
    panel.querySelector('#akf-saved').textContent = 'Saved.\n' + files();
  };
  if (!m.email || !(S.get('resume_main') || S.get('resume_exec'))) panel.querySelector('#akf-setup').open = true;
  return panel;
}
function banner(text, good, ms) {   // an unmissable confirmation that the filler is live on this page
  try {
    let el = document.getElementById('akf-banner');
    if (!el) { el = document.createElement('div'); el.id = 'akf-banner'; document.documentElement.appendChild(el); }
    el.textContent = text;
    el.style.cssText = `position:fixed;top:0;left:0;right:0;z-index:2147483647;padding:10px 14px;text-align:center;font:600 14px system-ui,sans-serif;color:#fff;background:${good ? '#0b6b58' : '#a15c07'}`;
    clearTimeout(banner.t); banner.t = setTimeout(() => { try { el.remove(); } catch (e) {} }, ms || (good ? 4000 : 9000));
  } catch (e) {}
}
function status(t) { ui().querySelector('#akf-status').textContent = t; }
function buttons(list) {
  const b = ui().querySelector('#akf-btns'); b.innerHTML = '';
  for (const [label, fn, primary] of list) {
    const x = document.createElement('button'); x.textContent = label;
    x.style.cssText = `padding:6px 10px;border-radius:8px;border:0;cursor:pointer;font-weight:600;${primary ? 'background:#22c55e;color:#052e16' : 'background:#334155;color:#e2e8f0'}`;
    x.onclick = fn; b.appendChild(x);
  }
}
function summary(rep) {
  const lines = [];
  lines.push(`Resume: ${rep.resume || '-'}`);
  lines.push(`Answered: ${rep.filled.length}`);
  if (rep.ask.length) lines.push(`For you (AI-use / personal certification): ${rep.ask.map(x => x.slice(0, 60)).join('; ')}`);
  if (rep.human.length) lines.push(`For you (the form asks bots not to answer; paste your answer from the run page): ${rep.human.map(x => x.slice(0, 60)).join('; ')}`);
  if (rep.missing.length) lines.push(`Still needed: ${rep.missing.map(x => x.slice(0, 60)).join('; ')}`);
  if (rep.office.length) lines.push(`Heads-up: this form asks about office days outside the Bay Area / NY hybrid (${rep.office.map(x => x.slice(0, 60)).join('; ')}): your call.`);
  if (rep.notes.length) lines.push(`Notes: ${rep.notes.join('; ').slice(0, 300)}`);
  lines.push(rep.ready ? 'Ready: review the form, then click Submit Application.' : 'Please complete the items above, then click Submit Application.');
  return lines.join('\n');
}

// ---------------- batch (userscript) ----------------
const Q_KEY = 'queue';
function curJobId() { const m = location.pathname.match(/\/([0-9a-f-]{36})/i); return m && m[1].toLowerCase(); }
function nextUrl(item) {
  if (/jobs\.lever\.co/.test(item.u)) return item.u.replace(/\/apply\/?$/, '').replace(/\/$/, '') + '/apply';
  return item.u.replace(/\/application\/?$/, '').replace(/\/$/, '') + '/application';
}
// ---- Built In Click Run (builtin.js): its second tab ("akf-bichild") lands here from a Built In Apply link ----
const BIHOP_KEY = 'bihop', BI_CHILD = 'akf-bichild';
function biHopActive() {   // the CURRENT job's tab: its window name ("akf-bichild:<job>", 2026-12-08: one tab per job), or (if a cross-site move cleared the name) a tab opened by the Built In tab
  const h = S.get(BIHOP_KEY, null);
  if (!h || h.state !== 'hop' || Date.now() - h.at > 90000) return null;
  const nm = String(W.name || '');
  if (nm.startsWith(BI_CHILD)) return nm === BI_CHILD || nm === BI_CHILD + ':' + h.id ? h : null;   // another job's tab, left open for the applicant: never answers for this job
  let op = false; try { op = !!W.opener; } catch (e) { op = true; }
  return op ? h : null;
}
async function biLanding() {   // an Ashby / Lever posting: a one-job auto batch (the usual fill + submit-when-complete); true when handled
  const h = biHopActive(); if (!h) return false;
  const m = location.pathname.match(/^\/([^/]+)\/([0-9a-f-]{36})/i);
  if (!m) { h.state = 'external'; h.url = location.href.split('#')[0]; h.host = location.hostname; S.set(BIHOP_KEY, h); return false; }
  const id = m[2].toLowerCase(), u = `https://${location.hostname}/${m[1]}/${id}`;
  h.url = u; h.host = location.hostname;
  const cq = S.get(Q_KEY, null);
  if (cq && !cq.done && !cq.stopped && !cq.bi) { h.state = 'external'; h.url = location.href.split('#')[0]; S.set(BIHOP_KEY, h); return false; }   // the applicant's own Ashby / Lever run is active: do not take it over
  if (doneMap()[id]) { h.state = 'result'; h.res = { status: 'already', why: 'already submitted from this browser' }; S.set(BIHOP_KEY, h); return true; }
  h.state = 'ats'; S.set(BIHOP_KEY, h);
  const item = { c: h.c, t: h.t, u, id };
  S.set(Q_KEY, { name: 'Built In', auto: true, pace: h.pace || null, items: [item], i: 0, results: {}, bi: h.id });
  location.href = nextUrl(item);
  return true;
}
function biLandingOther() {   // Greenhouse: a one-job Greenhouse Click Run (ghrun.js); any other site: record the employer link (filled, never submitted)
  try {
    const h = biHopActive(); if (!h) return;
    const m = location.href.match(/[?&](?:token|gh_jid)=(\d{5,})|\/jobs\/(\d{5,})/) || [];
    const id = m[1] || m[2];
    const board = (location.href.match(/[?&]for=([^&#]+)/) || location.pathname.match(/^\/([^/]+)\/jobs\//) || [])[1];
    const gq = S.get('ghq', null), busy = gq && !gq.done && !gq.stopped && !gq.bi;   // never take over the applicant's own Greenhouse run
    if (/(^|\.)greenhouse\.io$/.test(location.hostname) && id && board && !busy) {
      const u = `https://boards.greenhouse.io/embed/job_app?for=${board}&token=${id}`;
      h.state = 'ats'; h.kind = 'greenhouse'; h.url = u; h.host = location.hostname; S.set(BIHOP_KEY, h);
      S.set('ghq', { name: 'Built In', items: [{ c: h.c, t: h.t, u, id }], i: 0, results: {}, pace: h.pace || null, bi: h.id, started: Date.now() });
      if (location.href.split('#')[0] !== u) location.href = u;   // the hosted form; ghrun.js applies there
      return;
    }
    h.state = 'external'; h.url = location.href.split('#')[0]; h.host = location.hostname; S.set(BIHOP_KEY, h);
  } catch (e) {}
}
const LOG_KEY = 'runlog';
// 2026-12-29: the written answers each application got, kept in this browser only (newest 600 applications); they are part of "Download log"
const SAID_KEY = 'said';
function said(rep, q, v) { if (String(v).length > 60) (rep.said = rep.said || []).push([clean(q).slice(0, 160), String(v).slice(0, 1200)]); }
function logSaid(rep, item) {
  try {
    if (!rep || !(rep.said || []).length) return;
    const it = item || {}, u = it.u || location.href.split(/[?#]/)[0]; const L = (S.get(SAID_KEY, []) || []).filter(e => e.u !== u);
    L.push({ at: new Date().toISOString(), c: it.c || JOB.company || '', t: it.t || JOB.title || '', u, a: rep.said }); S.set(SAID_KEY, L.slice(-600));
  } catch (x) {}
}
function logRun(e) { try { const L = S.get(LOG_KEY, []) || []; L.push(Object.assign({ at: new Date().toISOString() }, e)); if (L.length > 4000) L.splice(0, L.length - 4000); S.set(LOG_KEY, L); } catch (x) {} }
const LOG_LABEL = { submitted: 'SUBMITTED (confirmation seen)', unconfirmed: 'CLICKED SUBMIT - NO CONFIRMATION', needs: 'NOT SUBMITTED - needs an answer', blocked: 'BLOCKED by Ashby (spam / unavailable)', refused: 'REFUSED by the page (error)', limit: "NOT ACCEPTED - the employer's application limit", captcha: 'CAPTCHA - not submitted', closed: 'CLOSED / no form', skipped: 'SKIPPED - already submitted earlier', stuck: 'STUCK - moved on', error: 'ERROR', unknown: 'UNKNOWN' };
function logCSV() {
  const L = S.get(LOG_KEY, []) || []; const cols = ['at', 'run', 'n', 'company', 'title', 'result', 'detail', 'answered', 'fill_s', 'confirm_s', 'url'];
  const q = v => '"' + String(v == null ? '' : v).replace(/"/g, '""') + '"';
  const A = (S.get(SAID_KEY, []) || []).map(e => ({ at: e.at, company: e.c, title: e.t, url: e.u, result: 'WRITTEN ANSWERS', detail: e.a.map(([x, y]) => `Q: ${x} | A: ${y}`).join(' || ') }));
  return [cols.join(',')].concat(L.concat(A).map(e => cols.map(c => q(e[c])).join(','))).join('\n');
}
function resultsText() {   // 2026-12-30: what became of every application sent from this browser, short enough to paste into a chat (no contact data)
  const L = S.get(LOG_KEY, []) || [], site = u => /lever\.co/.test(u || '') ? 'Lever' : /ashbyhq\.com/.test(u || '') ? 'Ashby' : 'other site', day = {}, why = {};
  const plain = x => clean(String(x == null ? '' : x)).replace(/[\w.+-]+@[\w.-]+/g, '<email>');
  for (const e of L) {
    const k = String(e.at || '').slice(0, 10) + ' ' + site(e.url), d = day[k] = day[k] || {}; d[e.result] = (d[e.result] || 0) + 1;
    if (e.detail && !/^NOT SUBMITTED/.test(e.result || '')) { const w = `${site(e.url)}, ${e.result}: ${plain(e.detail).slice(0, 110)}`; why[w] = (why[w] || 0) + 1; }
  }
  const top = o => Object.entries(o).sort((a, b) => b[1] - a[1]);
  return [`Application results in this browser (filler ${VERSION}, ${L.length} entries${L.length ? ', first ' + String(L[0].at || '').slice(0, 10) : ''})`]
    .concat(Object.keys(day).sort().map(k => `${k}: ` + top(day[k]).map(([r, n]) => `${n} ${r}`).join(' | ')))
    .concat(['', 'What the pages said, most frequent first:']).concat(top(why).slice(0, 25).map(([w, n]) => `${n}x ${w}`))
    .concat(['', 'Newest 40 jobs:']).concat(L.slice(-40).map(e => `${String(e.at || '').slice(5, 16)} ${plain(e.company)} - ${plain(e.title).slice(0, 50)}: ${e.result}${e.detail ? ' (' + plain(e.detail).slice(0, 70) + ')' : ''}`))
    .concat(['', 'Every job since November, by result (first 8 characters of its id):']).concat(Object.entries(L.filter(e => String(e.at || '') >= '2026-11').reduce((o, e) => { const m = String(e.url || '').match(/\/([0-9a-f]{8})-[0-9a-f-]{27}/i); if (m) (o[e.result] = o[e.result] || new Set()).add(m[1].toLowerCase()); return o; }, {})).map(([r, x]) => `${r}: ${[...x].join(' ')}`)).join('\n');
}
async function copyResults() {
  const t = resultsText();
  try { await navigator.clipboard.writeText(t); status('Results copied. Paste them into the chat with Claude.'); }
  catch (e) {   // the browser refused the clipboard: show them, selected, to copy by hand
    const a = document.createElement('textarea'); a.value = t; a.style.cssText = 'width:100%;height:140px;color:#0f172a;font-size:11px'; status('Press Ctrl+C to copy the results, then paste them into the chat with Claude:'); ui().querySelector('#akf-status').appendChild(a); a.focus(); a.select();
  }
}
const LOG_BTNS = () => [['Copy results for Claude', copyResults], ['Run log', showLog], ['Download log', downloadLog]];
function downloadLog() {
  try { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([logCSV()], { type: 'text/csv' })); a.download = `ashby_run_log_${new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-')}.csv`; document.body.appendChild(a); a.click(); a.remove(); }
  catch (e) { alert('Could not download the log: ' + e); }
}
function showLog() {
  const L = (S.get(LOG_KEY, []) || []).slice(-40).reverse();
  const by = {}; (S.get(LOG_KEY, []) || []).forEach(e => { by[e.result] = (by[e.result] || 0) + 1; });
  status('Run log (newest first, last 40):\n' + Object.entries(by).map(([k, v]) => `${v} ${k}`).join(' | ') + '\n\n' + L.map(e => `${e.at.slice(11, 19)}  ${e.result}  ${e.company} - ${(e.title || '').slice(0, 40)}${e.detail ? '  (' + String(e.detail).slice(0, 90) + ')' : ''}`).join('\n'));
}
function report(q, item, res) {
  logRun({ run: q.name, n: (q.i || 0) + 1, company: item.c, title: item.t, url: item.u, result: LOG_LABEL[res.status] || res.status, detail: res.why || '', answered: res.answered, fill_s: res.fillSecs, confirm_s: res.confirmSecs });
  q.results = q.results || {};
  q.results[item.id] = Object.assign({ t: item.t, c: item.c, u: item.u, at: Date.now() }, res);
  S.set(Q_KEY, q);
  try { if (W.opener) W.opener.postMessage({ akf: 'result', id: item.id, res: q.results[item.id] }, '*'); } catch (e) {}
}
const CLOSED_RX = /job (is )?no longer|not found|no longer accepting|no longer available|(doesn.t|does not|don.t) exist|(has been|is|was) (closed|filled|removed|unpublished)|position (is )?(closed|filled)|404/i;
// ---- pacing, one-window lock, and a persistent record of every job this browser already submitted ----
const PACE_MIN = 5000, PACE_MAX = 50000;            // random wait AFTER the form is filled, right before each submission: 5 s - 50 s (the run page can set its own), doubled after each Ashby block (up to x4)
const CAPTCHA_WAIT = 3 * 60000;                      // a captcha waits 3 min for the applicant (desktop notification), then the run moves on
const BLOCK_WAIT = [240000, 360000];                 // after Ashby's "submission unavailable" / spam block: 4-6 min before the next job
const TAB_ID = (() => {   // one id per browser tab: window.name survives every page load in the tab (also Ashby <-> Lever)
  if (!CORE_SITE) return 'akf-' + Math.random().toString(36).slice(2, 10);   // other sites: never rename the page's window (iCIMS targets its frame by name)
  try { const n = String(W.name || ''); if (/^akf-[a-z0-9]{6,}$/.test(n)) return n; const id = 'akf-' + Math.random().toString(36).slice(2, 10); W.name = id; return id; }
  catch (e) { return 'akf-' + Math.random().toString(36).slice(2, 10); }
})();
let lastProgress = Date.now();
const progress = () => { lastProgress = Date.now(); };
const STUCK_MS = 120000;                             // a job with no progress for 2 minutes is recorded and the run moves on
const DONE_KEY = 'done';                             // {jobId: ts} - submitted jobs, kept across batches so a job is never sent twice
function doneMap() { return S.get(DONE_KEY, {}) || {}; }
function markDone(id) { const d = doneMap(); d[id] = Date.now(); S.set(DONE_KEY, d); }
async function acquireLock(q) {
  // only one window applies at a time: a second window waits while the first one's heartbeat is fresh
  for (let i = 0; i < 720; i++) {
    const l = S.get('lock', null);
    if (!l || l.id === TAB_ID || (l.next && l.next === curJobId()) || Date.now() - l.ts > 150000) { S.set('lock', { id: TAB_ID, ts: Date.now() }); return true; }   // l.next: the run's previous page handed the lock to this job (2026-12-09)
    if (q && S.get(Q_KEY, q).stopped) return false;
    status(`Another window is applying right now; this one waits so Ashby is not hit twice at once... (${Math.round((150000 - (Date.now() - l.ts)) / 1000)} s)`);
    progress(); await sleep(5000);
  }
  return true;
}
function heartbeat() { progress(); if (advance.once) return; const l = S.get('lock', null); if (!l || l.id === TAB_ID) S.set('lock', { id: TAB_ID, ts: Date.now() }); }   // after advance() the lock belongs to the next job's page
function releaseLock() { const l = S.get('lock', null); if (l && l.id === TAB_ID) S.set('lock', null); }
async function paceWait(item, q, ms, label) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    if (S.get(Q_KEY, q).stopped) return false;
    heartbeat();
    const last = S.get('lastSubmitAt', 0); const ago = last ? Math.round((Date.now() - last) / 1000) : null;
    status(`Batch "${q.name}": ${q.i + 1} of ${q.items.length}\n${item.c} - ${item.t}\n${label || 'Form filled. Waiting'} ${Math.ceil((ms - (Date.now() - t0)) / 1000)} s ${label ? '' : 'before submitting '}(random ${(q.pace || [PACE_MIN, PACE_MAX]).map(x => Math.round(x / 1000)).join('-')} s, filler v${VERSION})${ago != null ? `\nLast submission: ${ago} s ago` : ''}`);
    await sleep(1000);
  }
  return true;
}
function watchdog(q, item) {   // a job that makes no progress for 2 minutes (page hung, form never loads) is recorded and skipped
  (async () => {
    for (;;) {
      await sleep(5000);
      if (advance.once || waitingForYou) return;
      const cur = S.get(Q_KEY, null);
      if (!cur || cur.done || cur.stopped || cur.i !== q.i) return;
      if (Date.now() - lastProgress > STUCK_MS) { report(cur, item, { status: 'stuck', why: `no progress for 2 minutes while: ${STEP}`, answered: -1 }); advance(cur); return; }
    }
  })();
}
let waitingForYou = false;
// Chrome slows a HIDDEN tab's own timers (after 5 minutes: to about once a minute). Ashby's form code runs on those timers,
// so in such a tab Location look-ups and Yes/No answers do not take and jobs come out half-filled ('needs you' for questions
// the rules answer). The filler's own timers run in a Worker and are not slowed, so it can measure the page's: a 20 ms page
// timer that has not fired within 2.5 s means the tab is throttled. Then the run PAUSES (banner + desktop notification) until
// the tab is in front again; nothing is filled or submitted meanwhile. With Chrome started by 'ashby.sh fast' (throttling
// switched off) the check passes and the run keeps going in the background.
async function pageThrottled() {
  if (!document.hidden) return false;
  return await Promise.race([new Promise(res => setTimeout(() => res(false), 20)), sleep(2500).then(() => true)]);
}
async function whileThrottled(q, item, what) {
  if (!await pageThrottled()) return true;
  waitingForYou = true; let told = false; const t0 = Date.now();
  while (await pageThrottled()) {
    if (S.get(Q_KEY, q).stopped) { waitingForYou = false; return false; }
    heartbeat();
    const m = Math.round((Date.now() - t0) / 60000);
    banner(`⏸ Paused before ${what} ${item.c}: Chrome is slowing this hidden tab, so forms would come out half-filled. Bring this tab to the front (or run 'bash ~/ashby.sh fast') and it continues by itself.${m ? ' Paused ' + m + ' min.' : ''}`, false, 4000);
    status(`Batch "${q.name}": ${q.i + 1} of ${q.items.length}\n${item.c} - ${item.t}\nPAUSED: this tab is hidden and Chrome is slowing it.\nBring it to the front to continue.`);
    if (!told) { notify(`Ashby run paused at ${item.c}: bring the run tab to the front to continue.`); told = true; try { whileThrottled.title = document.title; document.title = '⏸ Run paused - click this tab'; } catch (e) {} }
    await sleep(3000);
  }
  waitingForYou = false; progress();
  if (told) { try { if (whileThrottled.title != null) document.title = whileThrottled.title; } catch (e) {} }
  if (told) watchdog(q, item);   // the stuck-job watchdog stood down while paused: start it again
  return true;
}
async function batchStep(q) {
  const item = q.items[q.i];
  if (!item || curJobId() !== item.id) return false;
  progress(); watchdog(q, item);
  // ONE random wait per job, whatever happens to it: before Submit when it is submitted, before moving on otherwise
  const [pMin, pMax] = (Array.isArray(q.pace) && q.pace.length === 2 && q.pace[1] >= q.pace[0]) ? q.pace : [PACE_MIN, PACE_MAX];   // pacing chosen by the run page
  const paceMs = q.auto ? Math.round((pMin + Math.random() * (pMax - pMin)) * (q.paceMul || 1)) : 0;
  const yours = SITE === 'ashby' && q.auto && !q.autoAshby;   // the applicant presses Submit (reason: further down)
  const gap = async (why) => {   // the SPACER: a visible countdown after every job, before the next application opens
    if (!(paceMs > 0) || S.get(Q_KEY, q).stopped) return true;
    if (yours) { banner(why, true, 2000); await sleep(1500); return true; }   // the applicant is at the screen and nothing was sent here
    const t0 = Date.now(), pz = [pMin, pMax].map(x => Math.round(x / 1000)).join('-');
    while (Date.now() - t0 < paceMs) {
      if (S.get(Q_KEY, q).stopped) return false;
      heartbeat();
      const left = Math.ceil((paceMs - (Date.now() - t0)) / 1000);
      banner(`⏳ ${why} - next application in ${left} s (random ${pz} s spacing, v${VERSION})`, true, 2500);
      status(`Batch "${q.name}": ${q.i + 1} of ${q.items.length}\n${item.c} - ${item.t}\n${why}.\nNext application in ${left} s (random ${pz} s spacing).`);
      await sleep(1000);
    }
    return true;
  };
  status(`Batch "${q.name}": ${q.i + 1} of ${q.items.length}\n${item.c} - ${item.t}\nFilling...`);
  buttons([['Stop batch', () => { q.stopped = 'by you'; S.set(Q_KEY, q); status('Batch stopped.'); buttons(LOG_BTNS()); }], ...LOG_BTNS()]);
  if (doneMap()[item.id] && !item.again) {   // (item.again: the page lists it once more because it never arrived) this browser already submitted this exact job (an earlier batch / the other window)
    report(q, item, { status: 'skipped', why: 'already submitted earlier from this browser', answered: 0 });
    S.set(Q_KEY, q); await sleep(1500); advance(q); return true;   // nothing was sent, so no long wait
  }
  if (!await acquireLock(q)) return true;
  keepAlive();
  const said0 = ashbyBox();
  if ((said0 && said0.status === 'submitted') || onThanks() || (SITE === 'lever' && OK_RX.test(document.body.innerText || '') && !entries().length)) {   // the confirmation page of the job just submitted
    report(q, item, { status: 'submitted', why: (said0 && said0.why) || (document.body.innerText.match(OK_RX) || ['confirmation page'])[0], answered: -1 }); markDone(item.id);
    q.blocks = 0; S.set(Q_KEY, q); await gap(`Submitted ${item.c}`); advance(q); return true;
  }
  heartbeat();
  // a closed / removed posting never holds the batch: wait (20 s at most) for the form OR a closed notice, then move on
  const seen = await waitFor(() => entries().length ? 'form' : (CLOSED_RX.test(document.body.innerText || '') ? 'closed' : null), 12000, 300);
  if (seen !== 'form') {
    if (q.stopped) return true;
    report(q, item, { status: 'closed', why: seen === 'closed' ? 'posting closed / not found' : 'no application form on the page (posting removed?)', answered: 0 });
    q.blocks = 0; S.set(Q_KEY, q); await gap(seen === 'closed' ? 'Posting closed - skipped' : 'No application form - skipped'); advance(q); return true;
  }
  if (!await whileThrottled(q, item, 'filling')) return true;
  let rep; const tFill = Date.now(); STEP = 'filling the form';
  try {
    rep = await fillForm(jobOpts(item));
    if (!rep.ready && (rep.missing.length || rep.resume === 'FAILED') && !rep.ask.length && !rep.office.length && !rep.human.length && rep.resume && rep.resume !== 'NOT SET UP') {
      // questions the rules answer but the page did not take (slow list, re-render): settle, then answer them once more
      STEP = 'second pass on: ' + rep.missing.join('; ').slice(0, 60);
      if (!await whileThrottled(q, item, 'filling')) return true;
      await sleep(2500); rep = await fillForm(jobOpts(item)); rep.notes.push('second pass');
    }
  }
  catch (e) {   // a filler error on one job is logged and the batch continues
    if (q.stopped) return true;
    report(q, item, { status: 'unknown', why: 'filler error: ' + String((e && e.message) || e).slice(0, 80), answered: 0 });
    S.set(Q_KEY, q); await gap('Filler error - skipped'); advance(q); return true;
  }
  let res;
  if (q.stopped) return true;
  // 2026-12-30: none of the Ashby applications a run pressed Submit on since November brought an e-mail; the one the applicant sent
  // by hand did, within a minute. Ashby checks that a person is there, and rightly so: the applicant reads each form and presses Submit.
  if (/job (is )?no longer|not found|no longer accepting/i.test(document.body.innerText) && !entries().length) res = { status: 'closed', why: 'posting closed' };
  else if (yours) { await ensureSaved(rep); res = { status: 'yours', why: '' }; }
  else if (q.auto && rep.ready && captchaChallenge()) res = { status: 'captcha', why: 'tick the captcha, then click Submit application' };
  else if (q.auto && rep.ready) {
    const since = Date.now() - (S.get('lastSubmitAt', 0) || 0);   // shared by every tab and window: never two submissions closer than the spacing
    if (since < paceMs && !await paceWait(item, q, paceMs - since)) return true;
    if (!await whileThrottled(q, item, 'submitting')) return true;
    S.set('lastSubmitAt', Date.now());
    status(`Submitting ${item.c} - ${item.t}...`); res = await submitForm();
  }
  else res = { status: 'needs', why: (rep.missing.concat(rep.ask).concat(rep.human.map(x => 'for you (bots asked not to answer): ' + x)).concat(rep.office.map(x => 'office days: ' + x)).map(x => x.slice(0, 60)).join('; ') + (rep.notes.length ? ' || ' + rep.notes.filter(n => n !== 'second pass').slice(0, 3).join(' | ') : '')).replace(/^ \|\| /, '') || 'not auto-submitted' };
  logSaid(rep, item);
  res.answered = rep.filled.length; res.fillSecs = Math.round((Date.now() - tFill) / 1000) - (res.confirmSecs || 0);
  if (res.status === 'captcha' || res.status === 'yours' || !q.auto) {   // the applicant reads the form and clicks Submit; the next job opens after the site confirms
    const forYou = rep.missing.concat(rep.ask, rep.human, rep.office), cap = res.status === 'captcha', before = pageBefore();
    const ask = cap ? 'Captcha: tick it, then click Submit application' : forYou.length ? `${forYou.length} answer${forYou.length > 1 ? 's are' : ' is'} for you (${forYou.map(x => x.slice(0, 50)).join('; ').slice(0, 160)}). Then press Submit Application` : `${item.c}: filled. Read it over, then press Submit Application`;
    const tell = more => status(`Batch "${q.name}": ${q.i + 1} of ${q.items.length}\n${item.c} - ${item.t}\n\n${more || ''}${summary(rep)}${cap ? '\n\n' + res.why : ''}\n\nWhen the site has accepted it, the next job opens by itself.${cap && q.auto ? ' (Moves on by itself after 3 minutes.)' : ''}`);
    tell(); banner(ask, !cap && !forYou.length, 3600000);
    if (cap) notify(`Captcha for ${item.c} - ${item.t}: tick it and click Submit`); else if (document.hidden) notify(`${item.c} - ${item.t} is filled: read it over and press Submit Application`);
    try { const e = entries().find(x => isRequired(x) && !answered(x)) || findSubmit(); if (e) e.scrollIntoView({ block: 'center' }); } catch (e) {}
    let skipped = false, no = null, shown = false; const refused = [];
    buttons([['Skip this job', () => { skipped = true; }], ['Stop batch', () => { q.stopped = 'by you'; S.set(Q_KEY, q); skipped = true; }], ...LOG_BTNS()]);
    const t0 = Date.now(); waitingForYou = true;
    while (!skipped && Date.now() - t0 < (cap && q.auto ? CAPTCHA_WAIT : 60 * 60000)) {
      heartbeat();
      await sleep(700);
      const r = resultNow(before);
      if (!r) { shown = false; continue; }
      if (r.status === 'submitted' || r.status === 'limit') { no = null; res = Object.assign({ by: 'you' }, r); if (refused.length) res.why = `${r.why.slice(0, 120)} [press ${refused.length + 1}; refused before: ${refused.join(' / ').slice(0, 160)}]`; break; }
      no = Object.assign({ by: 'you' }, r);   // refused: the form is still there, so another try is the applicant's choice
      if (!shown) { shown = true; refused.push(r.why.slice(0, 80)); tell(`The page answered: "${r.why.slice(0, 160)}"\nPress Submit again, or "Skip this job".\n\n`); banner(`${item.c} was not accepted. Press Submit again, or "Skip this job" in the filler's box`, false, 3600000); }
    }
    waitingForYou = false; progress();
    try { const el = document.getElementById('akf-banner'); if (el) el.remove(); } catch (e) {}
    if (no) res = no;
    else if (skipped && !/submitted|limit/.test(res.status)) res = { status: 'skipped', why: 'skipped by you' };
    else if (res.status === 'yours') { res = { status: 'needs', why: 'nobody pressed Submit for an hour' }; q.stopped = 'nobody pressed Submit for an hour'; }
    res.answered = rep.filled.length;
  }
  report(q, item, res);
  if (res.status === 'submitted') markDone(item.id);
  q.blocks = res.status === 'blocked' ? (q.blocks || 0) + 1 : 0;
  if (res.status === 'blocked') q.paceMul = Math.min(4, (q.paceMul || 1) * 2);   // Ashby pushed back: slow down for the rest of the run
  if (yours && q.blocks >= 2 && !q.stopped) q.stopped = 'Ashby refused two applications in a row, even with your own click. Press "Copy results for Claude" and paste them into the chat';
  if (q.blocks >= 3 && !q.stopped) q.stopped = "Ashby rejected three submissions in a row (submission unavailable / spam check): wait an hour, then press Start again";
  S.set(Q_KEY, q);
  if (yours) {   // the applicant is at the screen: no countdown between jobs
    banner({ submitted: `✓ Accepted: ${item.c}`, limit: `${item.c}: not accepted, the employer limits applications` }[res.status] || `${item.c}: not sent (${res.status})`, res.status === 'submitted', 2500);
    await sleep(q.stopped ? 300 : 2200); advance(q); return true;
  }
  if (res.status === 'blocked' && !q.stopped) {   // back off before the next job instead of hammering
    const ms = BLOCK_WAIT[0] + Math.floor(Math.random() * (BLOCK_WAIT[1] - BLOCK_WAIT[0]));
    const t0 = Date.now();
    while (Date.now() - t0 < ms && !S.get(Q_KEY, q).stopped) { heartbeat(); status(`Ashby blocked that submission ("${(res.why || '').slice(0, 60)}"). Waiting ${Math.ceil((ms - (Date.now() - t0)) / 1000)} s before the next job...`); await sleep(1000); }
  }
  if (res.status !== 'blocked') await gap(res.status === 'submitted' ? `✓ Submitted ${item.c} (confirmation seen)` : res.status === 'limit' ? `${item.c}: not accepted, the employer limits applications` : res.status === 'unconfirmed' ? `⚠ ${item.c}: clicked Submit, no confirmation (logged)` : res.status === 'needs' ? `Not submitted: ${item.c} needs an answer (logged)` : `Not submitted (${res.status}): ${item.c}`);
  await sleep(800);
  advance(q);
  return true;
}
function advance(q) {
  if (advance.once) return; advance.once = true;   // one job per page: never skip a job by advancing twice
  q = S.get(Q_KEY, q);
  if (q.stopped) return finish(q);
  q.i += 1;
  // 2026-12-28: jobs this browser already submitted (from an earlier page) are passed over at once, without opening them
  const sent = doneMap(); q.results = q.results || {};
  for (; q.i < q.items.length && sent[q.items[q.i].id] && !q.items[q.i].again; q.i++) {
    const x = q.items[q.i]; if (q.results[x.id]) continue;
    q.results[x.id] = { t: x.t, c: x.c, u: x.u, at: Date.now(), status: 'skipped', why: 'already submitted earlier from this browser', answered: 0 };
    try { if (W.opener) W.opener.postMessage({ akf: 'result', id: x.id, res: q.results[x.id] }, '*'); } catch (e) {}
  }
  S.set(Q_KEY, q);
  if (q.i >= q.items.length) return finish(q);
  // hand the lock to the next job's page (2026-12-09): moving between Ashby and Lever can clear the tab's name in Chrome, and the
  // next page then got a new tab id and waited out this page's lock (up to 150 s, "Another window is applying right now")
  S.set('lock', { id: TAB_ID, ts: Date.now(), next: q.items[q.i].id });
  location.href = nextUrl(q.items[q.i]);
}
function finish(q) {
  releaseLock();
  const r = Object.values(q.results || {});
  const by = s => r.filter(x => x.status === s);
  const lines = [`Batch "${q.name}" ${q.stopped ? 'stopped: ' + q.stopped : 'finished'}.`, `Accepted (the site confirmed it): ${by('submitted').length}`, `Clicked Submit, no answer from the site: ${by('unconfirmed').length}`, `Not accepted, the employer limits applications: ${by('limit').length}`, `Need you (missing answers / captcha): ${by('needs').length + by('captcha').length}`, `Stuck / errors: ${by('stuck').length + by('unknown').length + by('error').length}`, `Skipped (already submitted earlier): ${by('skipped').length}`, `Refused by the site: ${by('blocked').length + by('refused').length}`, `Closed: ${by('closed').length}`];
  const left = q.items.slice(q.i + (q.stopped ? 1 : 0)).filter(x => !(q.results || {})[x.id]).map(x => ({ c: x.c, t: x.t, u: x.u, status: 'not started' }));
  const todo = r.filter(x => /needs|captcha|unknown|blocked|refused|unconfirmed|stuck|error/.test(x.status)).concat(q.stopped ? left : []);
  status(lines.join('\n') + (todo.length ? '\n\nOpen these to finish (the form fills itself):\n' : ''));
  const st = ui().querySelector('#akf-status');
  for (const x of todo) { const a = document.createElement('a'); a.href = x.u.replace(/\/$/, '') + '/application'; a.target = '_blank'; a.textContent = `• ${x.c} - ${x.t} (${x.status}${x.why ? ': ' + x.why.slice(0, 50) : ''})`; a.style.cssText = 'display:block;color:#93c5fd'; st.appendChild(a); }
  buttons([['Copy results for Claude', copyResults, true], ['Run log', showLog], ['Download log', downloadLog], ['Clear batch', () => { S.set(Q_KEY, null); status('Cleared.'); buttons(LOG_BTNS()); }]]);
  q.done = true; S.set(Q_KEY, q);
  try { if (W.opener) W.opener.postMessage({ akf: 'done', results: q.results }, '*'); } catch (e) {}
}
function readHashQueue() {
  const m = location.hash.match(/akf2?=([A-Za-z0-9_\-]+)/);   // akf2 (pages since 2026-12-30): a filler older than .8 does not know it, so it cannot run such a list
  if (!m) return null;
  history.replaceState(null, '', location.pathname + location.search);
  try {
    const json = decodeURIComponent(escape(atob(m[1].replace(/-/g, '+').replace(/_/g, '/'))));
    const d = JSON.parse(json);
    const items = (d.items || []).filter(x => x && /^https:\/\/jobs\.(ashbyhq\.com|lever\.co)\/[^/]+\/[0-9a-f-]{36}/i.test(x.u)).map(x => Object.assign(x, { id: x.u.match(/([0-9a-f-]{36})/i)[1].toLowerCase() }));
    if (!items.length) return null;
    const pace = Array.isArray(d.pace) && d.pace.length === 2 ? d.pace.map(Number).map(x => Math.max(1000, Math.min(300000, x || 0))) : null;
    return { name: String(d.name || 'batch').slice(0, 60), auto: !!d.auto, autoAshby: d.autoAshby === true, pace, items, i: 0, results: {} };
  } catch (e) { return null; }
}

// ---------------- entry points ----------------
async function run(opts = {}) {
  ui();
  if (!HAS_GM && !opts.manual && !S.get('autofill', false)) { status('Click "Fill this application".'); buttons([['Fill this application', () => run({ manual: true }), true]]); return; }
  status('Filling...'); buttons([]);
  const qq = S.get(Q_KEY, null); const mine = qq && qq.items && qq.items.find(x => x.id === curJobId());   // per-job answers of this posting, if a run page sent them
  const rep = await fillForm(jobOpts(mine)); logSaid(rep);
  // apply on its own when asked to and the form is complete (bookmarklet single-job auto-submit)
  if (opts.submit && rep.ready && !captchaChallenge()) {
    banner('Submitting your application…', true);
    status(summary(rep) + '\n\nSubmitting…');
    const res = await submitForm();
    if (res.status === 'submitted') { banner('✓ Application submitted', true); status(summary(rep) + '\n\n✓ Submitted. Open the next job and click the bookmark again.'); buttons([['Fill again', () => run({ manual: true })]]); window.__AKF_LAST = rep; return rep; }
    status(summary(rep) + `\n\nCould not confirm (${res.why}). Review and click Submit Application yourself.`);
    buttons([['Fill again', () => run({ manual: true })]]); window.__AKF_LAST = rep; return rep;
  }
  if (rep.ready) banner('✓ Form filled — review and click Submit Application', true);
  else banner('Form filled; some items need you (see the panel)', false);
  status(summary(rep));
  buttons([['Fill again', () => run({ manual: true })], ...LOG_BTNS()]);
  window.__AKF_LAST = rep;
  if (SITE === 'ashby') watchSingle(rep);
  return rep;
}
async function watchSingle(rep) {   // an Ashby job opened on its own: what Ashby answers to the applicant's click goes into the same log
  if (watchSingle.on) return; watchSingle.on = true; const id = curJobId(), before = pageBefore(); let last = '';
  for (const t0 = Date.now(); Date.now() - t0 < 2 * 3600000 && curJobId() === id; await sleep(1000)) {
    const r = resultNow(before); if (!r) { last = ''; continue; }
    if (r.status === last) continue; last = r.status;
    logRun({ run: 'single job', n: 1, company: JOB.company || '', title: JOB.title || '', url: location.href.split(/[?#]/)[0], result: LOG_LABEL[r.status] || r.status, detail: r.why, answered: rep.filled.length });
    if (r.status === 'submitted') { markDone(id); banner('✓ Accepted by Ashby', true); status('✓ Accepted by Ashby: ' + r.why); buttons(LOG_BTNS()); break; }
  }
  watchSingle.on = false;
}
async function boot() {
  if (!/(^|\.)jobs\.(ashbyhq\.com|lever\.co)$/.test(location.hostname)) { alert('Open an Ashby or Lever application page first.'); return; }
  banner(`✓ ${SITE === 'lever' ? 'Lever' : 'Ashby'} filler active · v` + VERSION, true);
  if (await biLanding()) return;   // the Built In Click Run's second tab: this posting becomes a one-job auto batch
  const hq = readHashQueue();
  if (hq) {
    try { if (W.opener) W.opener.postMessage({ akf: 'started', v: VERSION, n: hq.items.length }, '*'); } catch (e) {}
    const n = hq.items.length;
    const pz = (hq.pace || [PACE_MIN, PACE_MAX]).map(x => Math.round(x / 1000)).join('-');
    const sentN = hq.items.filter(x => doneMap()[x.id] && !x.again).length;
    const nA = hq.autoAshby ? 0 : hq.items.filter(x => /ashbyhq\.com/.test(x.u)).length;
    const how = !hq.auto ? `Fill ${n} application${n > 1 ? 's' : ''}` : [nA ? `${nA} on Ashby: each form is filled for you. Read it over and press "Submit Application" yourself; the next one then opens by itself.` : '', n - nA ? `${n - nA} ${nA ? 'on Lever' : 'applications'}: sent by the filler, with a random ${pz} s pause before each.` : ''].filter(Boolean).join('\n');
    const ok = (hq.auto && n === 1) ? true : confirm(`Filler v${VERSION} - start "${hq.name}"?\n\n${how}\n${sentN ? `${sentN} of them were already sent from this browser and are skipped.\n` : ''}\n` +
      hq.items.slice(0, 20).map(x => `• ${x.c} - ${x.t}`).join('\n') + (n > 20 ? `\n...and ${n - 20} more` : '') +
      (hq.auto && n - nA ? '\n\nThe filler sends a form only if every required question is answered by your rules; anything else is left for you.' : ''));
    if (ok) S.set(Q_KEY, hq);
  }
  const q = S.get(Q_KEY, null);
  if (q && !q.done && !q.stopped && q.items && q.items[q.i]) {
    if (curJobId() === q.items[q.i].id) { await sleep(900); if (await batchStep(q)) return; }
    else if (/(^|\.)jobs\.(ashbyhq\.com|lever\.co)$/.test(location.hostname)) {
      await sleep(1200);
      const body = document.body.innerText || '';
      const item = q.items[q.i]; let res;
      const box = ashbyBox();
      if (box) res = Object.assign({ answered: -1 }, box);
      else if (OK_RX.test(body) && (SITE === 'lever' || !entries().length) && !(SITE === 'ashby' && curJobId())) res = { status: 'submitted', why: (body.match(OK_RX) || [''])[0], answered: -1 };
      else if (SPAM_RX.test(body)) res = { status: 'blocked', why: (body.match(SPAM_RX) || [''])[0], answered: -1 };
      else res = { status: 'unknown', why: 'left the application page before a confirmation was seen', answered: -1 };
      report(q, item, res);
      if (res.status === 'submitted') markDone(item.id);
      q.blocks = res.status === 'blocked' ? (q.blocks || 0) + 1 : 0;
      if (q.blocks >= 2) q.stopped = "Ashby's spam check rejected two submissions in a row";
      S.set(Q_KEY, q);
      await sleep(1200); advance(q); return;
    }
  }
  if (q && q.done) { ui(); finish(q); }
  const auto = S.get('autofill', HAS_GM);
  if (curJobId() && (auto || window.__AKF) && (SITE === 'ashby' || /\/apply\/?$/.test(location.pathname))) { await sleep(1500); return run({ manual: true, submit: !!(window.__AKF && window.__AKF.auto) }); }
  ui(); status('Open an application, then click Fill.'); buttons([['Fill this application', () => run({ manual: true }), true], ...LOG_BTNS()]);
}
window.__AKF_LOADED = { run, fillForm, submitForm, ashbyBox, resultNow, pageBefore, resultsText, logSaid, logCSV, pick, ruleFor, payFit, neutral, JOB, techAnswer, bestIndex, ensureSaved, savesNow, unsaved, touchAll, payTop, postingPay, edits: EDITS, version: VERSION };
// helpers for generic.js (every ATS that is not Ashby or Lever): the same rules, storage and matching as above
const LIB = { R, S, me, P, sub, noAiAsked, postingText, OWN_WORDS, said, logSaid, pick, ruleFor, techAnswer, bestIndex, match, clean, esc, sleep, waitFor, visible, hover, press, touch, leave, setValue, b64ToFile, resumeFor, whyFor, whyText, coverText, category, today, notify, banner, JOB, compile, setJobRules,
  TEXT, CHOICE, AUTH_TEXT, AUTH_CHOICE, authBad, authMask, setPlace, ldPlace, BAY_RX, sponsorClaim, statusClaim, PERSONAL_Q, COMMIT, TECH_Q, HEAR_BAD, HEAR_Q, OPTION_TRUE, STACK_TRUE, ENV_TRUE, tickSet, fitAsk, payFit, payTop, postingPay, startIn, AI_TEXT, AI_USE, AI_YES, BOT_ASK, DISCLOSE, ACK, ESIGN, PERSONAL_CERT, BAY_OFFICE, OFFICE3_Q, HAS_GM, W, VERSION, numberFrom };
if (!window.__AKF_TEST) {
  if (/(^|\.)builtin\.com$/.test(location.hostname)) { if (typeof AKF_BUILTIN === 'function') { try { AKF_BUILTIN(LIB); } catch (e) { try { console.warn('builtin run:', e); } catch (x) {} } } }   // the Built In Click Run (builtin.js)
  else if (location.hostname === 'mail.google.com') { if (typeof AKF_GMAILCODE === 'function') { try { AKF_GMAILCODE(LIB); } catch (e) { try { console.warn('gmail code:', e); } catch (x) {} } } }   // Greenhouse security codes (gmailcode.js); nothing else runs on Gmail
  else if (!CORE_SITE && typeof AKF_GENERIC === 'function') {
    biLandingOther(); try { AKF_GENERIC(LIB); } catch (e) { try { console.warn('job filler:', e); } catch (x) {} }
    if (/(^|\.)greenhouse\.io$/.test(location.hostname) && typeof AKF_GHRUN === 'function') { try { AKF_GHRUN(LIB); } catch (e) { try { console.warn('greenhouse run:', e); } catch (x) {} } }   // the Greenhouse Click Run (ghrun.js)
    if (typeof AKF_AMRUN === 'function') { try { AKF_AMRUN(LIB); } catch (e) { try { console.warn('apply myself run:', e); } catch (x) {} } }   // the Apply Myself run (amrun.js)
  }
  else boot();
  if (/(^|\.)wellfound\.com$/.test(location.hostname) && typeof AKF_WELLFOUND === 'function') { try { AKF_WELLFOUND(LIB); } catch (e) { try { console.warn('wellfound run:', e); } catch (x) {} } }   // the Wellfound Click Run (wellfound.js)
}
})();
