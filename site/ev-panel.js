"use strict";
// Event-anchored reaction panel for the news section. Static measured numbers, no fetching.
// Source: Binance XAUTUSDT 1m klines, 18,000 bars, 2026-11-23 00:00 to 2026-12-05 11:59 UTC.
// Denominator: 22 distinct scheduled stamps (the file has 61 rows but 11 share a minute and 32 sit in the 13:00Z hour).
(function () {
  const D = {
    asof: "2026-12-05 13:00 UTC",
    rows: 61, stamps: 22, ctrl: 440,
    cells: [
      {h: "1د",   e: [0.049, 50.0], c: [0.022, 19.3]},
      {h: "5د",   e: [0.092, 45.5], c: [0.061, 20.7]},
      {h: "15د",  e: [0.142, 40.9], c: [0.114, 20.9]},
      {h: "60د",  e: [0.384, 40.9], c: [0.227, 20.9]},
      {h: "240د", e: [0.706, 22.7], c: [0.366, 18.0]}
    ]
  };
  window.evPanel = function () {
    const mk = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
    const w = mk("div", "lvl");
    const h = mk("b");
    h.append("قياس مربوط بوقت الحدث المجدول (ساعة الإصدار = الصفر) ");
    h.append(mk("span", "pill p-lbl", "مقاس"));
    w.append(h);
    const src = mk("div", "src");
    src.append("دقة القياس دقيقة واحدة فقط، ولا شيء تحت الدقيقة. المصدر: شموع XAUTUSDT دقيقة من باينانس، 18,000 شمعة من ");
    const d1 = document.createElement("bdi"); d1.dir = "ltr"; d1.textContent = "2026-11-23 00:00";
    const d2 = document.createElement("bdi"); d2.dir = "ltr"; d2.textContent = "2026-12-05 11:59";
    src.append(d1, " إلى ", d2, " UTC.");
    w.append(src);
    w.append(mk("div", "src", "المقام 22 توقيتاً مستقلاً وليس 61 صفاً: 11 صفاً في نفس الدقيقة و32 داخل ساعة 13:00Z، فالنوافذ تتداخل وليست مستقلة."));
    w.append(mk("div", "src", "في كل خلية ثلاثة أسطر بالترتيب: الوسيط، ثم نسبة الحركة التي تجاوزت p90، ثم حجم العينة n. الأفق بالدقائق، فـ 1د تعني دقيقة واحدة. عمود الحدث بجانبه عمود الضابط المسحوب من نفس الساعة في أيام أخرى."));
    const t = mk("table");
    t.dir = "rtl";
    t.style.cssText = "width:100%;border-collapse:collapse;font-size:11px;margin:6px 0;table-layout:fixed";
    const row = () => { const r = document.createElement("tr"); t.append(r); return r; };
    const head = row();
    ["الأفق", "الحدث", "الضابط بنفس الساعة"].forEach(x => {
      const c = document.createElement("th"); c.textContent = x;
      c.style.cssText = "border-bottom:1px solid #D4AF37;padding:3px;text-align:center;font-weight:600";
      head.append(c);
    });
    D.cells.forEach(k => {
      const r = row();
      const a = document.createElement("td"); a.textContent = k.h;
      a.style.cssText = "border-bottom:1px solid #333;padding:3px;text-align:center;white-space:nowrap";
      const cell = (med, gt, nn) => {
        const td = document.createElement("td");
        td.style.cssText = "border-bottom:1px solid #333;padding:3px;text-align:center";
        const v = document.createElement("div"); v.dir = "ltr"; v.style.cssText = "font-weight:600;white-space:nowrap"; v.textContent = med.toFixed(3) + "%";
        const g = document.createElement("div"); g.style.cssText = "font-size:11px;white-space:nowrap"; g.textContent = "فوق p90: " + gt.toFixed(1) + "%";
        const s = document.createElement("div"); s.dir = "ltr"; s.style.cssText = "opacity:.65;font-size:11px;white-space:nowrap"; s.textContent = "n=" + nn;
        td.append(v, g, s); return td;
      };
      r.append(a, cell(k.e[0], k.e[1], D.stamps), cell(k.c[0], k.c[1], D.ctrl));
    });
    w.append(t);
    w.append(mk("div", "src", "معنى «فوق p90»: نسبة الصفوف التي كانت حركتها المطلقة أكبر من p90 لحركة الفترة كلها عند نفس الأفق. العتبة محسوبة من 17,880 دقيقة عند 60، ومن 17,520 عند 240. الدقيقة العادية تتجاوزها 10% من الوقت، والضابط بنفس الساعة يقف عند نحو 20% لأن ساعات الأحداث أكثر تقلباً، فالمقارنة الصحيحة مع عمود الضابط وليست مع 10%."));
    w.append(mk("div", "src", "قبل الحدث: 15 توقيتاً نظيفاً، الوسيط 0.193% والضابط 0.237%، وفوق p90 نسبة 13.3% مقابل 22.7%. الفرق داخل الضجيج، فلا إثبات لتسريب ولا وصف للنافذة بالهدوء."));
    w.append(mk("div", "src", "عمود الأهمية غير مستخدم كفلتر: الصفوف الـ28 المصنفة unrated فيها أكبر الحركات (وسيط 0.376% عند دقيقة و0.862% عند 15 دقيقة) بينما MEDIUM الأصغر، فالتصنيف لا يرتب الحركة."));
    const fin = mk("div", "src");
    const asof = document.createElement("bdi"); asof.dir = "ltr"; asof.textContent = D.asof;
    fin.append("حُسب: ", asof, " على ", String(D.rows), " صفاً و", String(D.stamps), " توقيتاً و", String(D.ctrl), " ضابطاً.");
    w.append(fin);
    return w;
  };
})();
