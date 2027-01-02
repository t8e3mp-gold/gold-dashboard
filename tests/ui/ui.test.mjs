// Mobile UI test. Set DATA=<dir> to test freshly generated data (CI does). Needs: npm i playwright-core@1.65.1 and a Chrome install (CI has google-chrome).
import http from "node:http"; import fs from "node:fs"; import path from "node:path"; import { chromium } from "playwright-core";
const ROOT = path.resolve(process.argv[2] || "."); const DATA = path.resolve(process.env.DATA || path.join(ROOT, "data")); let fails = 0;
const ok = (c, m) => { console.log((c ? "PASS " : "FAIL ") + m); if (!c) fails++; };
const types = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json"};
const srv = http.createServer((q, r) => {
  const u = decodeURIComponent(q.url.split("?")[0]); const f = u.startsWith("/data/") ? path.join(DATA, u.slice(6)) : path.join(ROOT, "site", u === "/" ? "index.html" : u);
  if (!fs.existsSync(f)) { r.writeHead(404); return r.end(); } r.writeHead(200, { "content-type": types[path.extname(f)] || "text/plain" }); r.end(fs.readFileSync(f));
}).listen(0); const base = "http://127.0.0.1:" + srv.address().port + "/";
const b = await chromium.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox"] });
async function load(mutate, files, opts) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, deviceScaleFactor: 2, ...(opts || {}) }); const p = await ctx.newPage();
  if (mutate) await p.route("**/data/meta.json*", async rt => { const j = JSON.parse(fs.readFileSync(path.join(DATA, "meta.json"), "utf8")); mutate(j); rt.fulfill({ contentType: "application/json", body: JSON.stringify(j) }); });
  for (const [u, fn] of Object.entries(files || {})) await p.route("**/" + u + "*", async rt => {
    const j = JSON.parse(fs.readFileSync(path.join(DATA, path.basename(u)), "utf8")); fn(j); rt.fulfill({ contentType: "application/json", body: JSON.stringify(j) }); });
  await p.goto(base); await p.waitForSelector(".card"); return p;
}
// Freshness as the page must compute it: each module's newest record, then the newest and oldest of those across
// modules. Read from the data files, never from the build time in meta.json.
const HEAVY = ["forward-log", "forward-score", "forward-archive", "rec-log"];
function freshness() {
  const mj = JSON.parse(fs.readFileSync(path.join(DATA, "meta.json"), "utf8")); const per = [];
  for (const [id, m] of Object.entries(mj.modules)) {
    const ts = [];
    for (const o of m.outputs) { if (HEAVY.includes(o)) continue; const f = path.join(DATA, o + ".json"); if (!fs.existsSync(f)) continue;
      for (const r of (JSON.parse(fs.readFileSync(f, "utf8")).records || [])) if (r.fetched_at) ts.push(Date.parse(r.fetched_at)); }
    if (ts.length) per.push({ id, name: m.name_ar, frozen: m.status === "frozen", t: Math.max(...ts) });
  }
  return { per, newest: per.reduce((a, b) => (!a || b.t > a.t ? b : a), null), oldest: per.reduce((a, b) => (!a || b.t < a.t ? b : a), null),
    flagged: per.filter(x => Date.now() - x.t > 36e5), meta: mj };
}
const cairoOf = ms => { const o = {}; new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).formatToParts(new Date(ms)).forEach(x => { o[x.type] = x.value; }); return o.year + "-" + o.month + "-" + o.day + " " + o.hour + ":" + o.minute + ":" + o.second; };
// 1. fresh data: every card shows source, time, label, status; no overflow; timestamp not wrapped
let p = await load(null);
// open every section of every tab and collect what is on screen
async function collect(p) {
  const cards = [], x = { spark: 0, flowbars: 0, vprofile: 0, wrap: true, overflow: false, flowRects: [], profRects: [], sparkOk: true, secs: {}, heads: [] };
  for (const t of ["XAUT", "ETH", "SOL", "BNB", "journal", "reclog", "system"]) {
    await p.click('nav button[data-t="' + t + '"]'); await p.waitForTimeout(150);
    await p.$$eval("details.sec", ds => ds.forEach(d => { d.open = true; }));
    cards.push(...await p.$$eval(".card", cs => cs.map(c => c.innerText)));
    x.spark += await p.$$eval(".spark:not(.flowbars):not(.vprofile)", e => e.length);
    x.sparkOk = x.sparkOk && await p.$$eval(".spark:not(.flowbars):not(.vprofile)", e => e.every(s => s.querySelector("polyline").getAttribute("points").length > 100));
    x.flowbars += await p.$$eval(".flowbars", e => e.length); x.vprofile += await p.$$eval(".vprofile", e => e.length);
    x.flowRects.push(...await p.$$eval(".flowbars", e => e.map(s => s.querySelectorAll("rect").length))); x.profRects.push(...await p.$$eval(".vprofile", e => e.map(s => s.querySelectorAll("rect").length)));
    x.wrap = x.wrap && await p.$$eval(".src bdi", bs => bs.every(b => b.getClientRects().length === 1));
    x.overflow = x.overflow || !(await p.$eval("body", e => e.scrollWidth <= window.innerWidth));
    x.secs[t] = await p.$$eval("details.sec > summary", e => e.map(s => s.innerText)); x.heads.push(await p.$$eval(".head", e => e.map(h => h.innerText)));
  }
  return { cards, x };
}
const { cards, x: X } = await collect(p);
ok(cards.length > 0, "cards rendered (" + cards.length + ")");
ok(cards.every(t => t.includes("المصدر") && t.includes("الوقت") && t.includes("العمر") && /مقاس|محاكاة|حي|فرضية|ذكاء اصطناعي/.test(t) && /محدّثة|قديمة|مجمّدة/.test(t)), "every card has source, time, age, label and status");
ok(!X.overflow, "no horizontal overflow at 390px in any tab (all sections open)");
ok(X.wrap, "timestamps do not wrap");
{ const mj = JSON.parse(fs.readFileSync(path.join(DATA, "meta.json"), "utf8"));
  // The banner names the modules that need attention: failed ones and live ones whose data went stale.
  // A frozen record is neither, so it must not be expected there (and must not appear there).
  const flagged = Object.entries(mj.modules).filter(([, m]) => m.status === "failed" || m.status === "stale").map(([id]) => id);
  const frozenIds = Object.entries(mj.modules).filter(([, m]) => m.status === "frozen").map(([id]) => id);
  const bn = await p.$eval("#banner", e => e.hidden ? "" : e.innerText);
  ok((flagged.length === 0) === (bn === "") && (flagged.length === 0 || flagged.every(id => bn.includes(id))) && frozenIds.every(id => !bn.includes(id)),
    "banner matches the data (" + (flagged.length ? "names every failed or stale module: " + flagged.join(",") : "hidden, every module ok") + (frozenIds.length ? "; frozen kept out: " + frozenIds.join(",") : "") + ")"); }
{ const jc = cards.find(t => t.includes("دفتر صفقات الحساب التجريبي")) || "";
  const ag = Number((jc.match(/العمر: ([\d.]+)/) || [])[1]);
  // Assert where the age comes from, not how big it is: the card must read the journal's own record time, not the
  // build time, and a frozen record may sit past its max age without raising a banner. A magnitude bound here goes
  // red on its own as the clock moves.
  const tj = JSON.parse(fs.readFileSync(path.join(DATA, "trade-journal.json"), "utf8"));
  const ownH = (Date.now() - Date.parse(tj.records[0].fetched_at)) / 36e5;
  ok(jc.includes("الوقت") && ag > 24 && Math.abs(ag - ownH) < 2, "hand-written demo journal keeps its own timestamp and true age (" + ag.toFixed(1) + "h, its own record " + ownH.toFixed(1) + "h ago, not the build) with no banner"); }
{ // header freshness: the numbers describe the records, not the build
  const F = freshness(), gt = await p.$eval("#gen", e => e.innerText);
  ok(gt.includes("أحدث سجل في الوحدات") && gt.includes("أقدم سجل في الوحدات"), "header shows a newest-record line and an oldest-record line");
  ok(gt.includes(cairoOf(F.newest.t)) && gt.includes(cairoOf(F.oldest.t)), "header times are the newest (" + cairoOf(F.newest.t) + ") and oldest (" + cairoOf(F.oldest.t) + ") record times in the data");
  ok(!gt.includes("آخر تحديث للبيانات"), "the header no longer presents the build time as the data's last update");
  ok(gt.includes(F.flagged.length + " وحدة أحدث سجل فيها أقدم من ساعة") || (F.flagged.length === 0 && gt.includes("كل الوحدات أحدث سجل فيها أقل من ساعة")),
    "header count matches the modules whose newest record is over an hour old (" + F.flagged.length + ")");
  ok(F.flagged.length > 4 ? gt.includes("تبويب النظام") : F.flagged.every(x => gt.includes(x.name)),
    "header names the modules past an hour, or points at the system tab when there are many (" + F.flagged.length + ": " + F.flagged.map(x => x.id).join(",") + ")"); }
{ // every record five minutes old except one module at three hours: only that module is flagged, on its own cards
  const mj = JSON.parse(fs.readFileSync(path.join(DATA, "meta.json"), "utf8"));
  const near = new Date(Date.now() - 5 * 6e4).toISOString(), far = new Date(Date.now() - 3 * 36e5).toISOString();
  const files = {};
  for (const m of Object.values(mj.modules)) for (const o of m.outputs) {
    if (HEAVY.includes(o) || !fs.existsSync(path.join(DATA, o + ".json"))) continue;
    files["data/" + o + ".json"] = j => (j.records || []).forEach(r => { r.fetched_at = o === "price-spot" ? far : near; });
  }
  // The service worker takes control of a fresh page and its own fetches skip page routing, so block it here.
  p = await load(null, files, { serviceWorkers: "block" });
  const gt = await p.$eval("#gen", e => e.innerText);
  ok(gt.includes("1 وحدة أحدث سجل فيها أقدم من ساعة") && gt.includes(cairoOf(Date.parse(far))), "with one module forced 3h old and the rest fresh, the header counts exactly 1 and its oldest line is that record");
  await p.$$eval("details.sec", ds => ds.forEach(d => { d.open = true; }));
  const rows = await p.$$eval(".card", cs => cs.map(c => ({ t: c.querySelector("h2").innerText, m: c.innerText.includes("أقدم من ساعة") })));
  const ps = JSON.parse(fs.readFileSync(path.join(DATA, "price-spot.json"), "utf8")).records.filter(r => /XAUT/i.test(r.id));
  ok(rows.filter(r => r.m).length === ps.length && rows.filter(r => r.m).every(r => /XAUT/.test(r.t)),
    "the old module's own XAUT cards carry the أقدم من ساعة mark (" + rows.filter(r => r.m).map(r => r.t).join("، ") + ")");
  ok(rows.filter(r => !r.m).every(r => !/^(سعر |تغيّر 24)/.test(r.t)), "no card of a fresh module carries the mark (" + rows.filter(r => !r.m).length + " cards checked)");
  ok(await p.$eval("body", e => e.scrollWidth <= window.innerWidth), "freshness header: no horizontal overflow at 390px");
  await p.screenshot({ path: "/tmp/ui-freshness.png" }); }
ok(cards.length >= 55 && cards.some(c => c.includes("دفتر صفقات الحساب التجريبي")), "all 55 cards are reachable through the tabs (" + cards.length + ")");
ok(await p.$$eval("nav button", bs => bs.map(b => b.innerText).join(",") === "XAUT,ETH,SOL,BNB,دفتر الصفقات,سجل القرارات,النظام"), "tab row: XAUT, ETH, SOL, BNB, journal, then system");
const pc = cards.filter(t => t.startsWith("سعر "));
ok(pc.length === 4 && pc.every(t => t.includes("مطابقة") || t.includes("مصدر واحد")), "4 price cards, each shows a cross-check or a single-source warning");
const kc = cards.filter(t => t.startsWith("شموع"));
ok(kc.length === 8 && kc.every(t => t.includes("آخر إغلاق") && t.includes("الفرق الوسيط")), "8 candle cards, each with last close and cross-check");
ok(X.spark === 8 && X.sparkOk, "8 sparklines drawn");
const fc = cards.filter(t => t.startsWith("تدفق"));
ok(fc.length === 8 && fc.every(t => t.includes("الصافي") && t.includes("نسبة الشراء") && (t.includes("الفرق") || t.includes("بلا مطابقة"))), "8 flow cards: net delta, buy share, and a check or a no-check warning");
ok(X.flowbars === 8 && X.flowRects.every(n => n === 48), "8 delta bar charts of 48 bars");
const vc = cards.filter(t => t.startsWith("بروفايل الحجم"));
ok(vc.length === 8 && vc.every(t => t.includes("أكثر سعر تداولا") && t.includes("منطقة القيمة") && t.includes("تقدير")), "8 volume-profile cards: POC, value area, estimate disclaimer");
ok(X.vprofile === 8 && X.profRects.every(n => n === 60), "8 profile charts of 60 bins");
ok(pc.every(t => t.includes("لقطة محفوظة وليست حية")), "price cards are labelled as saved snapshots, not live");
ok(fc.every(t => t.includes("الساعة الجارية غير محسوبة")), "flow cards say the open hour is not counted");
ok(["XAUT", "ETH", "SOL", "BNB"].every(c => ["لقطة السعر", "الشموع", "التدفق", "بروفايل الحجم", "مؤشرات النية", "المستويات", "الاختبارات"].every(k => X.secs[c].some(s => s.includes(k)))), "each coin tab has price, candles, flow, profile, intent, recommendation and tests sections");
ok(X.heads[0].some(h => h.includes("XAUT") && h.includes("لا إشارة مقاسة") && h.includes("السعر الحي")), "XAUT header shows price slot and the measured state (no signal)");
ok(X.heads[6].some(h => h.includes("حالة النظام")) && cards.some(t => t.includes("سجل")), "system tab shows status and the cross-check log");
{ await p.click('nav button[data-t="system"]'); await p.waitForTimeout(250);
  const rows = await p.$$eval("#main .src", es => es.map(e => e.innerText));
  const mj2 = JSON.parse(fs.readFileSync(path.join(DATA, "meta.json"), "utf8"));
  const froz = Object.entries(mj2.modules).filter(([, m]) => m.status === "frozen").map(([id]) => id);
  // A module that is not ok must show its own last-real-event date and a reason it is not current, whichever
  // copy its own status maps to. Zero frozen modules is a valid state, not a failure.
  const utcOf = ts => "UTC " + new Date(ts).toISOString().slice(11, 19);
  const notOk = Object.entries(mj2.modules).filter(([, m]) => m.status !== "ok");
  const notOkRows = notOk.map(([, m]) => ({ m, row: rows.find(r => r.startsWith(m.name_ar + ": ")) || "" }));
  const reasonOk = ({ m, row }) =>
    m.status === "frozen" ? row.includes("مجمّدة") && row.includes("لا تتحدث")
    : m.status === "stale" ? row.includes("قديمة") && /قبل [\d.]+ ساعة، الحد [\d.]+ ساعة/.test(row)
    : m.status === "failed" ? row.includes("فشلت")
    : false;
  ok(notOkRows.length >= 1 && notOkRows.every(x => x.row && reasonOk(x) && (!x.m.last_ok || x.row.includes(utcOf(x.m.last_ok)))) && new Set(notOkRows.map(x => x.row)).size === notOk.length, "system tab: every module that is not ok shows its own last-real-event date and says why it is not current (" + notOkRows.filter(x => x.row && reasonOk(x)).length + " of " + notOk.length + ", " + froz.length + " frozen)");
  const bnEl = await p.$("#banner");
  const bnTxt = bnEl ? await bnEl.evaluate(e => e.innerText) : "";
  ok(froz.every(id => !bnTxt.includes(id)), "a frozen record stays out of the failure and stale banner");
  const rlRow = rows.find(r => r.includes("قرار لكل صفقة")) || "";
  const rlMod = mj2.modules["rec-log"];
  const rlNewest = JSON.parse(fs.readFileSync(path.join(DATA, "rec-log-summary.json"), "utf8")).records[0].value.last_decision_ts;
  const rlReason = rlMod.status === "frozen" ? rlRow.includes("مجمّدة") && rlRow.includes("لا تتحدث")
    : rlMod.status === "stale" ? rlRow.includes("قديمة") && /قبل [\d.]+ ساعة، الحد [\d.]+ ساعة/.test(rlRow)
    : rlMod.status === "failed" ? rlRow.includes("فشلت")
    : rlRow.includes("سليمة") && /قبل [\d.]+ ساعة، الحد [\d.]+ ساعة/.test(rlRow);
  ok(Date.parse(rlMod.last_ok) === Date.parse(rlNewest) && rlReason, "system tab: the decision log's age comes from its newest decision, not the build, and its row states why it is not current for its own status (last_ok equals the newest decision's own timestamp; status " + rlMod.status + ")"); }
{ const rl = cards.filter(t => t.includes("عدّادات القرارات"));
  ok(rl.length === 1 && rl[0].includes("عدّادات القرارات") && rl[0].includes("التعرض المفتوح") && rl[0].includes("لا يُعدّل بعد كتابته"), "rec-log tab: counters, open exposure and the append-only note");
  ok(rl[0].includes("كل الأرقام فوق من المسار الحقيقي وحده"), "rec-log counters name the live track and say nothing else is counted");
  await p.click('nav button[data-t="reclog"]'); await p.waitForTimeout(200);
  const hdr = await p.$$eval("table.jt:not(.rt) thead th", e => e.map(x => x.innerText));
  const rows = await p.$$eval("table.jt:not(.rt) tbody tr", e => e.map(x => x.innerText));
  const rhd = await p.$$eval("table.jt.rt thead th", e => e.map(x => x.innerText));
  const rrows = await p.$$eval("table.jt.rt tbody tr", e => e.map(x => x.innerText));
  ok(rhd.length === 8 && rhd[3].includes("صافي العائد") && rhd[5].includes("شراء واحتفاظ") && rhd[7].includes("فرق الهبوط"), "rec-log rule table has the 8 comparison columns");
  const byRule = JSON.parse(fs.readFileSync(path.join(DATA, "rec-log-summary.json"), "utf8")).records[0].value.by_rule;
  const verdictCell = b => b.scored < b.min_sample ? "لا بيانات (" + b.scored + " من " + b.min_sample + ")" : String(b.scored);
  ok(rrows.length >= 1 && rrows.length === byRule.length && byRule.every(b => { const row = rrows.find(r => r.includes(b.rules_version) && r.includes(b.symbol)) || ""; return row.includes(verdictCell(b)) && (b.scored >= b.min_sample || row.includes("من " + b.min_sample)); }), "rule table refuses a verdict below the sample floor: one row per rule, no verdict under " + (byRule[0] ? byRule[0].min_sample : "?") + " (" + rrows.length + " rows, " + byRule.filter(b => b.scored < b.min_sample).length + " below the floor)");
  ok(!/نسبة الصواب:/.test(await p.$eval("#main", e => e.innerText)), "hit rate is labelled a diagnostic, not headlined");
  ok(hdr.length === 8 && hdr[2].includes("التعرض") && hdr[6].includes("النتيجة"), "rec-log table has the 8 contract columns");
  ok(rows.length >= 1 && rows.every(r => /XAUT|BNB|ETH|SOL/.test(r) && /%/.test(r)), "rec-log table shows every recorded decision with its exposure (" + rows.length + " rows)");
  ok(await p.$eval("body", e => e.scrollWidth <= window.innerWidth), "rec-log: no horizontal overflow");
  await p.screenshot({ path: "/tmp/ui-reclog.png" }); }
{ // shadow track: its own block, never inside the live counters
  const liveN = JSON.parse(fs.readFileSync(path.join(DATA, "rec-log-summary.json"), "utf8")).records[0].value.counters.decisions;
  const ctx2 = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, deviceScaleFactor: 2, serviceWorkers: "block" });
  const p2 = await ctx2.newPage(); const errs = []; p2.on("pageerror", e => errs.push(e.message));
  await p2.route("**/data/rec-log-summary.json*", async rt => {
    const j = JSON.parse(fs.readFileSync(path.join(DATA, "rec-log-summary.json"), "utf8")); const v = j.records[0].value;
    v.shadow = [{ track: "shadow-b", decisions: 3, scored: 0, open: 3, rules_versions: ["shadow-b-2026-12-05"] }];
    v.note_shadow_ar = "مسار ظل: بلا رأس مال وبلا أوامر.";
    rt.fulfill({ contentType: "application/json", body: JSON.stringify(j) });
  });
  await p2.goto(base); await p2.waitForSelector(".card");
  await p2.click('nav button[data-t="reclog"]'); await p2.waitForTimeout(600);
  const t2 = await p2.$eval("#main", e => e.innerText);
  ok(errs.length === 0, "shadow block renders with no script error" + (errs.length ? ": " + errs[0] : ""));
  ok(t2.includes("مسار ظل") && t2.includes("shadow-b") && t2.includes("نسخة القواعد"), "shadow track is shown as its own separate block");
  const m2 = /قرارات مسجلة: (\d+)/.exec(t2);
  ok(m2 && Number(m2[1]) === liveN, "live counters still count only the live track (" + (m2 ? m2[1] : "?") + " = " + liveN + ", shadow 3 excluded)");
  await p2.screenshot({ path: "/tmp/ui-shadow.png" }); await ctx2.close(); }
{ const all = cards.join(" ").split("\n").filter(l => l.includes("المصدر")).join(" ").replace(/XAUT|BNB|ETH|SOL|USDT|UTC|\d|https?:\S+/g, ""); const m = all.match(/[A-Za-z]{3,}/g); ok(!m, "no Latin words left in card source lines" + (m ? ": " + [...new Set(m)].slice(0, 8).join(",") : "")); }
await p.click('nav button[data-t="XAUT"]'); await p.waitForTimeout(300);
await p.screenshot({ path: "/tmp/ui-fresh.png" });
// 2. forced stale data: banner and stale badge appear
p = await load(j => { j.generated_at = "2026-01-01T00:00:00Z"; });
ok(await p.$eval("#banner", e => !e.hidden && e.innerText.includes("قديمة")), "banner shows when data is older than 26h");
// 3. forced failed module: banner and warning on card
p = await load(j => { for (const m of Object.values(j.modules)) { m.status = "failed"; m.detail = "test"; } });
ok(await p.$eval("#banner", e => !e.hidden && e.innerText.includes("فشلت")), "banner shows when a module failed");
await p.$$eval("details.sec", ds => ds.forEach(d => { d.open = true; }));
ok((await p.$$eval(".card", cs => cs.map(c => c.innerText))).every(t => t.includes("تحذير")), "failed module warning on card");
await p.screenshot({ path: "/tmp/ui-failed.png" });
// 3b. data built for a newer page than the one loaded: tell the user to reload
p = await load(j => { j.app_version = 999; });
ok(await p.$eval("#banner", e => !e.hidden && e.innerText.includes("نسخة أحدث")), "banner shows when data expects a newer page version");
p = await load(null);
ok(await p.$eval("#banner", e => e.hidden || !e.innerText.includes("نسخة أحدث")), "no new-version banner when versions match");
// 4. phone clock 5 days wrong: ages must still be right (server time is used)
{ const ctx = await b.newContext({ viewport: { width: 390, height: 844 } });
  await ctx.addInitScript(() => { const o = Date.now; Date.now = () => o() - 5 * 864e5; });
  const q = await ctx.newPage(); await q.goto(base); await q.waitForSelector(".card");
  const txt = (await q.$$eval(".card", cs => cs.map(c => c.innerText))).join(" ");
  const age = Number((txt.match(/العمر: (-?[\d.]+)/) || [])[1]);
  ok(age >= 0 && age < 2, "age correct with a phone clock 5 days behind (age " + age + "h)");
  ok(await q.$eval("#banner", e => e.hidden || !e.innerText.includes("البيانات قديمة")), "no false stale banner with a wrong phone clock"); }
// 5. offline: service worker serves last data and says so
{ const ctx = await b.newContext({ viewport: { width: 390, height: 844 } }); const q = await ctx.newPage();
  await q.goto(base); await q.waitForSelector(".card"); await q.evaluate(() => navigator.serviceWorker.ready);
  await q.reload(); await q.waitForSelector(".card"); await q.waitForTimeout(500);
  await ctx.setOffline(true); await q.reload(); await q.waitForSelector(".card", { timeout: 8000 });
  ok(await q.$eval("#banner", e => !e.hidden && e.innerText.includes("غير متصل")), "offline: cards still shown with an offline banner");
  await q.screenshot({ path: "/tmp/ui-offline.png" }); }
async function tabsText(q, sel) { const out = []; for (const t of ["XAUT", "ETH", "SOL", "BNB"]) { await q.click('nav button[data-t="' + t + '"]'); await q.waitForTimeout(200); out.push(await q.$eval(sel, e => e.innerText)); } return out.join("\n"); }
// 6. live prices (browser-side): mocked exchanges
const BASE = { XAUT: 4000, BNB: 600, ETH: 3000, SOL: 150 };
async function liveCase(o) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, deviceScaleFactor: 2 }); const q = await ctx.newPage(); const hits = { binance: 0 };
  await q.route("**/data-api.binance.vision/**", r => { hits.binance++; if (o.binance === "451") return r.fulfill({ status: 451, body: "blocked" });
    r.fulfill({ contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify(Object.entries(BASE).map(([k, v]) => ({ symbol: k + "USDT", price: String(o.binance === "zero" ? 0 : v) }))) }); });
  await q.route("**/www.okx.com/**", r => { if (o.okx === "fail") return r.fulfill({ status: 500, body: "x" }); const id = new URL(r.request().url()).searchParams.get("instId").split("-")[0];
    r.fulfill({ contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify({ data: [{ last: String(BASE[id] * (o.okxMul && o.okxMul[id] || 1)) }] }) }); });
  await q.route("**/api.gateio.ws/**", r => { if (o.gate === "fail") return r.fulfill({ status: 500, body: "x" }); const id = new URL(r.request().url()).searchParams.get("currency_pair").split("_")[0];
    r.fulfill({ contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify([{ last: String(BASE[id]) }]) }); });
  await q.goto(base); await q.waitForSelector(".card"); await q.waitForTimeout(1500);
  return { q, hits, txt: await tabsText(q, "#live") };
}
{ const { q, hits, txt } = await liveCase({ okxMul: { XAUT: 1.001 } });
  ok(/XAUT\s*4000/.test(txt) && /ETH\s*3000/.test(txt) && txt.includes("حي") && txt.includes("متطابق") && txt.includes("باينانس"), "live: 4 prices shown, label live, source, cross-check matched");
  ok(await q.$eval("body", e => e.scrollWidth <= window.innerWidth), "live: no horizontal overflow");
  await q.screenshot({ path: "/tmp/ui-live.png" });
  await q.waitForTimeout(10500); ok(hits.binance >= 2, "live: polls again after about 10 s (requests: " + hits.binance + ")"); }
{ const { txt } = await liveCase({ okxMul: { XAUT: 1.02 } }); ok(txt.includes("تحذير فرق"), "live: a 2% source difference raises the warning"); }
{ const { txt } = await liveCase({}); ok(!/Binance|OKX|Gate/.test(txt) && txt.includes("بتوقيت القاهرة") && /UTC \d\d:\d\d:\d\d/.test(txt), "live: Arabic source names, Cairo time with UTC second"); }
// P9: a source that keeps failing is not hit every 10 s (30 s cool-down); prices still shown from the fallback
{ const { q, hits, txt } = await liveCase({ binance: "451" }); await q.waitForTimeout(25000); const t2 = await tabsText(q, "#live");
  ok(hits.binance <= 8 && /XAUT\s*4000/.test(t2), "P9: failing Binance is backed off (" + hits.binance + " requests in ~26 s, ticker plus order book, would be about 15 without back-off); price still shown"); }
{ const { txt } = await liveCase({ binance: "451" }); ok(/XAUT\s*4000/.test(txt) && txt.includes("أو كي إكس") && txt.includes("بديل"), "live: falls back to OKX when Binance answers 451"); }
{ const { txt } = await liveCase({ binance: "zero" }); ok(txt.includes("أو كي إكس") && !/XAUT\s*0\b/.test(txt), "live: a zero price from Binance is rejected"); }
{ const { txt } = await liveCase({ binance: "451", okx: "fail" }); ok(txt.includes("جيت") && /XAUT\s*4000/.test(txt), "live: falls back to Gate.io when Binance and OKX fail"); }
{ const { txt } = await liveCase({ binance: "451", okx: "fail", gate: "fail" }); ok(txt.includes("تعذّر جلب"), "live: all sources down shows a clear warning and no price"); }
// 7. order book (browser only): mocked depth
function book(mid, depth, bidMul, askMul) { const bids = [], asks = []; for (let i = 0; i < 100; i++) { bids.push([String((mid * (1 - 0.00002 * (i + 1))).toFixed(4)), String(depth * bidMul)]); asks.push([String((mid * (1 + 0.00002 * (i + 1))).toFixed(4)), String(depth * askMul)]); } return { bids, asks }; }
async function obCase(o) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, deviceScaleFactor: 2 }); const q = await ctx.newPage(); const mids = { XAUT: 4000, BNB: 600, ETH: 3000, SOL: 150 };
  const sym = u => (u.searchParams.get("symbol") || u.searchParams.get("instId") || u.searchParams.get("currency_pair")).split(/[-_]/)[0].replace("USDT", "");
  await q.route("**/data-api.binance.vision/api/v3/depth*", r => { if (o.binance === "451") return r.fulfill({ status: 451, body: "x" }); const u = new URL(r.request().url()); const s = sym(u);
    r.fulfill({ contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify(o.crossed ? { bids: [["101", "1"]], asks: [["100", "1"]] } : book(mids[s], 1, s === "XAUT" ? 3 : 1, 1)) }); });
  await q.route("**/data-api.binance.vision/api/v3/ticker/**", r => r.fulfill({ status: 500, body: "x" }));
  await q.route("**/www.okx.com/api/v5/market/books*", r => { if (o.okx === "fail") return r.fulfill({ status: 500, body: "x" }); const u = new URL(r.request().url()); const s = sym(u);
    r.fulfill({ contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify({ data: [book(mids[s], 1, 1, 1)] }) }); });
  await q.route("**/api.gateio.ws/api/v4/spot/order_book*", r => { if (o.gate === "fail") return r.fulfill({ status: 500, body: "x" }); const u = new URL(r.request().url()); r.fulfill({ contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify(book(mids[sym(u)], 1, 1, 1)) }); });
  await q.goto(base); await q.waitForSelector(".card"); await q.waitForTimeout(1500);
  return { q, txt: await tabsText(q, "#obook") };
}
{ const { q, txt } = await obCase({});
  ok(txt.includes("حي") && txt.includes("باينانس") && /XAUT/.test(txt) && txt.includes("نطاق"), "order book: 4 rows, label live, source, band shown");
  ok(/XAUT[\s\S]*?\+50%/.test(txt) && /BNB[\s\S]*?\+0%/.test(txt), "order book: imbalance computed (XAUT bids 3x asks = +50%, BNB equal = 0%)");
  ok(await q.$eval("body", e => e.scrollWidth <= window.innerWidth), "order book: no horizontal overflow");
  ok(txt.includes("اختلال الشراء/البيع") && txt.includes("فارق السعر بين أفضل شراء وأفضل بيع") && txt.includes("لا تقارن الأشرطة بين العملات"), "order book: imbalance, spread and per-coin band wording present");
  ok(!/Binance|OKX|Gate|UTC\s*\d{4}/.test(txt) && txt.includes("بتوقيت القاهرة") && /UTC \d\d:\d\d:\d\d/.test(txt), "order book: Arabic source names, Cairo time with UTC second");
  await q.screenshot({ path: "/tmp/ui-ob.png" }); }
{ const { txt } = await obCase({ binance: "451" }); ok(txt.includes("أو كي إكس") && txt.includes("بديل"), "order book: falls back to OKX"); }
{ const { txt } = await obCase({ binance: "451", okx: "fail" }); ok(txt.includes("جيت"), "order book: falls back to Gate.io"); }
{ const { txt } = await obCase({ crossed: true, okx: "fail", gate: "fail" }); ok(txt.includes("تعذّر جلب"), "order book: crossed or failed books are rejected with a clear warning"); }
// levels: hand-computed pick + distinct styles + legend (added with the levels feature)
{ const ctx = await b.newContext({ viewport: { width: 390, height: 844 } }); const q = await ctx.newPage(); await q.goto(base); await q.waitForSelector(".card");
  const r = await q.evaluate(() => typeof window.__levelPick);
  ok(r === "function", "levelPick exposed");
  const recOpen = await q.evaluate(() => { const d = [...document.querySelectorAll("details.sec")].find(x => x.querySelector("summary").innerText.includes("المستويات والمنطقة")); return d ? d.open : null; });
  ok(recOpen === true, "the analysis card is open on load, not hidden behind a collapsed summary line");
  const txt = await q.evaluate(() => document.body.innerText);
  ok(/المستويات/.test(txt), "levels section present");
  const n = await q.evaluate(() => document.querySelectorAll(".legend .lgi").length);
  ok(n === 9, "legend shows 9 distinct level styles (" + n + ")");
  const sty = await q.evaluate(() => new Set([...document.querySelectorAll(".ladder line")].map(l => l.getAttribute("stroke") + "|" + l.getAttribute("stroke-dasharray") + "|" + l.getAttribute("stroke-width"))).size);
  ok(sty >= 4, "ladder lines use several distinct color/dash styles (" + sty + ")");
  const ov = await q.evaluate(() => [...document.querySelectorAll("svg.ladder")].map(s => { const bs = [...s.querySelectorAll("text")].map(t => t.getBoundingClientRect()).sort((a, b) => a.top - b.top); let bad = 0; for (let i = 1; i < bs.length; i++) if (bs[i].top < bs[i - 1].bottom - 0.5) bad++; return bad; }));
  ok(ov.length > 0 && ov.every(n => n === 0), "ladder labels never overlap another label at 390px (" + ov.join(",") + " overlaps per chart)");
  await ctx.close(); }
// backtest section (added with R1): shown per coin, simulated, with out-of-sample and baseline numbers, Arabic source
{ const ctx = await b.newContext({ viewport: { width: 390, height: 844 } }); const q = await ctx.newPage(); await q.goto(base); await q.waitForSelector(".card");
  const txt = await q.evaluate(() => { document.querySelectorAll("details.sec").forEach(d => d.open = true); return document.body.innerText; });
  ok(/الاختبارات الرجعية \(محاكاة\)/.test(txt), "backtest section present");
  ok(/خارج العينة/.test(txt) && /بدون مستويات/.test(txt), "backtest shows out-of-sample and baseline");
  ok(!/لم يُبنَ بعد[^]{0,40}الاختبارات/.test(txt), "no backtest placeholder left");
  const srcs = await q.evaluate(() => [...document.querySelectorAll(".card")].filter(c => /الاختبار الرجعي/.test(c.innerText)).map(c => c.querySelector(".src:last-of-type") ? c.innerText : ""));
  ok(!/Binance public klines (backtest|history)/.test(txt) && txt.includes("ما بتتجابش لحظيا"), "backtest source translated to Arabic and says results are saved, not fetched live");
  await ctx.close(); }
// news section (R4): headlines with Cairo time, scheduled events, wait + possible leak/trap flags (mocked event in window), failed feed warning
{ const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: "block" }); const q = await ctx.newPage();
  await q.route("**/data/news.json*", async r => { const d = JSON.parse(fs.readFileSync(path.join(DATA, "news.json"), "utf8")); const now = Date.now();
    d.records.forEach(x => { x.value.stance.wait = true; x.value.stance.leak_trap = true; x.value.stance.move_in_atr = 3.5; x.value.stance.next_event = { title: "TEST EVENT", start: new Date(now + 3600e3).toISOString(), source: "BEA", time_assumed: false }; x.stats.feeds.ecb = { ok: false, error: "URLError" }; });
    r.fulfill({ contentType: "application/json", body: JSON.stringify(d) }); });
  await q.goto(base); await q.waitForSelector(".card");
  const txt = await q.evaluate(() => { document.querySelectorAll("details.sec").forEach(d => d.open = true); return document.body.innerText; });
  ok(/الأخبار والأحداث المجدولة/.test(txt), "news section present");
  ok(/احتمال تسريب أو فخ/.test(txt), "leak/trap flag shown when flagged");
  ok(/تحذير: مصادر لم تعمل/.test(txt) && /البنك المركزي الأوروبي/.test(txt), "failed feed is named, not hidden");
  ok(/الإصدار الرسمي تأكيد وليس أول إشارة/.test(txt), "official release is confirmation rule stated");
  ok(!/Al Jazeera RSS, Federal Reserve/.test(txt), "news source name translated");
  const hl = await q.evaluate(() => document.querySelectorAll(".card a[href^=http]").length); ok(hl >= 8, "headlines are links (" + hl + ")");
  await ctx.close(); }
// news impact (measured): sample size and fetch time next to the numbers, band shares, mixed label, latest rows with their own thresholds, not-measured list
{ const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: "block" }); const q = await ctx.newPage();
  await q.goto(base); await q.waitForSelector(".card");
  const txt = await q.evaluate(() => { document.querySelectorAll("details.sec").forEach(d => d.open = true); return document.body.innerText; });
  ok(/أثر الأخبار على السعر \(قياس\)/.test(txt), "news impact panel present");
  ok(/العينة: [\d,]+ صف قياس \| [\d,]+ خبرا مقاسا من [\d,]+ في الأرشيف، 8 صفوف لكل خبر مقاس/.test(txt) && /آخر التقاط/.test(txt), "impact sample size, measured count and fetch time sit with the numbers");
  ok(/الخلية: المرجع والأفق/.test(txt) && /بُني التجميع/.test(txt) && /أقصى معرّف صف/.test(txt), "per-cell aggregate carries its build time and the max row id it was computed from");
  ok(/وقت النشر \| 5 دقيقة: [\d,]+ صف مقاس/.test(txt) && /الوسيط بإشارته/.test(txt) && /المئينات المطلقة/.test(txt) && /الحركات السالبة: /.test(txt) && /الأساس: .*bl_gateio_v1/.test(txt), "each cell names its anchor, horizon, n, signed median, absolute percentiles, negative share and baseline id");
  ok(/^طبيعي: [\d,]+$/m.test(txt) && /^ملحوظ: [\d,]+$/m.test(txt) && !/الشرائح: /.test(txt), "one band per line, name and number on the same line, no combined band line");
  ok(/توزيع الحركة:[\s\S]{0,400}?\d+(\.\d+)?٪ \([\d,]+ صف\)/.test(txt), "band shares carry their row counts and an LTR percent sign");
  ok(/^ملحوظ\+قوي\+شديد \(فوق p50\): [\d.]+٪ \([\d,]+ صف\)$/m.test(txt) && /^قوي\+شديد \(فوق p90\): [\d.]+٪ \([\d,]+ صف\)$/m.test(txt) && /^شديد وحده \(فوق p99\): [\d.]+٪ \([\d,]+ صف\)$/m.test(txt), "every band share names the bands it sums, one per line");
  ok(/القراءة العملية:/.test(txt) && /من الوسيط العادي/.test(txt) && /معظم الحركة تكون حدثت قبل أن نرى الخبر/.test(txt), "the detection-anchor finding is stated up front, not buried");
  ok(/مقارنة بعتبات الأساس لنفس الأفق: p50 = [\d.]+×/.test(txt), "each cell shows its measured ratio to the baseline thresholds");
  ok(/مختلط: /.test(txt), "mixed aggregate is labelled mixed");
  ok(/قاعدة التصنيف:/.test(txt) && /حتى p99 = قوي/.test(txt), "band rule stated in words");
  ok(/عتبات الحركة العادية:/.test(txt) && /60 دقيقة:[\s\S]{0,80}?p50 = [\d.]+٪[\s\S]{0,40}?p90 = [\d.]+٪[\s\S]{0,40}?p99 = [\d.]+٪[\s\S]{0,40}?n = [\d,]+/.test(txt), "per-horizon p50/p90/p99 each named beside its value");
  const rows = await q.evaluate(() => [...document.querySelectorAll(".card .src")].filter(e => /× الأساس/.test(e.innerText)).length);
  ok(rows === 5, "five latest measured rows with their own thresholds (" + rows + ")");
  const p50n = await q.evaluate(() => [...document.querySelectorAll(".card .src")].filter(e => /× الأساس/.test(e.innerText) && /p50 = /.test(e.innerText)).length);
  ok(p50n === 5, "every measured row prints its p50 as well as p90 and p99 (" + p50n + ")");
  ok(/ما لم يُقس بعد:/.test(txt), "not-measured list shown");
  ok(await q.evaluate(() => document.body.scrollWidth <= window.innerWidth), "news impact panel does not overflow at 390px");
  await ctx.close(); }
// recommendation (R5): stance, reasons with numbers, conditional plans, A/B/C, honest gate; header uses it
{ const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: "block" }); const q = await ctx.newPage(); await q.goto(base); await q.waitForSelector(".card");
  const txt = await q.evaluate(() => { document.querySelectorAll("details.sec").forEach(d => d.open = true); return document.body.innerText; });
  ok(/المستويات والمنطقة وما يقيسه الاختبار \(فرضية\)/.test(txt), "levels section present");
 ok(/تحليل XAUT \(عرض فقط\)/.test(txt), "the coin card is titled as analysis, display only");
  ok(/لا ميزة مثبتة/.test(txt) && /الأسباب \(بالترتيب\)/.test(txt), "no-edge gate and reasons shown");
  ok(/منطقة مقاسة تحت السعر/.test(txt) && /حد إبطال القياس: تحت/.test(txt), "measured zone and its invalidation level shown");
  ok(!/خطة شراء|خطة بيع|منطقة دخول|أوامر تنفيذ/.test(txt), "no buy or sell call framing left on the page");
  ok(/أ: لمس الدعم/.test(txt) && /ب: /.test(txt) && /ج: /.test(txt), "the three measured cases shown");
  ok(!/لم تُبنَ بعد|لم يُبنَ بعد/.test(txt), "no 'not built yet' placeholders remain");
  ok(!/وحدات المستويات والأخبار والاختبار الرجعي \(computed|computed rules/.test(txt), "recommendation source translated");
  ok(/المستويات المقاسة حول السعر/.test(txt) && /حد إبطال القياس: تحت/.test(txt) && /أول مستوى هدف مقاس/.test(txt) && /العائد إلى المخاطرة بعد الرسوم/.test(txt), "zone, invalidation, first target and R:R are kept as information");
  ok(!/شرائح مقاسة فوق السعر/.test(txt) && !/القياس يفترض بقاء الباقي/.test(txt), "the sell-side tranche block and its hold instruction are gone");
  await ctx.close(); }
// engine card: the engine's own decision and its own scored result with their own times, and why nothing is newer
{ const eng = cards.find(t => t.includes("قرار المحرك ونتائجه")) || "";
  ok(eng.includes("آخر قرار كتبه المحرك") && eng.includes("نتيجته كما قيّمها المشغّل") && /وقت النتيجة:/.test(eng), "engine card carries the engine's own decision and its scored result, each with its own time");
  ok(/لا يوجد أحدث من كده/.test(eng), "engine card says why there is nothing newer than the last decision");
  ok(!/ملخص أرقام الحساب التجريبي يُكتب يدويا/.test(eng), "engine card does not present the hand-written journal summary as the engine's own output");
  const dm = cards.find(t => t.startsWith("نتائج الحساب التجريبي")) || "";
  ok(/يحسبه المشغّل من دفتر الصفقات/.test(dm), "the demo summary says it is computed by the pipeline from the journal"); }
// forward log (R6)
{ const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: "block" }); const q = await ctx.newPage(); await q.goto(base); await q.waitForSelector(".card");
  const txt = await q.evaluate(() => { document.querySelectorAll("details.sec").forEach(d => d.open = true); return document.body.innerText; });
  ok(/السجل الأمامي: ماذا حدث بعد التوصية/.test(txt), "forward-log section present");
  ok(/سُجّل: \d+ مرة/.test(txt) && /العينة الآن صغيرة/.test(txt), "forward-log counts and small-sample warning shown");
  ok(/الهدف المطلوب: نجاح 98%/.test(txt), "forward-log shows the 98% target it is measured against");
  await ctx.close(); }
// G1 drill: a 1% disagreement between price sources must show the warning pill on every price card (record forced through the page's real renderer)
{ const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: "block" }); const q = await ctx.newPage();
  await q.route("**/data/price-spot.json*", async rt => { const j = JSON.parse(fs.readFileSync(path.join(DATA, "price-spot.json"), "utf8")); for (const r of j.records) if (r.id.startsWith("price.") && r.checked_against) { r.checked_against.diff_pct = 1.0; r.checked_against.ok = false; } rt.fulfill({ contentType: "application/json", body: JSON.stringify(j) }); });
  await q.goto(base); await q.waitForSelector(".card");
  await q.evaluate(() => document.querySelectorAll("details.sec").forEach(d => d.open = true));
  let bad = 0; for (const t of ["XAUT", "ETH", "SOL", "BNB"]) { await q.click('nav button[data-t="' + t + '"]'); await q.waitForTimeout(150); await q.$$eval("details.sec", ds => ds.forEach(d => { d.open = true; })); bad += await q.$$eval(".pill.p-bad", e => e.filter(x => x.innerText.includes("فرق كبير")).length); }
  ok(bad === 4, "1% source disagreement shows the warning pill on all 4 price cards (" + bad + ")");
  await ctx.close(); }
await b.close(); srv.close(); process.exit(fails ? 1 : 0);
