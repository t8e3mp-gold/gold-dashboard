"use strict";
// Event-anchored reaction panel for the news tab. Static measured numbers, no fetching.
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
    w.append(mk("div", "src", "دقة القياس دقيقة واحدة فقط، ولا شيء تحت الدقيقة. المصدر: شموع XAUTUSDT دقيقة من باينانس، 18,000 شمعة من 2026-11-23 00:00 إلى 2026-12-05 11:59 UTC."));
    w.append(mk("div", "src", "المقام 22 توقيتاً مستقلاً وليس 61 صفاً: 11 صفاً في نفس الدقيقة و32 داخل ساعة 13:00Z، فالنوافذ تتداخل وليست مستقلة."));
    const t = mk("table");
    t.dir = "ltr";
    t.style.cssText = "width:100%;border-collapse:collapse;font-size:12px;margin:6px 0";
    const row = () => { const r = document.createElement("tr"); t.append(r); return r; };
    const head = row();
    ["الأفق (د = دقيقة)", "الحدث: الوسيط | فوق p90", "الضابط بنفس الساعة: الوسيط | فوق p90"].forEach(x => {
      const c = document.createElement("th"); c.textContent = x;
      c.style.cssText = "border-bottom:1px solid #D4AF37;padding:3px;text-align:right;font-weight:600";
      head.append(c);
    });
    D.cells.forEach(k => {
      const r = row();
      const a = document.createElement("td"); a.textContent = k.h;
      a.style.cssText = "border-bottom:1px solid #333;padding:3px;text-align:right;white-space:nowrap";
      const cell = (med, gt, nn) => {
        const td = document.createElement("td");
        td.style.cssText = "border-bottom:1px solid #333;padding:3px;text-align:right";
        const v = document.createElement("bdi"); v.dir = "ltr"; v.textContent = med.toFixed(3) + "% | " + gt.toFixed(1) + "%";
        const s = document.createElement("div"); s.dir = "ltr"; s.style.cssText = "opacity:.65;font-size:11px"; s.textContent = "n=" + nn;
        td.append(v, s); return td;
      };
      r.append(a, cell(k.e[0], k.e[1], D.stamps), cell(k.c[0], k.c[1], D.ctrl));
    });
    w.append(t);
    w.append(mk("div", "src", "«فوق p90» = نسبة الصفوف التي |حركتها| أكبر من p90 لـ|الحركة| عند نفس الأفق على كل دقائق الفترة: 17,880 دقيقة عند 60، و17,520 عند 240. دقيقة عادية تكون فوقه 10%، والضابط بنفس الساعة يقف عند نحو 20% لأن ساعات الأحداث أكثر تقلباً، فالمقارنة الصحيحة مع عمود الضابط وليس مع 10%."));
    w.append(mk("div", "src", "قبل الحدث: 15 توقيتاً نظيفاً، الوسيط 0.193% والضابط 0.237%، وفوق p90 13.3% مقابل 22.7%. الفرق داخل الضجيج، فلا إثبات لتسريب ولا وصف للنافذة بالهدوء."));
    w.append(mk("div", "src", "عمود الأهمية غير مستخدم كفلتر: الصفوف الـ28 المصنفة unrated فيها أكبر الحركات (وسيط 0.376% عند دقيقة و0.862% عند 15 دقيقة) بينما MEDIUM الأصغر، فالتصنيف لا يرتب الحركة."));
    w.append(mk("div", "src", "حُسب: " + D.asof + " على " + D.rows + " صفاً و" + D.stamps + " توقيتاً و" + D.ctrl + " ضابطاً."));
    return w;
  };
})();
