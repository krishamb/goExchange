/* wellfound.js - the Wellfound Click Run (added 2026-12-02), part of the filler userscript; runs only on wellfound.com,
 * in the applicant's own signed-in Chrome (nothing here signs in or handles a password).
 *  - On a Wellfound job list (jobs/home, a search, a role or company page) "Collect this page" scrolls the list, reads
 *    every job link with its company and row, and queues those that pass the applicant's rules: leadership titles
 *    (CTO / Chief Architect / Head of / VP / Director; Settings can widen it to Senior / Staff / Principal), an engineering
 *    or technology domain, no excluded role, and the company gates from the pipeline (never-apply list, rejected or
 *    interviewing companies, two roles per company, never the same role twice).
 *  - 2026-12-30: the company list is a private file (pipeline/wf_data.py --private) that the applicant loads with "Load my list";
 *    it stays in the filler's own storage in this browser. Nothing of it is ever put into the page, so Wellfound cannot see it.
 *    Without a list of the last days the run does not start (the published wf_data.js is from Dec 16).
 *  - Only jobs posted in the last 7 days; a "Reposted" job counts as old. Leadership titles go first.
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
const D0 = typeof AKF_WF_DATA !== 'undefined' ? AKF_WF_DATA : null;
if (!D0) return;
const S = L.S, clean = L.clean, sleep = L.sleep, R = L.R || {};
const PANEL_ID = 'akf-wf-panel', RUN = 'wf_run', DONE = 'wf_done', LOCAL = 'wf_local', CFG = 'wf_cfg', PRIV = 'wf_private', LIST_DAYS = 5;
const DEF = { pace: [25, 55], max: 15, dry: false, lead: false, repost: false };
const cfg = () => Object.assign({}, DEF, S.get(CFG, null) || {});
const txt = el => clean((el && (el.innerText || el.textContent)) || '');
const bodyText = () => (document.body && document.body.innerText) || '';
function visible(el) {
  try { if (!el || !el.isConnected) return false; const r = el.getBoundingClientRect(), cs = getComputedStyle(el); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none'; } catch (e) { return false; }
}
const rand = (a, b) => Math.round(a + Math.random() * Math.max(0, b - a));

// ---------------- rules (harvest.py / builtin.py / gates.py, exported by pipeline/wf_data.py) ----------------
let D, RX, NEVER, SUFFIX, LEVELS;
function useData(d) {
  const rx = {}; for (const k of Object.keys(d.rx)) rx[k] = new RegExp(d.rx[k].src, d.rx[k].i ? 'i' : '');
  NEVER = new RegExp(d.never, 'i'); LEVELS = d.levels.map(([n, p]) => [n, new RegExp(p, 'i')]);
  SUFFIX = new RegExp(d.suffix.replace(/^\(\?i\)/, ''), 'gi');   // 2026-12-30: the exported pattern starts with Python's "(?i)", which browsers reject: since Dec 16 the panel had not come up at all
  RX = rx; D = d;
}
const isList = d => !!(d && d.private === true && d.rx && d.count && d.roles && Date.parse(d.generated || ''));
useData(D0);
{ const own = S.get(PRIV, null); if (isList(own)) { try { useData(own); } catch (e) { useData(D0); } } }
const listAge = () => D.private ? (Date.now() - Date.parse(D.generated)) / 86400000 : Infinity;   // days
const listOk = () => listAge() <= LIST_DAYS;
function listNote() {
  if (!D.private) return 'First press "Load my list" and pick the file WELLFOUND_LIST from Claude. It tells the run where you have applied already, stays in this browser and is never shown to Wellfound.';
  const day = new Date(D.generated).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
  return listOk() ? `Your list is from ${day}.` : `Your list is from ${day}, too old to start with. Ask Claude for a new WELLFOUND_LIST and press "Load my list".`;
}
function loadList() {   // the picker is never attached to the page
  if (typeof GM_setValue !== 'function') { status('The list can only be kept by the Tampermonkey script.'); return; }   // never in the site's own storage, which Wellfound could read
  const i = document.createElement('input'); i.type = 'file'; i.accept = '.json,application/json';
  i.onchange = async () => {
    const f = i.files && i.files[0]; if (!f) return;
    let d = null; try { d = JSON.parse(await f.text()); } catch (e) {}
    if (!isList(d)) { status('That is not the Wellfound list. Pick the file whose name starts with WELLFOUND_LIST.'); return; }
    try { useData(d); } catch (e) { useData(D0); status('This browser cannot read the list: ' + String(e && e.message || e).slice(0, 120)); return; }
    S.set(PRIV, d); ui(); status(`${listNote()} ${Object.keys(D.count).length} company names loaded.` + (jobIdOf(location.pathname) ? '' : ' Now press "Collect this page".'));
  };
  i.click();
}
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
const slugName = s => dec(s || '').replace(/-\d{1,3}$/, '').replace(/[-_]+/g, ' ');   // "scale-ai-2" is Scale AI
function keysOf(company, slug) { return [...new Set([norm(company), key(company)].concat(slug ? [norm(slugName(slug)), key(slugName(slug))] : []))].filter(Boolean); }
let elseAt = 0, elseMap = {};
function sentElsewhere() {   // sent from this browser on other sites since the list was made (one-click run, Apply Myself run)
  if (Date.now() - elseAt < 60000) return elseMap;
  const t0 = Date.parse(D.generated || '') || 0; elseMap = {}; elseAt = Date.now();
  for (const e of (S.get('runlog', []) || [])) if (/^SUBMITTED/.test(e.result || '') && Date.parse(e.at || '') > t0) for (const k of keysOf(e.company)) (elseMap[k] = elseMap[k] || []).push({ t: e.title });
  return elseMap;
}
function localRoles(k) {   // roles sent from this browser that the list does not know yet
  const loc = ((S.get(LOCAL, {}) || {})[k] || []).concat(sentElsewhere()[k] || []);
  return loc.filter(e => !(D.roles[k] || []).some(r => sameRole(r, e.t))).map(e => e.t);
}
function gate(company, title, slug) {   // '' = allowed, else the reason (gates.allow)
  const blob = `${company} ${slugName(slug)} ${title}`;
  if (NEVER.test(blob)) return 'never-apply list';
  if (RX.STAFF.test(company) || (slug && RX.STAFF.test(slugName(slug)))) return 'staffing / recruiting agency';
  const ks = keysOf(company, slug);
  const nolimit = ks.some(k => D.nolimit.includes(k));
  if (!nolimit) for (const k of ks) if (D.blocked[k]) return D.blocked[k];
  const mine = [...new Set(ks.flatMap(localRoles))];
  const roles = [...new Set(ks.flatMap(k => D.roles[k] || []).concat(mine))];
  if (roles.some(r => sameRole(title, r))) return 'same role already applied / listed';
  if (ks.some(k => (D.nope[k] || []).some(r => sameRole(title, r)))) return 'same role screened out before';
  if (nolimit) return '';
  const n = Math.max(0, ...ks.map(k => D.count[k] || 0)) + mine.length;
  if (n >= D.cap) return `company limit (${D.cap} roles applied / listed)`;
  const lv = level(title);
  if (D.private) return lv === 'other' && roles.some(r => level(r) === 'other') ? 'one role without a level per company' : '';
  if (lv !== 'other' && roles.some(r => level(r) === lv)) return `level '${lv}' already used at this company`;
  return '';
}
// 2026-12-30: nobody looks a title over before this run sends, so it needs a real engineering / product / technology role in it, and near misses the sweeps leave to a person are out
const ROLE_OK = new RegExp(['\\b(?:engineers?|engineering|developers?|architects?|architecture|programmer|cto|mts|software|technologist)\\b', '\\bchief (?:technology|product|ai|data|information|digital|innovation|technical|architect)\\b',
  '\\b(?:technical staff|tech(?:nical|nology)? lead(?:er)?)\\b', '\\b(?:cio|cpto|cdao|caio)\\b', '\\b(?:founding|principal|lead|senior|sr\\.?|staff|group|technical|ai) pms?\\b', '\\bteam lead\\b[ ,(-]*(?:platform|engineering|software|data|ai|back-?end|infrastructure)\\b',
  '(?:c\\+\\+|\\bback-?end|\\bfull-?stack|\\bapi|\\bdata|\\bsoftware|\\binfrastructure|\\bprotocol|\\bpayments|\\bcloud) (?:team )?lead\\b', '\\bproduct (?:manager|lead|leader|director|owner|management)\\b',
  '\\b(?:head|vp|svp|evp|vice president|director)\\b[ ,]*(?:of )?(?:the )?(?:global |applied |enterprise )?(?:software|product|technology|platforms?|infrastructure|data|ai|artificial intelligence|gen ?ai|generative ai|agentic|ml|machine learning|web3|blockchain|crypto|digital assets?|cloud)\\b',
  '^(?:senior |sr\\.? |group )?(?:manager|lead)\\b[ ,]*(?:of )?(?:software|product|technology|platforms?|infrastructure|data|ai|ml|machine learning|web3|blockchain|crypto)\\b',
  '\\b(?:ai|ml|gen ?ai|machine learning|platform|blockchain|web3|crypto) (?:lead|leader|director|head)\\b'].join('|'), 'i');
const NEAR_MISS = /\b(assistant|chief of staff|data entry|annotat\w*|labell?er|editor|animator|illustrator|accountant|bookkeep\w*|polic(?:y|ies)|ux|ui|games?|gaming|unity|unreal|autonomous (?:vehicles?|driving)|self[- ]driving|robot\w*|drones?|service ?now|salesforce|sap|netsuite|clinical|general manager|interim|acting|advis[eo]r|volunteer|teacher|tutor|instructor|technician|counsel|attorney)\b|\b(?:art|medical|creative|casting|music|film|nursing|school) director\b|\bgrowth (?:lead|manager|market\w*|hacker|product manager|pm)\b|\bhead of growth\b/i;
function payTop(x) {   // the upper figure of "$150k – $200k"
  const m = String(x || '').match(/\$\s?([\d.,]+)\s?([kKmM])?\s*(?:to|[^\w\s$]{1,4})\s*\$?\s?([\d.,]+)\s?([kKmM])?(?!\s*%)/); if (!m) return 0;
  const u = m[4] || m[2] || ''; return parseFloat(m[3].replace(/,/g, '')) * (/k/i.test(u) ? 1e3 : /m/i.test(u) ? 1e6 : 1);
}
const SHORT = /\b(?:cpto|cdao|caio)\b|\b(?:founding|principal|lead|senior|sr\.?|staff|group) pms?\b/i;   // short forms that lists made before 2026-12-30 07:05Z don't know yet
const isLead = t => RX.LEAD.test(t) || /\b(?:evp|cpto|cdao|caio|cio)\b/i.test(t);
const noLevel = t => !RX.LEVEL.test(t) && !/\b(?:evp|cpto|cdao)\b/i.test(t) && !(RX.AI_TITLE && RX.AI_TITLE.test(t));
const payForNoLevel = (pay, where) => pay >= (RX.BAY.test(where || '') ? 180000 : 200000);   // a title without a level counts only with senior pay
function titleWhy(t, row) {
  const c = cfg();
  if (!t) return 'no title';
  const dsLead = /\bdata scien/i.test(t) && /\b(director|head|vp|vice president|chief)\b/i.test(t);   // data science leaders are in scope, data scientists are not
  if (RX.NO.test(dsLead ? t.replace(/\bdata scien\w*/ig, 'data') : t) || NEAR_MISS.test(t) || (!dsLead && /\bdata scien/i.test(t))) return 'excluded role (title)';
  if (/\b(junior|jr|new grad\w*|graduate|entry[- ]level|intern(ship)?|apprentice\w*|associate (?:software|product|engineer|data)|trainee|co-?founder|fractional|part[- ]time|temporary|freelance)\b|(?<!smart )\bcontract(or)?\b/i.test(t)) return 'excluded role (title)';
  if ((RX.LV_CS && RX.LV_CS.test(t)) || (RX.LV_CI && RX.LV_CI.test(t))) return 'a level I to IV title';
  if (!(RX.ENG.test(t) || SHORT.test(t)) || !ROLE_OK.test(t)) return 'not an engineering / technology title';
  if (c.lead) return isLead(t) ? '' : 'not a CTO / Chief Architect / Head / VP / Director title';
  if (noLevel(t) && !(row !== undefined && payForNoLevel(payTop(row), row))) return 'no level in the title and no senior pay shown';
  return '';
}
const rank = t => noLevel(t) ? 4 : isLead(t) ? 0 : /\b(architect|principal|distinguished|staff|fellow)\b/i.test(t) ? 1 : /\bproduct\b/i.test(t) ? 2 : 3;   // leadership first

// ---------------- posting date: the last 7 days only, a re-posted job is an old one (applicant 2026-12-19: "Only Jobs that are 7 days old") ----------------
const AGO = /\b(re-?)?posted\b\s*:?\s*(?:(today|just now|moments ago|yesterday)|(?:about |over |more than )?(an?|\d+)\+?\s*(min(?:ute)?|hour|day|week|month|year)s?\s*ago|(?:on )?((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2}(?:,? \d{4})?))/i;
const UNIT = { min: 0, minute: 0, hour: 0, day: 1, week: 8, month: 31, year: 366 };   // "1 week ago" covers 7 to 13 days: too old
function agoDays(m) {
  if (m[2]) return /yesterday/i.test(m[2]) ? 1 : 0;
  if (m[5]) { let d = new Date(/\d{4}/.test(m[5]) ? m[5] : `${m[5]}, ${new Date().getFullYear()}`); if (d > Date.now() + 86400000) d = new Date(d.getFullYear() - 1, d.getMonth(), d.getDate()); return isNaN(d) ? -1 : Math.floor((Date.now() - d) / 86400000); }
  return (/^an?$/i.test(m[3]) ? 1 : +m[3]) * UNIT[m[4].toLowerCase()];
}
function ldDate() {   // datePosted of the page's own JobPosting record, when it has one
  const walk = (o, n) => { if (!o || typeof o !== 'object' || n > 6) return ''; if (/JobPosting/.test(String(o['@type'])) && o.datePosted) return String(o.datePosted); for (const v of Object.values(o)) { const r = walk(v, n + 1); if (r) return r; } return ''; };
  for (const e of document.querySelectorAll('script[type="application/ld+json"]')) { try { const r = walk(JSON.parse(e.textContent), 0); if (r) return r; } catch (x) {} }
  return '';
}
function pageDate(id) {   // the page's own data block: when this listing went live
  const e = document.getElementById('__NEXT_DATA__'); if (!e || !id) return 0;
  const walk = (o, n) => { if (!o || typeof o !== 'object' || n > 9) return 0; const t = o.liveStartAt || o.live_start_at || o.postedAt; if (t && String(o.id) === id) return isNaN(+t) ? Date.parse(t) || 0 : +t * (+t < 1e11 ? 1000 : 1); for (const v of Object.values(o)) { const r = walk(v, n + 1); if (r) return r; } return 0; };
  try { return walk(JSON.parse(e.textContent), 0); } catch (x) { return 0; }
}
function rowOld(row) { const m = String(row || '').match(AGO); return !!m && ((!!m[1] && !cfg().repost) || agoDays(m) > (D.days || 7)); }
function ageWhy() {   // '' = new enough
  const lim = D.days || 7, m = bodyText().slice(0, 9000).match(AGO), ld = Math.min(...[Date.parse(ldDate()), pageDate(jobIdOf(location.pathname))].filter(x => x > 0)), a = m ? agoDays(m) : -1, b = isFinite(ld) ? Math.floor((Date.now() - ld) / 86400000) : -1;
  if (a < 0 && b < 0) return 'no posting date shown';
  if (Math.max(a, b) > lim) return `older than ${lim} days (${a >= b ? clean(m[0]) : 'posted ' + new Date(ld).toISOString().slice(0, 10)})`;
  return m && m[1] && !cfg().repost ? `an older job, only re-posted (${clean(m[0])})` : '';
}

// ---------------- the job list: links, companies, rows ----------------
function jobIdOf(u) { const m = String(u || '').match(/\/jobs\/(\d{4,})(?=[-/?#]|$)/); return m ? m[1] : ''; }
function jobLinks() {
  const out = [];
  for (const a of document.querySelectorAll('a[href]')) {
    if (a.closest('#' + PANEL_ID)) continue;
    let u; try { u = new URL(a.getAttribute('href'), location.href); } catch (e) { continue; }
    if (!/(^|\.)wellfound\.com$/.test(u.hostname)) continue;
    const sl = u.searchParams.get('job_listing_slug') || '', id = jobIdOf(u.pathname) || (sl.match(/^\d{4,}/) || [])[0]; if (!id) continue;   // the signed-in list can open a job as "?job_listing_slug=123-title"
    out.push({ id, a, url: jobIdOf(u.pathname) ? u.origin + u.pathname : `${u.origin}/jobs/${sl}` });
  }
  return out;
}
const BADGE = /\s*[\u2022\u00b7|]?\s*\b(actively hiring|promoted|featured|top \d+% of responders|responds within|recently funded|growing fast|highly rated|early stage|same investor)\b.*$/i;   // labels next to the name are not part of it
function slugOf(a) {   // "acme-ai" of the nearest /company/acme-ai link
  let el = a.parentElement;
  for (let i = 0; i < 12 && el && el !== document.body; i++, el = el.parentElement) for (const c of el.querySelectorAll('a[href*="/company/"]')) { const m = (c.getAttribute('href') || '').match(/\/company\/([^/?#]+)/); if (m) return m[1]; }
  return (location.pathname.match(/\/company\/([^/?#]+)/) || [])[1] || '';
}
function companyOf(a) {   // the nearest ancestor holding a company link: its first line is the company name
  let el = a.parentElement;
  for (let i = 0; i < 12 && el && el !== document.body; i++, el = el.parentElement) {
    for (const c of el.querySelectorAll('a[href*="/company/"]')) {
      if (jobIdOf(c.getAttribute('href'))) continue;
      const name = (c.innerText || '').split('\n').map(clean).filter(x => x && !/^(view|see|show)\b/i.test(x))[0];
      if (name && name.replace(BADGE, '')) return name.replace(BADGE, '').slice(0, 80);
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
      seen.set(x.id, { id: x.id, url: x.url, title, company: companyOf(x.a), slug: slugOf(x.a), row: rowOf(x.a, title) });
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
const HYBRID_SAID = /\bhybrid\b|\b(?:[1-4]|one|two|three|four)(?:\s*(?:-|\u2013|to|or)\s*(?:[2-5]|two|three|four|five))?\s*(?:x|\+?\s*days?)\s*(?:a|per|each|\/)?\s*week\b[^.\n]{0,60}\b(?:office|on-?site|in[- ]person)|\b(?:office|on-?site|in[- ]person)\b[^.\n]{0,60}\b(?:[1-4]|one|two|three|four)\s*(?:x|days?)\s*(?:a|per|each|\/)?\s*week\b/i;
function placeWhy(p) {
  const where = p.loc || p.head.slice(0, 900), pol = (p.pol || '').toLowerCase(), t = p.desc || '';
  const remote = /remote/.test(pol) || (!pol && /\bremote\b/i.test(p.head));
  if (!remote && RX.STRICT5 && RX.STRICT5.test(t)) return 'five days a week in the office';   // out everywhere (applicant)
  if (RX.BAY.test(where)) return '';
  // 2026-12-16 (applicant: "Go for both NY and SF roles") and 2026-12-22 ("NJ is fine as long as senior level Roles"): hybrid counts. 2026-12-23: fully on site there only from $400K
  if (/new york|\bnyc\b|brooklyn|manhattan|new jersey|jersey city|hoboken|\bNJ\b/i.test(where) && !remote) {
    if (/hybrid/.test(pol) || HYBRID_SAID.test(t)) return '';
    return p.payMax >= 400000 && !/new jersey|jersey city|hoboken|\bNJ\b/i.test(where) ? '' : 'fully on site in New York / New Jersey';
  }
  if (/new york|\bnyc\b|brooklyn|manhattan/i.test(where) && /onsite or remote/.test(pol)) return '';
  if (/in office|hybrid/.test(pol)) return `${p.pol} outside the Bay Area and New York${p.loc ? ' (' + p.loc.slice(0, 60) + ')' : ''}`;
  if (!remote) return 'location unclear - check it yourself';
  if (p.hires && !/united states|\bus\b|\busa\b|north america|\bamericas\b|everywhere|worldwide|anywhere|global/i.test(p.hires)) return `remote only in ${p.hires.slice(0, 60)}`;
  const tz = p.tz || '';
  if (/eastern|\best\b|\bedt\b|\bet\b/i.test(tz) && !/pacific|\bpst\b|\bpdt\b|\bpt\b|mountain|central|\bcst\b|\bmst\b|any\b|flexible|americas|all us/i.test(tz)) return 'remote on Eastern time only';
  return '';
}
function jobWhy(p) {
  if (/contract|intern|part[- ]?time|temporary|freelance/i.test(p.type || '')) return `job type: ${p.type}`;
  if (p.payMax && p.payMax < 1000) return `hourly pay (${p.pay})`;
  if (noLevel(p.title || '') && !payForNoLevel(p.payMax || 0, p.loc || p.head)) return 'no level in the title and no senior pay stated';
  if (p.payMax && p.payMax < 180000) return `pay below the $180K floor (${p.pay})`;
  if (p.payMax && p.payMax < 250000 && /\b([se]?vp|avp|vice president)\b/i.test(p.title || '')) return `vice president pay below $250K (${p.pay})`;   // applicant 2026-12-19
  if (/\b(on behalf of|for|with) (one of )?our clients?\b[^.\n]{0,60}\b(is|are|who|looking|seeking|hiring|search)|\bour client,? (is|a|an|the)\b/i.test(p.desc)) return 'recruiter hiring for a client';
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
  if (/__[A-Z]{3,}__/.test(String(v))) return;   // never an internal token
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
  const w0 = ageWhy(); if (w0) return { s: w0 === 'no posting date shown' ? 'needs' : 'skip', why: w0, head: w0 === 'no posting date shown' ? b0.slice(0, 700) : undefined };
  const p = readJob(); p.title = item.title;   // the list's title already passed; a page heading can be the company name
  const w1 = placeWhy(p); if (w1) return { s: 'skip', why: 'location: ' + w1 };
  const w2 = jobWhy(p); if (w2) return { s: 'skip', why: w2 };
  if (L.noAiAsked && L.noAiAsked(b0)) return { s: 'needs', why: 'this employer asks for answers written without AI' };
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
    for (const k of keysOf(item.company, item.slug)) { loc[k] = (loc[k] || []).concat([{ t: item.title, at: Date.now() }]); }
    S.set(LOCAL, loc);
  }
}
async function step() {
  const run = getRun();
  if (!run || !run.running || run.paused) { ui(); return; }
  if (Date.now() - (run.beat || 0) > 15 * 60000) { run.paused = 'The run was interrupted (tab closed or asleep). Press Resume to continue.'; saveRun(run); ui(); return; }
  if (run.max && (run.sent || 0) >= run.max) return finish(run, `Stopped at the limit of this run (${run.max} sent).`);   // a run started before 2026.12.30.6 keeps its limit
  const item = run.queue[run.i];
  if (!item) return finish(run, 'Done.' + ((run.pending || []).length ? ` ${run.pending.length} more in the list below for another run.` : ''));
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
  run.running = false; run.paused = ''; run.finished = new Date().toISOString(); run.msg = msg; tickTop(run); saveRun(run);
  L.notify(`Wellfound run finished: ${counts(run).sent || 0} sent`); ui(); status(msg + ' ' + countLine(run));
}
function counts(run) { const c = {}; for (const r of Object.values(run.results || {})) c[r.s] = (c[r.s] || 0) + 1; return c; }
const SAY = { sent: 'sent', needs: 'need you', external: "on the company's own site", ready: 'filled, not sent', error: 'did not work', skip: 'left out', already: 'already applied', closed: 'closed' };
function countLine(run) { const c = counts(run); return Object.keys(SAY).filter(k => c[k]).map(k => `${c[k]} ${SAY[k]}`).join(', ') || 'nothing processed yet'; }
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

// ---------------- the list to read before anything is sent ----------------
// Wellfound's help pages count applying to many jobs without checking the fit as spam (a warning, then limits or a ban), so a run only takes roles the applicant has seen here.
function tickTop(run) {   // the first ones are ticked (the list is sorted, leadership first); what the applicant ticked or unticked stays
  const list = run.pending || []; let n = cfg().max - list.filter(x => x.hand && x.on).length;
  for (const x of list) if (!x.hand) x.on = n-- > 0;
}
const ticked = run => ((run && run.pending) || []).filter(x => x.on).length;
const startLabel = n => `Start with ${n} ticked`;
function reviewUi(p, run) {
  const box = p.querySelector('#akf-wf-review'), old = box.querySelector('#akf-wf-list'), top = old ? old.scrollTop : 0;
  const list = run && !run.running && listOk() ? (run.pending || []) : [];
  box.textContent = ''; p.style.width = list.length ? '460px' : '330px';
  if (!list.length) return;
  const el = (tag, css, t) => { const e = document.createElement(tag); e.style.cssText = css; if (t) e.textContent = t; return e; };
  box.appendChild(el('div', 'color:#fbbf24;margin:4px 0 6px', 'Read this list and untick what does not fit you. Wellfound treats applying to many jobs without checking the fit as spam and can limit an account.'));
  const ul = el('div', 'max-height:36vh;overflow:auto;border:1px solid #334155;border-radius:8px;padding:2px 8px;margin-bottom:8px'); ul.id = 'akf-wf-list';
  for (const x of list) {
    const row = el('div', 'display:flex;gap:8px;align-items:flex-start;padding:5px 0;border-bottom:1px solid #1e293b');
    const lab = el('label', 'display:flex;gap:8px;flex:1;cursor:pointer'), c = el('input', 'margin-top:3px'); c.type = 'checkbox'; c.checked = !!x.on;
    c.onchange = () => {
      const now = getRun(), y = ((now && now.pending) || []).find(z => z.id === x.id); if (y) { y.on = c.checked; y.hand = true; saveRun(now); }
      const b = p.querySelector('#akf-wf-start'); if (b) b.textContent = startLabel(ticked(now));
    };
    const d = el('div', ''); d.appendChild(el('div', 'font-weight:600', x.title)); d.appendChild(el('div', 'color:#94a3b8;font-size:12px', clean(`${x.company} \u2022 ${(x.row || '').replace(x.title, '')}`).slice(0, 150)));
    lab.appendChild(c); lab.appendChild(d); row.appendChild(lab);
    const a = el('a', 'color:#7dd3fc;font-size:12px;padding-top:2px', 'open'); a.href = x.url; a.target = '_blank'; a.rel = 'noopener'; row.appendChild(a); ul.appendChild(row);
  }
  box.appendChild(ul); ul.scrollTop = top;
}

// ---------------- panel ----------------
function ui() {
  let p = document.getElementById(PANEL_ID);
  if (!p) {
    p = document.createElement('div'); p.id = PANEL_ID;
    p.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:2147483646;width:330px;max-height:70vh;overflow:auto;background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:12px;padding:10px 12px;font:13px/1.4 system-ui,sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.35)';
    p.innerHTML = '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px"><b>Wellfound Click Run</b><span id="akf-wf-min" style="cursor:pointer;color:#94a3b8">hide</span></div><div id="akf-wf-status" style="white-space:pre-wrap;margin:6px 0"></div><div id="akf-wf-review"></div><div id="akf-wf-btns" style="display:flex;flex-wrap:wrap;gap:6px"></div><details id="akf-wf-set" style="margin-top:8px"><summary style="cursor:pointer;color:#94a3b8">Settings</summary><div id="akf-wf-setbody" style="margin-top:6px"></div></details>';
    document.documentElement.appendChild(p);
    p.querySelector('#akf-wf-min').onclick = () => { const b = p.querySelector('#akf-wf-btns'), s = p.querySelector('#akf-wf-status'), d = p.querySelector('#akf-wf-set'), v = p.querySelector('#akf-wf-review'); const hide = b.style.display !== 'none'; for (const x of [b, s, d, v]) x.style.display = hide ? 'none' : ''; p.querySelector('#akf-wf-min').textContent = hide ? 'show' : 'hide'; };
    settingsUi(p);
  }
  const run = getRun(), list = !jobIdOf(location.pathname);
  if (run && !run.running && (run.pending || []).some(x => x.on === undefined)) { tickTop(run); saveRun(run); }   // collected with an older version
  const btns = [];
  if (run && run.running && !run.paused) {
    btns.push(['Pause', () => { const r = getRun(); r.paused = 'Paused. Press Resume to continue.'; saveRun(r); ui(); }]);
    btns.push(['Stop', () => { const r = getRun(); r.running = false; r.paused = ''; r.msg = 'Stopped.'; saveRun(r); ui(); }]);
  } else if (run && run.running && run.paused) {
    status(run.paused + '\n' + countLine(run));
    btns.push(['Resume', () => { const r = getRun(); r.paused = ''; saveRun(r); step(); }, true]);
    btns.push(['Stop', () => { const r = getRun(); r.running = false; r.paused = ''; r.msg = 'Stopped.'; saveRun(r); ui(); }]);
  } else {
    const q = (run && !run.running && run.queue) ? run.queue.slice(run.i || 0) : [], ok = listOk();
    btns.push([ok ? 'Load a newer list' : 'Load my list', loadList, !ok]);
    if (list && ok) btns.push(['Collect this page', collectUi, true]);
    if (!ok) { /* no list of the last days: nothing to start */ }
    else if (run && run.pending && run.pending.length) btns.push([startLabel(ticked(run)), startRun, true]);
    else if (q.length && run && !run.finished) btns.push([`Start (${q.length})`, startRun, true]);
    if (!ok) status(listNote());
    else if (!list && !(run && run.running)) status(run && run.msg ? run.msg + ' ' + countLine(run) : 'Open a Wellfound job list (jobs home or a search), then press "Collect this page".');
    else if (list && !(run && (run.pending || []).length)) status(run && run.msg ? run.msg + ' ' + countLine(run) : listNote() + ' Set your Wellfound search (CTO, VP, Head of, Director, Architect, Staff, Principal, Senior or Product; Remote US, SF Bay Area or New York), then press "Collect this page". You can collect several searches before Start.');
  }
  if (run && Object.keys(run.results || {}).length) {
    btns.push(['Copy summary', () => { try { navigator.clipboard.writeText(summaryText(getRun())); status('Summary copied: paste it to Claude.'); } catch (e) { status('Copy failed: use Download log.'); } }]);
    btns.push(['Download log', () => { const r = getRun(); const blob = new Blob([JSON.stringify(r, null, 1)], { type: 'application/json' }); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `wellfound_run_${(r.created || '').replace(/[:.]/g, '-')}.json`; document.body.appendChild(a); a.click(); a.remove(); }]);
  }
  reviewUi(p, run);
  const box = p.querySelector('#akf-wf-btns'); box.innerHTML = '';
  for (const [label, fn, primary] of btns) {
    const x = document.createElement('button'); x.textContent = label;
    x.style.cssText = `padding:6px 10px;border-radius:8px;border:0;cursor:pointer;font-weight:600;${primary ? 'background:#22c55e;color:#052e16' : 'background:#334155;color:#e2e8f0'}`;
    if (fn === startRun) x.id = 'akf-wf-start';
    x.onclick = fn; box.appendChild(x);
  }
  return p;
}
function status(t) { const p = ui.p || document.getElementById(PANEL_ID); if (p) p.querySelector('#akf-wf-status').textContent = t; }
function settingsUi(p) {
  const c = cfg(), b = p.querySelector('#akf-wf-setbody');
  b.innerHTML = `<label>Seconds between applications <input id="akf-wf-p0" type="number" min="10" value="${c.pace[0]}" style="width:52px"> to <input id="akf-wf-p1" type="number" min="10" value="${c.pace[1]}" style="width:52px"></label><br>
<label>Roles ticked for you per run <input id="akf-wf-max" type="number" min="1" value="${c.max}" style="width:60px"></label><br>
<label><input id="akf-wf-lead" type="checkbox" ${c.lead ? 'checked' : ''}> Leadership titles only (CTO / Chief Architect / Head / VP / Director)</label><br>
<label><input id="akf-wf-repost" type="checkbox" ${c.repost ? 'checked' : ''}> Also jobs that were only re-posted in the last 7 days</label><br>
<label><input id="akf-wf-dry" type="checkbox" ${c.dry ? 'checked' : ''}> Test mode: fill but never send</label><br>
<button id="akf-wf-save" style="margin-top:6px;padding:4px 10px;border-radius:8px;border:0;background:#334155;color:#e2e8f0;cursor:pointer">Save settings</button>
<button id="akf-wf-clear" style="margin-top:6px;padding:4px 10px;border-radius:8px;border:0;background:#7f1d1d;color:#fee2e2;cursor:pointer">Clear queue and log</button>`;
  b.querySelector('#akf-wf-save').onclick = () => {
    const n = id => parseInt(b.querySelector(id).value, 10);
    const p0 = Math.max(10, n('#akf-wf-p0') || 25), p1 = Math.max(p0, n('#akf-wf-p1') || 55);
    S.set(CFG, { pace: [p0, p1], max: Math.max(1, n('#akf-wf-max') || DEF.max), lead: b.querySelector('#akf-wf-lead').checked, repost: b.querySelector('#akf-wf-repost').checked, dry: b.querySelector('#akf-wf-dry').checked });
    status('Settings saved.');
  };
  b.querySelector('#akf-wf-clear').onclick = () => { if (confirm('Clear the Wellfound queue and run log in this browser?')) { S.set(RUN, null); ui(); status('Cleared.'); } };
}
async function collectUi() {
  if (!listOk()) { ui(); status(listNote()); return; }
  status('Collecting: scrolling the list ...');
  const found = await collectPage((n, r) => status(`Collecting: ${n} jobs found (scroll ${r}) ...`));
  const done = S.get(DONE, {}) || {};
  let run = getRun();
  if (run && run.finished) { const h = S.get('wf_hist', []) || []; h.push({ created: run.created, finished: run.finished, results: run.results }); S.set('wf_hist', h.slice(-10)); }
  if (!run || run.running || run.finished) run = { created: new Date().toISOString(), queue: [], i: 0, results: {}, pending: (run && run.finished && run.pending) || [] };   // what was not ticked last time stays
  const have = new Set(run.queue.concat(run.pending || []).map(x => x.id));
  const why = {}, keep = [], pend = run.pending || [];
  for (const x of found) {
    if (have.has(x.id)) continue;
    if (done[x.id]) { why['already handled in an earlier run'] = (why['already handled in an earlier run'] || 0) + 1; continue; }
    const w = titleWhy(x.title, x.row) || (rowOld(x.row) ? `older than ${D.days || 7} days or re-posted` : '') || gate(x.company, x.title, x.slug)
      || (pend.concat(keep).filter(y => keysOf(y.company, y.slug).some(k => keysOf(x.company, x.slug).includes(k))).some(y => sameRole(y.title, x.title) || (!D.private && level(x.title) !== 'other' && level(y.title) === level(x.title))) ? 'the same role at this company is already queued' : '')
      || ((() => { const ks = keysOf(x.company, x.slug); const n = pend.concat(keep).filter(y => keysOf(y.company, y.slug).some(k => ks.includes(k))).length; const prior = Math.max(0, ...ks.map(k => D.count[k] || 0)) + [...new Set(ks.flatMap(localRoles))].length; return !ks.some(k => D.nolimit.includes(k)) && prior + n >= D.cap ? `company limit (${D.cap} roles, counting this queue)` : ''; })());
    if (w) { why[w] = (why[w] || 0) + 1; continue; }
    keep.push(x);
  }
  run.pending = pend.concat(keep).map((x, i) => [rank(x.title), i, x]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(x => x[2]);
  tickTop(run); saveRun(run);
  if (!found.length) { ui(); status('No job links found on this page. Scroll down once and press "Collect this page" again, or open one of Wellfound\'s role searches. If it stays empty, send Claude a screenshot of the page.'); return; }
  const top = Object.entries(why).sort((a, b) => b[1] - a[1]).slice(0, 6).map(([k, v]) => `${v} ${k}`).join('; ');
  ui();
  status(`Found ${found.length} jobs on this page; ${keep.length} pass your rules (list: ${run.pending.length}, ticked: ${ticked(run)}).${top ? '\nLeft out: ' + top : ''}\nYou can collect another search before you start.`);
}
function startRun() {
  const c = cfg(); let run = getRun();
  if (!run) return;
  if (!listOk()) { ui(); status(listNote()); return; }
  if (run.pending && run.pending.length) {
    const go = run.pending.filter(x => x.on), off = run.pending.filter(x => !x.on && x.hand), left = run.finished ? [] : run.queue.slice(run.i || 0);
    if (!go.length && !left.length) { status('Nothing is ticked. Tick the roles you want, then press Start.'); return; }
    const done = S.get(DONE, {}) || {}; for (const x of off) done[x.id] = 'unticked'; S.set(DONE, done);   // unticked by hand: not offered again
    run.queue = left.concat(go); run.pending = run.pending.filter(x => !x.on && !x.hand); run.i = 0; run.finished = ''; run.msg = '';
  }
  run.running = true; run.paused = ''; run.pace = c.pace; run.max = 0; run.dry = c.dry; run.sent = 0; run.errors = 0;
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
