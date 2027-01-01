/* Any-ATS application filler (generic part of the Ashby filler userscript). build.py puts it before core.js; core.js calls
 * AKF_GENERIC(helpers) on every page that is not Ashby or Lever (SmartRecruiters, iCIMS, Workable, BambooHR, Rippling, Gem,
 * SuccessFactors, Pinpoint, ADP, Teamtailor, Zoho Recruit, Dover, UKG, Paycor, JazzHR, ClearCompany, Comeet, Oracle Cloud,
 * Jobvite, Greenhouse, Workday - the @match lines of the userscript header).
 * - FILL ONLY. It never clicks Submit / Apply / Next / Send (nor any submit button or link), presses Enter only inside Workday's
 *   search prompts, never signs in, and never touches a CAPTCHA (reCAPTCHA / hCaptcha / Turnstile / DataDome) or a field the page asks to leave blank.
 * - Answers come from the same tables as the Ashby / Lever filler (AKF_RULES TEXT_RULES / CHOICE_RULES, exported from
 *   tools/apply.py) and from the applicant's details kept in this browser (Setup: email, phone, street, ZIP, resume). Nothing
 *   personal is in the repository. A question the rules do not answer is left empty for the applicant; so is anything already
 *   filled, and a certification that no AI was used / that the applicant personally completed the form is never ticked.
 * - It fills what is on the page, then watches the page (multi-step forms, questions that appear late) and fills new fields as
 *   they appear. The small panel says how many fields it filled and has "Fill again". */
function AKF_GENERIC(L) {
'use strict';
const R = L.R, S = L.S, clean = L.clean, sleep = L.sleep, bestIndex = L.bestIndex, JOB = L.JOB;
const PANEL_ID = 'akf-gpanel';
let IN_FRAME = false; try { IN_FRAME = window.top !== window.self; } catch (e) { IN_FRAME = true; }
const HOST = location.hostname.toLowerCase();
const dbg = (...a) => { try { if (Array.isArray(window.__AKF_DEBUG)) window.__AKF_DEBUG.push([Date.now() % 100000].concat(a.map(x => typeof x === 'string' ? x.slice(0, 80) : x))); } catch (e) {} };   // tests only

// ---------------- where it may act (only career / application pages of these domains) ----------------
function pageOk() {
  const h = HOST, path = location.pathname.toLowerCase(), all = (location.pathname + location.search + location.hash).toLowerCase();
  if (/(^|\.)wellfound\.com$/.test(h)) return !!window.__AKF_WF_ALLOW;   // Wellfound: only inside the apply form, when wellfound.js asks
  if (/(^|\.)builtin\.com$/.test(h)) return false;   // Built In: only the Click Run controller (builtin.js) runs there
  if (/(^|\.)oraclecloud\.com$/.test(h)) return /candidateexperience|\/hcmui\/candidate|recruit/.test(all);
  if (/(^|\.)adp\.com$/.test(h)) return /recruit|career|mascsr|\/jobs?\b|apply/.test(all);
  if (/(^|\.)bamboohr\.com$/.test(h)) return /^\/(careers|jobs|hiring)\b/.test(path);
  if (/(^|\.)ultipro\.com$/.test(h)) return /^recruiting/.test(h) || /jobboard|opportunit|candidate|recruit/.test(all);
  if (/(^|\.)(successfactors|sapsf)\.\w+$/.test(h)) return /career|candidate|apply|jobreq|recruit/.test(all);
  if (/(^|\.)icims\.com$/.test(h)) return /^\/jobs\b/.test(path);
  if (/^app\.(teamtailor|pinpointhq)\.com$/.test(h)) return false;   // the recruiters' own app, not a careers site
  if (/(^|\.)clearcompany\.com$/.test(h)) return /career|job|apply|candidate|opening/.test(all);
  if (/(^|\.)dover\.com$/.test(h)) return /^\/(apply|jobs|careers)\b/.test(path);
  if (/(^|\.)myworkday(jobs|site)\.com$/.test(h)) return /\/apply(\/|$)|\/login\b/.test(path);   // Workday: the application itself, not the job list
  if (/^app\.jobvite\.com$/.test(h)) return /^\/companyjobs\//.test(path);   // the legacy apply pages, not the recruiters' app
  return true;
}

// ---------------- DOM helpers (open shadow roots included) ----------------
const txt = el => clean((el && (el.innerText || el.textContent)) || '');
function roots() {
  const wf = /(^|\.)wellfound\.com$/.test(HOST) && window.__AKF_WF_ROOT && window.__AKF_WF_ROOT.isConnected ? window.__AKF_WF_ROOT : null;   // Wellfound: the apply modal only
  const base = wf || document, out = [base];
  const walk = r => { for (const el of r.querySelectorAll('*')) if (el.shadowRoot) { out.push(el.shadowRoot); walk(el.shadowRoot); } };
  try { walk(base); } catch (e) {}
  return out;
}
function qsa(sel, rs) { const out = []; for (const r of rs || roots()) { try { for (const el of r.querySelectorAll(sel)) out.push(el); } catch (e) {} } return out; }
function byId(el, id) {
  if (!id) return null;
  try { const r = el.getRootNode ? el.getRootNode() : document; return (r && r.getElementById && r.getElementById(id)) || document.getElementById(id); } catch (e) { return null; }
}
// Web components (SmartRecruiters spl-*, ADP sdf-*): a control sits alone in the shadow root of its component; its question is an attribute of the component, a second component beside it or text outside.
// Until 2026-12-31 only the control's own shadow root was searched: such questions stayed open and were not even listed as open.
const CTL = 'input:not([type="hidden"]), select, textarea', TICK = /^(radio|checkbox)$/;
function hostOf(el) { try { const r = el && el.getRootNode && el.getRootNode(); return r && r !== document && r.host ? r.host : null; } catch (e) { return null; } }
function within(p) {   // every control under an element: its own shadow root and those of the components below it included
  const out = [], walk = (r, n) => { for (const e of r.querySelectorAll('*')) { if (e.matches(CTL)) out.push(e); if (e.shadowRoot && n < 5) walk(e.shadowRoot, n + 1); } };
  try { if (p && p.shadowRoot) walk(p.shadowRoot, 0); if (p) walk(p, 0); } catch (e) {}
  return out;
}
function inside(h) { return h && h.shadowRoot ? within(h) : []; }
const seen_ = x => shown(x) || TICK.test(x.type || '');   // styled radios and boxes are often invisible themselves
function deepText(h) {   // the words a component without controls shows
  const out = [], walk = (r, n) => { for (const k of r.children) if (!/^(style|script|link|template|svg|button)$/i.test(k.tagName)) out.push(strip(k)); for (const e of r.querySelectorAll('*')) if (e.shadowRoot && n < 3) walk(e.shadowRoot, n + 1); };
  try { walk(h.shadowRoot, 0); } catch (e) {}
  return clean(out.join(' '));
}
function hostLabel(el, mine) {   // what the component calls the control (or the group of radios) it holds; '' when it holds other questions too
  const own = mine || [el], tick = TICK.test(el.type || ''), textual = x => !TICK.test(x.type || '') && x.type !== 'file' && x.tagName !== 'SELECT' && x.getAttribute('role') !== 'combobox';
  for (let h = hostOf(el), i = 0; h && i < 4; h = hostOf(h), i++) {
    if (inside(h).some(x => !own.includes(x) && seen_(x) && (tick || !textual(el) || textual(x)))) return '';   // (a phone field may hold a country menu as well)
    let t = ariaText(h, 'aria-labelledby');
    if (!t && h.id) { try { const l = h.getRootNode().querySelector('label[for="' + CSS.escape(h.id) + '"]'); if (l) t = strip(l); } catch (e) {} }
    if (!t) { const l = h.closest('label'); if (l) t = strip(l); }
    for (const a of ['label', 'aria-label', 'data-label', 'label-text', 'heading']) if (!t) t = clean(h.getAttribute(a) || '');
    if (!t && tick && own.length === 1) { t = strip(h); if (t.length > 300) t = ''; }   // <radio-button>Yes</radio-button>
    if (t && !WEAK.test(t)) return t;
  }
  return '';
}
function outerText(el, mine) {   // nothing named inside: the text before the component, outwards; only for the first control a component holds
  const own = mine || [el];
  for (let h = hostOf(el), i = 0; h && i < 4; h = hostOf(h), i++) {
    const f = inside(h).find(seen_); if (f && !own.includes(f)) return '';
    const t = prevText(h); if (t) return t;
  }
  return '';
}
function soloHost(el) { let s = null; for (let h = hostOf(el), i = 0; h && i < 5; h = hostOf(h), i++) { if (inside(h).length !== 1) break; s = h; } return s; }   // the outermost component that holds just this control
function radioBox(h) {   // radios that sit one by one in components: the element around all of them
  const g = h.closest('fieldset, [role="radiogroup"], [role="group"]'); if (g && within(g).filter(x => x.type === 'radio').length > 1) return g;
  for (let p = h.parentElement, i = 0; p && i < 4; p = p.parentElement, i++) { const w = within(p); if (w.length > 1) return w.every(x => x.type === 'radio') ? p : null; }
  return null;
}
function shown(el) {
  if (!el || el.nodeType !== 1 || !el.isConnected) return false;
  if (!(el.offsetParent || el.getClientRects().length)) return false;
  const cs = getComputedStyle(el);
  return cs.visibility !== 'hidden' && cs.display !== 'none';
}
function realBox(el) {   // a field a person can see: not a 1-px or off-screen bot trap
  const r = el.getBoundingClientRect();
  if (r.width < 6 || r.height < 6) return false;
  if (r.right < 0 || r.left > (window.innerWidth || 4000) + 40 || r.bottom + (window.scrollY || 0) < 0) return false;
  for (let p = el, i = 0; p && p.nodeType === 1 && i < 8; p = p.parentElement, i++) { if (getComputedStyle(p).opacity === '0') return false; }
  return true;
}
function deepActive() { let a = document.activeElement; try { while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement; } catch (e) {} return a; }
const CAPTCHA_SEL = '.g-recaptcha, .grecaptcha-badge, .h-captcha, .cf-turnstile, .frc-captcha, [data-sitekey], [data-hcaptcha-widget-id], [class*="captcha" i], [id*="captcha" i], [class*="turnstile" i], [id*="turnstile" i], [class*="datadome" i]';
const CHROME_SEL = 'header, nav, footer, [role="search"], [role="navigation"], [role="banner"], [role="contentinfo"], #onetrust-consent-sdk, #onetrust-banner-sdk, #CybotCookiebotDialog, [id*="cookie-banner" i], [class*="cookie-banner" i], [class*="cookieconsent" i], [id*="cookieconsent" i]';
function offLimits(el) {
  try {
    if (el.closest('#' + PANEL_ID + ', #akf-panel, #akf-banner')) return true;
    if (el.closest(CAPTCHA_SEL)) return true;                    // CAPTCHA widgets are never touched
    if (el.closest(CHROME_SEL)) return true;                     // site search, menus, cookie banners
    if (el.closest('[aria-hidden="true"], [inert]')) return true;
    if (el.closest('[data-automation-id="beecatcher"]')) return true;   // Workday's bot trap ("for robots only")
  } catch (e) {}
  const s = ((el.id || '') + ' ' + (el.getAttribute('name') || '') + ' ' + (typeof el.className === 'string' ? el.className : '') + ' ' + (el.getAttribute('autocomplete') || '')).toLowerCase();
  if (/captcha|turnstile|honeypot|hpcsaf|requiredinput|iti__search|g-recaptcha|select2-search|chosen-search|bs-searchbox|choices__input--cloned|[_-]hp\b|\bhp[_-]/.test(s)) return true;
  const h = hostOf(el); return !!h && offLimits(h);   // the same for the component around it (a site search inside the page's header)
}
// never click these: anything that sends, submits, moves to the next step, signs in or leaves the page
const STOP_TEXT = /\b(submit|apply|send|next|continue|proceed|save|finish|complete|review|confirm( and)? submit|sign ?in|log ?in|sign ?up|register|create (an )?account|delete|remove|withdraw|upload|attach|import|autofill|back)\b/i;
function canClick(el) {
  if (!el || offLimits(el)) return false;
  const b = el.closest('button, a[href], input[type="submit"], input[type="image"], input[type="reset"], input[type="button"], [role="button"], [role="link"]');
  if (!b) return true;
  if (b.tagName === 'INPUT') return false;
  let t = clean(b.innerText || b.getAttribute('aria-label') || b.getAttribute('title') || '');
  { const h = hostOf(b); if (h && h.shadowRoot.querySelectorAll('button, [role="button"]').length === 1) { const w = clean((h.innerText || '') + ' ' + (h.getAttribute('label') || '') + ' ' + (h.getAttribute('aria-label') || '')); if (w.length <= 60) t = clean(t + ' ' + w); if (/^submit$/i.test(h.getAttribute('type') || '')) return false; } }   // a button component: its words are on the component
  if (STOP_TEXT.test(t) && !b.matches('[aria-haspopup], [role="option"], [role="combobox"]')) return false;
  if (b.tagName === 'BUTTON') return !((b.type || 'submit') === 'submit' && b.form) && b.type !== 'reset';
  if (b.tagName === 'A') return /^\s*(#|javascript:)/i.test(b.getAttribute('href') || '');
  return true;
}
function realClick(el) {   // a mouse click as a person makes it: some widgets ignore el.click() (detail 0 = a keyboard click)
  const r = el.getBoundingClientRect();
  const base = { bubbles: true, cancelable: true, composed: true, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, button: 0 };
  const PE = typeof PointerEvent === 'function' ? PointerEvent : MouseEvent;
  const ev = (C, t, extra) => { try { el.dispatchEvent(new C(t, Object.assign({}, base, extra))); } catch (e) {} };
  L.hover(el);
  ev(PE, 'pointerdown', { pointerType: 'mouse', isPrimary: true, buttons: 1, detail: 1 });
  ev(MouseEvent, 'mousedown', { buttons: 1, detail: 1 });
  try { if (el.matches('button, input, select, textarea, [tabindex]')) focusIt(el); } catch (e) {}
  ev(PE, 'pointerup', { pointerType: 'mouse', isPrimary: true, buttons: 0, detail: 1 });
  ev(MouseEvent, 'mouseup', { buttons: 0, detail: 1 });
  ev(PE, 'click', { pointerType: 'mouse', isPrimary: true, detail: 1 });
}
const KEYCODE = { Enter: 13, Escape: 27, ArrowDown: 40, ArrowUp: 38, Tab: 9 };
function key(el, k) { for (const t of ['keydown', 'keyup']) { try { el.dispatchEvent(new KeyboardEvent(t, { key: k, code: k, keyCode: KEYCODE[k] || 0, which: KEYCODE[k] || 0, bubbles: true, cancelable: true, composed: true })); } catch (e) {} } }
let lastFocused = null;   // the last element the filler itself focused (blurred again at the end of a run)
function focusIt(el) { try { el.focus({ preventScroll: true }); lastFocused = el; } catch (e) {} }
const MARK = /__[A-Z]{3,}__/;   // a rule's internal token is never typed into a form, whatever the rules return
function setText(el, v, keepFocus) {   // the native setter + input / change (+ blur): React, Angular and Vue all take it
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const d = Object.getOwnPropertyDescriptor(proto, 'value');
  if (MARK.test(String(v))) return;
  focusIt(el);
  if (d && d.set) d.set.call(el, v); else el.value = v;
  el.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
  if (keepFocus) return;
  el.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
  L.leave(el, false);
}
function setSelect(sel, i) {
  focusIt(sel);
  sel.selectedIndex = i;
  sel.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
  sel.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
  L.leave(sel, false);
}

// ---------------- question text ----------------
const WEAK = /^(attach|attach file|upload|upload (a )?file|browse|choose( a)? files?|select( a)? files?|drop (your )?files?.*|or drag.*|drag (and|&) drop.*|select\W*|select\.\.\.|choose\W*|choose one\W*|choose an option|please select\W*|please choose\W*|select an option|select one|-+\s*select\s*-+|-+|–select–|type here\W*|start typing.*|search\W*|enter manually|optional|required|answer|your answer|enter (your )?answer( here)?|enter your text here|type your (answer|response) here|no file (selected|chosen)|file-input|none)$/i;
function strip(el) {   // an element's own words, without form controls and option lists inside it
  if (!el) return '';
  const c = el.cloneNode(true);
  try { c.querySelectorAll('select, option, input, textarea, button, svg, style, script, [role="listbox"], [role="option"], [role="alert"], [class*="error" i]').forEach(x => x.remove()); } catch (e) {}
  return clean(c.textContent || '');
}
function tidy(t) {
  return clean(String(t || '').replace(/\(\s*(required|optional)\s*\)/ig, ' ').replace(/\s*(required|optional)\s*$/i, '').replace(/[\u2009\u200b]/g, ' ').replace(/\s*[:]\s*$/, '')).slice(0, 500);
}
function ariaText(el, attr) {
  const ids = (el.getAttribute(attr) || '').split(/\s+/).filter(Boolean);
  return clean(ids.map(id => byId(el, id)).filter(x => x && x !== el).map(strip).join(' '));
}
function labelOf(el) {   // the control's own label: aria-labelledby, <label>, aria-label
  const a = ariaText(el, 'aria-labelledby'); if (a) return a;
  let ls = [];
  try { ls = el.labels ? [...el.labels] : []; } catch (e) {}
  if (!ls.length && el.id) { try { ls = [...el.getRootNode().querySelectorAll('label[for="' + CSS.escape(el.id) + '"]')]; } catch (e) {} }
  if (!ls.length && el.closest) { const c = el.closest('label'); if (c) ls = [c]; }
  const t = clean(ls.map(strip).filter(Boolean).join(' '));
  if (t) return t;
  if (!/^(radio|checkbox)$/.test(el.type || el.getAttribute('role') || '')) {   // Zoho Recruit names a field on its own wrapper (a label without "for" stands beside it): "First Name" next to the salutation menu and "Mobile" next to the country code had stayed blank
    const z = el.closest && el.closest('[cx-prop-label]'), zl = z && clean(z.getAttribute('cx-prop-label') || ''); if (zl) return zl;
  }
  const al = clean(el.getAttribute('aria-label') || '');
  return al && !WEAK.test(al) ? al : (hostOf(el) && hostLabel(el)) || al;
}
function sectionBox(g, mine) {   // a fieldset / group that holds other questions too: its legend is a heading of the form, not this control's question (2026-12-29, Pinpoint: "3.Questions" over every yes / no question, "1.Personal Details ... Apply with LinkedIn" over the address boxes, which got the LinkedIn address)
  const m0 = mine[0], other = [...g.querySelectorAll('input:not([type="hidden"]), select, textarea')].filter(x => !mine.includes(x) && shown(x));
  if (m0.type === 'radio' && other.some(x => x.type === 'radio' && x.name !== m0.name)) return true;
  return other.filter(x => !/^(radio|checkbox)$/.test(x.type || '')).length > 3;
}
function forLabel(m) {   // a label tied to the whole group of radios / boxes: its "for" is the part their ids share (Rails forms: ..._answer for ..._answer_true / ..._answer_false) or their name
  if (m.length < 2) return '';
  const ids = m.map(x => x.id || ''), cand = [], root = m[0].getRootNode();
  if (ids.every(Boolean)) {
    let c = ids[0];
    for (const x of ids) { let i = 0; while (i < c.length && c[i] === x[i]) i++; c = c.slice(0, i); }
    c = c.replace(/[_\-:.]+$/, ''); if (c.length > 3 && !ids.includes(c)) cand.push(c);
  }
  const nm = m[0].getAttribute('name') || ''; if (nm && !ids.includes(nm)) cand.push(nm);
  for (const c of cand) {
    let l = null; try { l = root.querySelector('label[for="' + CSS.escape(c) + '"]'); } catch (e) {}
    const t = l && !m.some(x => l.contains(x)) ? strip(l) : '';
    if (t.length > 3 && !WEAK.test(t)) return t;
  }
  return '';
}
function groupLabel(el, mine) {   // the question a group of controls answers: fieldset legend, role=group / radiogroup label
  const g = el.closest && el.closest('fieldset, [role="radiogroup"], [role="group"]');
  if (!g || sectionBox(g, mine || [el])) return '';
  const lg = g.tagName === 'FIELDSET' ? g.querySelector('legend') : null;
  if (lg && strip(lg)) return strip(lg);
  return ariaText(g, 'aria-labelledby') || clean(g.getAttribute('aria-label') || '');
}
function prevText(el, stopAtControl = true) {   // the nearest text before the control (no own label)
  const host = el.getRootNode && el.getRootNode() !== document ? el.getRootNode() : document.body;
  if (!host) return '';
  let w; try { w = document.createTreeWalker(host, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT); w.currentNode = el; } catch (e) { return ''; }
  let n, steps = 0;
  while ((n = w.previousNode()) && steps++ < 300) {
    if (n.nodeType === 1) {
      if (n === el || n.contains(el)) continue;
      if (stopAtControl && n.matches(CTL) && shown(n)) return '';
      if (n.shadowRoot) { const w = inside(n); if (w.some(seen_)) { if (stopAtControl) return ''; } else { const d = deepText(n); if (d && d.length <= 400 && !WEAK.test(d)) return d; } }
      continue;
    }
    const s = clean(n.nodeValue); if (!s) continue;
    const pe = n.parentElement;
    if (!pe || pe.closest('option, select, script, style, button, [role="listbox"], [role="option"], [role="alert"], [class*="error" i]')) continue;
    const ol = pe.closest('label');
    if (stopAtControl && ol && !ol.contains(el) && ol.querySelector('input:not([type="hidden"]), select, textarea')) return '';   // another control's own label
    if (/^(this field is required|required|optional|\*|error.*)$|^(type|reference|network)?error\b|failed to (fetch|load|upload)|upload failed|something went wrong|try again/i.test(s) || WEAK.test(s)) continue;
    const blk = pe.querySelector('input, select, textarea') ? null : pe.closest('label, legend, h1, h2, h3, h4, h5, h6, p, li, dt, th, td, span, div');
    const t = blk && !blk.querySelector('input, select, textarea') ? strip(blk) : s;
    return t.length <= 400 ? t : s;
  }
  return '';
}
function humanize(s) { return clean(String(s || '').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[\[\]._\-]+/g, ' ').replace(/\d{3,}/g, ' ')); }
function questionOf(el) {
  const s = ST.get(el);
  if (s && s.q != null) return s.q;
  const q = questionOf_(el);
  st(el).q = q;
  return q;
}
function questionOf_(el) {
  if (el.type === 'file') { const j = jvFile(el); if (j) return j; }
  let q = labelOf(el);
  if (!q || WEAK.test(q)) q = groupLabel(el) || q;
  if (!q || WEAK.test(q)) { const t = prevText(el); if (t && !WEAK.test(t)) q = t; }
  const ph = clean(el.getAttribute('placeholder') || '');
  if ((!q || WEAK.test(q)) && hostOf(el) && !(ph && labelKey(ph))) { const t = outerText(el); if (t && !WEAK.test(t)) q = t; }
  if (!q || WEAK.test(q)) { if (ph && !WEAK.test(ph)) q = ph; }
  if (!q || WEAK.test(q)) q = clean(el.getAttribute('title') || '') || humanize(el.getAttribute('name') || el.id || '');
  return tidy(WEAK.test(q) ? '' : q);
}
function requiredOf(el, extra) {
  if (el.required || el.getAttribute('aria-required') === 'true') return true;
  if (hostOf(el)) {   // on the component, or an asterisk in the words that stand for its label
    for (let h = hostOf(el), i = 0; h && i < 4; h = hostOf(h), i++) {
      if (inside(h).filter(shown).length > 1 && !TICK.test(el.type || '')) break;
      if ((h.hasAttribute('required') && h.getAttribute('required') !== 'false') || h.getAttribute('aria-required') === 'true') return true;
    }
    if (/[*✱]/.test(hostLabel(el) || outerText(el))) return true;
  }
  const zo = el.closest && el.closest('[cx-prop-label]');   // Zoho Recruit: the asterisk stands on the row, far above the control
  if (zo) { const row = zo.closest('.crc-form-row'); return !!(row && /[*✱]/.test(row.textContent || '')) && !/^salutation\b/i.test(zo.getAttribute('cx-prop-label') || ''); }
  const g = el.closest && el.closest('[aria-required="true"], fieldset[required]'); if (g) return true;
  let t = '';
  try { t = (el.labels && el.labels[0] ? el.labels[0].textContent : '') || (byId(el, (el.getAttribute('aria-labelledby') || '').split(/\s+/)[0]) || {}).textContent || ''; } catch (e) {}
  if (/[*✱]|\brequired\b/i.test(t + ' ' + (extra || ''))) return true;
  for (let p = el.parentElement, i = 0; p && i < 4; p = p.parentElement, i++) {   // an asterisk in the field's own block (labels not tied to the control)
    const ctl = [...p.querySelectorAll('input:not([type="hidden"]), select, textarea')];
    if (ctl.length > 1 && (!/^(radio|checkbox)$/.test(el.type || '') || ctl.some(c => c.name !== el.name || !el.name))) break;
    if (p.querySelectorAll('fieldset, [role="radiogroup"], [role="group"]').length > 1) break;
    if (/[*✱]/.test(strip(p).slice(0, 400) + (p.textContent || '').slice(0, 400))) return true;
  }
  return false;
}

// ---------------- the applicant's profile (Setup in this browser + the exported profile; nothing personal in the repo) ----------------
const PROF = R.PROFILE || {};
const NAME = clean(PROF.name || '');
function profileValue(k) {
  const m = L.me() || {};
  switch (k) {
    case 'first': return NAME.split(' ')[0] || '';
    case 'last': return NAME.split(' ').slice(1).join(' ');
    case 'name': return NAME;
    case 'email': case 'phone': case 'street': case 'zip': return m[k] || '';
    case 'linkedin': return PROF.linkedin || '';
    case 'github': return PROF.github || '';
    case 'website': return PROF.website || PROF.github || '';
    case 'city': return PROF.city || '';
    case 'state': return PROF.state || '';
    case 'county': return PROF.county || (PROF.city === 'Santa Clara' ? 'Santa Clara' : '');
    case 'country': return PROF.country || 'United States';
    case 'location': return PROF.location || '';
    case 'company': return PROF.org || '';
    case 'title': return pickText('your current title') || '';
  }
  return '';
}
function profilePrefs(k) {   // the same facts as menu answers
  if (k === 'country') return [PROF.country || 'United States', 'United States of America', 'USA', 'US', 'U.S.', 'United States (US)'];
  if (k === 'state') return [PROF.state || 'California', 'California', 'CA', 'California (CA)', 'CA - California', 'US-CA'];
  if (k === 'city') return [PROF.city || 'Santa Clara', 'Santa Clara'];
  if (k === 'county') return [profileValue('county'), profileValue('county') + ' County'].filter(x => x && x !== ' County');
  if (k === 'phonecc') return ['United States (+1)', 'United States +1', 'United States', 'US (+1)', 'USA (+1)', '+1 (United States)', '+1 United States', 'US +1', '+1'];
  return null;
}
const NOT_SELF = /referr|reference|emergency|supervisor|manager.?s|recruiter|spouse|parent|guardian|relative|school|university|college|institution|previous|former|prior|employer.?s|company.?s|other names|maiden|alias|middle|nick ?name|pronunc|preferred name/i;
const KEY_LABEL = [
  ['email', /^(your |primary |personal |candidate )?e-?mail( address| id)?( \(.{0,40}\))?$|^(confirm|re-?enter|re-?type|verify) (your )?e-?mail( address)?$/],
  ['phone', /^(your |primary |personal |mobile |cell |home |candidate )?(phone|mobile|cell(ular)?|telephone|cell phone|mobile phone)( phone)?( number| no\.?| #)?( \(.{0,40}\))?$|^contact (phone|number)$|^phone number \(.{0,40}\)$/],
  ['first', /^(legal |your )?first( name)?( \(.{0,40}\))?$|^given name$|^forename$|^first \/ given name$/],
  ['last', /^(legal |your )?last( name)?( \(.{0,40}\))?$|^surname$|^family name$|^last \/ family name$/],
  ['name', /^(your |full |legal |candidate )?(full )?name$|^full legal name$|^first (and|&) last name$|^name \(first (and|&) last\)$/],
  ['linkedin', /linked ?in/],
  ['github', /^github( (profile|url|link|username|handle))?( url)?$/],
  ['website', /^(personal )?(website|web site|portfolio|blog)( url| link| address)?$|^website, blog or portfolio$|^portfolio( \/ |, | or )website$/],
  ['street', /^(street( address)?|address( line)? ?1|address line one|home address|mailing address|current address|residential address|address)$/],
  ['city', /^(city|town|city ?\/ ?town|city of residence|current city)$/],
  ['state', /^(state|province|state ?\/ ?province|state or province|region|state ?\/ ?region|state \/ province \/ region)$/],
  ['county', /^county( of residence)?$/],
  ['zip', /^(zip|zip code|zipcode|postal code|post code|postcode|zip ?\/ ?postal code|postal ?\/ ?zip code|zip \/ postal)$/],
  ['country', /^(country|country of residence|country ?\/ ?region|current country|country \/ territory)$/],
  ['phonecc', /^(country( calling)? code|phone country( code)?|dial(ing)? code|country code \(phone\))$/],
];
const AC_KEY = { 'given-name': 'first', 'family-name': 'last', 'name': 'name', 'email': 'email', 'tel': 'phone', 'tel-national': 'phone', 'address-line1': 'street', 'street-address': 'street', 'address-level2': 'city', 'address-level1': 'state', 'postal-code': 'zip', 'country': 'country', 'country-name': 'country' };
const NAME_KEY = [['first', /\b(first ?name|fname|given ?name|firstname)\b/], ['last', /\b(last ?name|lname|surname|family ?name|lastname)\b/], ['email', /\be ?mail( ?address)?\b|\bemailaddress\b/],
  ['phone', /\b(phone|mobile|cell ?phone|telephone|phone ?number)\b/], ['linkedin', /\blinked ?in\b/], ['github', /\bgithub\b/], ['zip', /\b(zip|zip ?code|postal ?code|postcode)\b/], ['city', /\bcity\b/]];
function labelKey(q) {   // a contact / profile field named by its label
  const l = (q || '').toLowerCase().replace(/[\u2009\u200b]/g, ' ').replace(/\s+/g, ' ').trim();
  if (!l || l.length > 70 || NOT_SELF.test(l)) return '';
  for (const [k, re] of KEY_LABEL) if (re.test(l)) return k;
  return '';
}
function attrKey(el, q) {   // ... or by its autocomplete / name / id attributes (labels that say nothing useful)
  if (q && NOT_SELF.test(q)) return '';
  const ac = (el.getAttribute('autocomplete') || '').toLowerCase().trim().split(/\s+/).pop();
  if (AC_KEY[ac]) return AC_KEY[ac];
  const s = humanize((el.getAttribute('name') || '') + ' ' + (el.id || '')).toLowerCase();
  if (/\b(type|ext|extension|country|code|prefix|device|confirm(ation)? code|referr)/.test(s)) return '';
  for (const [k, re] of NAME_KEY) if (re.test(s)) return k;
  return '';
}

// ---------------- rules (the exported tables, same order and matching as core.js / apply.py) ----------------
function pickRule(label, kind) {   // the raw rule value (may hold {{email}} ...), undefined when no rule matches (core.js ruleFor: work authorization first, special hyphens, the employer's own name)
  const v = L.payFit(label, L.ruleFor(label, kind));
  return JOB.why && typeof v === 'string' && v === R.WHY_US ? L.whyText(kind === 'text' ? label : '') : v;
}
function pickText(q) {   // a rule's text answer: string, '' (the rule says leave it empty) or null (no rule / not set up yet)
  const v = pickRule(q, 'text');
  if (v === '__ASK__') return v;   // the applicant's own answer; textAnswer() and the menus leave it open
  if (v === undefined || v === null || typeof v !== 'string') return null;
  if (v === '') return '';
  const m = L.me() || {};
  for (const k of ['email', 'phone', 'street', 'zip']) if (v.indexOf('{{' + k + '}}') >= 0 && !m[k]) return null;   // Setup not done: never half an answer
  const s = L.sub(v);
  return /[a-z0-9]/i.test(s) ? s : null;
}
const RACE_LBL = /\brace\b|\braces\b|racial|\bethn|\bethin/i, CLEAR_LBL = /clearance|polygraph|\bsecret\b|\bts\/sci\b/i, LOC_Q = /location|city|where .{0,20}(based|live|located|reside)|residence/i;
const AUTH_LBL = /authori[sz]|sponsor|\bvisa\b|immigration|work permit|right to work|eligib\w* to work|citizenship|legally (able|eligible|permitted|allowed)/i;
const ASIAN_SUB = /\b(east|southeast|south-east|central|west|western|eastern)\s+asian\b/i, ASIAN_OURS = /\bsouth asian\b|\basian indian\b|\bindian\b(?! or alaska)/i;
function raceBad(t) {   // apply.py race_bad: never another race, 'Two or more', 'Other' or Hispanic / Latino (the applicant is Asian)
  const s = (t || '').replace(/\(\s*not\s+(hispanic|latin[aoxe]?)[^)]*\)|,?\s*\bnot\s+(hispanic|latin[aoxe]?)(\s+or\s+(latin[aoxe]?|hispanic))?\b|\(united states( of america)?\)/gi, '').toLowerCase();
  if (/\basian\b/.test(s)) return ASIAN_SUB.test(s) && !ASIAN_OURS.test(s);
  if (/\bnot\b|^\s*no\b|decline|wish|prefer|choose|rather|n\/a|undisclosed|self.?identify/.test(s)) return false;
  return /american indian|alaska|\bblack\b|african|hawaiian|pacific islander|\bwhite\b|caucasian|two or more|multi.?racial|\bmixed\b|middle eastern|north african|hispanic|latin[aoxe]|\bother\b/.test(s);
}
function clearanceClaim(t) {   // apply.py clearance_claim: an option claiming a clearance the applicant never held
  const s = (t || '').toLowerCase();
  if (/\b(do not|don.?t|never|no longer|not currently)\b.{0,30}\b(have|hold|held|had)\b|^\s*no\b|never had|none\b|\bno (active|current|existing)\b|\beligible\b|\bclearable\b|\bwithout\b/.test(s)) return false;
  return /already (have|hold)|currently (have|hold)|i (have|hold) (a|an|my) |^\s*yes,? ?(confidential|secret|top secret|ts)|^\s*(active|inactive|expired) clearance|\b(active|current) (secret|top secret|ts\/sci|clearance)\b/.test(s);
}
function sponsorClaim(t) {   // apply.py sponsor_claim: an option saying the applicant needs sponsorship / holds a temporary visa
  const s = (t || '').toLowerCase();
  if (/^\s*no\b|\b(do|does|will|would|shall)( not|n.?t)\b.{0,25}\b(need|require)|\bnever\b.{0,25}\b(need|require)|\bnot (need|require)|\bwithout\b|\bno (visa |employer |company |immigration )?sponsorship|\bnot (currently )?(on|hold\w*|hav\w*) (a |an |any )?(temporary|visa|h-?1)|\bnot required\b|\bnot applicable\b|^\s*n\/?a\b/.test(s)) return false;
  if (/\b(need|needs|needing|require|requires|requiring|may need|may require|would need|would require|with)\b.{0,30}\bsponsor|\bsponsorship (is )?(needed|required)\b/.test(s)) return true;
  return /\b(h-?1b?|f-?1|opt|stem opt|cpt|tn|l-?1|e-?3|j-?1|o-?1|h-?4)\b/.test(s) && !/citizen|green card|permanent/.test(s);
}
function mask(texts, q) {   // options the applicant's rules never pick (apply.py mask_hear and friends)
  return L.authMask(texts, q).map(t => {
    if (!t) return t;
    if (L.HEAR_Q.test(q) && L.HEAR_BAD.test(t)) return '';
    if (LOC_Q.test(q) && /santa clara/i.test(t) && !/california|\bca\b|united states|\busa?\b/i.test(t) && !(/^santa clara$/i.test(t) && labelKey(q) === 'city')) return '';   // the bare name is right only in a plain "City" list
    if (RACE_LBL.test(q) && raceBad(t)) return '';
    if (CLEAR_LBL.test(q) && clearanceClaim(t)) return '';
    if (L.authBad ? L.authBad(t, q) : (AUTH_LBL.test(q) && sponsorClaim(t))) return '';   // 2026-12-18: core.js authBad also drops 'Permanent Resident', 'Non-U.S. citizen', 'Visa holder' ... (U.S. citizen)
    if (/\bcountry\b|nationality/i.test(q) && /minor outlying|virgin islands/i.test(t)) return '';
    return t;
  });
}
function officeAsk(q, rep) {   // office days outside the Bay Area / NY hybrid are the applicant's call (core.js OFFICE3_Q): left for them
  if (!L.OFFICE3_Q.test(q) || JOB.okOffice || L.BAY_RX.test(q)) return false;   // a Bay Area office named in the question itself is fine as well (five days a week stay with the applicant: answer rules)
  rep.ask.push('Office days (your call): ' + q.slice(0, 60)); return true;
}
function choicePrefs(el, q, rep) {   // the preference list for a menu / radio / checkbox question, null when no rule answers it
  if (L.BOT_ASK.test(q)) { rep.ask.push(q + ' (the form asks bots not to answer)'); return null; }
  if (officeAsk(q, rep)) return null;
  let p = pickRule(q, 'choice');
  if (p === undefined || p === null) { const k = labelKey(q) || (el ? attrKey(el, q) : ''); p = profilePrefs(k); }
  if (p === undefined || p === null) {   // no menu rule: a short text-rule answer ('LinkedIn', 'California', 'No') is the same answer
    const t = pickText(q);
    if (t && t.length <= 60) p = [t];
    else if (t && /^(yes|no)\b[.,:;]/i.test(t)) p = [t.match(/^(yes|no)/i)[1]];
  }
  if (!p) return null;
  if (!Array.isArray(p)) p = [p];
  if (p[0] === '__ASK__') { rep.ask.push(q); return null; }
  if (p[0] === '__MULTI__') p = p.slice(1);
  p = p.filter(x => typeof x === 'string' && x);
  if (L.HEAR_Q.test(q)) p = p.filter(x => !L.HEAR_BAD.test(x));
  return p.length ? p : null;
}
const NEVER_FILL = /leave (this |it )?(field |box )?(blank|empty)|do not (fill|enter|type|complete)|don'?t (fill|enter|type)|if you are (a )?human|password|passcode|pass code|verification code|one[- ]time|\botp\b|security (code|answer|question)|\bpin\b|\bssn\b|social security|date of birth|\bdob\b|birth ?date|driver'?s licen[cs]e|passport (number|no)|tax (id|identification)|national (id|insurance)|bank (account|routing|name)|routing number|account number|credit card|card number|\bcvv\b/i;
const NO_AI_CERT = /\b(no|not|without|never|did ?n[o']?t|have ?n[o']?t|has ?n[o']?t|was ?n[o']?t|were ?n[o']?t|free (of|from))\b.{0,60}\b(ai|a\.i\.|artificial intelligence|chat ?gpt|gpt|llms?|generative|gen ?ai|automated tools?|bots?)\b|\b(ai|artificial intelligence|chat ?gpt|llms?|generative ai|gen ?ai)\b.{0,60}\b(was|were|has|have)? ?(not|never) (been )?(used|utili[sz]ed|involved)|\b(solely|entirely|completely|only) (by )?(me|myself)\b|my own (work|words),? without/i;
const OPTIONAL_FLUFF = /^middle name|pronunciation|favou?rite|like (most|best) about|fun fact|hobb(y|ies)|nickname|^\s*if\s*['"“‘]?other\b|^\s*if you (selected|chose|answered|picked)\s*['"“‘]?(other|yes)\b|something you built with/i;   // core.js: optional and personal

// ---------------- the job (company / title, for the rules' "why us" answer) ----------------
function slugCompany() {
  if (HOST === 'jobs.workable.com') { const m = location.pathname.match(/\/view\/[^/]+\/.*-at-([a-z0-9-]+)\/?$/i); return m ? m[1].replace(/-+/g, ' ').replace(/\b[a-z]/g, c => c.toUpperCase()) : ''; }   // .../view/<id>/<title>-in-<place>-at-<employer>
  const seg = location.pathname.split('/').filter(Boolean), nice = s => { const t = decodeURIComponent(s).replace(/[-_+]+/g, ' ').replace(/\s+\d+$/, '').trim(); return t === t.toLowerCase() ? t.replace(/\b[a-z]/g, c => c.toUpperCase()) : t; };
  if (/greenhouse\.io$|smartrecruiters\.com$|workable\.com$|rippling\.com$|jobs\.gem\.com$|jobvite\.com$|comeet\.com$/.test(HOST)) {
    const s = seg.find(x => !/^(j|jobs?|embed|job_app|oneclick-ui|company|careers|publication|apply|en|en-us)$/i.test(x));
    return s ? nice(s) : '';
  }
  const sub = HOST.split('.')[0].replace(/^(us|global|uk|eu)?(careers?|jobs|apply|application|hire|recruiting)\d*[-.]?/i, '');
  return /^(www|app|ats|recruiting|careers?|jobs|fa-\w+|workforcenow|myjobs)$/i.test(sub) || /oraclecloud|ultipro|adp|successfactors|sapsf/.test(HOST) ? '' : nice(sub);
}
function pageCompany(slug) {   // the employer's own spelling on the page (title, logo) for the name in the address: "Acme" for acme-xyz (2026-12-29: a letter began "Dear Acme Xyz Hiring Team")
  const n = x => String(x || '').toLowerCase().replace(/[^a-z0-9]/g, ''), want = n(slug); if (want.length < 3) return slug;
  let alts = []; try { alts = [...document.querySelectorAll('header img[alt], a img[alt], img[alt*="logo" i]')].slice(0, 8).map(i => i.alt.replace(/\s*\blogo\b\s*/ig, ' ')); } catch (e) {}
  for (const c of [...(document.title || '').split(/\s+[-\u2013|@\u00b7:]\s+/).slice(1), ...alts]) { const t = clean(c).replace(/\s*(careers?|jobs|job board|recruiting)$/i, ''), k = n(t); if (t.length <= 60 && k.length >= 3 && (k === want || (k.length >= 4 && want.startsWith(k)) || (want.length >= 5 && k.startsWith(want)))) return t; }
  return slug;
}
function runItem() {   // the Apply Myself run open in this tab: its list has the exact names of the employer and the job
  try { const q = S.get('amq', null), x = q && !q.over && q.items && q.items[q.i]; return x && sessionStorage.getItem('akf_am') === q.run ? { c: clean(x.c).replace(/\s*\([^)]*\)\s*$/, ''), t: clean(x.t) } : null; } catch (e) { return null; }
}
// Oracle's apply steps do not name the job ("Authentication screen ..."): the title read on the posting page is kept for this tab
const ORACLE_ID = () => /(^|\.)oraclecloud\.com$/.test(HOST) ? (location.pathname.match(/\/job\/([\w-]+)/) || [])[1] : '';
function oracleJob(id, set) { try { if (set) sessionStorage.setItem('akf_job_' + id, JSON.stringify(set)); return set || JSON.parse(sessionStorage.getItem('akf_job_' + id) || 'null'); } catch (e) { return null; } }
function oracleNote() { const id = ORACLE_ID(); if (!id || /\/apply\b/.test(location.pathname)) return; const i = jobInfo_(); if (i.title) oracleJob(id, [i.title, i.company]); }
function jobInfo() {
  const run = runItem(), info = jobInfo_(), id = ORACLE_ID(), old = id && oracleJob(id); if (old) { info.title = old[0] || info.title; info.company = old[1] || info.company; }
  if (run) { if (run.c) info.company = run.c.slice(0, 60); if (run.t) info.title = run.t.slice(0, 120); }
  return info;
}
function ldJob() {   // the page's own job data (schema.org JobPosting): the exact title and employer; null when there is none or more than one
  const out = [], walk = j => { if (!j || typeof j !== 'object') return; if (Array.isArray(j)) { j.forEach(walk); return; } if ([].concat(j['@type'] || []).includes('JobPosting')) out.push(j); if (j['@graph']) walk(j['@graph']); };
  for (const x of document.querySelectorAll('script[type="application/ld+json"]')) { try { walk(JSON.parse(x.textContent)); } catch (e) {} }
  if (out.length !== 1) return null;
  const dec = v => clean(String(v || '').replace(/<[^>]+>/g, ' ').replace(/&nbsp;|&#160;/g, ' ').replace(/&#0?39;|&#x27;|&apos;|&rsquo;/gi, "'").replace(/&quot;|&#34;/g, '"').replace(/&ndash;|&mdash;/g, '-').replace(/&amp;|&#38;/g, '&'));
  const o = out[0].hiringOrganization, c = dec(typeof o === 'string' ? o : o && o.name), t = dec(out[0].title);
  return c && t && c.length < 80 && !/^(confidential|undisclosed|n\/a|null)$/i.test(c) ? { title: t, company: c } : null;
}
const PLAIN_TITLE = /^(apply( now| here| online| for (this|the) (job|position|role|vacancy))?|(new |job |your |online |employment )?applications?( form| page)?|careers?( page| site| home| portal)?|career opportunities|jobs?( openings?| board| details?| description| listings?)?|jobs by workable|join (us|our team)|current openings|open(ings| positions| roles)|search|home|sign in|log ?in|thank you.*|cookies?|are you still .*|authentication screen.*|sorry\b.*|(an? )?(unknown |unexpected )?error\b.*|loading.*|please wait.*|smartrecruiters|bamboohr|workable|greenhouse|icims|jobvite|teamtailor|zoho recruit|adp|oracle)\W*$/i;
function trimTitle(t, company) {   // the job title alone: without "Apply for", the employer's name or the site's own words around it
  const co = squash(company || ''), bad = x => !clean(x) || PLAIN_TITLE.test(clean(x)) || (co && squash(clean(x).replace(/\s*(careers?|jobs|career page|career site)$/i, '')) === co);
  const parts = clean(t || '').replace(/^(apply( now)? (for|to)( the)?( (position|role) of)?:?|(job )?application (for|to)( the)?( (position|role) of)?:?)\s+(?=\S)/i, '').split(/(\s+[-–—|@]\s+)/);
  while (parts.length > 1 && bad(parts[parts.length - 1])) parts.splice(-2);
  while (parts.length > 1 && bad(parts[0])) parts.splice(0, 2);
  const r = clean(parts.join('')); return bad(r) ? '' : r;
}
function jobInfo_() {
  if (/(^|\.)wellfound\.com$/.test(HOST) && window.__AKF_WF_JOB) { const j = window.__AKF_WF_JOB; return { title: clean(j.title || '').slice(0, 120), company: clean(j.company || '').slice(0, 60), desc: clean(j.desc || '').slice(0, 6000) }; }
  const meta = n => { const m = document.querySelector(`meta[property="${n}"], meta[name="${n}"]`); return m ? clean(m.getAttribute('content') || '') : ''; };
  const dt = clean(document.title || '');
  let title = '', company = '';
  if (WD) {   // the address names the job: /job/<place>/<Title-words>_<number>/apply
    const p = location.pathname.match(/\/job\/(?:[^/]+\/)?([^/]+?)_[^/_]+(?:\/|$)/), h2 = [...document.querySelectorAll('h2, h3')].map(txt)[0] || '';
    let t = ''; try { t = p ? decodeURIComponent(p[1]).replace(/-+/g, ' ') : ''; } catch (e) {}
    const tt = dt.replace(/\s*\b(careers?|jobs|job board|recruiting|external|search for jobs)\b.*$/i, ''), slug = HOST.split('.')[0], c = tt && squash(tt) && (squash(tt) === squash(slug) || (slug.length >= 4 && squash(tt).startsWith(squash(slug)))) ? tt : pageCompany(slug.length > 4 ? slugCompany() : slug.toUpperCase());
    return { title: clean(t || h2).slice(0, 120), company: clean(c).slice(0, 60), desc: clean(document.body ? document.body.innerText : '').slice(0, 6000) };
  }
  const m1 = dt.match(/^job application for (.+?) at (.+?)$/i), ld = m1 ? null : ldJob(), m = m1 || (ld ? null : dt.match(/^(.+?) at (.+?)(?: [-|–] .*)?$/i));
  if (m) { title = m[1]; company = m[2]; } else if (ld) { title = ld.title; company = ld.company; }
  if (!company) company = meta('og:site_name') || pageCompany(slugCompany());
  company = clean(company).replace(/\s*(careers?|jobs|job board|recruiting|(candidate experience|career|careers) site|candidate experience)$/i, '').replace(/^(.{3,}?)\s+[-–—|]\s+.*$/, '$1').slice(0, 60);
  for (const x of dt.split(/\s+[-–—|@]\s+/)) {   // an abbreviation in the address, "... | <full name> Careers" in the page title: the full name when its initials are the short one
    const n = clean(x).replace(/\s+(careers?|jobs)( page| site)?$/i, ''), ini = n.split(/\s+/).filter(w => !/^(the|of|and|for|&)$/i.test(w)).map(w => w[0]).join('').toLowerCase();
    if (ini.length >= 3 && ini === squash(company)) { company = n.slice(0, 60); break; }
  }
  if (!title) for (const t of [...[...document.querySelectorAll('h1')].filter(shown).slice(0, 3).map(txt), meta('og:title'), dt]) { title = trimTitle(t, company); if (title) break; }   // Pinpoint's heading is just "Apply"; JazzHR's page title ends in "- <company> - Career Page"
  title = trimTitle(title, company).slice(0, 120);
  if (/^(smartrecruiters|bamboohr|workable|greenhouse|icims|jobvite|rippling|oracle|adp|ukg|paycor|jazzhr|teamtailor|pinpoint|comeet|dover|gem)$/i.test(company)) company = pageCompany(slugCompany());
  return { title, company, desc: clean(document.body ? document.body.innerText : '').slice(0, 6000) };
}
function setupJob() {
  const info = jobInfo();
  JOB.company = info.company; JOB.title = info.title; JOB.desc = info.desc; JOB.noAi = L.noAiAsked(L.postingText());
  const run = window.__AKF_AMRUN && window.__AKF_AMRUN.state(), it = run && run.items && run.items[run.i];   // the guided Apply Myself run knows the earlier applications at this employer
  const listed = (it && it.z) || '', head = document.title + ' ' + listed + ' ' + info.desc.slice(0, 4000);   // ... and the place from the list: many form pages do not name it
  L.setPlace(head, [listed, L.ldPlace()].filter(Boolean).join('; '));
  JOB.okOffice = JOB.bay || (/New York|NYC|Manhattan|Brooklyn/.test(head) && /hybrid|office days/i.test(listed + ' ' + info.desc));
  L.setJobRules(it && Array.isArray(it.p) ? { prior: it.p, last: it.pd, talked: it.iv, same: it.s } : {});
  JOB.pay = L.payTop(it && it.y) || L.payTop(L.postingPay());   // top of the posted range: from the list, else from the page
  JOB.own = !!(it && it.v);   // 2027-01-01: texts written for this very role, from the Apply Myself page (item.v / item.v2)
  JOB.why = (it && it.v) || (info.company && info.title ? L.whyFor(info.company, info.title, info.desc) : ''); JOB.why2 = (it && it.v2) || ''; JOB.whyFor = new Map();
  JOB.plan = {};
}

// ---------------- the fields on the page ----------------
const FIELD_SEL = 'input, select, textarea, [role="combobox"], [role="radio"], [role="checkbox"], button[aria-haspopup], [role="button"][aria-haspopup]';
function selectLike(b) {   // a button that is really a drop-down field (BambooHR's Fabric select), not a menu of actions
  if (/select|dropdown|combo|picker|listbox/i.test(typeof b.className === 'string' ? b.className : '')) return true;
  const w = b.parentElement && b.parentElement.parentElement;
  return !!(w && w.querySelector('select') && w.querySelectorAll('[aria-haspopup]').length === 1);
}
function kindOf(el) {
  const tag = el.tagName;
  if (tag === 'SELECT') return 'select';
  if (tag === 'TEXTAREA') return 'text';
  if (tag === 'INPUT') {
    const t = (el.getAttribute('type') || 'text').toLowerCase();
    if (t === 'radio') return 'radio';
    if (t === 'checkbox') return 'checkbox';
    if (t === 'file') return 'file';
    if (/^(hidden|submit|button|image|reset|password|search|color|range)$/.test(t)) return '';
    if (el.getAttribute('role') === 'combobox' || el.getAttribute('aria-autocomplete') === 'list' || el.getAttribute('aria-haspopup') === 'listbox') return 'combo';
    if (t === 'date') return 'date';
    return /^(text|email|tel|url|number)$/.test(t) ? 'text' : '';
  }
  const role = el.getAttribute('role');
  if (role === 'combobox' || (tag === 'BUTTON' && el.getAttribute('aria-haspopup') === 'listbox')) return el.querySelector('input') ? '' : 'combo';
  if ((tag === 'BUTTON' || role === 'button') && /^(true|menu)$/.test(el.getAttribute('aria-haspopup') || '') && selectLike(el)) return 'toggle';
  if (role === 'radio') return 'aradio';
  if (role === 'checkbox') return 'acheck';
  return '';
}
function comboBox(el) {   // the visible box around a combobox input (react-select's input is 2 px wide)
  const c = el.parentElement && el.parentElement.closest('[class*="__control"], [class*="-control"], [class*="Select-control"]');
  if (c && c.querySelectorAll('input:not([type="hidden"]), select, textarea').length <= 2) return c;
  let b = el;
  for (let i = 0; i < 5 && b.parentElement; i++) { b = b.parentElement; if (b.getBoundingClientRect().width >= 60) break; }
  return b;
}
const JOBVITE = /(^|\.)jobvite\.com$/.test(HOST);
function jvFile(el) { return JOBVITE && /^file-input-\d+$/.test(el.id || '') ? (el.closest('#attachResume') || /-0$/.test(el.id) ? 'Resume' : 'Cover letter') : ''; }   // Jobvite: both file boxes stay hidden behind the "Select" and "Add Cover Letter" menus
function collect(rs) {
  const out = [], seen = new Set();
  for (const el of qsa(FIELD_SEL, rs)) {
    if (seen.has(el)) continue; seen.add(el);
    const k = kindOf(el); if (!k) continue;
    if (el.disabled || el.getAttribute('aria-disabled') === 'true' || (offLimits(el) && !jvFile(el))) continue;
    if (k === 'text' && el.readOnly) continue;
    if (k === 'radio' || k === 'checkbox') { const lab = (el.labels && el.labels[0]) || el.closest('label'); if (!shown(el) && !(lab && shown(lab))) continue; }
    else if (k === 'file') { if (!jvFile(el) && !shown(el) && !shown(el.parentElement) && !(el.labels && [...el.labels].some(shown)) && !shown(el.closest('.form-group, [class*="upload" i], [class*="dropzone" i]'))) continue; }
    else if (k === 'select') { if (!shown(el) && !(el.parentElement && shown(el.parentElement) && labelOf(el))) continue; }
    else if (k === 'combo') { if (!shown(el) && !shown(comboBox(el))) continue; }
    else if (k === 'toggle') { if (!shown(el)) continue; }
    else if (!shown(el) || !realBox(el)) continue;
    const sg = (el.getAttribute('name') || '') + '|' + (el.id || '') + '|' + labelOf(el).slice(0, 80);   // a re-used element (next step) is a new question
    const s = st(el); if (s.sig !== sg) { if (s.sig != null) { s.done = false; s.tries = 0; s.q = null; } s.sig = sg; }
    out.push({ el, kind: k });
  }
  return out;
}
const isOn = el => !!(el.checked || el.getAttribute('aria-checked') === 'true');
function ownPart(inp) {   // an option that names itself "<question> <YES>" (aria-labelledby = the group's label plus its own): its own part only. A question of more than 500 characters pushed the YES / NO out of the text (2026-12-31, Workable)
  const ids = (inp.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean), g = ids.length > 1 && inp.closest && inp.closest('[role="radiogroup"], fieldset, [role="group"]');
  const q = g ? (g.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean) : [], mine = ids.filter(i => !q.includes(i));
  return q.length && mine.length && mine.length < ids.length ? clean(mine.map(id => byId(inp, id)).filter(Boolean).map(strip).join(' ')) : '';
}
function optionLabel(inp) {   // the text of one radio / checkbox option
  const own = ownPart(inp); if (own) return tidy(own);
  if (inp.tagName !== 'INPUT') return tidy(labelOf(inp) || strip(inp));
  let t = labelOf(inp);
  if (!t && inp.nextElementSibling && !inp.nextElementSibling.querySelector('input')) t = strip(inp.nextElementSibling);
  if (!t && inp.nextSibling && inp.nextSibling.nodeType === 3) t = clean(inp.nextSibling.nodeValue);
  if (!t && inp.parentElement && inp.parentElement.querySelectorAll('input').length === 1) t = strip(inp.parentElement);
  return tidy(t || inp.value || '');
}
function groups(fields) {   // radios / checkboxes -> one entry per question
  const out = [], byKey = new Map();
  for (const f of fields) {
    if (!/^(radio|checkbox|aradio|acheck)$/.test(f.kind)) continue;
    const el = f.el, nm = el.getAttribute('name') || '';
    const box = el.closest('fieldset, [role="radiogroup"], [role="group"]');
    let k; const solo = el.type === 'radio' && hostOf(el) ? soloHost(el) : null, rb = solo && radioBox(solo);
    if (rb) k = [rb, 'c', ''];   // one component per radio
    else if (nm && /radio/.test(f.kind)) k = [el.form || el.getRootNode(), 'n', nm];
    else if (nm && f.kind === 'checkbox') {
      const scope = el.form || el.getRootNode();
      let same = 0; try { same = scope.querySelectorAll('input[type="checkbox"][name="' + CSS.escape(nm) + '"]').length; } catch (e) {}
      k = same > 1 ? [scope, 'n', nm.replace(/\[\d*\]$/, '')] : (box && /select all|check all|all that apply|which of|hear about|race|ethnic|pronoun|gender|veteran|disab/i.test(groupLabel(el)) ? [box, 'b', ''] : [el, 'e', '']);
    }
    else k = box ? [box, 'b', f.kind] : [el, 'e', ''];
    let byScope = byKey.get(k[0]); if (!byScope) { byScope = new Map(); byKey.set(k[0], byScope); }
    const kk = k[1] + ':' + k[2];
    let g = byScope.get(kk);
    if (!g) { g = { kind: /radio/.test(f.kind) ? 'radio' : 'checkbox', members: [], el }; byScope.set(kk, g); out.push(g); }
    g.members.push(el);
  }
  return out;
}
function groupQuestion(g) {
  const m = g.members, first = m[0];
  let opts = m.map(optionLabel);
  const apart = m.length > 1 && m.some(x => hostOf(x) !== hostOf(first));   // radios in components of their own
  let q = apart ? '' : forLabel(m) || groupLabel(first, m) || (hostOf(first) ? hostLabel(first, m) : '');
  const mem = apart ? m.map(x => soloHost(x) || hostOf(x) || x) : m;
  if (apart) {
    let b = mem[0].parentElement; while (b && !mem.every(x => b.contains(x))) b = b.parentElement;
    for (let p = b, i = 0; p && i < 3 && !q; p = p.parentElement, i++) { const lg = p.querySelector('legend'); q = (p.tagName === 'FIELDSET' && lg ? strip(lg) : '') || ariaText(p, 'aria-labelledby') || clean(p.getAttribute('label') || p.getAttribute('aria-label') || ''); }
    if (!q && b && hostOf(b)) q = hostLabel(b, m);
  }
  if (!q && m.length === 1) { q = optionLabel(first); const pre = prevText(first.closest('label') || first); if (pre && pre !== q && pre.length < 400) q = pre; }
  if (!q) {
    let box = mem[0].parentElement;
    while (box && !mem.every(x => box.contains(x))) box = box.parentElement;
    for (let p = box, i = 0; p && i < 5 && !q; p = p.parentElement, i++) {
      let t = strip(p); for (const o of opts) if (o) t = t.split(o).join(' ');
      t = clean(t); if (/^(\W|yes\b|no\b|true\b|false\b)*$/i.test(t)) t = '';   // only the options' own words
      if (t.length >= 3 && t.length <= 400) q = t; else if (t.length > 400) break;
    }
    if (!q) q = apart ? prevText(mem[0], false) : prevText(first.closest('label') || first, false);
    if (!q && hostOf(first)) q = apart ? '' : outerText(first, m);
  }
  const lead = clean(q).toLowerCase().replace(/[\s*?:.]+$/, '');   // "Do you have ...? yes" / "Do you have ...? no": the option is the last word
  if (m.length > 1 && lead.length > 8 && opts.every(o => o.toLowerCase().startsWith(lead) && o.length > lead.length + 1)) opts = opts.map(o => clean(o.slice(lead.length).replace(/^[\s*?:.\-\u2013]+/, '')) || o);
  return { q: tidy(q), opts };
}

// ---------------- answering ----------------
const ST = new WeakMap();   // per element: { tries, done }
const ATTACHED = {};          // 'resume|<path>' -> how many times a file was attached on this page
const st = el => { let s = ST.get(el); if (!s) { s = { tries: 0, done: false }; ST.set(el, s); } return s; };
let filledTotal = 0;
function textAnswer(el, q, req, rep) {
  if (NEVER_FILL.test(q) || NEVER_FILL.test(el.getAttribute('placeholder') || '')) return null;
  if (L.BOT_ASK.test(q)) { rep.ask.push(q + ' (the form asks bots not to answer)'); return null; }
  const isArea = el.tagName === 'TEXTAREA';
  const k = !isArea ? labelKey(q) : '';
  if (k) { const v = profileValue(k); if (v) return v; if (/^(email|phone|street|zip)$/.test(k)) { rep.setup = true; return null; } }
  if (L.AI_USE.test(q)) { const v = pickText(q); if (v && L.AI_YES.test(v)) return v; rep.ask.push(q); return null; }
  if (!req && OPTIONAL_FLUFF.test(q)) return null;
  if (officeAsk(q, rep)) return null;
  if (/^\s*if you (selected|chose|answered|picked)\s*['"“‘]?other\b/i.test(q)) return 'N/A';
  let v = null;
  if (isArea && /cover letter/i.test(q)) v = L.coverText(JOB.company || 'your team', JOB.title || 'this', JOB.desc);
  if (v == null) { v = pickText(q); if (v === '') return null; }
  if (v === '__ASK__') { if (req) rep.ask.push(q); return null; }   // '__ASK__' = the applicant's own answer: named for them, the box stays as it is (2026-12-31: versions .9 to .15 typed the marker itself into the box)
  if (v == null) { const ph = clean(el.getAttribute('placeholder') || ''); if (ph && !WEAK.test(ph) && ph !== q) { v = pickText(ph); if (v === '' || v === '__ASK__') return null; } }
  if (v == null && !isArea) { const k2 = attrKey(el, q); if (k2) v = profileValue(k2) || null; }
  if (v == null && isArea && techOk(q, req)) { v = L.techAnswer(q); if (v && v !== R.TECH_DEFAULT) rep.tech.push(q); else v = null; }
  return v;
}
const BANK = (R.TECH_BANK || []).map(([p]) => new RegExp(p));
function techOk(q, req) {   // a technical question with no rule: the applicant's technical answers (core.js / apply.py tech_answer)
  const l = q.toLowerCase();
  if (!req && /\b(link|url|website|github|portfolio|profile|handle|twitter|linkedin)\b|^\s*if (yes|so|applicable|other)\b|anything else|additional (info|comments?|notes?|details)|cover letter|message (to|for)|note (to|for)/.test(l)) return false;
  if (/\b(education|degree|diploma|school|university|college|gpa|graduat\w*|certification|contact|reach you|e-?mail|phone|address|name|pronoun|salary|pay|start|available|availability|zip|postal|references?)\b/.test(l)) return false;
  // what the applicant wants, feels or values needs their own words (generic forms are stricter than core.js here)
  if (/looking for|excite|motivat|passion|important (to you|thing)|\bideal\b|dream|\bvalues?\b|why (do|did|are|would|should) (you|we)|what (do|would|did) you (want|like|enjoy|love|hope|expect)|your (goals?|plans?|aspirations?)|career (goals?|plans?|path)|about yourself|tell us about you|outside (of )?work|hobb|fun\b|proud/.test(l)) return false;
  return BANK.some(re => re.test(l));   // a named technical topic, never the catch-all paragraph
}
const DATE_PH = /^(mm|dd|yyyy|m|d)[\/.\- ](mm|dd|yyyy|m|d)[\/.\- ](mm|dd|yyyy|yy)$/i;
function dateFor(q, fmt) {   // core.js answerDate: a start / availability date is two weeks out, a signature date is today
  const plus = /start|available|availability|join|begin|notice/i.test(q) ? L.startIn() : (/today|date of application|signature|sign/i.test(q) ? 0 : null);
  if (plus == null) return null;
  const d = new Date(Date.now() + plus * 86400000), mm = String(d.getMonth() + 1).padStart(2, '0'), dd = String(d.getDate()).padStart(2, '0'), yy = String(d.getFullYear());
  if (fmt === 'iso') return `${yy}-${mm}-${dd}`;
  const f = fmt.toLowerCase(), sep = (f.match(/[\/.\- ]/) || ['/'])[0];
  return f.split(/[\/.\- ]/).map(p => p[0] === 'm' ? mm : p[0] === 'd' ? dd : (p.length === 2 ? yy.slice(2) : yy)).join(sep);
}
const PAY_WANTED = /\b(expected|desired|target|minimum|required)\b.{0,30}\b(salary|pay|compensation|rate|ctc|base)\b|\b(salary|pay|compensation|ctc)\b.{0,30}\b(expectations?|expected|desired|requirements?|required)\b/i;
function fitText(q, v, max) {   // a field with a length limit: a shorter true answer or whole sentences; '' = left to the applicant. Never a cut-off phrase (2026-12-29: "I prefer" in an 8-character field)
  const first = list => list.find(s => s.length <= max) || '';
  if (PAY_WANTED.test(q) && !/\b(current|present|existing|last|previous)\b/i.test(q)) { const p = JOB.pay && JOB.pay < 250000 ? JOB.pay : 250000; return first([L.payFit(q, '$250,000 - $325,000'), '$' + p.toLocaleString('en-US'), String(p), Math.floor(p / 1000) + 'k']); }
  if (/notice period|how soon|when (can|could) you (start|join)|start date|available to start|availability to start/i.test(q)) return first(['Immediately, or within 2 weeks', 'Within 2 weeks', 'Immediately', '2 weeks']);
  let end = -1;
  for (let i = 0; i < max && i < v.length; i++) if (/[.!?]/.test(v[i]) && (i + 1 === v.length || /\s/.test(v[i + 1]))) end = i;
  return end + 1 >= Math.min(60, max * 0.4) ? v.slice(0, end + 1).trim() : '';
}
function signatureBox(el, q) {   // a name typed as a signature (Oracle's last box "Full Name", "By typing my name below I am signing ..."): only the applicant signs
  const l = clean(q).replace(/[*:]+$/, '').trim();
  if (/^(e-?|electronic |digital |applicant('s)? |candidate('s)? |your )?signature\b/i.test(l)) return true;
  if (!/^((type|enter) )?(your )?(legal )?(full )?(legal )?name\b.{0,40}$/i.test(l)) return false;
  if (/(^|\.)oraclecloud\.com$/.test(HOST) && /full/i.test(l)) return true;
  for (let p = el.parentElement, i = 0; p && i < 6; i++, p = p.parentElement) { const t = strip(p); if (t.length > 900) break; if (/\b(e-?)?signature\b|electronically sign|\bsigning\b|by typing (my|your) (full |legal )*name/i.test(t)) return true; }
  return false;
}
async function doText(f, rep) {
  const el = f.el, q = f.q;
  if (clean(el.value)) return 'had';
  if (signatureBox(el, q)) { rep.ask.push('Your signature: ' + q.slice(0, 70)); return 'left'; }
  const ph = clean(el.getAttribute('placeholder') || '');
  let v = DATE_PH.test(ph) ? dateFor(q, ph) : null;
  if (v == null) v = textAnswer(el, q, f.req, rep);
  if (v == null || v === '') return 'left';
  let val = L.fitAsk(q, String(v));
  const type = (el.getAttribute('type') || 'text').toLowerCase();
  if (type === 'number' || (el.closest && el.closest('crux-number-component, crux-integer-component, crux-bigint-component, crux-decimal-component, crux-currency-component'))) { val = L.numberFrom(q, val); if (!val) { if (f.req) rep.ask.push(q); return 'left'; } }
  if (type === 'email' && !/@/.test(val)) return 'left';
  if (type === 'url' && !/^https?:\/\//i.test(val)) return 'left';
  if (el.maxLength > 0 && val.length > el.maxLength) { val = fitText(q, val, el.maxLength); if (!val) { if (f.req) rep.ask.push(q); return 'left'; } }
  if (JOB.noAi && val.length > 140) { if (f.req) rep.ask.push((L.OWN_WORDS + q).slice(0, 160)); return 'left'; }   // this employer asks for answers written without AI
  setText(el, val);
  await sleep(60);
  if (!clean(el.value)) return 'fail';
  const isPhone = type === 'tel' || labelKey(q) === 'phone';
  if (isPhone && !/^\s*\+/.test(val) && /^\+(?!1\b|1\d{10}$)\d/.test(el.value.replace(/[\s()-]/g, '')) && (L.me() || {}).phone === val) {   // the applicant's number is a US one
    setText(el, '+1 ' + val); await sleep(60);
  }
  rep.filled.push([q, val.slice(0, 70)]); L.said(rep, q, val);
  return 'filled';
}
async function doDate(f, rep) {
  if (f.el.value) return 'had';
  const v = dateFor(f.q, 'iso'); if (!v) return 'left';
  setText(f.el, v); await sleep(60);
  if (!f.el.value) return 'fail';
  rep.filled.push([f.q, v]); return 'filled';
}
const placeholderOpt = o => !o || !clean(o.text) || /^(-+|—|–|select|choose|please (select|choose)|pick|\(?select|none selected|--)/i.test(clean(o.text)) || (o.value === '' && /select|choose|please/i.test(o.text));
function toggleFor(sel) {   // the visible button that opens the custom menu behind a hidden one-option select
  let p = sel.parentElement;
  for (let i = 0; i < 4 && p; i++, p = p.parentElement) {
    if (p.querySelectorAll('select').length > 1) return null;
    const t = [...p.querySelectorAll('button[aria-haspopup], [role="button"][aria-haspopup], [role="combobox"]:not(input)')].find(x => shown(x) && !x.querySelector('select, input'));
    if (t) return t;
  }
  return null;
}
function toggleSelect(tg) {   // the hidden select a toggle button stands for (its label is the question)
  for (let p = tg.parentElement, i = 0; p && i < 4; p = p.parentElement, i++) { const ss = p.querySelectorAll('select'); if (ss.length === 1) return ss[0]; if (ss.length > 1) return null; }
  return null;
}
function toggleQuestion(tg) {
  const sel = toggleSelect(tg);
  const q = sel ? labelOf(sel) : '';
  if (q && !WEAK.test(q)) return tidy(q);
  const cur = strip(tg), own = labelOf(tg);
  return tidy(own && cur && own !== cur ? own.replace(cur, ' ') : (own || prevText(tg)));
}
async function doToggle(tg, sel, q, rep) {
  const cur = strip(tg);
  if (cur && !WEAK.test(cur) && !/^[-–—\s]*$/.test(cur)) return 'had';
  const prefs = choicePrefs(sel || tg, q, rep); if (!prefs) return 'left';
  if (!canClick(tg)) return 'left';
  dbg('toggle', q, prefs[0]);
  const before = optsBefore();
  realClick(tg);
  const opts = await waitOpts(tg, 2500, null, before);
  const texts = mask(opts.map(o => clean(o.textContent)), q), i = bestIndex(texts, prefs);
  dbg('toggle-opened', q, opts.length, i, texts.slice(0, 4).join(' | '));
  if (i < 0 || !canClick(opts[i])) { key(tg, 'Escape'); if (opts.length) rep.options[q] = texts.filter(Boolean).slice(0, 12); return opts.length ? 'left' : 'fail'; }
  realClick(opts[i]); await sleep(450);
  const now = strip(tg);
  dbg('toggle-now', q, now);
  if (!now || WEAK.test(now) || /^[-–—\s]*$/.test(now)) return 'fail';
  rep.filled.push([q, texts[i].slice(0, 70)]);
  return 'filled';
}
async function doSelect(f, rep) {
  const sel = f.el, q = f.q;
  const tg = sel.options.length <= 1 ? toggleFor(sel) : null;
  if (tg) return doToggle(tg, sel, q, rep);
  if (sel.selectedIndex >= 0 && !placeholderOpt(sel.options[sel.selectedIndex]) && !sel.multiple) return 'had';
  if (sel.multiple && [...sel.options].some(o => o.selected)) return 'had';
  const prefs = choicePrefs(sel, q, rep); if (!prefs) return 'left';
  const texts = [...sel.options].map(o => placeholderOpt(o) ? '' : clean(o.text));
  const i = bestIndex(mask(texts, q), prefs);
  if (i < 0) { rep.options[q] = texts.filter(Boolean).slice(0, 12); return 'left'; }
  setSelect(sel, i); await sleep(120);
  if (sel.selectedIndex !== i) return 'fail';
  rep.filled.push([q, texts[i]]);
  return 'filled';
}
const NO_CHOICE = /^-+\s*none\s*-+$/i;   // Zoho's empty menu reads "-None-"
function comboValue(el) {   // what a combobox shows as chosen ('' when nothing / a placeholder)
  for (let p = el.parentElement, i = 0; p && i < 5; p = p.parentElement, i++) {
    if (p.querySelectorAll('[role="combobox"]').length > 1) break;
    const sv = p.querySelector('[class*="single-value" i], [class*="singlevalue" i], [class*="multi-value" i], [class*="multivalue" i], [class*="selected-value" i]');
    if (sv && clean(sv.textContent)) return clean(sv.textContent);
  }
  if (el.tagName === 'INPUT') { const v = clean(el.value); return v && !WEAK.test(v) ? v : ''; }
  const t = strip(el) || clean(el.getAttribute('aria-label') || '').replace(clean(labelOf(el) || ''), '');
  return t && !WEAK.test(t) && !NO_CHOICE.test(t) ? t : '';
}
function listFor(el) {
  for (const a of ['aria-controls', 'aria-owns', 'data-menu-id']) { const lb = byId(el, el.getAttribute(a)); if (lb) return lb; }
  return null;
}
function optionsNow(el, before) {   // the open option list of this control (one that was already on the page does not count)
  const lb = listFor(el);
  let opts = lb ? [...lb.querySelectorAll('[role="option"], [role="menuitem"], [role="menuitemradio"]')] : [];
  if (!opts.length) opts = qsa('[role="option"], [class*="select__option"]').filter(o => !o.closest('nav, header, [role="navigation"], [role="menubar"]') && !(before && before.has(o)));
  return opts.filter(o => shown(o) && !o.closest('#' + PANEL_ID) && o.getAttribute('aria-disabled') !== 'true' && !o.closest(CAPTCHA_SEL));
}
async function waitOpts(el, ms, ok, before) {
  const t0 = Date.now(); let o = [];
  while (Date.now() - t0 < ms) { o = optionsNow(el, before); if (o.length && (!ok || ok(o))) return o; await sleep(150); }
  return o;
}
const optsBefore = () => new Set(qsa('[role="option"], [class*="select__option"]').filter(shown));
async function openList(el, before) {
  focusIt(el);
  const box = comboBox(el);
  const toggle = box && [...box.querySelectorAll('button')].find(b => /toggle|open|show|expand|arrow|caret|chevron|flyout/i.test((b.getAttribute('aria-label') || '') + ' ' + (b.className || '')) && canClick(b));
  if (canClick(el)) realClick(el); else if (toggle) realClick(toggle);
  let o = await waitOpts(el, 1500, null, before);
  if (!o.length) { key(el, 'ArrowDown'); o = await waitOpts(el, 1200, null, before); }
  return o;
}
function closeList(el) { key(el, 'Escape'); L.leave(el, false); }
async function doCombo(f, rep) {
  const el = f.el, q = f.q;
  if (comboValue(el)) return 'had';
  if (NEVER_FILL.test(q)) return 'left';
  const k = labelKey(q) || attrKey(el, q);
  const loc = (k === 'city' || /^(current |your |home )?location( \(city\))?$|^city\b|where (are you|do you) (currently )?(based|live|located)|location \(city\)|city,? state/i.test(q)) && !/countr|state of|province|relocat|willing|open to|office|prefer|commut/i.test(q);
  const want = loc ? /santa clara.{0,40}(california|\bca\b|united states|usa)/i : null;
  const prefs = loc ? ['Santa Clara, California, United States', 'Santa Clara, CA, USA', 'Santa Clara, California', 'Santa Clara, CA'] : choicePrefs(el, q, rep);
  if (!prefs) return 'left';
  if (/auto-?suggest/i.test(typeof el.className === 'string' ? el.className : '')) {   // Oracle's Address Line 1: the typed text is the answer, its list only helps
    const v = k === 'street' ? profileValue('street') : (textAnswer(el, q, f.req, rep) || ''); if (!v) return 'left';
    focusIt(el); setText(el, v, true); await sleep(500); L.leave(el, false); await sleep(300);
    if (!clean(el.value)) return 'fail';
    rep.filled.push([q, v.slice(0, 70)]); return 'filled';
  }
  const pickIn = texts => { if (!want) return bestIndex(texts, prefs); const n = texts.findIndex(t => t && want.test(t)); return n < 0 && k === 'city' ? texts.findIndex(t => /^santa clara$/i.test(t || '')) : n; };   // a plain city list beside State / ZIP boxes shows the name alone
  dbg('combo', q, prefs[0]);
  const before = optsBefore();
  let opts = await openList(el, before);
  let texts = mask(opts.map(o => clean(o.textContent)).map(t => NO_CHOICE.test(t) ? '' : t), q), i = pickIn(texts);
  dbg('opened', q, opts.length, i, texts.slice(0, 5).join(' | '));
  const wr = loc && k !== 'city' ? pickRule(q, 'choice') : null, wide = Array.isArray(wr) && wr[0] !== '__ASK__' ? wr.filter(x => typeof x === 'string' && !/^__/.test(x)) : null;
  if (i < 0 && wide && opts.length > 2 && /\bwhere (are|do) you\b/i.test(q)) i = bestIndex(texts, wide);   // a plain list of states, regions or countries (Squarespace: "Where do you currently live?" -> California)
  if (i < 0 && el.tagName === 'INPUT' && !el.readOnly) {   // long or searched lists: type the answer to narrow it
    setText(el, loc ? 'Santa Clara' : ((prefs.find(p => !/^__/.test(p)) || '').slice(0, 30)), true);
    for (const t of ['keydown', 'keypress', 'keyup']) { try { el.dispatchEvent(new KeyboardEvent(t, { key: 'a', bubbles: true, composed: true })); } catch (e) {} }   // some look-ups start on key events
    opts = await waitOpts(el, loc ? 7000 : 3500, o => pickIn(mask(o.map(x => clean(x.textContent)), q)) >= 0, before);
    texts = mask(opts.map(o => clean(o.textContent)), q); i = pickIn(texts);
  }
  if (i < 0 && wide) {   // nothing under the town's name: the answer by state, region or country, from a freshly opened list
    if (el.tagName === 'INPUT' && !el.readOnly && clean(el.value)) setText(el, '', true);
    closeList(el); await sleep(350); opts = await openList(el, optsBefore());
    texts = mask(opts.map(o => clean(o.textContent)).map(t => NO_CHOICE.test(t) ? '' : t), q); i = bestIndex(texts, wide);
    dbg('wide', q, opts.length, i, texts.slice(0, 5).join(' | '));
  }
  if (i < 0 || !canClick(opts[i])) {
    if (el.tagName === 'INPUT' && clean(el.value)) setText(el, '', true);
    closeList(el);
    if (opts.length) rep.options[q] = texts.filter(Boolean).slice(0, 12);
    return opts.length ? 'left' : 'fail';
  }
  dbg('press', q, texts[i]);
  realClick(opts[i]); await sleep(450);
  if (deepActive() === el) L.leave(el, false);
  await sleep(100);
  const shownNow = comboValue(el);
  dbg('shown', q, shownNow);
  if (!shownNow) { closeList(el); return 'fail'; }
  rep.filled.push([q, texts[i].slice(0, 70)]);
  return 'filled';
}
async function tick(el) {
  if (isOn(el)) return true;
  const lab = el.tagName === 'INPUT' ? ((el.labels && el.labels[0]) || el.closest('label')) : null;
  const target = lab && canClick(lab) ? lab : el;
  if (!canClick(target)) return false;
  realClick(target); await sleep(150);
  if (!isOn(el) && target !== el && canClick(el)) { el.click(); await sleep(150); }
  if (!isOn(el) && el.tagName !== 'INPUT') {   // Workable: the visible box ignores a click on itself; the space key or the label inside it work
    await sleep(250);
    if (!isOn(el)) { try { el.focus(); } catch (e) {} for (const t of ['keydown', 'keypress', 'keyup']) el.dispatchEvent(new KeyboardEvent(t, { key: ' ', code: 'Space', keyCode: 32, which: 32, bubbles: true, cancelable: true, composed: true })); await sleep(300); }
    const l = !isOn(el) && el.querySelector('label'); if (l && canClick(l)) { realClick(l); await sleep(300); }
  }
  if (isOn(el)) L.leave(el, false);
  return isOn(el);
}
function ariaAnswered(e) {   // a [role=radio] / [role=checkbox] question: answered when one of its options is on (null = another kind of field)
  const r = e.getAttribute('role'); if (!/^(radio|checkbox)$/.test(r || '')) return null;
  const box = e.closest('[role="radiogroup"], fieldset, [role="group"]');
  return isOn(e) || !!(box && [...box.querySelectorAll('[role="' + r + '"]')].some(isOn));
}
async function doRadios(g, rep) {
  const ins = g.members, q = g.q;
  if (ins.some(isOn)) return 'had';
  if (L.BOT_ASK.test(q)) { rep.ask.push(q + ' (the form asks bots not to answer)'); return 'left'; }
  const opts = g.opts;
  const p1raw = pickRule(q, 'choice');
  if (Array.isArray(p1raw) && p1raw[0] === '__ASK__') { rep.ask.push(q); return 'left'; }
  if (officeAsk(q, rep)) return 'left';
  const cands = [];
  const p1 = choicePrefs(ins[0], q, { ask: [] }); if (p1) cands.push(p1);
  const p2 = pickRule(opts.join(' '), 'choice'); if (Array.isArray(p2) && p2[0] !== '__ASK__') cands.push(p2.filter(x => typeof x === 'string' && x !== '__MULTI__'));
  const texts = mask(opts, q);
  let i = -1;
  for (const prefs of cands) { i = bestIndex(texts, prefs); if (i >= 0) break; }
  if (i < 0 && texts.length >= 2 && texts.every(t => /,\s*[A-Z]{2}\b|,\s*[A-Z][a-z]+|remote|hybrid/i.test(t))) {   // an office list with no question: the Bay Area office
    for (const re of L.BAY_OFFICE) { i = texts.findIndex(t => re.test(t)); if (i >= 0) break; }
  }
  if (i < 0) i = texts.findIndex(t => t && L.OPTION_TRUE.test(t) && !/\b(not|unable|outside|don't|do not)\b/i.test(t));
  if (i < 0) { rep.options[q] = opts.slice(0, 12); return 'left'; }
  if (!await tick(ins[i])) return 'fail';
  rep.filled.push([q, opts[i].slice(0, 70)]);
  return 'filled';
}
async function doChecks(g, rep) {
  const boxes = g.members, q = g.q, labs = g.opts;
  if (boxes.some(isOn)) return 'had';
  if (boxes.length === 1) {   // one box: a consent / acknowledgment (ticked) or a disclosure (never)
    const t = labs[0] || q, both = t + ' ' + q;
    if (NO_AI_CERT.test(both) || L.PERSONAL_CERT.test(both)) { rep.ask.push(t.slice(0, 90)); return 'left'; }
    if (/not a robot|i am (a )?human|captcha/i.test(both)) return 'left';
    if (TERMS_NEVER.test(both)) { if (g.req) rep.ask.push('Your decision (arbitration, a waiver or text messages): ' + t.slice(0, 70)); return 'left'; }
    if (L.COMMIT.test(t) || L.COMMIT.test(q + ' ' + t)) { rep.ask.push('Your decision: ' + t.slice(0, 90)); return 'left'; }
    if (L.ESIGN.test(both)) { rep.ask.push('Your signature: ' + t.slice(0, 70)); return 'left'; }
    if (!g.req && /marketing|newsletter|future (job )?(opportunit|vacanc|roles?|positions?|openings?)|other (roles|positions|vacancies|openings|opportunities)|talent (community|pool|network)|keep me|stay in touch|text message|\bsms\b|job alerts|subscribe|promotional|similar (jobs|roles|positions)|visible (in|inside|on|to) linkedin|linkedin recruiter/i.test(both)) return 'left';
    if (/i understand.{0,100}((5|five) days?|fully on-?site|100% (in[- ]?office|on-?site)|every (week)?day in (the )?office)/i.test(both)) return 'left';
    if (officeAsk(both, rep)) return 'left';
    if (L.DISCLOSE.test(t) && !L.ACK.test(q)) return 'left';
    let ok = L.ACK.test(t) || L.ACK.test(q);
    if (!ok && q && q !== t) { const p = choicePrefs(boxes[0], q, { ask: [] }); ok = !!(p && bestIndex([t], p) === 0); }
    if (!ok) return 'left';
    if (!await tick(boxes[0])) return 'fail';
    rep.filled.push([t || q, 'checked']); return 'filled';
  }
  if (NO_AI_CERT.test(q) || L.PERSONAL_CERT.test(q)) { rep.ask.push(q.slice(0, 90)); return 'left'; }
  const isSrc = L.HEAR_Q.test(q);
  let members = boxes.map((b, i) => [b, labs[i]]);
  if (isSrc) members = members.filter(m => !L.HEAR_BAD.test(m[1]));
  const raw = pickRule(q, 'choice');
  if (Array.isArray(raw) && raw[0] === '__ASK__') { rep.ask.push(q); return 'left'; }
  const ks = isSrc ? null : L.tickSet(q, members.map(m => m[1]));
  if (ks) {   // "select all that apply": every option that is true for the applicant, nothing else
    const ticked = [];
    for (const k of ks) if (await tick(members[k][0])) ticked.push(members[k][1].slice(0, 30));
    if (ticked.length) { rep.filled.push([q, ticked.join(', ').slice(0, 70)]); return 'filled'; }
    rep.options[q] = labs.slice(0, 12); return 'left';
  }
  let want = choicePrefs(boxes[0], q, { ask: [] }) || (isSrc ? ['LinkedIn', 'Job Board', 'Online Job Board', 'Social Media', 'Company Website', 'Careers page', 'Other'] : null);
  if (!want) { rep.options[q] = labs.slice(0, 12); return 'left'; }
  const texts = mask(members.map(m => m[1]), q);
  let i = bestIndex(texts, want);
  if (i < 0 && isSrc) i = members.findIndex(m => /^other\b/i.test(m[1]));
  if (i < 0) { rep.options[q] = labs.slice(0, 12); return 'left'; }
  if (!await tick(members[i][0])) return 'fail';
  rep.filled.push([q, members[i][1].slice(0, 70)]);
  return 'filled';
}
function fileShown(el) {   // the upload area already names a file
  let p = el.parentElement;
  for (let i = 0; i < 4 && p; i++, p = p.parentElement) {
    if (p.querySelectorAll('input[type="file"]').length > 1) break;
    const t = p.innerText || '';
    if (/[\w)\]-]\.(pdf|docx?|rtf|txt|odt)\b/i.test(t) && !/no file (selected|chosen)/i.test(t)) return true;
  }
  return false;
}
async function doFile(f, rep) {
  const el = f.el;
  if ((el.files && el.files.length) || fileShown(el)) return 'had';
  const s = f.q + ' ' + (el.id || '') + ' ' + (el.getAttribute('name') || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.getAttribute('data-testid') || '');
  const cover = /cover/i.test(s), resume = !cover && /resume|r[ée]sum[ée]|\bcv\b|curriculum/i.test(s);
  if (!cover && !resume) return 'left';
  const ak = (cover ? 'cover|' : 'resume|') + location.pathname;
  if ((ATTACHED[ak] || 0) >= 2) { if (resume) rep.resume = 'attached twice but the page did not keep it: attach it yourself'; return 'left'; }
  const file = cover ? S.get('cover') : L.resumeFor(JOB.title);
  if (!file) { if (resume) rep.resume = 'not set up (open Setup in this panel and choose your resume once)'; return 'left'; }
  try {
    const dt = new DataTransfer(); dt.items.add(L.b64ToFile(file));
    el.files = dt.files;
    el.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
    el.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
  } catch (e) { return 'fail'; }
  ATTACHED[ak] = (ATTACHED[ak] || 0) + 1;
  await sleep(1500);
  if (resume) rep.resume = file.name;
  rep.filled.push([cover ? 'Cover letter' : 'Resume', file.name]);
  return 'filled';
}

// ---------------- Workday (2026-12-29): the applicant signs in, presses "Save and Continue" and submits; each step fills itself ----------------
// Same field handling as tools/apply_workday.py: every question sits in a formField- block; menus are buttons with a pop-up list,
// "search" prompts can hold a tree (How did you hear > Job Board > LinkedIn), dates are three small number boxes.
const WD = /(^|\.)myworkday(jobs|site)\.com$/.test(HOST);
const aid = n => '[data-automation-id="' + n + '"]', FF = '[data-automation-id^="formField-"]';
const squash = s => String(s || '').toLowerCase().replace(/[^a-z0-9+#]/g, '');
const until = async (fn, ms) => { const t0 = Date.now(); for (;;) { let v = null; try { v = fn(); } catch (e) {} if (v || Date.now() - t0 > ms) return v; await sleep(150); } };
const WDF = new WeakMap();   // formField block -> what it asks
function wdOpen() {   // past sign-in, with questions or the resume upload on the page
  if (qsa('input' + aid('password') + ', input[type="password"], ' + aid('signInContent')).some(shown)) return false;
  return qsa(FF).some(shown) || qsa(aid('file-upload-drop-zone') + ', input' + aid('file-upload-input-ref')).some(x => shown(x) || shown(x.parentElement));
}
function wdScan(root) {
  const out = [];
  for (const box of (root || document).querySelectorAll(FF)) {
    if (!shown(box) || (box.parentElement && box.parentElement.closest(FF)) || offLimits(box)) continue;
    const has = s => box.querySelector(s), id = box.getAttribute('data-automation-id').slice(10);
    const lab = has('legend, label, ' + aid('richText')), raw = (lab && (lab.innerText || lab.textContent)) || '';   // not txt(): it drops the asterisk of a required question
    const kind = has('button[aria-haspopup="listbox"]') ? 'list' : has(aid('multiselectInputContainer') + ', ' + aid('searchBox')) ? 'prompt' : has('input[type="radio"]') ? 'radio' : has('input[type="checkbox"]') ? 'checkbox'
      : has('[data-automation-id^="dateSection"]') ? 'date' : has('textarea, input:not([type="hidden"]):not([type="file"]):not([type="password"])') ? 'text' : '';
    if (!kind) continue;
    const g = box.closest('[role="group"][aria-labelledby$="-section"]');
    const f = { box, id, kind, q: tidy(raw.replace(/\s*[*✱]\s*$/, '')) || humanize(id), req: /[*✱]/.test(raw) || !!has('[aria-required="true"], [required]'), sec: g ? g.getAttribute('aria-labelledby').replace(/-section$/, '') : '' };
    if (/veteranstatus/i.test(id) && !/veteran/i.test(f.q)) f.q = 'Veteran status: ' + f.q;   // some tenants label it only "Please make a selection"
    const s = st(box), sg = id + '|' + f.q; if (s.sig !== sg) { s.sig = sg; s.done = false; s.tries = 0; }
    WDF.set(box, f); out.push(f);
  }
  return out;
}
const wdSelected = box => [...box.querySelectorAll(aid('selectedItem'))].map(txt).filter(Boolean);
function wdValue(f) {
  const { box, kind } = f;
  if (kind === 'list') { const t = txt(box.querySelector('button[aria-haspopup="listbox"]')); return /^(select one|select|)$/i.test(t) ? '' : t; }
  if (kind === 'prompt') return wdSelected(box).join('; ');
  if (kind === 'radio' || kind === 'checkbox') return [...box.querySelectorAll('input')].some(isOn) ? 'on' : '';
  if (kind === 'date') { const d = [...box.querySelectorAll('[data-automation-id$="-display"]')].map(txt); if (d.length) return d.every(x => /^\d+$/.test(x)) ? d.join('/') : ''; return [...box.querySelectorAll('input')].map(i => i.value).filter(Boolean).join('/'); }
  const i = box.querySelector('textarea, input:not([type="hidden"])'); return clean(i && i.value);
}
const wdOpts = () => qsa('[role="listbox"]:not(' + aid('selectedItemList') + ') [role="option"]').filter(o => shown(o) && o.getAttribute('aria-disabled') !== 'true' && !o.closest(aid('selectedItemList')));
const wdItems = () => qsa(aid('menuItem') + '[role="option"], ' + aid('promptOption')).filter(shown).map(el => el.closest('[role="option"]') || el).filter((e, i, a) => a.indexOf(e) === i && !e.closest(aid('selectedItemList')))   // not the choices already made
  .map(el => ({ el, t: txt(el), sub: !!el.querySelector('[data-uxi-multiselectlistitem-hassidecharm="true"]') }));
const wdHit = el => el.querySelector(aid('promptLeafNode') + ', ' + aid('promptOption')) || el;   // a row reacts only to a click inside it, not on its outer box
async function wdShut(el) {   // close an open list or prompt
  const open = () => wdOpts().length || wdItems().length;
  for (const a of [deepActive(), el]) if (a && open()) { key(a, 'Escape'); await until(() => !open(), 500); }
  if (open()) { L.leave(el, false); realClick(document.querySelector('h2, h3') || document.body); await until(() => !open(), 700); }
}
async function wdList(btn, pick) {   // a single-select: open it, choose, check that the button shows the choice
  await wdShut(btn);
  if (!canClick(btn)) return { texts: [] };
  try { btn.scrollIntoView({ block: 'center' }); } catch (e) {}
  realClick(btn);
  let o = await until(() => { const x = wdOpts(); return x.length ? x : null; }, 4000) || [];
  if (o.length) { await sleep(250); o = wdOpts(); }
  const texts = o.map(x => clean(x.innerText || x.textContent)), i = pick(texts);
  if (i == null || i < 0 || !o[i]) { await wdShut(btn); return { texts }; }
  try { o[i].scrollIntoView({ block: 'nearest' }); } catch (e) {}
  realClick(o[i]);
  const want = squash(texts[i]), ok = await until(() => { const b = squash(txt(btn)); return b && (b === want || (b.length >= 6 && (want.startsWith(b) || b.startsWith(want)))); }, 3500);
  if (!ok) await wdShut(btn);
  return { texts, v: ok ? texts[i] : '' };
}
async function wdPrompt(box, query) {   // open a search prompt at its top level, or at the results of a search. Returns what Workday picked by itself (a single result)
  const inp = box.querySelector('input:not([type="hidden"])'), before = wdSelected(box);
  if (!inp) return [];
  await wdShut(inp);
  try { inp.scrollIntoView({ block: 'center' }); } catch (e) {}
  realClick(inp); focusIt(inp);
  if (query) {
    setText(inp, query.slice(0, 40), true); await sleep(200); key(inp, 'Enter');
    const title = () => qsa(aid('promptTitle')).filter(shown).map(txt).join(' ');
    await until(() => wdSelected(box).length !== before.length || (/search results|no match/i.test(title()) && (wdItems().length || /no match/i.test(title()))), 8000);
    await sleep(300);
    return wdSelected(box).filter(x => !before.includes(x));
  }
  if (!await until(() => wdItems().length, 3500)) { const ic = box.querySelector(aid('promptIcon')); if (ic) { realClick(ic); await until(() => wdItems().length, 4000); } }
  for (let n = 0; n < 3; n++) {   // it can reopen inside a sub-list: back to the top
    const b = qsa(aid('backButton')).find(shown); if (!b) break;
    const was = wdItems().map(x => x.t).join('|'); realClick(b); await until(() => wdItems().map(x => x.t).join('|') !== was, 3000);
  }
  return [];
}
function wdScroll(items) {   // the lists draw about 14 rows at a time
  let p = items.length ? items[items.length - 1].el.parentElement : null;
  while (p && !(p.scrollHeight > p.clientHeight + 4 && /(auto|scroll)/.test(getComputedStyle(p).overflowY))) p = p.parentElement;
  if (!p) return false; const t = p.scrollTop; p.scrollTop = t + p.clientHeight * 0.8; return p.scrollTop !== t;
}
async function wdLevel() {   // every item of the open level
  const seen = new Map();
  for (let n = 0; n < 25; n++) {
    const it = wdItems(); let fresh = 0;
    for (const x of it) if (x.t && !seen.has(x.t)) { seen.set(x.t, x.sub); fresh++; }
    if (!fresh || !wdScroll(it)) break;
    await sleep(300);
  }
  return [...seen].map(([t, sub]) => ({ t, sub }));
}
async function wdClickItem(t) {
  for (let n = 0; n < 25; n++) {
    const it = wdItems(), x = it.find(i => i.t === t);
    if (x) {
      const was = it.map(i => i.t).join('|'); realClick(wdHit(x.el));
      if (x.sub) await until(() => { const now = wdItems().map(i => i.t).join('|'); return now && now !== was; }, 5000); else await sleep(700);
      return true;
    }
    if (!it.length || !wdScroll(it)) return false;
    await sleep(300);
  }
  return false;
}
async function wdClear(box) { for (let n = 0; n < 6; n++) { const x = box.querySelector(aid('DELETE_charm')); if (!x) return; realClick(x); await sleep(450); } }
async function wdPick(box, path) {   // click through a prompt to one item and check that it is the one selected
  const auto = path[0][0] === '?' ? await wdPrompt(box, path[0].slice(1)) : (await wdPrompt(box), []);
  let ok = auto.length === 1 && squash(auto[0]) === squash(path[path.length - 1]);
  if (!ok) for (const t of path) { if (t[0] === '?') continue; ok = await wdClickItem(t); if (!ok) break; }
  await wdShut(box.querySelector('input:not([type="hidden"])') || box);
  const sel = wdSelected(box);
  if (ok && sel.length === 1 && squash(sel[0]) === squash(path[path.length - 1])) return sel[0];
  if (sel.length) await wdClear(box);   // never leave another item selected
  return '';
}
function hearScore(t, cat) {   // apply_workday.py hear_score: LinkedIn is where the applicant finds roles; never a recruiter, referral, event or university
  const l = String(t || '').trim().toLowerCase().replace(/^[^a-z0-9]+/, ''), c = String(cat || '').trim();
  if (!l) return 0;
  const bad = /recruit|inmail|message|referr|employee|learning|event|fair/.test(l);
  if (/\blinked ?in\b/.test(l) && !bad) return 120;
  if (/\blinked ?in\b/i.test(c) && !bad && /^(job (board|posting|post|ad)s?|posting|other|website)$/.test(l)) return 110;
  if (/^(online |internet )?(job ?boards?|job postings?|job post site|job sites?|job search (site|engine)s?|job boards?\/websites?|online job (board|posting)s?)$/.test(l) || /^job (adverts?|advertisements?|ads?)( ?\/ ?job ?boards?)?$/.test(l) || (/^(internet|online)\s*[-\u2013:\/]\s*job (boards?|sites?|search)/.test(l) && !bad)) return 60;
  if (/^(online |internet )?job ?(boards?|sites?|postings?)$/i.test(c) && /^other\b/.test(l)) return 55;
  if (/^social( media| networks?| networking( sites?)?)?$/.test(l)) return 50;
  if (/\bsocial (media|network)/.test(l) && !bad) return 45;
  if (/^browsing the internet$|^internet( search)?$|^online( search)?$/.test(l)) return 30;
  if (/^other\b|not listed/.test(l) && !/recruit|referr|employee|event/i.test(c)) return 20;
  return 0;
}
function hearCat(c) {   // which branches of a source tree may hold it
  if (/recruiter|referr|employee|event|fair|agency|universit|campus|school/i.test(c)) return 9;
  if (/linked ?in|social|job ?boards?|recruiting (boards?|sites?|websites?)|online job|job posting|internet|online/i.test(c)) return 0;
  if (/web|site|career|search/i.test(c)) return 1;
  if (/other/i.test(c)) return 2;
  return /job|posting|advert/i.test(c) ? 3 : 9;
}
const best = (texts, score) => { let k = -1, s = 0; texts.forEach((t, i) => { const v = score(t); if (v > s) { s = v; k = i; } }); return k; };
async function wdSource(box) {   // "How Did You Hear About Us?" as a tree
  await wdPrompt(box);
  const top = await wdLevel(); let b = { s: 0, path: null };
  const see = (t, path, cat) => { const s = hearScore(t, cat); if (s > b.s) b = { s, path }; };
  for (const x of top) if (!x.sub) see(x.t, [x.t]);
  if (b.s < 120) for (const c of top.filter(x => x.sub && hearCat(x.t) <= 3).sort((p, q) => hearCat(p.t) - hearCat(q.t))) {
    await wdPrompt(box); if (!await wdClickItem(c.t)) continue;
    for (const x of await wdLevel()) if (!x.sub) see(x.t, [c.t, x.t], c.t);
    if (b.s >= 120) break;
  }
  if (b.s < 110) {   // a long or oddly grouped tree: search it
    const auto = await wdPrompt(box, 'LinkedIn');
    if (auto.length) await wdClear(box);
    for (const t of auto.length ? auto : wdItems().filter(x => !x.sub).map(x => x.t)) if (hearScore(t) >= 110) see(t, ['?LinkedIn', t]);
  }
  if (!b.path) { await wdShut(box.querySelector('input') || box); return { texts: top.map(x => x.t) }; }
  return { texts: top.map(x => x.t), v: await wdPick(box, b.path) };
}
async function wdSearch(box, prefs, q, words) {   // a flat prompt: search for the answer, take the item that is exactly it
  let seen = [];
  for (const w of (words || prefs.slice(0, 3))) {
    const auto = await wdPrompt(box, w);
    if (auto.length) { if (prefs.some(p => squash(p) === squash(auto[0]))) { await wdShut(box.querySelector('input') || box); return { texts: auto, v: auto[0] }; } await wdClear(box); continue; }
    const it = wdItems().filter(x => !x.sub).map(x => x.t); seen = seen.concat(it);
    dbg('wd-search', w, qsa(aid('promptTitle')).filter(shown).map(txt).join('/'), it.slice(0, 6).join(' | '), wdItems().length);
    const t = it.find(x => prefs.some(p => squash(p) === squash(x))); if (!t) continue;
    if (await wdClickItem(t)) { await wdShut(box.querySelector('input') || box); const sel = wdSelected(box); if (sel.some(x => squash(x) === squash(t))) return { texts: it, v: t }; if (sel.length) await wdClear(box); }
  }
  await wdShut(box.querySelector('input') || box);
  return { texts: seen };
}
async function wdDate(box, mo, dy, yr) {
  let last = null;
  for (const [n, v] of [['Month', mo && String(mo).padStart(2, '0')], ['Day', dy && String(dy).padStart(2, '0')], ['Year', yr && String(yr)]]) {
    const i = box.querySelector(aid('dateSection' + n + '-input')); if (!i || !v) continue;
    setText(i, v, true); await sleep(120); last = i;
  }
  if (last) { L.leave(last, false); await sleep(250); }
  return wdValue({ box, kind: 'date' });
}
const TERMS_NEVER = /\barbitrat\w*|\bfinal and binding\b[^.]{0,80}\b(resolution|decision|determination|award|procedure)|\bbinding (dispute|grievance|resolution|alternative dispute)|waiv\w*[^.]{0,80}\b(jury|class[- ]action|collective action|right to (a )?(trial|sue))|jury[- ]trial waiver|class[- ]action waiver|\b(consent|agree|opt[- ]?in)\w*\b[^.]{0,200}\b((text|sms) messag\w*|sms)\b|\b((text|sms) messag\w*|sms)\b[^.]{0,200}\b(consent|agree|opt[- ]?in)/i;   // apply_workday.py TERMS_NEVER: these terms are the applicant's own decision
const WD_KEYS = [[/firstname$/i, 'first'], [/lastname$/i, 'last'], [/addressline1$/i, 'street'], [/(^|[-_])city$/i, 'city'], [/postalcode$/i, 'zip'], [/phonenumber$/i, 'phone']];
async function wdOne(f, rep) {
  const { box, id, kind, q } = f, low = q.toLowerCase();
  if (wdValue(f)) return 'had';
  if (NEVER_FILL.test(q)) return 'left';
  if (/(middlename|preferredcheck|addressline[2-9]|extension)$/i.test(id) || /^(phone )?extension\b|^middle name/.test(low)) return 'left';
  const hear = /(^|[-_])source$|sourceprompt/i.test(id) || L.HEAR_Q.test(q);
  const done = r => { if (r.v) { rep.filled.push([q, String(r.v).slice(0, 70)]); return 'filled'; } if ((r.texts || []).length) { rep.options[q] = r.texts.filter(Boolean).slice(0, 12); return 'left'; } return 'fail'; };
  const prefsFor = el => /disabilityForm$/i.test(id) ? ['English'] : /regionsubdivision1$/i.test(id) || /^county\b/.test(low) ? ['Santa Clara', 'Santa Clara County'] : /countryregion$/i.test(id) ? profilePrefs('state') : /^(country|countrydropdown)$/i.test(id) ? profilePrefs('country')
    : /check one of the boxes below|^disabilitystatus/i.test(q + ' ' + id) ? choicePrefs(null, 'Please check one of the boxes below:', rep) : choicePrefs(el, q, rep);
  if (kind === 'list') {
    const btn = box.querySelector('button[aria-haspopup="listbox"]');
    if (/phone(device)?type$/i.test(id) || /phone device type/.test(low)) return done(await wdList(btn, ts => { const g = ts.map((t, i) => [t, i]).filter(x => /mobile|cell/i.test(x[0]) && !/work|business|office|fax|pager/i.test(x[0])); const e = g.find(x => /^(personal )?(mobile|cell|cellular)( phone)?$/i.test(x[0])) || g[0]; return e ? e[1] : bestIndex(ts, ['Home', 'Personal']); }));
    if (hear) return done(await wdList(btn, ts => best(ts, t => hearScore(t))));
    const p = prefsFor(btn); if (!p) return 'left';
    return done(await wdList(btn, ts => bestIndex(mask(ts, q), p)));
  }
  if (kind === 'prompt') {
    if (/countryphonecode$/i.test(id)) return done(await wdSearch(box, ['United States of America (+1)', 'United States (+1)', 'USA (+1)', 'United States of America', 'United States'], q, ['United States']));
    if (hear) return done(await wdSource(box));
    if (/skills?$/i.test(id) || /add skills|^skills?\b/.test(low)) return 'left';
    const p = prefsFor(box.querySelector('input')); if (!p) return 'left';
    return done(await wdSearch(box, p, q));
  }
  if (kind === 'radio' || kind === 'checkbox') {
    const members = [...box.querySelectorAll('input[type="' + kind + '"]')], g = { kind, members, el: members[0], q, req: f.req, opts: members.map(optionLabel) };
    if (kind === 'radio') return await doRadios(g, rep);
    if (members.length === 1) {
      const all = g.opts[0] + ' ' + q;
      if (L.ACK.test(all) || /acceptterms/i.test(id)) {
        const w = clean(document.body.innerText).match(TERMS_NEVER);
        if (w) { rep.ask.push('Terms with "' + w[0].slice(0, 40) + '": read them, then tick the box yourself'); return 'left'; }
        if (/equivalent to (my|a) (handwritten|written) signature|same authority as my original signature/i.test(all) || L.ESIGN.test(all) || L.ESIGN.test(clean(document.body.innerText))) { rep.ask.push('Signature box (the terms call it your signature): read them, then tick it yourself: ' + all.slice(0, 60)); return 'left'; }
        if (/acceptterms/i.test(id) && !NO_AI_CERT.test(all)) { if (!await tick(members[0])) return 'fail'; rep.filled.push([q, 'checked']); return 'filled'; }
      }
    }
    return await doChecks(g, rep);
  }
  if (kind === 'date') {
    const iso = dateFor(/^date\s*$/i.test(q) ? 'signature date' : q, 'iso'); if (!iso) return 'left';
    const [y, m, d] = iso.split('-').map(Number), v = await wdDate(box, m, d, y); if (!v) return 'fail';
    rep.filled.push([q, v]); return 'filled';
  }
  const inp = box.querySelector('textarea, input:not([type="hidden"])');
  const k = (WD_KEYS.find(x => x[0].test(id)) || [])[1];
  if (k) {
    let v = profileValue(k); if (!v) { rep.setup = true; return 'left'; }
    if (k === 'phone') v = v.replace(/\D/g, '').slice(-10);
    setText(inp, v); await sleep(80); if (!clean(inp.value)) return 'fail';
    rep.filled.push([q, v.slice(0, 70)]); return 'filled';
  }
  if (/by typing (my|your)|typ(e|ing) (in )?(your|my) (full |legal )?name (as|to|below|here)/i.test(q)) { rep.ask.push('Signature: ' + q.slice(0, 70)); return 'left'; }
  if (/twitter|facebook|instagram|tiktok/i.test(q + ' ' + id)) return 'left';
  if (/numeric|currency/i.test(id) || inp.getAttribute('inputmode') === 'numeric' || box.querySelector('[data-automation-id*="numeric" i], [data-automation-id*="currency" i]')) {
    const v = textAnswer(inp, q, f.req, rep), n = v && String(v).match(/\d[\d,]*(\.\d+)?/); if (!n) return 'left';
    setText(inp, n[0].replace(/,/g, '')); await sleep(80); if (!clean(inp.value)) return 'fail';
    rep.filled.push([q, clean(inp.value)]); return 'filled';
  }
  return await doText({ el: inp, q, req: f.req }, rep);
}
const wdEntries = sec => qsa('[role="group"][aria-labelledby="' + sec + '-section"] [role="group"][aria-labelledby$="-panel"]').filter(shown);
let wdAdded = false;
async function wdHistory(rep) {   // My Experience: Workday reads the resume itself; here only an empty first entry (the applicant: "Employment info filling only hyperion AI")
  const sec = qsa('[role="group"][aria-labelledby="Work-Experience-section"]').find(shown); if (!sec) return;
  let ps = wdEntries('Work-Experience');
  if (!ps.length) {
    const add = sec.querySelector(aid('add-button')) || [...sec.querySelectorAll('button')].find(b => /^add\b/i.test(txt(b)));
    if (!add || wdAdded) return; wdAdded = true; realClick(add);
    await until(() => (ps = wdEntries('Work-Experience')).length, 3000); if (!ps.length) return;
    await sleep(400);
  }
  const by = {}; for (const f of wdScan(ps[0])) by[f.id.replace(/.*--/, '')] = f;
  const org = PROF.org || 'Hyperion AI', val = k => by[k] ? wdValue(by[k]) : '';
  if (val('companyName') && squash(val('companyName')) !== squash(org)) return;   // another employer, read from the resume: left as it is
  const put = async (k, v) => { if (!by[k] || val(k) || !v) return; const i = by[k].box.querySelector('textarea, input:not([type="hidden"])'); setText(i, v); await sleep(80); rep.filled.push(['Work history: ' + by[k].q, v.slice(0, 60)]); st(by[k].box).done = true; };
  const fresh = !val('companyName') && !val('jobTitle');
  await put('jobTitle', (pickText('your current title') || '').split(' / ')[0]); await put('companyName', org); await put('location', fresh ? 'Santa Clara, CA' : '');
  if (by.roleDescription && by.roleDescription.req) await put('roleDescription', pickText('Tell us about your most recent project'));
  for (const [k, m, y] of [['startDate', 1, 2023], ['endDate', 6, 2026]]) if (by[k] && !val(k)) { const v = await wdDate(by[k].box, m, null, y); if (v) rep.filled.push(['Work history: ' + by[k].q, v]); }
}
async function wdDegree(rep) {   // an Education entry that is already open and still empty (none is added)
  const p = wdEntries('Education')[0]; if (!p) return;
  const by = {}; for (const f of wdScan(p)) by[f.id.replace(/.*--/, '')] = f;
  const school = by.school || by.schoolName || by.schoolItem; if (!school || wdValue(school)) return;
  for (const f of [school, by.degree, by.fieldOfStudy]) if (f && !wdValue(f)) { try { if (await wdOne(f, rep) === 'filled') st(f.box).done = true; } catch (e) { dbg('wd-error', f.q, String(e).slice(0, 80)); } await sleep(150); }
  for (const [k, y] of [['firstYearAttended', 1991], ['lastYearAttended', 1995]]) if (by[k] && !wdValue(by[k])) { const v = await wdDate(by[k].box, null, null, y); if (v) rep.filled.push(['Education: ' + by[k].q, v]); }
}
async function wdPass(rep, record, skip, typing) {
  for (const el of qsa('input[type="file"]')) {   // the resume first: Workday reads it
    if (offLimits(el) || skip(el) || !(shown(el) || shown(el.parentElement) || shown(el.closest(aid('file-upload-drop-zone'))))) continue;
    let head = ''; for (let p = el.parentElement, n = 0; p && n < 8 && !head; p = p.parentElement, n++) { const h = p.querySelector('h2, h3, h4, legend, label'); if (h) head = txt(h); }
    if (/cover letter|certificat|transcript|portfolio|other doc/i.test(head) && !/resume|\bcv\b/i.test(head)) continue;
    if (qsa(aid('file-upload-item-name')).some(shown)) { record(el, 'had', 'Resume', false); continue; }
    const r = await doFile({ el, q: 'Resume/CV' }, rep); record(el, r, 'Resume/CV', false);
    if (r === 'filled') await until(() => qsa(aid('file-upload-successful') + ', ' + aid('file-upload-item-name')).some(shown), 12000);
    break;
  }
  if (typing()) return;
  await wdHistory(rep);
  await wdDegree(rep);
  const seen = new Set();
  for (let round = 0; round < 3; round++) {   // an answer can bring up another question
    const fs = wdScan().filter(f => !seen.has(f.box) && !/^(Work-Experience|Education|Certifications|Languages)$/.test(f.sec) && !/^(workExperience|education|certification|language)-?\d*--/i.test(f.id));
    if (!fs.length) break;
    for (const f of fs) {
      seen.add(f.box);
      if (typing()) return;
      if (skip(f.box) || !f.box.isConnected) continue;
      let r = 'left'; try { r = await wdOne(f, rep); } catch (e) { r = 'fail'; dbg('wd-error', f.q, String(e).slice(0, 80)); }
      dbg('wd', f.kind, f.id, f.q, r); record(f.box, r, f.q, f.req);
      await sleep(120);
    }
  }
}

// ---------------- one pass over the page ----------------
let busy = false, again = false, timer = 0, lastKey = 0, lastRep = null, runs = 0, lastSig = '', ownFocus = null, lastPath = '';
let saidNow = [];
const allLeft = new Map(), allAsk = new Set(), allFilled = [];
let resumeNote = '';
function looksLikeForm(fields) {
  let score = 0;
  for (const f of fields) {
    if (f.kind === 'file') score += 2;
    else if (/^(text|combo)$/.test(f.kind)) { const q = f.q != null ? f.q : (f.q = questionOf(f.el)); score += /^(first|last|name|email|phone)$/.test(labelKey(q) || attrKey(f.el, q)) ? 2 : 0.5; }
    else score += 0.25;
  }
  return score >= 3;
}
async function fill(opts = {}) {
  if (!pageOk()) return null;
  if (busy) { again = true; return null; }
  busy = true;
  const manual = !!opts.manual;
  const rep = { filled: [], ask: [], left: [], tech: [], options: {}, resume: '', setup: false, at: new Date().toISOString() };
  try {
    const rs = roots();
    if (WD && !wdOpen()) { busy = false; if (qsa('input[type="password"]').some(shown)) status('Workday needs its own account at each company: sign in or create one here. If it says your email is already in use, choose "Forgot your password?". Each step after that fills itself.'); return null; }
    let fields = WD ? [] : collect(rs);
    if (!WD && !opts.force && !looksLikeForm(fields)) { busy = false; if (manual) status('No application form found on this page yet.'); return null; }   // force: wellfound.js knows the modal is the form
    if (lastPath !== location.pathname) { lastPath = location.pathname; saidNow = []; allLeft.clear(); allAsk.clear(); allFilled.length = 0; filledTotal = 0; resumeNote = ''; }
    setupJob();
    if (manual) for (const f of fields.concat(WD ? wdScan().map(x => ({ el: x.box })) : [])) { const s = st(f.el); s.done = false; s.tries = 0; }
    const active = deepActive();
    const skip = el => { const s = st(el); return !manual && (s.done || s.tries >= 2 || el === active); };
    const record = (el, r, q, req) => {
      const s = st(el); s.tries++;
      if (r === 'filled') { s.done = true; allLeft.delete(q); }
      else if (r === 'had' || r === 'left') { s.done = true; if (r === 'left' && req && q) allLeft.set(q, el); else if (r === 'had') allLeft.delete(q); }
      else if (req && q) allLeft.set(q, el);
    };
    // 1) resume / cover letter first: a site that reads the resume fills fields from it
    let attached = false;
    for (const f of fields.filter(x => x.kind === 'file')) {
      if (skip(f.el)) continue;
      f.q = f.q || questionOf(f.el);
      const r = await doFile(f, rep); record(f.el, r, f.q, requiredOf(f.el));
      if (r === 'filled') attached = true;
    }
    if (attached) { await sleep(2500); fields = collect(roots()); }
    // 2) every other question, in page order
    const typing = () => !manual && Date.now() - lastKey < 1500;
    if (WD) { await wdPass(rep, record, skip, typing); if (typing()) again = true; }
    for (const f of fields) {
      if (typing()) { again = true; break; }
      if (!/^(text|date|select|combo|toggle)$/.test(f.kind) || skip(f.el)) continue;
      if (!f.el.isConnected) continue;
      if (f.kind === 'toggle') { f.q = toggleQuestion(f.el); const sv = toggleSelect(f.el); f.req = requiredOf(sv || f.el) || /[*✱]/.test((sv && sv.labels && sv.labels[0] && sv.labels[0].textContent) || ''); }
      f.q = f.q != null ? f.q : questionOf(f.el); f.req = f.req != null ? f.req : requiredOf(f.el);
      let r = 'left';
      try {
        if (f.kind === 'text') r = await doText(f, rep);
        else if (f.kind === 'date') r = await doDate(f, rep);
        else if (f.kind === 'select') r = await doSelect(f, rep);
        else if (f.kind === 'toggle') r = await doToggle(f.el, toggleSelect(f.el), f.q, rep);
        else r = await doCombo(f, rep);
      } catch (e) { r = 'fail'; }
      record(f.el, r, f.q, f.req);
    }
    for (const g of WD ? [] : groups(collect(roots()))) {
      if (typing()) { again = true; break; }
      if (skip(g.members[0])) continue;
      const gq = groupQuestion(g); g.q = gq.q; g.opts = gq.opts; g.req = g.members.some(m => requiredOf(m, g.q));
      let r = 'left';
      try { r = g.kind === 'radio' ? await doRadios(g, rep) : await doChecks(g, rep); } catch (e) { r = 'fail'; }
      for (const m of g.members) record(m, r, '', false);
      if (r !== 'filled' && r !== 'had' && g.req && g.q) allLeft.set(g.q, g.members[0]); else allLeft.delete(g.q);
    }
    const nowActive = deepActive();
    if (nowActive && nowActive === lastFocused && nowActive !== active) { try { nowActive.blur(); } catch (e) {} ownFocus = deepActive() === nowActive ? nowActive : null; }
    for (const q of rep.ask) allAsk.add(q.slice(0, 90));
    for (const x of rep.filled) allFilled.push(x);
    filledTotal = new Set(allFilled.map(x => x[0])).size;
    if ((rep.said || []).length) { saidNow = saidNow.filter(x => !rep.said.some(y => y[0] === x[0])).concat(rep.said); L.logSaid({ said: saidNow }); }   // several passes fill one form: keep all its written answers
    lastRep = rep; runs++;
    report(rep);
    return rep;
  } finally {
    busy = false;
    if (again) { again = false; schedule(1500); }
  }
}

// ---------------- panel ----------------
function el(tag, css, text) { const e = document.createElement(tag); if (css) e.style.cssText = css; if (text != null) e.textContent = text; return e; }
let P_ = null;
function panel() {
  if (P_ && P_.isConnected) return P_;
  const p = el('div', 'all:initial;position:fixed;left:14px;bottom:14px;z-index:2147483646;width:300px;max-height:60vh;overflow:auto;background:#0f172a;color:#e2e8f0;font:12.5px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;border-radius:10px;box-shadow:0 8px 24px rgba(0,0,0,.35);padding:10px 12px;box-sizing:border-box');
  p.id = PANEL_ID;
  const head = el('div', 'display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:4px');
  head.appendChild(el('b', 'font:600 13px system-ui,sans-serif;color:#e2e8f0', 'Job form filler'));
  const right = el('span', 'display:flex;gap:6px;align-items:center');
  right.appendChild(el('span', 'opacity:.6;font-size:10.5px', 'v' + L.VERSION));
  const min = el('button', 'all:initial;cursor:pointer;color:#e2e8f0;font:700 14px system-ui;padding:0 4px', '–'); min.type = 'button'; min.title = 'Minimize';
  right.appendChild(min); head.appendChild(right); p.appendChild(head);
  const body = el('div', ''); body.id = PANEL_ID + '-body';
  const stx = el('div', 'white-space:pre-wrap;word-break:break-word'); stx.id = PANEL_ID + '-status'; body.appendChild(stx);
  const btns = el('div', 'display:flex;gap:6px;flex-wrap:wrap;margin-top:8px');
  const bstyle = p2 => `all:initial;cursor:pointer;padding:5px 10px;border-radius:7px;font:600 12px system-ui,sans-serif;${p2 ? 'background:#22c55e;color:#052e16' : 'background:#334155;color:#e2e8f0'}`;
  const again_ = el('button', bstyle(true), 'Fill again'); again_.type = 'button'; again_.onclick = () => fill({ manual: true });
  const setupB = el('button', bstyle(false), 'Setup'); setupB.type = 'button';
  btns.appendChild(again_); btns.appendChild(setupB); body.appendChild(btns);
  const setup = el('div', 'display:none;margin-top:8px;gap:6px;flex-direction:column'); setup.id = PANEL_ID + '-setup';
  const m = L.me() || {};
  const inp = (label, k, type) => {
    const w = el('label', 'display:block;color:#e2e8f0;font:12px system-ui,sans-serif;margin-top:4px', label);
    const i = el('input', 'all:initial;display:block;box-sizing:border-box;width:100%;background:#fff;color:#0f172a;border-radius:5px;padding:3px 6px;font:12px system-ui,sans-serif;margin-top:2px');
    i.type = type || 'text'; if (k) i.value = m[k] || ''; i.dataset.k = k || ''; w.appendChild(i); setup.appendChild(w); return i;
  };
  const ie = inp('Email', 'email'), ip = inp('Phone', 'phone'), is = inp('Street address (optional)', 'street'), iz = inp('ZIP code (optional)', 'zip');
  const fr = inp('Resume (architect / engineer roles)', '', 'file'), fx = inp('Executive resume (CTO / VP / Head / Director)', '', 'file'), fc = inp('Cover letter file (optional)', '', 'file');
  [fr, fx, fc].forEach(x => { x.accept = '.pdf,.doc,.docx'; x.style.background = 'transparent'; x.style.color = '#e2e8f0'; });
  const save = el('button', bstyle(true) + ';margin-top:8px', 'Save'); save.type = 'button';
  const saved = el('div', 'opacity:.75;margin-top:4px;white-space:pre-wrap');
  const files = () => [['resume_main', 'Resume'], ['resume_exec', 'Executive resume'], ['cover', 'Cover letter']].map(([k, n]) => `${n}: ${(S.get(k) || {}).name || '-'}`).join('\n');
  saved.textContent = files();
  const readFile = i => new Promise(res => { const f = i.files && i.files[0]; if (!f) return res(null); const r = new FileReader(); r.onload = () => res({ name: f.name, type: f.type || 'application/pdf', b64: String(r.result).split(',')[1] }); r.readAsDataURL(f); });
  save.onclick = async () => {
    S.set('me', Object.assign({}, L.me() || {}, { email: ie.value.trim(), phone: ip.value.trim(), street: is.value.trim(), zip: iz.value.trim() }));
    for (const [i, k] of [[fr, 'resume_main'], [fx, 'resume_exec'], [fc, 'cover']]) { const f = await readFile(i); if (f && !S.set(k, f)) alert('Could not save ' + f.name + ' (too large for this browser storage).'); }
    saved.textContent = 'Saved.\n' + files();
  };
  setup.appendChild(save); setup.appendChild(saved); body.appendChild(setup);
  setupB.onclick = () => { setup.style.display = setup.style.display === 'none' ? 'flex' : 'none'; };
  p.appendChild(body);
  const setMin = on => { body.style.display = on ? 'none' : 'block'; p.style.width = on ? 'auto' : '300px'; min.textContent = on ? '+' : '–'; min.title = on ? 'Show' : 'Minimize'; S.set('gpanel_min', !!on); };
  min.onclick = () => setMin(body.style.display !== 'none');
  (document.body || document.documentElement).appendChild(p);
  setMin(!!S.get('gpanel_min', false));
  if (!(m.email && (S.get('resume_main') || S.get('resume_exec')))) setup.style.display = 'flex';
  P_ = p;
  return p;
}
function status(t) { try { panel().querySelector('#' + PANEL_ID + '-status').textContent = t; } catch (e) {} }
function stillEmpty() {   // required questions on the page that are still unanswered
  const out = [];
  for (const [q, e] of allLeft) {
    if (!e.isConnected || !(shown(e) || shown(e.parentElement))) { allLeft.delete(q); continue; }
    const aria = ariaAnswered(e), answered = aria != null ? aria : WDF.has(e) ? !!wdValue(WDF.get(e)) : e.tagName === 'SELECT' ? (e.selectedIndex >= 0 && !placeholderOpt(e.options[e.selectedIndex])) : /radio|checkbox/.test(e.type || '') ? !!(e.name && [...(e.form || document).querySelectorAll('input[name="' + CSS.escape(e.name) + '"]')].some(isOn)) || isOn(e) : !!comboValue(e) || !!clean(e.value || '');
    if (answered) { allLeft.delete(q); continue; }
    out.push(q);
  }
  return out;
}
function report(rep) {
  const left = stillEmpty();
  const lines = [`Filled ${filledTotal} field${filledTotal === 1 ? '' : 's'} - review, answer the rest, then submit.`];
  if (rep.resume) resumeNote = rep.resume;
  if (resumeNote) lines.push('Resume: ' + resumeNote);
  if (rep.setup) lines.push('Email / phone not set up yet: open Setup below.');
  if (allAsk.size) lines.push('For you: ' + [...allAsk].slice(0, 4).map(x => x.slice(0, 70)).join('; '));
  if (left.length) lines.push('Still empty (required): ' + left.slice(0, 6).map(x => x.slice(0, 60)).join('; ') + (left.length > 6 ? ` (+${left.length - 6} more)` : ''));
  lines.push('Never submitted for you: CAPTCHA, sign-in and Submit stay with you.');
  status(lines.join('\n'));
  try { window.__AKF_GLAST = { filled: allFilled.slice(), filledTotal, left, ask: [...allAsk], tech: rep.tech, options: rep.options, resume: resumeNote, runs, version: L.VERSION }; } catch (e) {}
}

// ---------------- watching the page (multi-step forms, late fields, single-page apps) ----------------
let dueAt = 0;
function schedule(ms) {
  ms = ms || 1200;
  if (timer && dueAt <= Date.now() + ms) return;   // a run is already due sooner
  clearTimeout(timer); dueAt = Date.now() + ms;
  timer = setTimeout(async () => {
    timer = 0;
    const a = deepActive();
    const typing = Date.now() - lastKey < 1500 || (a && a !== document.body && a !== ownFocus && a.matches && a.matches('input:not([type="checkbox"]):not([type="radio"]):not([type="file"]), textarea, select, [contenteditable="true"]') && !(P_ && P_.contains(a)));
    if (typing) return schedule(2000);   // the applicant is typing: wait
    await fill({ auto: true });
  }, ms);
}
function sig() { try { return location.href + '|' + collect(roots()).length; } catch (e) { return location.href; } }
function start() {
  if (/(^|\.)wellfound\.com$/.test(HOST)) { window.__AKF_GENERIC = { fill, last: () => lastRep, version: L.VERSION }; return; }   // Wellfound: no watching; wellfound.js calls fill() on the apply modal
  window.addEventListener('keydown', e => { if (e.isTrusted) lastKey = Date.now(); }, true);
  const auto = L.HAS_GM ? S.get('autofill', true) !== false : true;
  if (window.__AKF_LOADED) window.__AKF_LOADED.run = () => fill({ manual: true });
  window.__AKF_GENERIC = { fill, last: () => lastRep, version: L.VERSION };
  if (!auto) {   // the applicant switched automatic filling off (Setup on an Ashby page): fill on request only
    const t = setInterval(() => { if (pageOk() && looksLikeForm(collect(roots()))) { clearInterval(t); status('Automatic filling is off. Click "Fill again" to fill this form.'); } }, 3000);
    return;
  }
  schedule(1200);
  const mo = new MutationObserver(muts => {   // new or newly shown questions -> fill them (our own panel does not count)
    for (const m of muts) {
      const t = m.target;
      if (!t || t.nodeType !== 1 || (t.closest && t.closest('#' + PANEL_ID))) continue;
      if (m.type === 'childList') { for (const n of m.addedNodes) if (n.nodeType === 1 && (n.matches(FIELD_SEL) || n.querySelector(FIELD_SEL))) { schedule(); return; } }
      else if (t.matches(FIELD_SEL) || t.querySelector('input, select, textarea')) { schedule(); return; }
    }
  });
  try { mo.observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden', 'aria-hidden', 'style', 'class'] }); } catch (e) {}
  setInterval(() => { try { oracleNote(); } catch (e) {} const s = sig(); if (s !== lastSig) { lastSig = s; schedule(600); } }, 2500);   // changes inside shadow roots / route changes
}
start();
}
