"use strict";
const APP_VERSION = 38; // bump when the page code changes; data files carry the version they expect
// Freshness is read from the records themselves. A module whose newest record is older than this is flagged.
const STALE_H = 1;
// All data is rendered with textContent only. No HTML from data files is ever injected.
const LABELS = {measured:"مقاس", simulated:"محاكاة", live:"حي", hypothesis:"فرضية", ai:"ذكاء اصطناعي"};
const $ = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
// Time: never trust the phone clock. Offset = server time (HTTP Date + Age headers) minus phone time.
let offsetMs = Number(localStorage.getItem("gd-offset") || 0), offline = false, bust = String(Math.floor(Date.now() / 6e4));
const nowMs = () => Date.now() + offsetMs;
const ageH = ts => (nowMs() - Date.parse(ts)) / 36e5;

// Cairo time first, UTC second (display only). Source names in Arabic for the Arabic UI.
const cairoFmt = new Intl.DateTimeFormat("en-GB", {timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23"});
function cairoStr(ms) { const o = {}; cairoFmt.formatToParts(new Date(ms)).forEach(x => { o[x.type] = x.value; }); return o.year + "-" + o.month + "-" + o.day + " " + o.hour + ":" + o.minute + ":" + o.second; }
const AR_MONTHS = ["يناير","فبراير","مارس","أبريل","مايو","يونيو","يوليو","أغسطس","سبتمبر","أكتوبر","نوفمبر","ديسمبر"];
function arDate(ms) { const o = {}; cairoFmt.formatToParts(new Date(ms)).forEach(x => { o[x.type] = x.value; }); const m = parseInt(o.month, 10); return parseInt(o.day, 10) + " " + (AR_MONTHS[m - 1] || o.month) + " " + o.year; }
function frozenLabel(mod) { const d = mod.frozen && mod.frozen.decision_date; return "مجمّد — قرار " + (d ? arDate(Date.parse(d)) : "8 ديسمبر 2026"); }
function timeEl(ms) { const f = document.createDocumentFragment(), x = $("bdi", null, cairoStr(ms)), u = $("bdi", null, "UTC " + new Date(ms).toISOString().slice(11, 19)); x.dir = "ltr"; u.dir = "ltr"; f.append(x, " بتوقيت القاهرة (", u, ")"); return f; }
const arSrc = t => String(t).replace(/Demo trader journal saved in this repo by hand, not fetched live/g, "دفتر صفقات الحساب التجريبي يُكتب يدويا في المستودع ولا يُجلب حيا").replace(/Demo summary computed by the pipeline from the demo trade journal \(the journal itself is written by hand\), not fetched live/g, "ملخص أرقام الحساب التجريبي يحسبه المشغّل من دفتر الصفقات، والدفتر نفسه يُكتب يدويا").replace(/Demo account summary numbers saved in this repo by hand, not fetched live/g, "ملخص أرقام الحساب التجريبي يُكتب يدويا في المستودع ولا يُجلب حيا").replace(/klines module \(Binance public data\), daily candles closed at 00:00 UTC/g, "وحدة الشموع (بيانات باينانس العامة)، شموع يومية تُقفل 00:00 UTC").replace(/1h candles, last hour of the same day/g, "شموع الساعة، آخر ساعة في نفس اليوم").replace(/recommendation and klines modules \(Binance public data\), scored on real later candles/g, "وحدتا التوصية والشموع (بيانات باينانس العامة)، وتُقيَّم بشموع حقيقية لاحقة").replace(/recommendation decision log, scored by the pipeline on the decision.s own venue/g, "سجل قرارات التوصية، ويقيّمه المشغّل على نفس منصة القرار").replace(/Al Jazeera RSS, Federal Reserve press RSS, ECB press RSS, Fed FOMC calendar, BEA release schedule/g, "خلاصات الجزيرة، بيانات الاحتياطي الفيدرالي والبنك المركزي الأوروبي، تقويم الفيدرالي، جدول مكتب التحليل الاقتصادي").replace(/levels, news and backtest modules \(computed rules, no AI\)/g, "وحدات المستويات والأخبار والاختبار الرجعي (قواعد محسوبة بدون ذكاء اصطناعي)").replace(/Binance public klines history \(downloaded earlier\); backtest results saved in this repo, not fetched live/g, "تاريخ شموع باينانس العامة (اتحمّل قبل كده)، ونتائج الاختبار الرجعي محفوظة في المستودع وما بتتجابش لحظيا").replace(/klines and volume-profile modules \(Binance public data\)/g, "وحدتا الشموع وبروفايل الحجم (بيانات باينانس العامة)").replace(/gd-news worker \(gap 1\+2\), public JSON endpoint/g, "عامل جمع الأخبار على كلاودفلير (نقطة بيانات عامة، مشروع الفجوتين 1 و2)").replace(/gd-news worker \(gap 1\+2\), public endpoint/g, "عامل جمع الأخبار على كلاودفلير (نقطة بيانات عامة، مشروع الفجوتين 1 و2)").replace(/Cross-check results of the other modules/g, "نتائج الفحص المتبادل للوحدات الأخرى").replace(/Runner system clock \(UTC\)/g, "ساعة جهاز التشغيل (UTC)").replace(/klines module 1h volume over the same whole hours/g, "حجم الساعة من وحدة الشموع على نفس الساعات الكاملة").replace(/klines and flow modules \(Binance\)/g, "وحدتا الشموع والتدفق (باينانس)").replace(/OKX spot candles/g, "شموع أو كي إكس الفورية").replace(/OKX spot tickers/g, "أسعار أو كي إكس الفورية").replace(/, 1m candles/g, "، شموع الدقيقة").replace(/\(taker buy volume\)/g, "(حجم الشراء المبادر)").replace(/Binance aggTrades summed for the last closed hour/g, "مجموع الصفقات المجمعة من باينانس لآخر ساعة مغلقة").replace(/klines module volume \(same exchange\)/g, "حجم وحدة الشموع (نفس المنصة)").replace(/taker buy volume/g, "حجم الشراء المبادر").replace(/aggTrades/g, "الصفقات المجمعة").replace(/Binance public data mirror/g, "مرآة بيانات باينانس العامة").replace(/Binance/g, "باينانس").replace(/OKX/g, "أو كي إكس").replace(/Gate\.io/g, "جيت").replace(/\bbinance\b/g, "باينانس").replace(/\bokx\b/g, "أو كي إكس").replace(/\bgate\b/g, "جيت").replace(/klines/g, "الشموع").replace(/flow/g, "التدفق");

async function getJSON(p, track) {
  const r = await fetch(p + "?v=" + bust, {cache: "no-store"});
  if (!r.ok) throw new Error(p + " " + r.status);
  if (r.headers.get("x-sw-cache")) offline = true;
  else if (track && r.headers.get("date")) {
    const srv = Date.parse(r.headers.get("date")) + 1000 * Number(r.headers.get("age") || 0);
    if (!isNaN(srv)) { offsetMs = srv - Date.now(); localStorage.setItem("gd-offset", String(offsetMs)); }
  }
  return r.json();
}

function badge(mod, rec) {
  const wrap = $("span");
  wrap.append($("span", "pill p-lbl", LABELS[rec.label] || rec.label));
  const a = ageH(rec.fetched_at);
  if (mod.status === "frozen") { wrap.append($("span", "pill p-lbl", frozenLabel(mod))); return {wrap, a}; }
  if (mod.status === "idle") { wrap.append($("span", "pill p-lbl", "خاملة")); return {wrap, a}; }
  const stale = a > rec.max_age_hours || mod.status !== "ok";
  wrap.append($("span", "pill " + (stale ? "p-bad" : "p-ok"), stale ? "قديمة" : "محدّثة"));
  return {wrap, a};
}

function candleView(cs) {
  const w = $("div"), last = cs[cs.length - 1], day = t => new Date(t).toISOString().slice(0, 10);
  w.append($("div", "val", "آخر إغلاق " + last[4] + " USDT"));
  const closes = cs.map(r => r[4]), lo = Math.min(...closes), hi = Math.max(...closes);
  const NS = "http://www.w3.org/2000/svg", svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 300 60"); svg.setAttribute("class", "spark"); svg.setAttribute("role", "img");
  const pl = document.createElementNS(NS, "polyline");
  pl.setAttribute("points", closes.map((v, i) => (i * 299 / (closes.length - 1)).toFixed(1) + "," + (58 - (v - lo) / ((hi - lo) || 1) * 56).toFixed(1)).join(" "));
  pl.setAttribute("fill", "none"); pl.setAttribute("stroke", "#D4AF37"); pl.setAttribute("stroke-width", "1.5");
  svg.append(pl); w.append(svg);
  const d = $("div", "src", "عدد الشموع المغلقة: " + cs.length + " | من "); const a = $("bdi", null, day(cs[0][0])); a.dir = "ltr";
  const b = $("bdi", null, day(last[0])); b.dir = "ltr"; d.append(a, " إلى ", b, " | أدنى إغلاق " + lo + " | أعلى إغلاق " + hi);
  w.append(d); return w;
}

function flowView(cs) {
  const w = $("div"), l = cs[cs.length - 1], fx = n => Number(n.toPrecision(6)).toString();
  const pct = l[1] ? l[2] / l[1] * 100 : 0;
  w.append($("div", "val", "الصافي (شراء - بيع): " + fx(l[4])));
  w.append($("div", "src", "آخر شمعة مغلقة: شراء " + fx(l[2]) + " | بيع " + fx(l[3]) + " | نسبة الشراء " + pct.toFixed(1) + "% | التراكمي (من بداية النافذة) " + fx(l[5])));
  const bars = cs.slice(-48), mx = Math.max(...bars.map(r => Math.abs(r[4]))) || 1;
  const NS = "http://www.w3.org/2000/svg", svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 300 60"); svg.setAttribute("class", "spark flowbars"); svg.setAttribute("role", "img");
  const z = document.createElementNS(NS, "line"); z.setAttribute("x1", 0); z.setAttribute("x2", 300); z.setAttribute("y1", 30); z.setAttribute("y2", 30); z.setAttribute("stroke", "#555"); svg.append(z);
  bars.forEach((r, i) => { const h = Math.abs(r[4]) / mx * 28, rc = document.createElementNS(NS, "rect"), bw = 300 / bars.length;
    rc.setAttribute("x", (i * bw + 0.5).toFixed(1)); rc.setAttribute("width", (bw - 1).toFixed(1)); rc.setAttribute("height", Math.max(h, 0.5).toFixed(1));
    rc.setAttribute("y", (r[4] >= 0 ? 30 - h : 30).toFixed(1)); rc.setAttribute("fill", r[4] >= 0 ? "#1f9d55" : "#d64545"); svg.append(rc); });
  w.append(svg);
  w.append($("div", "src", "أخضر = المشترون المبادرون أكثر، أحمر = البائعون المبادرون أكثر (آخر " + bars.length + " شمعة). بيانات باينانس فقط، وهي ليست نية المتداول. الشموع المغلقة فقط: الساعة الجارية غير محسوبة، لذلك قد يظهر البيع في ساعة أغلقت بينما السعر يصعد الآن."));
  return w;
}

function profileView(rec) {
  const rows = rec.value, st = rec.stats, w = $("div"), NS = "http://www.w3.org/2000/svg", H = 150, rh = H / rows.length;
  const mx = Math.max(...rows.map(r => r[2])) || 1, svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 300 " + H); svg.setAttribute("class", "spark vprofile"); svg.setAttribute("role", "img"); svg.style.height = "160px";
  rows.slice().reverse().forEach((r, i) => { const inVA = r[1] > st.val && r[0] < st.vah, isPoc = st.poc > r[0] && st.poc <= r[1] + 1e-9, bw = r[2] / mx * 290, rc = document.createElementNS(NS, "rect");
    rc.setAttribute("x", 0); rc.setAttribute("y", (i * rh).toFixed(2)); rc.setAttribute("width", bw.toFixed(1)); rc.setAttribute("height", (rh - 0.4).toFixed(2));
    rc.setAttribute("fill", isPoc ? "#D4AF37" : inVA ? "#8a7424" : "#3a3a3a"); svg.append(rc); });
  w.append($("div", "val", "أكثر سعر تداولا: " + Number(st.poc.toPrecision(7))));
  w.append(svg);
  w.append($("div", "src", "منطقة القيمة 70%: من " + Number(st.val.toPrecision(7)) + " إلى " + Number(st.vah.toPrecision(7)) + " | النطاق " + Number(st.price_low.toPrecision(7)) + " - " + Number(st.price_high.toPrecision(7)) + " | الشموع: " + st.bars_used + " (" + st.bar_size + ")" + (st.coverage_pct != null ? " | تغطية " + st.coverage_pct + "%" : " | تحذير: شموع ساعة فقط، تقريب خشن")));
  w.append($("div", "src", "تقدير: حجم كل شمعة موزّع بالتساوي على مدى سعرها، وليس صفقات فعلية. ذهبي = أكثر سعر تداولا، بني = منطقة القيمة."));
  return w;
}

function intentSizeView(rec) {
  const st = rec.stats, w = $("div"), f = x => Number(Number(x).toPrecision(5));
  w.append($("div", "val", "حصة الصفقات الكبيرة من الحجم: " + st.large_volume_share_pct + "%"));
  w.append($("div", "src", "الصفقات الكبيرة: " + st.large_trades + " من " + st.sample_trades + " صفقة (آخر " + st.window_hours + " ساعات) | صافي شراء الكبيرة: " + f(st.large_net_buy) + " | نسبة الشراء بين الكبيرة: " + st.large_buy_share_pct + "%"));
  w.append($("div", "src", "حجم الصفقة: الوسيط " + f(st.p50) + " | 90% " + f(st.p90) + " | حد الكبيرة (99%) " + f(st.p99_threshold) + " | المتوسط " + f(st.mean_size)));
  w.append($("div", "src", "فرضية وليست نية: الصفقة الكبيرة قد تكون أمرا مقسما أو روبوتا، والحد 99% اختياري. لا تعتمد عليها قبل اختبار خارج العينة."));
  return w;
}
function intentDivView(rec) {
  const v = rec.value, h = rec.stats, w = $("div"), AR = {"no divergence": "لا يوجد تباعد", "price up while net taker flow is selling": "السعر صاعد بينما صافي المشترين الفعليين سالب (بيع)", "price down while net taker flow is buying": "السعر هابط بينما صافي المشترين الفعليين موجب (شراء)"};
  w.append($("div", "val", AR[v.state] || v.state));
  w.append($("div", "src", "آخر " + v.window_hours + " ساعات: تغير السعر " + v.price_change_pct + "% | صافي الدلتا " + v.net_delta_pct_of_volume + "% من الحجم"));
  w.append($("div", "src", "التاريخ (" + h.history_hours + " ساعة): " + h.past_events + " حالة سابقة" + (h.past_events ? "، تبعت الدلتا في " + h.next_window_followed_delta_direction + " (" + h.hit_rate_pct + "%، مجال 95%: " + h.ci95_low_pct + "-" + h.ci95_high_pct + "%) مقابل 50% للعملة" : "") + " | " + (h.reading === "no evidence" ? "لا دليل" : "المجال يستبعد 50% لكن غير مثبت")));
  w.append($("div", "src", "فرضية: عينة صغيرة وغير مختبرة خارج العينة."));
  return w;
}

function xcheckView(rec) {
  const st = rec.stats, w = $("div"), G = {price: "الأسعار", kline: "الشموع", flow: "التدفق", profile: "بروفايل الحجم", other: "أخرى"};
  w.append($("div", "val", "فحوصات مسجلة: " + st.checks_total + " | إنذارات: " + st.flagged_total));
  w.append($("div", "src", "عدد مرات التحديث المسجلة: " + st.runs + " (نحتفظ بآخر " + st.kept + ")"));
  Object.entries(st.groups).forEach(([k, g]) => w.append($("div", "src", (G[k] || k) + ": " + g.checks + " فحص | أكبر فرق حقيقي " + g.max_diff_pct + "% | متوسط " + g.mean_diff_pct + "% | إنذارات " + g.flagged)));
  w.append($("div", "src", "الغرض: التفريق بين فحص هادئ (فروق صغيرة دائما) وفحص ميت (لا يسجل شيئا). الإنذار يظهر عندما يتجاوز الفرق حد الفحص."));
  return w;
}

const LV = {
  res: {c: "#e5534b", w: 2, d: "", n: "مقاومة"}, resS: {c: "#e5534b", w: 5, d: "", n: "مقاومة أقوى"},
  sup: {c: "#2ea043", w: 2, d: "", n: "دعم"}, supS: {c: "#2ea043", w: 5, d: "", n: "دعم قوي"},
  watch: {c: "#D4AF37", w: 3, d: "7 4", n: "رقم المراقبة"}, bounce: {c: "#1fb6c9", w: 2, d: "2 3", n: "منطقة ارتداد"},
  form: {c: "#a371f7", w: 3, d: "9 3 2 3", n: "ارتداد يتشكل"}, wall: {c: "#f0883e", w: 2, d: "1 3", n: "جدار أوامر حي"}, px: {c: "#ffffff", w: 1.5, d: "", n: "السعر"}};
const NSv = "http://www.w3.org/2000/svg", svgEl = (t, a) => { const e = document.createElementNS(NSv, t); Object.entries(a).forEach(([k, v]) => e.setAttribute(k, v)); return e; };
function lvSample(k) { const sv = svgEl("svg", {viewBox: "0 0 34 10", width: 34, height: 10, class: "lvs"}); sv.append(svgEl("line", {x1: 1, x2: 33, y1: 5, y2: 5, stroke: LV[k].c, "stroke-width": Math.min(LV[k].w, 5), "stroke-dasharray": LV[k].d})); return sv; }
function legendView() { const g = $("div", "legend"); ["res", "resS", "sup", "supS", "watch", "bounce", "form", "wall", "px"].forEach(k => { const i = $("span", "lgi"); i.append(lvSample(k), LV[k].n); g.append(i); }); return g; }
function ladder(items, price, f) {
  // items: [{k, lo, hi}] ; horizontal lines on a price axis (display only).
  // Labels sit in a left gutter, one per price, pushed apart when prices crowd together: at 390px several
  // levels can share one price and their labels used to print on top of each other. A price that carries more
  // than one level gets a single label with its names on a second line, and a moved label keeps a leader line
  // back to its own level.
  const SHRT = {res: "مقاومة", resS: "مقاومة أقوى", sup: "دعم", supS: "دعم قوي", watch: "رقم المراقبة", bounce: "ارتداد", form: "يتشكل", wall: "جدار", px: "السعر"};
  const all = items.concat([{k: "px", lo: price, hi: price}]), mn = Math.min(...all.map(x => x.lo)), mx = Math.max(...all.map(x => x.hi)), pad = (mx - mn) * 0.06 || 1;
  const H = 210, GUT = 132, X0 = GUT + 8, top = 12, bot = H - 6;
  const y = v => top + (1 - (v - (mn - pad)) / ((mx + pad) - (mn - pad))) * (bot - top);
  const sv = svgEl("svg", {viewBox: "0 0 300 " + H, class: "ladder", role: "img", direction: "ltr"});
  const rows = all.slice().sort((a, b) => b.hi - a.hi).map(it => ({it, mid: (it.lo + it.hi) / 2, yy: y((it.lo + it.hi) / 2)}));
  const groups = [];
  rows.forEach(r => { const g = groups[groups.length - 1];
    if (g && Math.abs(g.mid - r.mid) <= g.mid * 2e-5) g.items.push(r.it); else groups.push({mid: r.mid, yy: r.yy, items: [r.it]}); });
  groups.forEach(g => { g.h = g.items.length > 1 ? 30 : 16; });
  let prev = top - 4;
  groups.forEach(g => { g.ly = Math.max(g.yy - 3, prev); prev = g.ly + g.h; });
  const lastg = groups[groups.length - 1];
  if (lastg && lastg.ly + lastg.h > bot) { const over = lastg.ly + lastg.h - bot; groups.forEach(g => { g.ly -= over; }); }
  groups.forEach(g => {
    const st = LV[g.items[0].k];
    g.items.forEach(it => { const sx = LV[it.k], yy = y((it.lo + it.hi) / 2);
      if (it.k === "bounce" || it.lo !== it.hi) sv.append(svgEl("rect", {x: X0, y: y(it.hi), width: 300 - X0, height: Math.max(y(it.lo) - y(it.hi), 3), fill: sx.c, opacity: 0.18}));
      sv.append(svgEl("line", {x1: X0, x2: 300, y1: yy, y2: yy, stroke: sx.c, "stroke-width": sx.w, "stroke-dasharray": sx.d})); });
    if (Math.abs(g.ly - (g.yy - 3)) > 0.6) sv.append(svgEl("line", {x1: GUT, x2: GUT, y1: g.yy, y2: g.ly + (g.h > 16 ? 13 : 1), stroke: st.c, "stroke-width": 1, opacity: 0.45}));
    const t1 = svgEl("text", {x: 2, y: g.ly + 1, fill: st.c, "font-size": 9.5, "font-weight": "bold"});
    t1.textContent = f(g.items[0].k === "px" ? price : g.mid) + (g.items.length > 1 ? "" : "  " + SHRT[g.items[0].k]);
    sv.append(t1);
    if (g.items.length > 1) { const t2 = svgEl("text", {x: 2, y: g.ly + 15, fill: st.c, "font-size": 8.5}); t2.textContent = g.items.map(it => SHRT[it.k]).join("، "); sv.append(t2); }
  });
  return sv;
}

// Pure function (tested): choose what to show from the zones relative to a price. Display only, no new numbers are invented.
function levelPick(zones, price) {
  const above = zones.filter(z => z.mid > price).sort((x, y) => x.mid - y.mid), below = zones.filter(z => z.mid < price).sort((x, y) => y.mid - x.mid);
  const near = (z) => Math.abs(z.mid - price) / price * 100 <= 5;
  const best = (arr, cmp) => arr.filter(near).sort(cmp)[0] || null;
  const res1 = above[0] || null, sup1 = below[0] || null;
  const resStrong = best(above, (x, y) => y.strength - x.strength || x.mid - y.mid), supStrong = best(below, (x, y) => y.strength - x.strength || y.mid - x.mid);
  const ratio = z => z.bounces / z.episodes;
  const bounce = best(below.filter(z => z.episodes >= 3), (x, y) => ratio(y) - ratio(x) || y.episodes - x.episodes);
  const all = zones.slice().sort((x, y) => Math.abs(x.mid - price) - Math.abs(y.mid - price));
  return {res1, resStrong, sup1, supStrong, bounce, watch: all[0] || null};
}
function levelsView(rec, sym) {
  const w = $("div"); w.dataset.levels = "1";
  const draw = () => {
    const v = rec.value, lp = live.ok && live.ok.prices[sym], price = lp || v.price_ref, pk = levelPick(v.zones, price), f = n => Number(Number(n).toPrecision(7));
    const dist = z => ((z.mid - price) / price * 100);
    const line = (title, z, k) => { const d = $("div", "lvl"); d.style.borderInlineStartColor = LV[k].c; d.style.borderInlineStartWidth = Math.min(LV[k].w, 5) + "px"; d.style.borderInlineStartStyle = LV[k].d ? (LV[k].d.length > 3 ? "dashed" : "dotted") : "solid"; d.append($("b", null, title + ": ")); d.firstChild.style.color = LV[k].c;
      if (!z) { d.append("لا يوجد قريب ضمن 5%"); return d; }
      const rg = z.lo === z.hi ? String(f(z.mid)) : f(z.lo) + " - " + f(z.hi), b = $("bdi", "val2", rg); b.dir = "ltr"; d.append(b);
      d.append(" (" + (dist(z) >= 0 ? "+" : "") + dist(z).toFixed(2) + "%)");
      d.append($("div", "src", "عينة: " + z.episodes + " لمسة سابقة، ارتد منها " + z.bounces + " | مصادر: " + z.why.slice(0, 3).join("، "))); return d; };
    w.replaceChildren();
    w.append($("div", "src", "السعر المرجعي: " + (lp ? "الحي " : "آخر شمعة ساعة ") + f(price)));
    const its = []; const add = (k, z) => { if (z) its.push({k, lo: z.lo, hi: z.hi}); };
    add("watch", pk.watch); add("res", pk.res1); add("resS", pk.resStrong); add("sup", pk.sup1); add("supS", pk.supStrong); add("bounce", pk.bounce);
    if (v.forming) its.push({k: "form", lo: v.forming.zone_mid, hi: v.forming.zone_mid});
    const ob0 = ob.ok && ob.ok.m[sym]; if (ob0) { if (ob0.bidWall) its.push({k: "wall", lo: ob0.bidWall.p, hi: ob0.bidWall.p}); if (ob0.askWall) its.push({k: "wall", lo: ob0.askWall.p, hi: ob0.askWall.p}); }
    w.append(ladder(its, price, f), legendView());
    if (pk.watch) w.append(line("رقم المراقبة (الأقرب للسعر)", pk.watch, "watch"));
    w.append(line("أقرب مقاومة", pk.res1, "res")); if (pk.resStrong && pk.resStrong !== pk.res1) w.append(line("مقاومة أقوى (ضمن 5%)", pk.resStrong, "resS"));
    w.append(line("أقرب دعم", pk.sup1, "sup")); if (pk.supStrong && pk.supStrong !== pk.sup1) w.append(line("دعم قوي (ضمن 5%)", pk.supStrong, "supS"));
    w.append(line("منطقة ارتداد محتملة (أفضل نسبة ارتداد سابقة، 3 لمسات فأكثر)", pk.bounce, "bounce"));
    const fm = v.forming; const fd = $("div", "lvl"); fd.style.borderInlineStartColor = LV.form.c; fd.style.borderInlineStartWidth = "3px"; fd.style.borderInlineStartStyle = "dashed"; fd.style.color = LV.form.c; fd.textContent = (fm ? "ارتداد يتشكل: " + (fm.side === "support" ? "السعر لمس منطقة دعم قرب " : "السعر لمس منطقة مقاومة قرب ") + f(fm.zone_mid) + " وأغلق بعيدا عنها في آخر 3 شموع ساعة (وصف لما حدث، ليس توقعا)" : "ارتداد يتشكل: لا يوجد الآن"); w.append(fd);
    const o = ob.ok && ob.ok.m[sym];
    if (o && (o.bidWall || o.askWall)) { const wl = (t, x) => x ? t + " " + f(x.p) + " (" + x.dist.toFixed(2) + "% بعيدا، " + x.x.toFixed(1) + " ضعف المعتاد)" : ""; w.append($("div", "src", "جدران أوامر حية (حي، قد تُلغى في أي لحظة): " + [wl("شراء", o.bidWall), wl("بيع", o.askWall)].filter(Boolean).join(" | "))); }
    w.append($("div", "src", "فرضيات من الماضي: مستويات من بروفايل الحجم والقمم والقيعان، عدد اللمسات والارتداد عينات صغيرة، ولم تُختبر خارج العينة. ليست توقعا ولا نصيحة."));
  };
  draw(); const key = () => (live.ok ? live.ok.prices[sym] : "") + "|" + (ob.ok ? ob.ok.at : "");
  let last = key(); const t = setInterval(() => { if (!w.isConnected) { clearInterval(t); return; } const k = key(); if (k !== last) { last = k; draw(); } }, 2000);
  return w;
}
window.__levelPick = levelPick;

function backtestView(rec) {
  const w = $("div"), v = rec.value, st = rec.stats, pc = x => (x * 100).toFixed(1) + "%", sg = x => (x > 0 ? "+" : "") + x.toFixed(2) + "%";
  w.append($("div", "src", "محاكاة على بيانات الماضي (شراء فقط، سبوت، رسوم وانزلاق " + (st.fee_per_side * 100 + st.slippage_per_side * 100).toFixed(2) + "% لكل جانب). الاختيار على أول " + Math.round(st.split * 100) + "% من الوقت والقياس على الباقي (خارج العينة). فرضية وليست توصية."));
  w.append($("div", "src", "عدد الشموع: " + st.candles + " (ساعة) من " + cairoStr(st.from) + " إلى " + cairoStr(st.to) + " بتوقيت القاهرة."));
  let any = false;
  Object.entries(v.strategies).forEach(([k, r]) => {
    const o = r.out_of_sample, b = r.baseline_oos_same_exits, d = $("div", "lvl"); d.append($("b", null, (v.names[k] || k) + ": "));
    if (!o || !o.trades) { d.append("لا صفقات كافية للاختيار"); w.append(d); return; }
    const pos = o.avg_net_per_trade_pct > 0; any = any || pos;
    d.style.borderInlineStartColor = pos ? "#2ea043" : "#e5534b"; d.style.borderInlineStartWidth = "4px";
    d.append("صفقات " + o.trades + " | نسبة النجاح " + pc(o.win_rate) + " (نطاق 95%: " + pc(o.win_rate_ci95[0]) + " إلى " + pc(o.win_rate_ci95[1]) + ") | صافي الصفقة بعد الرسوم " + sg(o.avg_net_per_trade_pct) + " | أقصى سحب " + o.max_drawdown_pct + "% | بدون مستويات (نفس الخروج) " + sg(b.avg_net_per_trade_pct));
    const e = $("div", "src", "خروج مختار: هدف " + (r.chosen.tp * 100) + "%، وقف " + (r.chosen.sl * 100) + "%" + (r.chosen.tranche ? "، شريحتان" : "") + " | صافي داخل العينة " + sg(r.chosen.in_sample.avg_net_per_trade_pct) + " على " + r.chosen.in_sample.trades + " صفقة");
    d.append(e); w.append(d);
  });
  const mx = Math.max(...Object.values(v.strategies).map(r => r.out_of_sample ? r.out_of_sample.trades : 0));
  w.append($("div", "src", any ? "بعض القواعد موجبة خارج العينة: لا تُعتبر مثبتة قبل عينة أكبر." : "لا قاعدة موجبة بعد الرسوم خارج العينة. نسبة نجاح عالية مع صافٍ سالب تعني أن الخسائر أكبر من الأرباح. شرطك (98% على 1000+ صفقة وسحب أقل من 20% وصافٍ موجب) غير متحقق؛ أكبر عينة هنا " + mx + " صفقة."));
  return w;
}
const FEEDAR = {"aljazeera-en": "الجزيرة (إنجليزي)", "aljazeera-ar": "الجزيرة (عربي)", fed: "الاحتياطي الفيدرالي (رسمي)", ecb: "البنك المركزي الأوروبي (رسمي)", fomc: "تقويم الفيدرالي", calendar: "تقويم رسمي مكتوب يدويا", bea: "جدول مكتب التحليل الاقتصادي الأمريكي"};
const EVSRC = src => /^official calendar/.test(src) ? "تقويم رسمي (مراجعة يدوية " + (src.match(/\d{4}-\d{2}-\d{2}/) || [""])[0] + ")" : src === "BEA" ? "مكتب التحليل الاقتصادي" : src === "FOMC calendar" ? "تقويم الفيدرالي" : src;
function impactView(rec) {
  const w = $("div"), v = rec.value;
  const num = n => n == null ? "-" : Number(n).toLocaleString("en-US");
  const iso = t => { const b = document.createElement("bdi"); b.dir = "ltr"; b.textContent = t; return b; };
  const pv = n => n == null ? "-" : Number(Number(n).toPrecision(3)).toString() + "٪";
  const rx = n => n == null ? "-" : Number(Number(n).toPrecision(3)).toString() + "×";
  const pct = n => iso(pv(n));
  const kv = (parent, label, val) => { if (parent.childNodes.length) parent.append(" · "); parent.append(iso(label + " = " + val)); };
  const kv0 = (parent, label, val) => { parent.append(iso(label + " = " + val)); };
  const kvn = (parent, label, val) => { parent.append(" · "); parent.append(iso(label + " = " + val)); };
  const line = (label, parts) => { const d = $("div", "src"); d.append(label); parts.forEach(x => d.append(x)); return d; };
  const d = $("div", "lvl"); d.append($("b", null, "أثر الأخبار على السعر (قياس)"));
  d.append($("div", "src", "قياس محسوب من نقطة بيانات عامة، وليس توصية. كل خبر يُقاس عليه تحرك السعر عند أربعة آفاق: 5 و15 و60 و240 دقيقة، ومن مرجعين: وقت النشر ووقت الرصد."));
  w.append(d);
  const ac = v.anchor_compare || {};
  if (ac.pub && ac.pub.ratio_min != null && ac.seen && ac.seen.ratio_min != null) {
    const lead = $("div", "lvl"); lead.append($("b", null, "القراءة العملية: "));
    lead.append($("div", "src", "الوسيط المطلق بعد النشر = " + rx(ac.pub.ratio_min) + " إلى " + rx(ac.pub.ratio_max) + " من الوسيط العادي، وعند وقت الرصد = " + rx(ac.seen.ratio_min) + " إلى " + rx(ac.seen.ratio_max) + " من الوسيط العادي."));
    lead.append($("div", "src", "أي أن معظم الحركة تكون حدثت قبل أن نرى الخبر: المتبقي بعد الرصد أصغر من الحركة العادية. القياس على |d_pct| مقابل عتبات الأساس لنفس الأفق."));
    w.append(lead);
  }
  const s = v.sample || {};
  const sm = $("div", "lvl"); sm.append($("b", null, "العينة: "));
  sm.append((s.rows == null ? "غير متاح" : num(s.rows) + " صف قياس") + (s.measured_items == null ? " على " + (s.items == null ? "-" : num(s.items) + " خبرا في الأرشيف") : " | " + num(s.measured_items) + " خبرا مقاسا من " + num(s.items) + " في الأرشيف، 8 صفوف لكل خبر مقاس") + " | آخر التقاط: ");
  if (v.capture_at) sm.append(timeEl(Date.parse(v.capture_at))); else sm.append("غير متاح");
  if (v.pending) sm.append($("div", "src", "معلّق: " + num(v.pending.due_backlog) + " خبرا انتهت نافذته بلا قياس، و" + num(v.pending.fail_items) + " خبرا فاشلا لم يُعد."));
  w.append(sm);
  const bt = $("div", "lvl"); bt.append($("b", null, "توزيع الحركة: "));
  (v.bands || []).forEach(b => { const x = $("div", "src"); x.append((b.band_ar || b.band) + ": "); x.append(pct(b.share_pct)); x.append(" (" + num(b.n) + " صف)"); bt.append(x); });
  (v.band_sums || []).forEach(x => { const r = $("div", "src"); r.append(x.label_ar + ": "); r.append(pct(x.share_pct)); r.append(" (" + num(x.n) + " صف)"); bt.append(r); });
  if ((v.band_sums || []).length) bt.append($("div", "src", "كل سطر يسمّي الشرائح التي جُمعت ثم مجموعها؛ مفيش «فوق p90» من غير ما نقول قوي+شديد."));
  if (v.mixed) bt.append($("div", "src", "مختلط: " + (v.mixed_note_ar || "النسب تخلط الآفاق والمرجعين معا.")));
  w.append(bt);
  const th = v.thresholds_pct || {}, bl = v.baseline || {};
  const tl = $("div", "lvl"); tl.append($("b", null, "قاعدة التصنيف: "));
  tl.append($("div", "src", "|التغير| أصغر من أو يساوي p50 = طبيعي؛ حتى p90 = ملحوظ؛ حتى p99 = قوي؛ فوق p99 = شديد. العتبات من نفس الأساس ونفس الأفق."));
  tl.append($("b", null, "عتبات الحركة العادية: "));
  ["5", "15", "60", "240"].forEach(h => { const x = th[h]; if (!x) return;
    const row = $("div", "src"); row.append(h + " دقيقة: ");
    kv(row, "p50", pv(x.p50)); kv(row, "p90", pv(x.p90)); kv(row, "p99", pv(x.p99)); kv(row, "n", num(x.n)); tl.append(row); });
  tl.append($("div", "src", "الأساس: " + (bl.src || "-") + "، " + (bl.days == null ? "-" : bl.days) + " يوما، " + num(bl.closes) + " شمعة دقيقة" + (bl.partial ? "، جزئي (أقل من 20 يوما)" : "")));
  w.append(tl);
  const lh = $("div", "lvl"); lh.append($("b", null, "أحدث " + (v.latest || []).length + " صف مقاس: "));
  (v.latest || []).forEach(r => { const x = $("div", "src");
    x.append((r.band_ar || r.band) + " | " + r.horizon_min + " دقيقة | " + (r.anchor_ar || r.anchor)); lh.append(x);
    const y = $("div", "src");
    kv(y, "d", pv(r.d_pct)); kv(y, "p50", pv(r.p50)); kv(y, "p90", pv(r.p90)); kv(y, "p99", pv(r.p99)); kv(y, "ratio", (r.ratio == null ? "-" : Number(Number(r.ratio).toPrecision(3))) + "×");
    y.append(" الأساس"); lh.append(y); });
  w.append(lh);
  const BANDAR = {"normal": "طبيعي", "notable": "ملحوظ", "strong": "قوي", "extreme": "شديد", "no-baseline": "بلا أساس"};
  const cl = $("div", "lvl"); cl.append($("b", null, "الخلية: المرجع والأفق (تجميع دقيق من الصفوف)"));
  cl.append($("div", "src", "كل سطر خلية واحدة: المرجع ثم الأفق، عدد الصفوف المقاسة، ثم p50 = ... و p90 = ... و p99 = ... من d_pct، ثم عدد كل شريحة، ثم الأساس الذي قيست عليه. الخلية بلا صفوف تُكتب «لم يُقس» ولا تُعرض صفرا."));
  if (v.cells_at) { const m = $("div", "src"); m.append("بُني التجميع: "); m.append(timeEl(Date.parse(v.cells_at))); m.append(" | أقصى معرّف صف: "); m.append(iso(String(v.cells_max_id == null ? "-" : v.cells_max_id))); m.append(v.cells_cached ? " | نسخة مخزنة عمرها " + num(v.cells_age_min) + " دقيقة" : " | محسوب الآن"); cl.append(m); }
  if (!(v.cells || []).length) cl.append($("div", "src", "لم يُقس: الطرف لم يُرجع التجميع في هذا التحديث."));
  (v.cells || []).forEach(c => {
    const head = $("div", "src"); head.append((c.anchor_ar || c.anchor) + " | " + c.horizon_min + " دقيقة: ");
    if (!c.n) { head.append("لم يُقس"); cl.append(head); return; }
    head.append(num(c.n) + " صف مقاس"); cl.append(head);
    const s1 = $("div", "src"); s1.append("الوسيط بإشارته (d_pct): "); kv0(s1, "p50", pv(c.p50)); if (c.nopx) kvn(s1, "بلا سعر", num(c.nopx)); cl.append(s1);
    const s2 = $("div", "src"); s2.append("المئينات المطلقة (|d_pct|): "); kv0(s2, "p50", pv(c.abs_p50)); kvn(s2, "p90", pv(c.abs_p90)); kvn(s2, "p99", pv(c.abs_p99)); cl.append(s2);
    cl.append($("div", "src", "الحركات السالبة: " + (c.neg_share == null ? "-" : Number((c.neg_share * 100).toPrecision(3)).toString() + "٪")));
    (c.band_list || []).forEach(b => cl.append($("div", "src", (b.band_ar || b.band) + ": " + num(b.n))));
    if (c.ratio50 != null || c.ratio90 != null || c.ratio99 != null) {
      const s3 = $("div", "src"); s3.append("مقارنة بعتبات الأساس لنفس الأفق: "); kv0(s3, "p50", rx(c.ratio50)); kvn(s3, "p90", rx(c.ratio90)); kvn(s3, "p99", rx(c.ratio99)); cl.append(s3);
    }
    const bs = Object.keys(c.baselines || {}).map(k => k + " (" + num(c.baselines[k]) + ")").join(" · ");
    cl.append($("div", "src", "الأساس: " + (bs || "-")));
  });
  if (v.cells_note_ar) cl.append($("div", "src", v.cells_note_ar));
  cl.append($("div", "src", "ثلاثة أشياء مختلفة في كل خلية، كل واحد في سطر باسمه: الوسيط بإشارته لـ d_pct، والمئينات المطلقة على |d_pct|، وعتبات الأساس المنشورة فوق. عدد كل شريحة محسوب على |d_pct| بنفس قاعدة التصنيف، ويُطبع سطرا واحدا لكل شريحة."));
  w.append(cl);
  if (v.lag_note_ar) { const lg = $("div", "src"); lg.append(v.lag_note_ar); w.append(lg); }
  const nm = $("div", "lvl"); nm.append($("b", null, "ما لم يُقس بعد:"));
  (v.not_measured_ar || []).forEach(x => nm.append($("div", "src", "• " + x)));
  w.append(nm);
  return w;
}
function newsView(rec) {
  const w = $("div"), v = rec.value, sx = v.stance, nowMs = Date.now(), fm = n => Number(Number(n).toPrecision(4)).toString();
  const mk = (t, k) => $("span", "pill " + k, t);
  const top = $("div", "lvl"); top.append($("b", null, "موقف الأخبار: "), mk(sx.wait ? "انتظر" : "لا حدث مجدول قريب", sx.wait ? "p-warn" : "p-ok"));
  if (sx.leak_trap) top.append(" ", mk("احتمال تسريب أو فخ", "p-bad"));
  top.append($("div", "src", sx.wait ? "قاعدة: انتظار من ساعتين قبل حدث مجدول إلى ساعة بعده. الإصدار الرسمي تأكيد وليس أول إشارة." : "قاعدة: انتظار من ساعتين قبل حدث مجدول إلى ساعة بعده، ولا حدث ضمنها الآن. الإصدار الرسمي تأكيد وليس أول إشارة."));
  top.append($("div", "src", "حركة آخر ساعتين: " + fm(sx.move_2h_pct) + "% (" + fm(sx.move_in_atr) + " ضعف متوسط المدى الساعي " + fm(sx.atr_1h_pct) + "%). تُرفع علامة التسريب فقط إذا كان الحدث خلال ساعتين والحركة ضعفين فأكثر."));
  w.append(top);
  const ne = sx.next_event;
  if (ne) { const d = $("div", "src"); d.append("أقرب حدث مجدول: " + ne.title + " | "); d.append(timeEl(Date.parse(ne.start))); if (ne.time_assumed) d.append(" (الساعة افتراضية 14:00 نيويورك وليست من الصفحة)"); d.append(" | " + EVSRC(ne.source)); w.append(d); }
  else w.append($("div", "src", "لا حدث مجدول قادم ضمن 7 أيام في المصادر المتاحة (لا تغطي هذه المصادر مؤشر الأسعار والوظائف الأمريكية)."));
  v.events.slice(0, 6).forEach(e => { const d = $("div", "src"); d.append("• " + e.title + " | "); d.append(timeEl(Date.parse(e.start))); w.append(d); });
  const h = $("div", "lvl"); h.append($("b", null, "آخر العناوين (كما نُشرت، بدون تقييم):")); w.append(h);
  v.headlines.slice(0, 8).forEach(x => { const d = $("div", "src"); d.append(mk(x.kind === "official" ? "رسمي" : "إعلام", x.kind === "official" ? "p-ok" : "p-lbl"), " " + (FEEDAR[x.feed] || x.feed) + " | "); d.append(timeEl(Date.parse(x.published))); d.append(" | ");
    const a = $("a", null, x.title); a.href = x.link; a.rel = "noopener"; a.dir = "auto"; d.append(a); w.append(d); });
  const bad = Object.entries(rec.stats.feeds).filter(([k, f]) => !f.ok);
  w.append($("div", "src", bad.length ? "تحذير: مصادر لم تعمل في آخر تحديث: " + bad.map(([k]) => FEEDAR[k] || k).join("، ") : "كل المصادر عملت في آخر تحديث."));
  if (window.evPanel) w.append(window.evPanel());
  return w;
}
const RULEAR = {support_bounce: "ارتداد من دعم", strict_support: "دعم مشدد", rsi_oversold: "RSI", bollinger_reclaim: "بولينجر", taker_flow: "تدفق المشترين", poc_recover: "عودة من تحت POC", session_open: "فتح جلسة"}, STANCEAR = {wait: "لا إشارة مقاسة", buy_watch: "ميل صاعد تحت المراقبة", sell_watch: "ميل هابط تحت المراقبة"};
const stageLabel = ed => ed.proven ? "مستوى الدليل الكامل (" + ed.stage + "%)" : ed.stage > 0 ? "تحت المراقبة: مرحلة " + ed.stage + "% (ليست توصية)" : "لا ميزة مثبتة";
const stageRule = "المراحل 60 ثم 70 ثم 80 ثم 90 ثم 98%. كل مرحلة تفتح بـ 200 صفقة خارج العينة على الأقل (مرحلة 60% تكفيها 100)، ونسبة نجاح بمستوى المرحلة، وصافٍ إجمالي موجب بعد الرسوم، والصفقات العالقة والمفتوحة محسوبة داخل الأرقام. 98% وحدها هي مستوى الدليل الكامل (وبحد سحب أقل من 20%).";
function recView(rec) {
  const w = $("div"), v = rec.value, f = n => Number(Number(n).toPrecision(7)).toString(), sg = x => (x > 0 ? "+" : "") + x, st = v.stance, ed = v.edge;
  const top = $("div", "lvl"); top.append($("b", null, "ما تقيسه القواعد: "), $("span", "pill " + (st === "wait" ? "p-warn" : "p-ok"), STANCEAR[st]), " ", $("span", "pill p-lbl", "فرضية"), " ", $("span", "pill " + (ed.stage > 0 && !ed.proven ? "p-warn" : "p-bad"), stageLabel(ed)));
  top.append($("div", "src", "عرض معلومات فقط: السعر والمستويات وما قاسه الاختبار، بدون تعليمات ولا توصيات.")); w.append(top);
  const R = {
    no_edge: r => "لا ميزة مثبتة بعد الاختبار الرجعي: أفضل قاعدة (" + (r.best ? RULEAR[r.best.rule] || r.best.rule : "-") + ") خارج العينة " + (r.best ? sg(r.best.avg_net_pct) + "% للصفقة بعد الرسوم على " + r.best.trades + " صفقة" : "بلا صفقات") + "؛ " + r.positive + " من " + r.tested + " قواعد موجبة" + (r.best && r.best.exits ? " (من صفقات أفضل قاعدة: عالقة بالوقت " + r.best.exits.time + "، مفتوحة " + r.best.exits.open_end + ")" : "") + ". " + stageRule,
    stage_observation: r => "مرحلة " + r.stage + "% مفتوحة (تحت المراقبة، ليست توصية): قاعدة (" + (RULEAR[r.rule.rule] || r.rule.rule) + ") خارج العينة نجاح " + (r.rule.win_rate * 100).toFixed(1) + "% على " + r.rule.trades + " صفقة، صافٍ إجمالي " + sg(r.rule.total_net_pct) + "% بعد الرسوم. " + stageRule,
    news_wait: () => "نافذة حدث مجدول (من ساعتين قبله إلى ساعة بعده): الانتظار هو الافتراضي.",
    leak_trap: () => "احتمال تسريب أو فخ: حركة حادة قبل إصدار مجدول، لا تُلاحَق.",
    near_support: () => "السعر قريب من أقرب دعم (ضمن متوسط مدى ساعي واحد).", near_resistance: () => "السعر قريب من أقرب مقاومة (ضمن متوسط مدى ساعي واحد).", forming_bounce: () => "ارتداد يتشكل عند منطقة (وصف لما حدث وليس توقعا)."};
  const rs = $("div", "lvl"); rs.append($("b", null, "الأسباب (بالترتيب):"));
  if (!v.reasons.length) rs.append($("div", "src", "لا أسباب للانتظار ولا إشارة قريبة."));
  v.reasons.forEach((r, i) => rs.append($("div", "src", (i + 1) + ". " + R[r.code](r)))); w.append(rs);
  const bp = v.buy_plan;
  if (bp) { const d = $("div", "lvl"); d.style.borderInlineStartColor = LV.watch.c; d.append($("b", null, "المستويات المقاسة حول السعر: "));
    d.append("منطقة مقاسة تحت السعر بين " + f(bp.zone_lo) + " و " + f(bp.zone_hi) + " (تبعد " + f(bp.dist_pct) + "% تحت السعر). عينة المنطقة: " + bp.samples + " لمسة، ارتد منها " + bp.bounces + ". حد إبطال القياس: تحت " + f(bp.invalidation) + " (خسارة محتملة " + f(bp.risk_pct) + "% من حدود المنطقة)." +
      (bp.target ? " أول مستوى هدف مقاس: " + f(bp.target) + " (+" + f(bp.reward_pct) + "%)، والعائد إلى المخاطرة بعد الرسوم " + f(bp.rr_after_fees) + "." : ""));
    d.append($("div", "src", "أرقام مقاسة من المستويات والاختبار الرجعي، للعرض فقط. مفيش أمر ولا هدف تنفيذي هنا، وما يقيسه الاختبار موصوف في الحالات الثلاث تحت."));
    w.append(d); }
  const abc = $("div", "lvl"); abc.append($("b", null, "ما يقيسه الاختبار في ثلاث حالات: "));
  abc.append($("div", "src", "أ: لمس الدعم ثم إغلاق شمعة ساعة فوقه، والنتيجة المقاسة في قسم الاختبارات."), $("div", "src", "ب: إغلاق شمعة ساعة تحت مستوى الإبطال، وعندها تُعد الفكرة منتهية في القياس."), $("div", "src", "ج: حدث مجدول أو علامة تسريب، والحركة حتى ساعة بعد الإصدار الرسمي لا تُحتسب."));
  w.append(abc);
  if (v.news.next_event) { const e = $("div", "src"); e.append("أقرب حدث مجدول: " + v.news.next_event.title + " | "); e.append(timeEl(Date.parse(v.news.next_event.start))); w.append(e); }
  const t = v.inputs_time, a = $("div", "src"); a.append("أعمار المدخلات: المستويات "); a.append(timeEl(Date.parse(t.levels))); a.append("، الأخبار "); a.append(timeEl(Date.parse(t.news))); a.append("، الاختبار الرجعي "); a.append(timeEl(Date.parse(t.backtest))); w.append(a);
  return w;
}
function fwdView(rec) {
  const w = $("div"), v = rec.value, pc = x => x == null ? "-" : (Math.round(x * 1000) / 10) + "%", sg = x => x == null ? "-" : (x > 0 ? "+" : "") + x;
  const d = $("div", "lvl"); d.append($("b", null, "السجل الأمامي (قياس حقيقي)"), " ", $("span", "pill p-lbl", "مقاس"));
  d.append($("div", "src", "كل ساعة تقريبا تُسجَّل التوصية كما قالتها، وبعد 24 ساعة تُقارَن بالشموع الحقيقية اللاحقة بعد رسوم 0.3%. لا تعديل لما سُجِّل ولا نظر للمستقبل."));
  w.append(d);
  const s = $("div", "lvl"); s.append($("div", "src", "سُجّل: " + v.logged + " مرة | حُسب نتيجته: " + v.scored + " | أيام مستقلة: " + v.independent_days + " (السجلات المتجاورة تتداخل، فالعدد الفعلي أقل)."));
  s.append($("div", "src", "بمنطقة مقاسة: " + v.with_plan + " | لمس المنطقة: " + v.touched + " | رابحة: " + v.wins + " | نسبة النجاح: " + pc(v.win_rate) + " | متوسط الصافي: " + sg(v.avg_net_pct) + "% | هدف أولا: " + v.target_first + " | إبطال أولا: " + v.invalid_first));
  s.append($("div", "src", "الهدف المطلوب: نجاح " + pc(v.target.win_rate) + " على " + v.target.trades + " صفقة فأكثر. العينة الآن صغيرة جدا ولا تثبت شيئا." + (v.first_logged ? "" : " لم يبدأ التسجيل بعد."))); w.append(s);
  if (v.first_logged) { const e = $("div", "src"); e.append("بدأ التسجيل: "); e.append(timeEl(Date.parse(v.first_logged))); w.append(e); }
  return w;
}
function watchView(rec) {
  const v = rec.value, w = $("div"), f = n => Number(Number(n).toPrecision(7)), st = {above: "فوق المستوى الأعلى", below: "تحت المستوى الأدنى", between: "بين المستويين"}[v.state];
  const d = $("div", "lvl"); const cb = $("bdi", "val", String(f(v.last_close.close))); cb.dir = "ltr";
  d.append($("b", null, "آخر إغلاق يومي (00:00 UTC): "), cb, " ", $("span", "pill " + (v.state === "between" ? "p-warn" : "p-ok"), st), " ", $("span", "pill p-lbl", "مقاس"));
  w.append(d);
  const l = $("div", "lvl"); l.append($("span", "pill p-lbl", "فرضية"), " مستويات حددها المستخدم (مش محسوبة ومش توقع): أعلى " + f(v.levels.upper) + " | أدنى " + f(v.levels.lower));
  l.append($("div", "src", "أيام متتالية إغلاقها فوق الأعلى: " + v.streak_above + " | تحت الأدنى: " + v.streak_below + ". الشمعة اليومية الجارية لا تُحسب أبدا، فقط الشموع المقفولة."));
  const t = $("div", "src", "آخر " + v.closes.length + " إغلاقات (الأحدث أولا):");
  v.closes.slice().reverse().forEach(c => { const r = $("div"), b = $("bdi", null, new Date(c.time).toISOString().slice(0, 10) + "  " + f(c.price)); b.dir = "ltr"; r.append(b); t.append(r); });
  l.append(t); w.append(l);
  w.append($("div", "src", "للعرض فقط. لا إشارة ولا نصيحة."));
  return w;
}
function demoView(rec) {
  const v = rec.value, w = $("div"), f = n => Number(Number(n).toPrecision(6)).toString(), sg = x => (x > 0 ? "+" : "") + f(x);
  const d = $("div", "lvl"); d.append($("b", null, "حساب تجريبي بفلوس افتراضية"), " ", $("span", "pill p-lbl", "تجريبي (ديمو)"), " ", $("span", "pill p-lbl", "محاكاة"));
  d.append($("div", "src", "عدد الصفقات: " + v.trades + " (منها مفتوحة أو عالقة الآن: " + v.open_trades + "، وهي محسوبة داخل الأرقام) | رابحة: " + v.wins + (v.win_rate != null ? " (" + (v.win_rate * 100).toFixed(1) + "%)" : "")));
  d.append($("div", "src", "الصافي الإجمالي بعد الرسوم: " + sg(v.total_net_pct) + "% من رأس المال التجريبي (الصفقات المفتوحة بسعرها الحالي، الرسوم حوالي " + f(v.fee_per_side_pct) + "% لكل جانب) | أسوأ هبوط غير محقق أثناء الصفقات: " + (v.max_drawdown_pct == null ? "غير مقاس (لا يفتح المرحلة الأخيرة)" : f(v.max_drawdown_pct) + "%") + ". محسوبة من الصفقات المحسوبة في البوابة فقط (انظر دفتر الصفقات)."));
  w.append(d);
  const g = $("div", "lvl"); g.append($("b", null, "مرحلة البوابة: "), $("span", "pill " + (v.stage > 0 ? "p-warn" : "p-bad"), v.stage > 0 ? "مرحلة " + v.stage + "% (تحت المراقبة)" : "لا مرحلة"));
  g.append($("div", "src", v.next_stage ? "المرحلة الأولى (" + v.next_stage + "%) تحتاج " + v.min_trades_for_next + " صفقة على الأقل، المتاح " + v.trades + ". " + (v.trades < v.min_trades_first_stage ? "العينة صغيرة جدا: صفقة أو قليل من الصفقات لا تثبت شيئا إحصائيا." : "") : "أعلى مرحلة."));
  g.append($("div", "src", "نفس قواعد مراحل التوصية (60 ثم 70 ثم 80 ثم 90 ثم 98%). الأرقام تُحدَّث يدويا، فانظر وقتها بالأسفل. لا أرصدة ولا بيانات حساب هنا. للعرض فقط، ليست توصية.")); w.append(g);
  return w;
}
function journalView(rec) {
  const v = rec.value, w = $("div"), f = n => Number(Number(n).toPrecision(6)).toString(), sg = x => (x > 0 ? "+" : "") + f(x);
  const tm = iso => { const x = $("bdi", null, cairoStr(Date.parse(iso))); x.dir = "ltr"; return x; };
  const S = v.summary, G = v.gate;
  const d = $("div", "lvl"); d.append($("b", null, "دفتر صفقات الحساب التجريبي (فلوس افتراضية)"), " ", $("span", "pill p-lbl", "تجريبي (ديمو)"), " ", $("span", "pill p-lbl", "محاكاة"));
  d.append($("div", "src", "كل الصفقات المقفولة: " + S.closed + " | رابحة " + S.wins + " | خاسرة " + S.losses + " | عالقة " + S.stuck + " | الصافي بعد الرسوم " + sg(S.net_usdt) + " دولار تيثر افتراضي."));
  d.append($("div", "src", "المحسوب في بوابة التوصية: " + G.trades + " صفقة (" + G.wins + " رابحة) من أصل 100 مطلوبة للمرحلة الأولى | الصافي " + sg(G.net_usdt) + " دولار افتراضي (" + sg(G.net_pct_of_base) + "% من رأس مال تجريبي " + f(v.base_usdt) + ")."));
  d.append($("div", "src", "المقام موضح: الرقم الأول يشمل كل الصفقات المقفولة، والثاني يشمل فقط صفقات الطريقة الحالية (مناطق الدعم والمقاومة). عينة صغيرة جدا ولا تثبت شيئا."));
  w.append(d);
  const co = $("div", "lvl"); co.append($("b", null, "الطرق (الفئات)"));
  v.cohorts.forEach(c => co.append($("div", "src", (c.counts_for_gate ? "تُحسب في البوابة: " : "لا تُحسب في البوابة: ") + c.name_ar + ". " + c.why_ar)));
  w.append(co);
  const co2 = id => v.cohorts.filter(c => c.id === id)[0];
  const tb = $("table", "jt"), hd = $("tr"); ["#", "الحالة", "منطقة الدخول", "سبب الدخول", "النتيجة", "سبب النجاح أو الفشل", "الأسلوب والتحليل"].forEach(h => hd.append($("th", null, h))); const th = $("thead"); th.append(hd); tb.append(th);
  const bd = $("tbody"); tb.append(bd);
  const row = cells => { const r = $("tr"); cells.forEach(x => { const c = $("td"); if (x instanceof Node) c.append(x); else c.textContent = x; r.append(c); }); bd.append(r); };
  const pr = (lbl, price, iso) => { const d2 = $("div"); d2.append(lbl + " " + f(price) + " | ", tm(iso)); return d2; };
  v.closed.forEach(t => { const e = $("div"); e.append(pr("دخول", t.entry, t.entry_time), pr("خروج", t.exit, t.exit_time));
    row(["" + t.n, t.result === "win" ? "مقفولة رابحة" : "مقفولة خاسرة", e, t.why_entry_ar,
      sg(t.net_usdt) + " دولار افتراضي (" + sg(t.net_pct_notional) + "%) | رسوم " + f(t.fees_usdt) + " | مدة " + t.hold_minutes + " دقيقة | أقصى هبوط " + (t.max_drawdown_pct == null ? "غير مقاس" : f(t.max_drawdown_pct) + "%") + " | عالقة: " + (t.stuck ? "نعم" : "لا"),
      t.exit_reason_ar + " " + t.lesson_ar, co2(t.cohort).name_ar + (co2(t.cohort).counts_for_gate ? " (تُحسب في البوابة). " : " (لا تُحسب في البوابة). ") + co2(t.cohort).analysis_ar]); });
  v.open.forEach(t => row(["" + t.n, "مفتوحة", f(t.entry), "-", "هدف " + f(t.target), t.stop_rule_ar, co2(t.cohort).analysis_ar]));
  v.pending.forEach(p => { const e = $("div"); e.append(pr("شراء", p.price, p.placed_time)); row(["أمر " + p.id, "معلّق (منفّذ " + f(p.filled_pct) + "%)", e, p.zone_ar + (p.strength != null ? " (قوة " + p.strength + ")" : ""), "لم يُنفَّذ بعد | هدف " + f(p.target), "الوقف: " + p.stop_rule_ar, co2(p.cohort).name_ar + ". " + co2(p.cohort).analysis_ar]); });
  const cl = $("div", "lvl"); cl.append($("b", null, "جدول الصفقات (المقفولة ثم المعلّقة) | عدد الصفقات المقفولة " + S.closed + "، معلّقة " + S.pending + ". اسحب الجدول يمين ويسار")); const wr = $("div", "jwrap"); wr.append(tb); cl.append(wr); w.append(cl);
  const la = $("div", "lvl"); la.append($("b", null, "تحليل الخسائر")); v.loss_analysis_ar.forEach(x => la.append($("div", "src", x))); w.append(la);
  const le = $("div", "lvl"); le.append($("b", null, "ملاحظات وعِبر (ليست دليلا)")); v.lessons_ar.forEach(x => le.append($("div", "src", x))); w.append(le);
  w.append($("div", "src", "الدفتر يُحدَّث يدويا، فانظر وقت آخر تحديث بالأسفل. محاكاة بفلوس افتراضية وبدون أرصدة أو بيانات حساب. للعرض فقط، ليست توصية."));
  return w;
}
function recLogView(rec) {
  const v = rec.value, w = $("div"), f = n => Number(Number(n).toPrecision(6)).toString(), sg = x => (x > 0 ? "+" : "") + f(x);
  const tm = iso => { const x = $("bdi", null, cairoStr(Date.parse(iso))); x.dir = "ltr"; return x; };
  const C = v.counters, ST = {flat: "انتظار", win: "رابح", loss: "خاسر", invalidated: "أُبطل", expired: "انتهت المدة", unscored: "بدون تقييم"};
  const d = $("div", "lvl");
  d.append($("b", null, "عدّادات القرارات"), " ", $("span", "pill p-lbl", "محاكاة"), " ", $("span", "pill p-lbl", "ديمو"));
  d.append($("div", "src", "قرارات مسجلة: " + C.decisions + " | مفتوحة: " + C.open + " | مُقيّمة: " + C.scored + " | بدون تقييم: " + C.unscored));
  d.append($("div", "src", "التعرض المفتوح الآن: " + f(C.open_exposure_pct) + "% من رأس المال التجريبي، والحد الأقصى " + f(C.exposure_pct_cap) + "%."));
  const hr = C.hit_rate == null ? "لا قرارات بمركز مُقيّمة بعد" : f(C.hit_rate * 100) + "% من " + C.scored_with_position;
  const av = C.avg_net_pnl_pct == null ? "-" : sg(C.avg_net_pnl_pct) + "%";
  const ddp = C.max_drawdown_pct == null ? "-" : f(C.max_drawdown_pct) + "%";
  d.append($("div", "src", "نسبة الصواب (تشخيص فقط، ليست الهدف): " + hr + " | متوسط الصافي بعد الرسوم: " + av + " | أقصى هبوط تراكمي: " + ddp));
  d.append($("div", "src", "نسبة الصواب تحسب القرارات التي دخلت بمركز فقط (تعرض أكبر من صفر). قرارات الانتظار تُقيّم بصفر حتى لا تتضخم النسبة."));
  d.append($("div", "src", "كل الأرقام فوق من المسار الحقيقي وحده (" + (v.live_track || "demo_testnet") + "). أي مسار تاني مش داخل فيها."));
  w.append(d);
  const SH = v.shadow || [], UN = v.unknown_tracks || [];
  const numX = x => (x == null ? "-" : Number(x).toLocaleString("en-US"));
  if (SH.length || UN.length) {
    const sb = $("div", "lvl"); sb.append($("b", null, "مسار ظل (منفصل، بلا رأس مال وبلا أوامر)"));
    if (SH.length) sb.append($("div", "src", v.note_shadow_ar || ""));
    SH.forEach(t => { const r = $("div", "src");
      r.append((t.track || "-") + " | قرارات: " + numX(t.decisions) + " | مُقيّمة: " + numX(t.scored) + " | مفتوحة: " + numX(t.open) + " | نسخة القواعد: " + ((t.rules_versions || []).join(", ") || "-"));
      sb.append(r); });
    if (SH.length) sb.append($("div", "src", "المسار ده بيبني عينة فقط؛ مش استراتيجية تانية ومش بيمس أي رقم من أرقام المسار الحقيقي."));
    UN.forEach(t => { const r = $("div", "src");
      r.append("مسار غير معروف «" + (t.track || "-") + "» | قرارات: " + numX(t.decisions) + " | مُقيّمة: " + numX(t.scored) + " — مستبعد من أرقام المسار الحقيقي");
      sb.append(r); });
    if (UN.length) sb.append($("div", "src", v.note_unknown_ar || ""));
    w.append(sb);
  }
  const RB = v.by_rule || [], MS = v.min_sample || 30;
  const rl = $("div", "lvl"); rl.append($("b", null, "الأداء لكل قاعدة (خارج العينة، بعد الرسوم)"));
  rl.append($("div", "src", "الهدف: صافي العائد يتغلب على شراء واحتفاظ بنفس العملة ونفس المنصة ونفس النافذة، مع هبوط أقل بوضوح. شراء واحتفاظ بعد رسم دخول وخروج واحد. أقل من " + MS + " صفقة مقيّمة = لا حكم."));
  const rt = $("table", "jt rt"), rh = $("tr");
  ["القاعدة", "العملة", "الصفقات المقيّمة", "صافي العائد", "أقصى هبوط", "شراء واحتفاظ", "فرق العائد", "فرق الهبوط"].forEach(h => rh.append($("th", null, h)));
  const rth = $("thead"); rth.append(rh); rt.append(rth);
  const rbd = $("tbody"); rt.append(rbd);
  if (!RB.length) { const tr = $("tr"); const c = $("td"); c.textContent = "لا قرارات بعد"; tr.append(c); rbd.append(tr); }
  RB.forEach(g => {
    const tr = $("tr"), pc = x => x == null ? "-" : sg(x) + "%";
    const cells = [g.rules_version, g.symbol,
      g.sufficient ? String(g.scored) : "لا بيانات (" + g.scored + " من " + g.min_sample + ")",
      g.sufficient ? pc(g.net_return_pct) : "-",
      g.sufficient ? f(g.max_drawdown_pct) + "%" : "-",
      g.buy_hold ? pc(g.buy_hold.return_pct) : "-",
      g.sufficient ? pc(g.excess_return_pct) : "-",
      g.sufficient ? sg(g.dd_improvement_pct_points) : "-"];
    cells.forEach(x => { const c = $("td"); c.style.whiteSpace = "nowrap"; c.textContent = x; tr.append(c); });
    rbd.append(tr);
  });
  const rw = $("div", "jwrap"); rw.append(rt); rl.append(rw); w.append(rl);
  const tb = $("table", "jt"), hd = $("tr");
  ["الوقت", "العملة", "التعرض", "الحجم", "السبب", "الإبطال", "النتيجة", "الصافي بعد الرسوم"].forEach(h => hd.append($("th", null, h)));
  const th = $("thead"); th.append(hd); tb.append(th);
  const bd = $("tbody"); tb.append(bd);
  (v.rows || []).forEach(r => {
    const tr = $("tr"), c1 = $("td"); c1.append(tm(r.ts));
    const inv = r.invalidation_price == null ? "-" : f(r.invalidation_price) + (r.invalidation_basis === "touch" ? " (لمس)" : r.invalidation_basis === "close_1d_below" ? " (إغلاق يومي)" : " (إغلاق ساعة)");
    const ex = (Math.round(r.exposure_pct * 100) / 100).toString();
    const ec = $("div");
    ec.append($("span", null, ex + "%"));
    const xbar = $("div"); xbar.style.cssText = "height:4px;margin-top:3px;background:#2a2a2a;border-radius:2px;overflow:hidden";
    const xfill = $("i"); xfill.style.cssText = "display:block;height:4px;background:#D4AF37;width:" + Math.min(100, r.exposure_pct) + "%";
    xbar.append(xfill); ec.append(xbar);
    [c1, r.symbol, ec, r.size_usdt == null ? "-" : f(r.size_usdt) + " USDT", r.reason_ar, inv,
      r.status == null ? "مفتوح" : (ST[r.status] || r.status), r.pnl_pct == null ? "-" : sg(r.pnl_pct) + "%"].forEach(x => {
      const c = $("td"); if (x instanceof Node) c.append(x); else c.textContent = x; tr.append(c); });
    bd.append(tr);
  });
  const cl = $("div", "lvl"); cl.append($("b", null, "أحدث " + (v.rows || []).length + " قرار (اسحب الجدول يمين ويسار)"));
  const wr = $("div", "jwrap"); wr.append(tb); cl.append(wr); w.append(cl);
  w.append($("div", "src", "القرار لا يُعدّل بعد كتابته: تصحيحه قرار جديد يشير إلى القديم. النتيجة تُحسب من نفس منصة القرار وبعد الرسوم المسجلة فيه. آخر قرار: " +
    (v.last_decision_ts ? cairoStr(Date.parse(v.last_decision_ts)) + " بتوقيت القاهرة" : "-") + "."));
  return w;
}
function engineCard(eng, dem) {
  const c = $("div", "card"), v = eng.r.value, C = v.counters, last = (v.rows || [])[0] || null;
  const f = n => Number(Number(n).toPrecision(6)).toString(), sg = x => (x > 0 ? "+" : "") + f(x);
  const ST = {flat: "انتظار", win: "رابح", loss: "خاسر", invalidated: "أُبطل", expired: "انتهت المدة", unscored: "بدون تقييم"};
  const t = iso => { const x = $("bdi", null, cairoStr(Date.parse(iso))); x.dir = "ltr"; return x; };
  c.append($("h2", null, "قرار المحرك ونتائجه (عرض فقط)"));
  const l1 = $("div", "src"); l1.append("آخر قرار كتبه المحرك: ");
  if (last) { l1.append($("span", "pill p-lbl", ST[last.direction] || last.direction), " "); l1.append("تعرض " + f(last.exposure_pct) + "% | الوقت: "); l1.append(t(last.ts)); if (last.reason_ar) l1.append(" | " + last.reason_ar); }
  else l1.append("لا قرار مسجل بعد");
  c.append(l1);
  c.append($("div", "src", "العدّادات: قرارات " + C.decisions + " | مفتوحة " + C.open + " | مُقيّمة " + C.scored + " | رابح " + C.wins + " / خاسر " + C.losses + " | التعرض المفتوح الآن " + f(C.open_exposure_pct) + "% من حد " + f(C.exposure_pct_cap) + "% | نسبة الصواب: " + (C.hit_rate == null ? "لا قرارات بمركز مُقيَّمة بعد" : f(C.hit_rate * 100) + "%")));
  const fz = eng.m.frozen;
  if (fz) c.append($("div", "src", "لا يوجد أحدث من كده: " + (fz.reason_ar || "المحرك مجمّد بقرار") + " (قرار " + (fz.decision_date || "") + ")"));
  if (last) { const l2 = $("div", "src");
    l2.append("نتيجته كما قيّمها المشغّل: " + (ST[last.status] || last.status || "بدون تقييم"));
    if (last.outcome_ts) { l2.append(" | وقت النتيجة: "); l2.append(t(last.outcome_ts)); }
    if (last.pnl_pct != null) l2.append(" | الصافي بعد الرسوم " + sg(last.pnl_pct) + "%");
    if (last.equity_usdt != null) l2.append(" | رأس المال التجريبي وقت القرار " + f(last.equity_usdt) + " USDT");
    c.append(l2); }
  if (dem) c.append($("div", "src", "أرقام دفتر الديمو المكتوب يدويا لها قسمها الخاص (نتائج الحساب التجريبي) وبتوقيتها، وليست من مخرجات المحرك."));
  const s = $("div", "src"), b = badge(eng.m, eng.r);
  s.append("المصدر: "); const a = $("a", null, arSrc(eng.r.source.name)); a.href = eng.r.source.url; a.rel = "noopener"; s.append(a);
  s.append(" | الوقت: "); s.append(timeEl(Date.parse(eng.r.fetched_at)));
  if (eng.m.status === "frozen") s.append(" | آخر حدث حقيقي قبل التجميد: " + cairoStr(Date.parse(eng.r.fetched_at)) + " ");
  else if (eng.m.status === "idle") s.append(" | سجل خامل: لا توجد صفقة جديدة منذ " + cairoStr(Date.parse(eng.r.fetched_at)) + " ");
  else s.append(" | العمر: " + b.a.toFixed(1) + " ساعة "); s.append(b.wrap);
  if (eng.m.status !== "ok" && eng.m.status !== "frozen" && eng.m.status !== "idle") s.append($("div", "src", "تحذير: آخر تشغيل للوحدة " + (eng.m.status === "failed" ? "فشل" : "قديم")));
  c.append(s);
  c.append($("div", "src", "عرض فقط: البطاقة تقرأ سجلات المحرك ولا تغذي أي قرار. المحرك يقرأ منصته مباشرة."));
  return c;
}

const KEYAR = {"price":"السعر","price_time":"وقت السعر","ret_24h_pct":"تغيّر 24 ساعة %","net_pct":"الصافي %","buy.zone_lo":"حد المنطقة الأدنى","buy.zone_hi":"حد المنطقة الأعلى","buy.invalidation":"مستوى الإبطال","buy.target":"الهدف","buy.risk_pct":"المخاطرة %","buy.reward_pct":"العائد %","zones.lo":"أدنى مستوى","zones.hi":"أعلى مستوى","zones.mid":"وسط المستوى","zones.episodes":"عدد المرات","zones.bounces":"عدد الارتدادات","zones.strength":"القوة","exposure_pct":"التعرض %","equity_usdt":"رأس المال (USDT)","pnl_pct":"الصافي %","pnl_usdt":"الربح (USDT)","price_at_decision.price":"سعر القرار","outcome.price":"سعر النتيجة","outcome.pnl_pct":"نتيجة الصفقة %","pending.price":"سعر الأمر المعلّق","pending.qty":"الكمية","pending.usdt":"القيمة (USDT)","pending.filled_pct":"نسبة التنفيذ %","closed.n":"عدد المقفولة","closed.hold_minutes":"مدة الاحتفاظ (دقيقة)","horizon_h":"الأفق (ساعة)","fees.fee_pct_roundtrip":"الرسوم ذهابا وعودة %","leverage":"الرافعة","book.levels_looked_at.bids":"مستويات الطلب المفحوصة","book.levels_looked_at.asks":"مستويات العرض المفحوصة","book.depth_levels_hashed":"مستويات العمق المجزّأة","edge.stages":"مراحل الميزة","win_rate":"نسبة الصواب","total_net_pct":"الصافي الإجمالي %","max_drawdown_pct":"أقصى هبوط %","decisions":"قرارات","scored":"مُقيّمة","wins":"رابح","losses":"خاسر","open":"مفتوحة","unscored":"بدون تقييم","trades":"صفقات","open_trades":"مفتوحة","closed_trades":"مقفولة"};
function humanKey(k) { const x = String(k).replace(/[._]+/g, " ").replace(/([a-z0-9])([A-Z])/g, "$1 $2").trim(); return x.charAt(0).toUpperCase() + x.slice(1); }
const KEYNO = {"open":1,"end":1,"value":1,"id":1,"count":1,"size":1,"index":1};
const KEYSEG = {"open_time_ms":"الوقت","hour_open_ms":"الساعة","o":"الفتح","h":"الأعلى","l":"الأدنى","c":"الإغلاق","base_volume":"الحجم","volume":"الحجم","buy_volume":"حجم الشراء","sell_volume":"حجم البيع","delta":"الفرق","cvd":"التراكمي","price_low":"أدنى سعر","price_high":"أعلى سعر","avg_size":"متوسط الحجم","large_trades":"الصفقات الكبيرة","large_buy_vol":"شراء كبير","large_sell_vol":"بيع كبير","large_share_pct":"نسبة الكبيرة %","time":"الوقت","price_ref":"السعر المرجعي","price_ref_time":"وقت السعر المرجعي","price":"السعر","price_time":"وقت السعر","price0":"السعر المرجعي","ret_24h_pct":"تغيّر 24 ساعة %","net_pct":"الصافي %","net_usdt":"الصافي (USDT)","zone_lo":"حد المنطقة الأدنى","zone_hi":"حد المنطقة الأعلى","invalidation":"مستوى الإبطال","target":"الهدف","risk_pct":"المخاطرة %","reward_pct":"العائد %","lo":"أدنى مستوى","hi":"أعلى مستوى","mid":"وسط المستوى","episodes":"عدد المرات","bounces":"عدد الارتدادات","strength":"القوة","exposure_pct":"التعرض %","equity_usdt":"رأس المال (USDT)","pnl_pct":"الصافي %","pnl_usdt":"الربح (USDT)","qty":"الكمية","usdt":"القيمة (USDT)","filled_pct":"نسبة التنفيذ %","hold_minutes":"مدة الاحتفاظ (دقيقة)","horizon_h":"الأفق (ساعة)","fee_pct_roundtrip":"الرسوم ذهابا وعودة %","leverage":"الرافعة","bids":"مستويات الطلب","asks":"مستويات العرض","depth_levels_hashed":"مستويات العمق المجزّأة","stages":"المراحل","stage":"المرحلة","win_rate":"نسبة الصواب","win_rate_ci95":"نسبة الصواب (فاصل 95%)","trades":"صفقات","max_drawdown_pct":"أقصى هبوط %","total_net_pct":"الصافي الإجمالي %","avg_net_pct":"متوسط الصافي %","avg_net_per_trade_pct":"متوسط الصافي للصفقة %","closes":"الإغلاقات","tested_in_sample":"اختبار داخل العينة","tp":"الهدف (TP)","sl":"الإبطال (SL)","stop":"الإبطال","exits_target":"خروج عند الهدف","exits_stop":"خروج عند الإبطال","exits_time":"خروج بالوقت","tested":"عدد الاختبارات","positive":"إيجابية","n":"العدد","wins":"رابح","losses":"خاسر","decisions":"قرارات","scored":"مُقيّمة","open_trades":"مفتوحة","closed_trades":"مقفولة"};
function humanKey(k) { const x = String(k).replace(/[._]+/g, " ").replace(/([a-z0-9])([A-Z])/g, "$1 $2").trim(); return x.charAt(0).toUpperCase() + x.slice(1); }
function labelOf(k) { if (KEYAR[k]) return {t: KEYAR[k], raw: false}; const seg = String(k).split(".").pop().trim(), base = seg.replace(/\s+\d+$/, ""); if (/^\d+$/.test(base) || KEYNO[base] || KEYNO[seg]) return {t: humanKey(k), raw: true}; if (KEYSEG[base]) return {t: KEYSEG[base], raw: false}; return {t: humanKey(k), raw: true}; }
function fmtN(n) { return Number(Number(n).toPrecision(6)).toString(); }
function numRows(v, path, out) {
  if (v == null) return out;
  if (typeof v === "number") { if (isFinite(v)) out.push([path || "value", v]); return out; }
  if (typeof v === "string") { const t = v.trim(); if (t && t.length < 24 && /^[-+]?\d+(\.\d+)?$/.test(t)) out.push([path || "value", Number(t)]); return out; }
  if (Array.isArray(v)) { v.slice(0, 10).forEach((x, i) => numRows(x, (path || "row") + " " + (i + 1), out)); return out; }
  if (typeof v === "object") { Object.keys(v).forEach(k => numRows(v[k], path ? path + "." + k : k, out)); return out; }
  return out;
}
const ROWFIELDS = {kline: ["open_time_ms", "o", "h", "l", "c", "base_volume"], flow: ["open_time_ms", "volume", "buy_volume", "sell_volume", "delta", "cvd"], profile: ["price_low", "price_high", "volume", "buy_volume"], intent: ["hour_open_ms", "trades", "volume", "avg_size", "large_trades", "large_buy_vol", "large_sell_vol", "large_share_pct"]}; function seriesTable(title, rec) { const F = ROWFIELDS[String(rec.id).split(".")[0]], v = rec.value; if (!F || !Array.isArray(v) || !v.length) return null; if (!v.every(r => Array.isArray(r) && r.length === F.length)) return null; const tb = gridTable(title, F.map(f => labelOf(f).t), (/_ms$/.test(F[0]) ? v.slice(-24).reverse() : v.slice(0, 24)).map(r => r.map((x, j) => ({v: (j === 0 && /(time|ts|_ms)$/.test(F[j]) && Math.abs(x) > 1e11) ? cairoStr(x).slice(5, 16) : fmtN(x), ltr: true})))); tb.className = "nt series"; return tb; } function numTable(title, rec) {
  if (ROWFIELDS[String(rec.id).split(".")[0]]) return seriesTable(title, rec); const rows = numRows(rec.value, "", []);
  if (!rows.length) return null;
  const tb = $("table", "nt");
  tb.append($("caption", null, title));
  const th = $("tr"); th.append($("th", null, "الحقل"), $("th", null, "القيمة"));
  const head = $("thead"); head.append(th); tb.append(head);
  const body = $("tbody");
  rows.slice(0, 24).forEach(([k, v]) => { const tr = $("tr");
    const sc = rows.length === 1 && k === "value", own = String(rec.title_ar || rec.id).replace(/\s*\([^)]*\)/g, "").replace(/\s*\b[A-Z][A-Z0-9]{1,7}\b/g, "").trim();
    const kd = $("td", "klab");
    if (sc) { kd.append($("div", "ktxt", own)); } else { const L = labelOf(k); kd.append($("div", L.raw ? "ktxt ktxtw" : "ktxt", L.t)); if (L.raw) kd.append($("div", "kraw", k)); }
    tr.append(kd);
    const isTime = /(time|ts|as_of)$/.test(k) && Math.abs(v) > 1e11;
    const td = $("td"), b = $("bdi", null, isTime ? cairoStr(v) : fmtN(v)); b.dir = "ltr"; td.append(b); tr.append(td); body.append(tr); });
  tb.append(body);
  return tb;
}
function gridTable(title, headers, rows) {
  const tb = $("table", "nt");
  tb.append($("caption", null, title));
  const hr = $("tr"); headers.forEach(h => hr.append($("th", null, h)));
  const head = $("thead"); head.append(hr); tb.append(head);
  const body = $("tbody");
  rows.forEach(cells => { const tr = $("tr");
    cells.forEach(c => { const td = $("td");
      if (c && c.ltr) { const b = $("bdi", null, String(c.v)); b.dir = "ltr"; td.append(b); }
      else td.textContent = c && c.v != null && c.v !== "" ? String(c.v) : "-";
      tr.append(td); });
    body.append(tr); });
  tb.append(body);
  return tb;
}
function tablesFor(t, all, coins, coinOf, meta) {
  const out = [], h = $("div", "head");
  const nm = t === "system" ? "النظام" : t === "journal" ? "دفتر الصفقات" : t === "reclog" ? "سجل القرارات" : t + " / USDT";
  h.append($("h2", null, "الجداول: " + nm));
  h.append($("div", "src", "نفس أرقام هذا التبويب في جداول: عمود للأسماء وعمود للأرقام، من غير نص. المصدر والوقت زي ما هما في الكروت."));
  out.push(h);
  const ST = {flat: "انتظار", win: "رابح", loss: "خاسر", invalidated: "أُبطل", expired: "انتهت المدة", unscored: "بدون تقييم"};
  if (coins.includes(t)) {
    const HIS = ["price", "change24h", "levels", "watch", "demo", "journal", "flow", "kline", "profile", "intent", "news"];
    const rk = r => { const i = HIS.indexOf(String(r.id).split(".")[0]); return i < 0 ? 99 : i; };
    const recs = all.filter(x => x.r && coinOf(x.r) === t).slice().sort((a, b) => (rk(a.r) - rk(b.r)) || String(a.r.id).localeCompare(String(b.r.id)));
    const his = [], res = [];
    recs.forEach(x => { const bs = x.r.title_ar || x.r.id, lb = LABELS[x.r.label] || x.r.label; const tb = numTable(bs.indexOf(lb) >= 0 ? bs : bs + " (" + lb + ")", x.r); if (!tb) return; (rk(x.r) < 99 ? his : res).push(tb); });
    his.forEach(tb => out.push(tb));
    if (res.length) { const rh = $("div", "head"); rh.append($("h2", null, "سجل البحث والقياسات")); rh.append($("div", "src", "تفاصيل تجارب المحرك والقياسات اللي ورا الأرقام اللي فوق: موجودة لو حبيت تراجعها، مش أرقام تتحسب.")); out.push(rh); res.forEach(tb => out.push(tb)); }
  } else if (t === "journal") {
    all.filter(x => x.r && /^journal\./.test(x.r.id)).forEach(x => { const tb = numTable((x.r.title_ar || x.r.id), x.r); if (tb) out.push(tb); });
  } else if (t === "reclog") {
    const x = all.filter(y => y.r && y.r.unit === "rec-log-summary")[0];
    if (x) { const v = x.r.value, C = v.counters;
      out.push(gridTable("العدّادات", ["البند", "القيمة"], [["قرارات مسجلة", C.decisions], ["مفتوحة", C.open], ["مُقيّمة", C.scored], ["بدون تقييم", C.unscored], ["رابح", C.wins], ["خاسر", C.losses], ["تعرض مفتوح %", C.open_exposure_pct]].map(r => [{ v: r[0] }, { v: fmtN(r[1]), ltr: true }])));
      out.push(gridTable("آخر القرارات", ["الوقت", "الاتجاه", "التعرض %", "الصافي %"], (v.rows || []).slice(0, 10).map(r => [{ v: cairoStr(Date.parse(r.ts)), ltr: true }, { v: ST[r.direction] || r.direction }, { v: fmtN(r.exposure_pct), ltr: true }, { v: r.pnl_pct == null ? "-" : fmtN(r.pnl_pct), ltr: true }])));
    }
  } else {
    out.push(gridTable("الوحدات", ["الوحدة", "الحالة", "العمر (ساعة)", "الحد (ساعة)"], Object.entries(meta.modules).map(([id, m]) => [{ v: m.name_ar }, { v: m.status === "ok" ? "سليمة" : m.status === "idle" ? "خاملة" : m.status === "frozen" ? "مجمّدة" : m.status === "stale" ? "قديمة" : "فشلت" }, { v: m.last_ok ? ageH(m.last_ok).toFixed(1) : "-", ltr: true }, { v: m.max_age_hours == null ? "-" : m.max_age_hours, ltr: true }])));
  }
  return out;
}

  let sub = "content";
  function subNav(t, rerender) {
    const sb = $("div", "subnav");
    [["content", "المحتوى"], ["tables", "الجداول"]].forEach(([k, label]) => {
      const b = $("button", null, label); b.dataset.sub = k; if (sub === k) b.classList.add("on");
      b.onclick = () => { sub = k; rerender(t); }; sb.append(b); });
    return sb;
  }
function recCard(mod, rec, sym) {
  const c = $("div", "card");
  const ttl = rec.title_ar || (mod.view ? mod.view.title : rec.id);
  c.append($("h2", null, rec.id.indexOf("price.") === 0 ? ttl + " (لقطة محفوظة وليست حية)" : (/^recommendation[.]/.test(rec.id) && sym ? "تحليل " + sym + " (عرض فقط)" : ttl)));
  if (rec.id.indexOf("price.") === 0) c.append($("div", "src", "هذه لقطة من آخر تحديث للبيانات وقد تختلف عن السعر الحي في أعلى الصفحة."));
  if (Array.isArray(rec.value) && /^candles/.test(rec.unit)) c.append(candleView(rec.value));
  else if (Array.isArray(rec.value) && /^flow/.test(rec.unit)) c.append(flowView(rec.value));
  else if (Array.isArray(rec.value) && /^profile/.test(rec.unit) && rec.stats) c.append(profileView(rec));
  else if (/^intent-size/.test(rec.unit) && rec.stats) c.append(intentSizeView(rec));
  else if (rec.unit === "levels" && rec.value) c.append(levelsView(rec, sym));
  else if (rec.unit === "watch" && rec.value) c.append(watchView(rec));
  else if (rec.unit === "demo" && rec.value) c.append(demoView(rec));
  else if (rec.unit === "rec-log-summary" && rec.value) c.append(recLogView(rec));
  else if (rec.unit === "journal" && rec.value) c.append(journalView(rec));
  else if (rec.unit === "backtest" && rec.value) c.append(backtestView(rec));
  else if (rec.unit === "news-impact" && rec.value) c.append(impactView(rec));
  else if (rec.unit === "news" && rec.value) c.append(newsView(rec));
  else if (rec.unit === "recommendation" && rec.value) c.append(recView(rec));
  else if (rec.unit === "forward-summary" && rec.value) c.append(fwdView(rec));
  else if (/^xcheck/.test(rec.unit) && rec.stats) c.append(xcheckView(rec));
  else if (rec.unit === "divergence" && rec.stats) c.append(intentDivView(rec));
  else c.append($("div", "val", typeof rec.value === "object" ? JSON.stringify(rec.value) : String(rec.value) + (rec.unit ? " " + rec.unit : "")));
  const s = $("div", "src");
  const b = badge(mod, rec);
  s.append("المصدر: ");
  if (/^https?:\/\//.test(rec.source.url)) { const l = $("a", null, arSrc(rec.source.name)); l.href = rec.source.url; l.rel = "noopener"; s.append(l); } else s.append(arSrc(rec.source.name));
  s.append(" | الوقت: "); s.append(timeEl(Date.parse(rec.fetched_at)));
  if (mod.status === "frozen") s.append(" | آخر حدث حقيقي قبل التجميد: " + cairoStr(Date.parse(rec.fetched_at)) + " ");
  else if (mod.status === "idle") s.append(" | سجل خامل: لا توجد صفقة جديدة منذ " + cairoStr(Date.parse(rec.fetched_at)) + " ");
  else s.append(" | العمر: " + b.a.toFixed(1) + " ساعة ");
  s.append(b.wrap);
  if (mod.status !== "frozen" && mod.status !== "idle" && mod.newestRec != null && (nowMs() - mod.newestRec) / 36e5 > STALE_H) s.append($("span", "pill p-bad", "أقدم من ساعة"));
  if (mod.status === "frozen") s.append($("div", "src", "لا تتحدث: " + ((mod.frozen && mod.frozen.reason_ar) || "السجل محفوظ يدويا والمحرك مجمّد بقرار") + " | آخر حدث حقيقي قبل التجميد: " + cairoStr(Date.parse(rec.fetched_at))));
  else if (mod.status === "idle") s.append($("div", "src", "الوحدة عملت بنجاح، ولا توجد صفقة جديدة منذ " + cairoStr(Date.parse(rec.fetched_at))));
  else if (mod.status !== "ok") s.append($("div", "src", "تحذير: آخر تشغيل للوحدة " + (mod.status === "failed" ? "فشل" : "قديم") + (mod.detail ? " (" + mod.detail + ")" : "")));
  const ck = rec.checked_against;
  if (ck) {
    const x = $("div", "src", "مطابقة مع " + arSrc(ck.source) + (ck.value != null ? ": " : ""));
    if (ck.value != null) { const v = $("bdi", null, String(ck.value)); v.dir = "ltr"; x.append(v); }
    x.append(ck.trades != null ? " | الفرق " + ck.diff_pct + "% (" + ck.trades + " صفقة)" : ck.median_diff_pct != null ? " | الفرق الوسيط " + ck.median_diff_pct + "% (الأقصى " + ck.max_diff_pct + "% على " + ck.candles_compared + " شمعة) " : " | الفرق " + ck.diff_pct + "% ");
    x.append($("span", "pill " + (ck.ok ? "p-ok" : "p-bad"), ck.ok ? "متطابق" : "تحذير: فرق كبير بين المصدرين (الحد " + ck.limit_pct + "%)"));
    s.append(x);
  } else if (rec.id.indexOf("price.") === 0 || rec.id.indexOf("flow.") === 0 || rec.id.indexOf("profile.") === 0) s.append($("div", "src", "تحذير: بلا مطابقة مستقلة"));
  c.append(s);
  return c;
}


// ---- Live prices (B1b): fetched by this page from public exchange APIs, never from our data files. Label: live.
const LIVE = {syms: ["XAUT", "BNB", "ETH", "SOL"], pollMs: 10000, checkEvery: 3, maxDiff: 0.5, staleSec: 35};
const LSRC = {
  binance: {name: "مرآة بيانات باينانس العامة", url: "https://data-api.binance.vision/api/v3/ticker/price",
    get: async () => { const r = await fetch("https://data-api.binance.vision/api/v3/ticker/price?symbols=" + encodeURIComponent(JSON.stringify(LIVE.syms.map(x => x + "USDT"))), {cache: "no-store"}); if (!r.ok) throw new Error("binance " + r.status);
      const o = {}; for (const t of await r.json()) o[t.symbol.slice(0, -4)] = Number(t.price); return o; }},
  okx: {name: "أو كي إكس", url: "https://www.okx.com/api/v5/market/ticker",
    get: async () => { const o = {}; await Promise.all(LIVE.syms.map(async s => { const r = await fetch("https://www.okx.com/api/v5/market/ticker?instId=" + s + "-USDT", {cache: "no-store"}); if (!r.ok) throw new Error("okx " + r.status); o[s] = Number((await r.json()).data[0].last); })); return o; }},
  gate: {name: "جيت", url: "https://api.gateio.ws/api/v4/spot/tickers",
    get: async () => { const o = {}; await Promise.all(LIVE.syms.map(async s => { const r = await fetch("https://api.gateio.ws/api/v4/spot/tickers?currency_pair=" + s + "_USDT", {cache: "no-store"}); if (!r.ok) throw new Error("gate " + r.status); o[s] = Number((await r.json())[0].last); })); return o; }},
};
// P9: a source that just failed (429 or any error) is skipped for COOL_MS so we do not hammer a rate-limited API every 10 s; if every source is cooling the poll is skipped (the old data keeps its age and turns stale by itself).
const COOL_MS = 30000, cool = {};
const coolFail = (grp, k) => { cool[grp + k] = performance.now() + COOL_MS; };
const order = (grp, ks) => ks.filter(k => !(cool[grp + k] > performance.now()));
const validPrices = o => LIVE.syms.every(s => Number.isFinite(o[s]) && o[s] > 0);
const live = {n: 0, ok: null, errs: {}};
let LIVEBOX = null, OBBOX = null, curSym = null;
const symsShown = () => LIVE.syms.filter(x => !curSym || x === curSym);
async function livePoll() {
  const srcs = order("L", ["binance", "okx", "gate"]); if (!srcs.length) { renderLive(); return; }
  live.n++;
  let prim = null, name = null; live.errs = {};
  for (const k of srcs) {
    try { const o = await LSRC[k].get(); if (!validPrices(o)) throw new Error("bad data"); prim = o; name = k; break; }
    catch (e) { live.errs[k] = String(e.message || e).slice(0, 40); coolFail("L", k); }
  }
  if (prim) {
    let chk = live.ok && live.ok.chk && live.n % LIVE.checkEvery ? live.ok.chk : null;
    if (!chk || live.n % LIVE.checkEvery === 1 || live.n === 1) {
      for (const k of order("L", ["okx", "gate", "binance"]).filter(x => x !== name)) {
        try { const o = await LSRC[k].get(); if (validPrices(o)) { chk = {k, o}; break; } } catch (e) { coolFail("L", k); /* the check is optional */ }
      }
    }
    live.ok = {name, prices: prim, chk, at: nowMs(), t0: performance.now()};
  }
  renderLive();
}
function updateHead() { if (window.__updateHead) window.__updateHead(); }
function renderLive() {
  const box = LIVEBOX; if (!box) return; updateHead();
  box.replaceChildren(); box.append($("h2", null, "الأسعار الحية (من المتصفح مباشرة)"));
  const l = live.ok, age = l ? (performance.now() - l.t0) / 1000 : null, stale = !l || age > LIVE.staleSec;
  if (!l) { box.append($("div", "src", "تحذير: تعذّر جلب الأسعار الحية من كل المصادر: " + Object.entries(live.errs).map(([k, v]) => arSrc(k) + " " + arSrc(v)).join("، "))); return; }
  for (const s of symsShown()) {
    const row = $("div", "lrow"); row.append($("span", "lsym", s));
    const v = $("bdi", "val", String(l.prices[s])); v.dir = "ltr"; row.append(v);
    if (l.chk) { const d = Math.abs(l.prices[s] - l.chk.o[s]) / l.chk.o[s] * 100, okc = d <= LIVE.maxDiff;
      row.append($("span", "pill " + (okc ? "p-ok" : "p-bad"), okc ? "متطابق " + d.toFixed(3) + "%" : "تحذير فرق " + d.toFixed(2) + "%")); }
    box.append(row);
  }
  const f = $("div", "src"); f.append($("span", "pill p-lbl", LABELS.live), $("span", "pill " + (stale ? "p-bad" : "p-ok"), stale ? "قديمة" : "محدّثة"));
  f.append(" المصدر: "); const a = $("a", null, LSRC[l.name].name); a.href = LSRC[l.name].url; a.rel = "noopener"; f.append(a);
  if (l.name !== "binance") f.append(" (بديل: " + Object.keys(live.errs).map(arSrc).join("، ") + " تعذّر)");
  if (l.chk) f.append(" | المطابقة: " + LSRC[l.chk.k].name);
  else f.append(" | تحذير: بلا مطابقة");
  f.append(" | الوقت: "); f.append(timeEl(l.at));
  f.append(" | العمر: " + Math.round(age) + " ث");
  box.append(f);
}
function startLive(main) {
  const box = $("section", "live"); box.id = "live"; LIVEBOX = box;
  renderLive();
  let timer = null;
  const tick = async () => { if (document.hidden || !navigator.onLine) { renderLive(); return; } try { await livePoll(); } catch (e) { /* shown as stale */ } };
  const loop = () => { clearInterval(timer); tick(); timer = setInterval(() => { tick(); }, LIVE.pollMs); };
  document.addEventListener("visibilitychange", () => { if (!document.hidden) loop(); });
  window.addEventListener("online", loop);
  setInterval(renderLive, 1000);
  loop();
}

// ---- Live order book view: browser only, labelled live, nothing stored, never used in a backtest (no free history exists).
const OB = {maxBand: 0.25, pollMs: 10000, staleSec: 35};
const OBSRC = {
  binance: {name: "مرآة بيانات باينانس العامة", url: "https://data-api.binance.vision/api/v3/depth",
    get: async s => { const r = await fetch("https://data-api.binance.vision/api/v3/depth?symbol=" + s + "USDT&limit=100", {cache: "no-store"}); if (!r.ok) throw new Error("binance " + r.status); const d = await r.json(); return {bids: d.bids, asks: d.asks}; }},
  okx: {name: "أو كي إكس", url: "https://www.okx.com/api/v5/market/books",
    get: async s => { const r = await fetch("https://www.okx.com/api/v5/market/books?instId=" + s + "-USDT&sz=100", {cache: "no-store"}); if (!r.ok) throw new Error("okx " + r.status); const d = (await r.json()).data[0]; return {bids: d.bids, asks: d.asks}; }},
  gate: {name: "جيت", url: "https://api.gateio.ws/api/v4/spot/order_book",
    get: async s => { const r = await fetch("https://api.gateio.ws/api/v4/spot/order_book?currency_pair=" + s + "_USDT&limit=100", {cache: "no-store"}); if (!r.ok) throw new Error("gate " + r.status); const d = await r.json(); return {bids: d.bids, asks: d.asks}; }},
};
// Pure function (tested): imbalance inside a price band around the mid. band = smaller of OB.maxBand and what both sides of the 100 levels really cover.
function obMetrics(raw) {
  const b = raw.bids.map(x => [Number(x[0]), Number(x[1])]), a = raw.asks.map(x => [Number(x[0]), Number(x[1])]);
  if (!b.length || !a.length || [...b, ...a].some(x => !(x[0] > 0) || !(x[1] >= 0))) throw new Error("bad book");
  if (b[0][0] >= a[0][0]) throw new Error("crossed book");
  const mid = (b[0][0] + a[0][0]) / 2, reach = Math.min((mid - b[b.length - 1][0]) / mid * 100, (a[a.length - 1][0] - mid) / mid * 100);
  const band = Math.max(Math.min(OB.maxBand, reach), 0);
  const bv = b.filter(x => x[0] >= mid * (1 - band / 100)).reduce((t, x) => t + x[1], 0);
  const av = a.filter(x => x[0] <= mid * (1 + band / 100)).reduce((t, x) => t + x[1], 0);
  const wallOf = (side, sgn) => { const q = side.map(x => x[1]).sort((x, y) => x - y), med = q[Math.floor(q.length / 2)] || 0; let best = null;
    side.forEach(x => { const d = Math.abs(x[0] - mid) / mid * 100; if (d <= 1 && med > 0 && x[1] >= 4 * med && (!best || x[1] > best.q)) best = {p: x[0], q: x[1], dist: d, x: x[1] / med}; }); return best; };
  return {mid, spreadPct: (a[0][0] - b[0][0]) / mid * 100, band, bv, av, imb: bv + av > 0 ? (bv - av) / (bv + av) : 0, bidWall: wallOf(b), askWall: wallOf(a)};
}
const ob = {ok: null, errs: {}};
async function obPoll() {
  const srcs = order("O", ["binance", "okx", "gate"]); if (!srcs.length) { renderOb(); return; }
  ob.errs = {};
  for (const k of srcs) {
    try {
      const out = {};
      await Promise.all(LIVE.syms.map(async s => { out[s] = obMetrics(await OBSRC[k].get(s)); }));
      ob.ok = {name: k, m: out, at: nowMs(), t0: performance.now()}; renderOb(); return;
    } catch (e) { ob.errs[k] = String(e.message || e).slice(0, 40); coolFail("O", k); }
  }
  renderOb();
}
function renderOb() {
  const box = OBBOX; if (!box) return;
  box.replaceChildren(); box.append($("h2", null, "دفتر الأوامر الحي (من المتصفح مباشرة)"));
  const o = ob.ok, age = o ? (performance.now() - o.t0) / 1000 : null, stale = !o || age > OB.staleSec;
  if (!o) { box.append($("div", "src", "تحذير: تعذّر جلب دفتر الأوامر من كل المصادر: " + Object.entries(ob.errs).map(([k, v]) => arSrc(k) + " " + arSrc(v)).join("، "))); return; }
  for (const s of symsShown()) {
    const m = o.m[s], row = $("div", "lrow"); row.append($("span", "lsym", s));
    const pct = Math.round((m.imb + 1) / 2 * 100), bar = $("span", "obbar"), g = $("i", "obg"), r = $("i", "obr");
    g.style.width = pct + "%"; r.style.width = (100 - pct) + "%"; bar.append(g, r); row.append(bar);
    const t = $("bdi", "src", (m.imb >= 0 ? "+" : "") + (m.imb * 100).toFixed(0) + "%"); t.dir = "ltr"; row.append(t);
    box.append(row);
    const d = $("div", "src", "اختلال الشراء/البيع (الشراء ناقص البيع على مجموعهما) داخل نطاق ±" + m.band.toFixed(3) + "% | شراء " + Number(m.bv.toPrecision(5)) + " | بيع " + Number(m.av.toPrecision(5)) + " | فارق السعر بين أفضل شراء وأفضل بيع " + m.spreadPct.toFixed(4) + "%");
    box.append(d);
  }
  const f = $("div", "src"); f.append($("span", "pill p-lbl", LABELS.live), $("span", "pill " + (stale ? "p-bad" : "p-ok"), stale ? "قديمة" : "محدّثة"));
  f.append(" المصدر: "); const a = $("a", null, OBSRC[o.name].name); a.href = OBSRC[o.name].url; a.rel = "noopener"; f.append(a);
  if (o.name !== "binance") f.append(" (بديل: " + Object.keys(ob.errs).map(arSrc).join("، ") + " تعذّر)");
  f.append(" | الوقت: "); f.append(timeEl(o.at));
  f.append(" | العمر: " + Math.round(age) + " ث"); box.append(f);
  box.append($("div", "src", "النسبة المئوية بجوار الشريط هي اختلال الشراء/البيع. عرض النطاق يختلف من عملة لأخرى (مثلا ETH أضيق بكثير)، فلا تقارن الأشرطة بين العملات. لقطة لحظية لأول 100 مستوى فقط، أخضر = أوامر شراء واقفة أكثر، أحمر = أوامر بيع أكثر. الأوامر الواقفة قد تُلغى أو تكون وهمية، ولا تدل على نية. لا يُحفظ لها تاريخ ولا تدخل في أي اختبار رجعي."));
}
function startOb(anchor) {
  const box = $("section", "live"); box.id = "obook"; OBBOX = box; renderOb();
  let timer = null; const tick = async () => { if (document.hidden || !navigator.onLine) { renderOb(); return; } try { await obPoll(); } catch (e) { /* shown as stale */ } };
  const loop = () => { clearInterval(timer); tick(); timer = setInterval(tick, OB.pollMs); };
  document.addEventListener("visibilitychange", () => { if (!document.hidden) loop(); }); window.addEventListener("online", loop);
  setInterval(renderOb, 1000); loop();
}

async function main() {
  const meta = await getJSON("data/meta.json", true);
  bust = meta.generated_at;
  const g = ageH(meta.generated_at);   // age of the last pipeline run: the banner's signal only, never the data's age
  const gen = document.getElementById("gen");
  gen.textContent = "جارٍ تحميل السجلات وحساب عمرها...";
  const failed = Object.entries(meta.modules).filter(([, m]) => m.status === "failed").map(([id]) => id);
  const staleMods = Object.entries(meta.modules).filter(([, m]) => m.status === "stale").map(([id]) => id);
  const msgs = [];
  if (g > 26) msgs.push("البيانات قديمة: آخر تحديث قبل " + g.toFixed(0) + " ساعة (الحد 26 ساعة)");
  if (failed.length) msgs.push("وحدات فشلت: " + failed.join("، "));
  if (staleMods.length) msgs.push("بياناتها قديمة: " + staleMods.join("، ") + " (عمر كل وحدة وحدّها الأقصى في تبويب النظام)");
  if (meta.manifest_errors.length) msgs.push("أخطاء في تعريف الوحدات");
  if (Number(meta.app_version || 0) > APP_VERSION) msgs.push("نسخة أحدث من الصفحة متاحة: أعد تحميل الصفحة (قد تكون نسخة قديمة محفوظة مؤقتا)");
  const bn = document.getElementById("banner");
  if (offline) msgs.unshift("غير متصل: عرض آخر نسخة محفوظة، والأعمار تقريبية");
  if (msgs.length) { bn.textContent = msgs.join(" | "); bn.hidden = false; }
  const nav = document.getElementById("tabs"), main = document.getElementById("main");
  startLive(main);
  startOb(null);
  // Load every output once, then group the records by coin (display only; no values are changed).
  const all = [];
  const HEAVY = ["forward-log", "forward-score", "forward-archive", "rec-log"];   // growing history files: the page only needs the summary
  for (const [id, m] of Object.entries(meta.modules)) {
    for (const o of m.outputs) {
      if (HEAVY.includes(o)) continue;
      try { const d = await getJSON("data/" + o + ".json"); d.records.forEach(r => all.push({m, r})); }
      catch (e) { all.push({m, err: o}); }
    }
  }
  // Header freshness (the numbers describe the data, not the build). A module's newest record is its current
  // reading, so the header shows the newest and the oldest of those, and flags every module past STALE_H.
  const ageOf = t => (nowMs() - t) / 36e5;
  const fresh = [];
  for (const m of Object.values(meta.modules)) {
    const ts = all.filter(x => x.m === m && x.r && x.r.fetched_at).map(x => Date.parse(x.r.fetched_at)).filter(t => !isNaN(t));
    m.newestRec = ts.length ? Math.max(...ts) : null;
    if (m.newestRec != null) fresh.push({m, t: m.newestRec});
  }
  const newestRec = fresh.reduce((a, b) => (!a || b.t > a.t ? b : a), null);
  const oldestRec = fresh.reduce((a, b) => (!a || b.t < a.t ? b : a), null);
  const flaggedMods = fresh.filter(x => x.m.status !== "idle" && ageOf(x.t) > STALE_H);
  {
    gen.replaceChildren();
    const line = () => { const s = $("span", "genline"); gen.append(s); return s; };
    if (!fresh.length) gen.append("تعذّر حساب عمر السجلات: لم يُحمّل أي سجل");
    if (newestRec) { const l = line(); l.append("أحدث سجل في الوحدات: "); l.append(timeEl(newestRec.t)); l.append(" | قبل " + ageOf(newestRec.t).toFixed(1) + " ساعة"); }
    if (oldestRec) { const l = line(); l.append("أقدم سجل في الوحدات: "); l.append(timeEl(oldestRec.t)); l.append(" | قبل " + ageOf(oldestRec.t).toFixed(1) + " ساعة | الوحدة: " + oldestRec.m.name_ar + (oldestRec.m.status === "frozen" ? " (مجمّدة بقرار)" : "")); }
    if (fresh.length && flaggedMods.length) {
      const l = line(), nFroz = flaggedMods.filter(x => x.m.status === "frozen").length;
      l.append($("span", "pill p-bad", flaggedMods.length + " وحدة أحدث سجل فيها أقدم من ساعة"), " ");
      // Name them when there are few; past that the header would run a full screen, so it points at the marks.
      if (flaggedMods.length <= 4) l.append(flaggedMods.map(x => x.m.name_ar + (x.m.status === "frozen" ? " (مجمّدة بقرار)" : "")).join("، "));
      else l.append("العلامة على كل بطاقة، والأسماء والأعمار في تبويب النظام" + (nFroz ? " (منها " + nFroz + " مجمّدة بقرار)" : ""));
    } else if (fresh.length) {
      const active = fresh.some(x => x.m.status !== "idle");
      if (active) line().append($("span", "pill p-ok", "كل الوحدات النشطة أحدث سجل فيها أقل من ساعة"));
      if (fresh.some(x => x.m.status === "idle")) line().append($("span", "pill p-lbl", "سجلات الديمو خاملة بلا صفقات جديدة"));
    }
  }
  const coinOf = r => { const x = /(xaut|bnb|eth|sol)usdt/.exec(r.id); return x ? x[1].toUpperCase() : null; };
  const SECS = [
    ["levels", "المستويات المراقَبة (فرضيات)", r => /^levels\./.test(r.id)],
    ["watch", "متابعة الإغلاق اليومي (مستويات المستخدم)", r => /^watch\./.test(r.id)],
    ["demo", "نتائج الحساب التجريبي (ديمو)", r => /^demo\./.test(r.id)],
    ["news", "الأخبار والأحداث المجدولة", r => /^news\./.test(r.id)],
    ["rec", "المستويات والمنطقة وما يقيسه الاختبار (فرضية)", r => /^recommendation\./.test(r.id)],
    ["fwd", "السجل الأمامي: ماذا حدث بعد التوصية", r => /^forwardsummary\./.test(r.id)],
    ["price", "لقطة السعر والفحص", r => /^(price|change24h)\./.test(r.id)],
    ["kline", "الشموع", r => /^kline\./.test(r.id)],
    ["flow", "التدفق (دلتا المشترين والبائعين)", r => /^flow\./.test(r.id)],
    ["profile", "بروفايل الحجم", r => /^profile\./.test(r.id)],
    ["intent", "مؤشرات النية (فرضيات)", r => /^intent\./.test(r.id)],
    ["tests", "الاختبارات الرجعية (محاكاة)", r => /^backtest\./.test(r.id)],
  ];
  const find = (c, f) => all.filter(x => x.r && coinOf(x.r) === c && f(x.r));
  const fx = n => Number(Number(n).toPrecision(6)).toString(), sg0 = x => (x > 0 ? "+" : "") + fx(x);
  function oneLine(key, c) {
    const L = {rec: () => { const x = find(c, r => /^recommendation\./.test(r.id))[0]; if (!x) return ""; return STANCEAR[x.r.value.stance] + " | " + stageLabel(x.r.value.edge); },
      watch: () => { const x = find(c, r => /^watch\./.test(r.id))[0]; if (!x) return ""; const v = x.r.value; return "آخر إغلاق " + fx(v.last_close.close) + " | " + ({above: "فوق", below: "تحت", between: "بين المستويين"}[v.state]); },
      demo: () => { const x = find(c, r => /^demo\./.test(r.id))[0]; if (!x) return ""; const v = x.r.value; return "صفقات " + v.trades + " | الصافي " + sg0(v.total_net_pct) + "% | " + (v.stage > 0 ? "مرحلة " + v.stage : "لا مرحلة"); },
      fwd: () => { const x = find(c, r => /^forwardsummary\./.test(r.id))[0]; if (!x) return ""; return "سُجّل " + x.r.value.logged + " | حُسب " + x.r.value.scored + " | لمس المنطقة " + x.r.value.touched; },
      news: () => { const x = find(c, r => /^news\./.test(r.id))[0]; if (!x) return ""; const sx = x.r.value.stance; return (sx.wait ? "انتظر (حدث مجدول)" : "لا حدث مجدول قريب") + (sx.leak_trap ? " | احتمال تسريب أو فخ" : ""); },
      tests: () => { const x = find(c, r => /^backtest\./.test(r.id))[0]; if (!x) return ""; const p = Object.values(x.r.value.strategies).filter(r => r.out_of_sample && r.out_of_sample.trades); const pos = p.filter(r => r.out_of_sample.avg_net_per_trade_pct > 0).length; return pos + " من " + p.length + " قواعد موجبة خارج العينة"; },
      levels: () => { const x = find(c, r => /^levels\./.test(r.id))[0]; if (!x) return ""; const pk = levelPick(x.r.value.zones, x.r.value.price_ref), f = n => Number(Number(n).toPrecision(7)); return "أقرب دعم " + (pk.sup1 ? f(pk.sup1.mid) : "-") + " | أقرب مقاومة " + (pk.res1 ? f(pk.res1.mid) : "-"); },
      kline: () => { const x = find(c, r => /^kline\..*\.1h$/.test(r.id))[0]; return x ? "آخر إغلاق ساعة: " + fx(x.r.value[x.r.value.length - 1][4]) : ""; },
      flow: () => { const x = find(c, r => /^flow\..*\.1h$/.test(r.id))[0]; return x ? "صافي آخر ساعة مغلقة: " + fx(x.r.value[x.r.value.length - 1][4]) : ""; },
      profile: () => { const x = find(c, r => /^profile\..*\.24h$/.test(r.id))[0]; return x ? "أكثر سعر تداولا 24 ساعة: " + fx(x.r.stats.poc) : ""; },
      intent: () => { const x = find(c, r => r.unit === "divergence")[0]; return x ? "تباعد السعر والدلتا: " + ({"no divergence": "لا يوجد", "price up while net taker flow is selling": "سعر صاعد وبيع صافٍ", "price down while net taker flow is buying": "سعر هابط وشراء صافٍ"}[x.r.value.state] || "") : ""; },
      price: () => { const x = find(c, r => /^price\./.test(r.id))[0]; return x ? "آخر لقطة: " + fx(x.r.value) : ""; }};
    return L[key] ? L[key]() : "";
  }
  function section(title, line, body, open) { const d = $("details", "sec"); if (open) d.open = true; const sm = $("summary", null, title); if (line) sm.append($("span", "sline", " | " + line)); d.append(sm); body.forEach(x => d.append(x)); return d; }
  const placeholder = (t, m) => { const d = $("div", "head"); d.append($("div", "src", m)); return section(t, "لم يُبنَ بعد", [d], false); };
  const coins = ["XAUT", "ETH", "SOL", "BNB"], modIdle = Object.values(meta.modules).filter(m => m.status === "idle").length, modOk = Object.values(meta.modules).filter(m => m.status === "ok" || m.status === "idle").length, modAll = Object.keys(meta.modules).length;
  function headFor(c) {
    const h = $("div", "head"); h.append($("h2", null, c + " / USDT"));
    const hp = $("div"); hp.append("السعر الحي: "); const v = $("bdi", "val", "..."); v.id = "headprice"; v.dir = "ltr"; hp.append(v); h.append(hp);
    const rx = find(c, r => /^recommendation\./.test(r.id))[0], sv = rx ? rx.r.value : null, st = $("div"); st.append("الحالة المقاسة: ", $("span", "pill " + (sv && sv.stance !== "wait" ? "p-ok" : "p-warn"), sv ? STANCEAR[sv.stance] : "لا إشارة مقاسة"), $("span", "pill p-lbl", "فرضية"));
    if (sv && !sv.edge.proven) st.append($("span", "pill " + (sv.edge.stage > 0 ? "p-warn" : "p-bad"), stageLabel(sv.edge))); h.append(st);
    h.append($("div", "src", sv ? "لا تُعرض حالة إيجابية حتى تثبت قاعدة ميزتها خارج العينة بعد الرسوم. التفاصيل والأسباب في قسم المستويات." : "لا قياس متاح الآن."));
    h.append($("div", "src", "حالة النظام: " + modOk + " من " + modAll + " وحدات سليمة" + (modIdle ? " | سجلات خاملة بلا صفقات جديدة: " + modIdle : "") + " | أحدث سجل قبل " + (newestRec ? ageOf(newestRec.t).toFixed(1) : "?") + " ساعة"));
    return h;
  }
  function updateHeadImpl() { const v = document.getElementById("headprice"); if (!v) return; const l = live.ok; v.textContent = l && curSym && l.prices[curSym] != null ? String(l.prices[curSym]) : "..."; }
  window.__updateHead = updateHeadImpl;
  async function show(t) {
    [...nav.children].forEach(b => b.classList.toggle("on", b.dataset.t === t));
    main.replaceChildren(); curSym = coins.includes(t) ? t : null;
    main.append(subNav(t, x => show(x)));
    if (sub === "tables") { tablesFor(t, all, coins, coinOf, meta).forEach(x => main.append(x)); return; }
    if (meta.manifest_errors.length) main.append($("div", "card", "أخطاء في تعريف الوحدات: " + meta.manifest_errors.join("؛ ")));
    if (curSym) {
      main.append(headFor(t));
      for (const [key, title, f] of SECS) {
        const items = find(t, f); if (!items.length) continue;
        if (key === "price") { main.append(LIVEBOX, OBBOX); renderLive(); renderOb(); }
        const body = items.map(x => recCard(x.m, x.r, t));
        if (key === "news") all.filter(x => x.r && x.r.unit === "news-impact").forEach(x => body.push(recCard(x.m, x.r, t)));
        main.append(section(title, oneLine(key, t), body, key === "levels" || key === "price" || key === "rec"));
      if (t === "XAUT") { const eng = all.filter(x => x.r && x.r.unit === "rec-log-summary")[0], dem = all.filter(x => x.r && x.r.unit === "demo")[0]; if (eng) main.append(engineCard(eng, dem)); }
      }
    } else if (t === "journal") {
      const h = $("div", "head"); h.append($("h2", null, "دفتر الصفقات (ديمو، فلوس افتراضية)"));
      h.append($("div", "src", "سجل منظم للصفقات المقفولة والأوامر المعلّقة وأسباب كل منطقة والنتيجة والأسلوب المستخدم. محاكاة فقط، وبدون أرصدة أو بيانات حساب."));
      main.append(h);
      const js = all.filter(x => x.r && /^journal\./.test(x.r.id));
      if (!js.length) main.append($("div", "card", "دفتر الصفقات غير متاح الآن"));
      js.forEach(x => main.append(recCard(x.m, x.r, "XAUT")));
    } else if (t === "reclog") {
      const h = $("div", "head"); h.append($("h2", null, "سجل القرارات"));
      h.append($("div", "src", "كل قرار بتعرضه وحجمه وسببه ومستوى إبطاله ووقته، والنتيجة تُحسب لاحقا من نفس المنصة بعد الرسوم. القرار لا يُعدّل بعد كتابته."));
      main.append(h);
      const xs = all.filter(x => x.r && x.r.unit === "rec-log-summary");
      if (!xs.length) main.append($("div", "card", "لا قرارات مسجلة بعد. القسم يمتلئ عندما تصل قرارات وكيل الديمو."));
      xs.forEach(x => main.append(recCard(x.m, x.r)));
    } else {
      const h = $("div", "head"); h.append($("h2", null, "حالة النظام"));
      h.append($("div", "src", "آخر تشغيل للمشغّل (وقت البناء، وليس وقت البيانات): ")); h.lastChild.append(timeEl(Date.parse(meta.generated_at)));
      const modFrozen = Object.values(meta.modules).filter(m => m.status === "frozen").length;
      h.append($("div", "src", "الوحدات السليمة: " + modOk + " من " + modAll + (modIdle ? " | سجلات خاملة بلا صفقات جديدة: " + modIdle : "") + (modFrozen ? " | مجمّدة بقرار: " + modFrozen : "") + " | أحدث سجل: " + (newestRec ? ageOf(newestRec.t).toFixed(1) : "-") + " ساعة | أقدم سجل: " + (oldestRec ? ageOf(oldestRec.t).toFixed(1) + " ساعة (" + oldestRec.m.name_ar + ")" : "-")));
      for (const [id, m] of Object.entries(meta.modules)) {
        const r = $("div", "src"); r.append(m.name_ar + ": ");
        r.append($("span", "pill " + (m.status === "ok" || m.status === "idle" ? "p-ok" : m.status === "frozen" ? "p-lbl" : "p-bad"), m.status === "ok" ? "سليمة" : m.status === "idle" ? "خاملة" : m.status === "stale" ? "قديمة" : m.status === "frozen" ? "مجمّدة" : "فشلت"));
        if (m.last_ok) { r.append(m.status === "idle" ? " آخر صفقة: " : " آخر بيانات: "); r.append(timeEl(Date.parse(m.last_ok)));
          if (m.status === "idle") r.append(" (لا توجد صفقة جديدة)");
          else if (m.status === "frozen") r.append(" (لا تتحدث: " + ((m.frozen && m.frozen.reason_ar) || "السجل محفوظ يدويا والمحرك مجمّد بقرار") + ")");
          else r.append(" (قبل " + ageH(m.last_ok).toFixed(1) + " ساعة، الحد " + m.max_age_hours + " ساعة)"); }
        if (m.last_run) { r.append(" | آخر تشغيل: "); r.append(timeEl(Date.parse(m.last_run))); }
        h.append(r);
      }
      main.append(h);
      all.filter(x => !x.r || (!coinOf(x.r) && x.r.unit !== "rec-log-summary" && x.r.unit !== "news-impact")).forEach(x => main.append(x.r ? recCard(x.m, x.r) : $("div", "card", "تعذّر تحميل " + x.err)));
    }
  }
  [...coins, "journal", "reclog", "system"].forEach(t => { const b = $("button", null, t === "system" ? "النظام" : t === "journal" ? "دفتر الصفقات" : t === "reclog" ? "سجل القرارات" : t); b.dataset.t = t; b.onclick = () => show(t); nav.append(b); });
  show("XAUT");
}
main().catch(e => { document.getElementById("gen").textContent = "تعذّر تحميل البيانات: " + e.message; });

if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js", {updateViaCache: "none"}).catch(() => {});
