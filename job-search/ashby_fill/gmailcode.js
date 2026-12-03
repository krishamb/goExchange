/* Greenhouse security codes from the applicant's own Gmail tab (added 2026-12-03; applicant: "use my gmail for any job code
 * like before and just keep applying them"). Greenhouse often answers a submitted application with "Enter the security code
 * sent to your email"; the code arrives as "Security code for your application to <Company>" from greenhouse-mail.io with
 * "Copy and paste this code into the security code field on your application: XXXXXXXX".
 * This runs on mail.google.com (top frame) and does NOTHING until the Greenhouse Click Run (ghrun.js) asks for a code
 * (storage key 'ghcode_req'). Then it searches this Gmail tab for Greenhouse code emails that arrived after the request
 * (Gmail's after:<epoch seconds>), reads the code from the message list (subject + preview line) and hands it back
 * ('ghcode'). It never opens, labels, deletes, archives or sends anything; the search is the only thing it changes, and the
 * tab goes back to where it was afterwards. Keep one Gmail tab open in the same Chrome during a Greenhouse run. */
function AKF_GMAILCODE(L) {
'use strict';
const S = L.S, sleep = L.sleep;
let TOP = true; try { TOP = window.top === window.self; } catch (e) { TOP = false; }
if (!TOP || location.hostname !== 'mail.google.com') return;
const RX = /security code field on your application:?\s*#?\s*([A-Za-z0-9]{6,12})\b/i;
const norm = s => String(s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]/g, '');
const SUFFIX = /(inc|llc|ltd|corp|corporation|co|company|technologies|technology|labs|ai|hq)$/;
const base = s => { let n = norm(s); for (let i = 0; i < 2; i++) n = n.replace(SUFFIX, ''); return n; };
async function serve(req) {
  const back = location.hash || '#inbox';
  const q = `from:greenhouse-mail.io "security code" after:${Math.floor((req.at - 90000) / 1000)}`;
  const go = () => { location.hash = '#search/' + encodeURIComponent(q).replace(/%20/g, '+'); };
  go();
  try {
    for (let i = 0; i < 45; i++) {   // up to ~2.5 min
      await sleep(3000);
      const cur = S.get('ghcode_req', null);
      if (!cur || cur.at !== req.at) return;   // the run moved on
      const rows = [...document.querySelectorAll('tr.zA')];
      const hits = [];
      for (const row of rows) {
        const t = (row.innerText || '').replace(/\s+/g, ' ');
        const m = t.match(RX); if (!m) continue;
        const subj = ((row.querySelector('.bog') || {}).textContent || t).replace(/^.*application to /i, '');
        hits.push({ code: m[1], subj });
      }
      if (hits.length) {
        const want = base(req.company);
        const pick = hits.find(h => want && (base(h.subj).includes(want.slice(0, 6)) || want.includes(base(h.subj).slice(0, 6)))) || hits[0];
        S.set('ghcode', { code: pick.code, at: Date.now(), req: req.at, subj: String(pick.subj).slice(0, 80) });
        return;
      }
      if (i % 5 === 4) { location.hash = '#inbox'; await sleep(1200); go(); }   // run the search again (new mail)
    }
  } finally { await sleep(1500); try { location.hash = back; } catch (e) {} }
}
(async () => {
  for (;;) {
    await sleep(2500);
    const r = S.get('ghcode_req', null);
    if (r && !r.served && Date.now() - r.at < 4 * 60000) { r.served = true; S.set('ghcode_req', r); try { await serve(r); } catch (e) {} }
  }
})();
}
