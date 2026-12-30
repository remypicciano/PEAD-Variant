/* PEAD walkthrough — reads data/results.json and renders every section. */

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

const COLORS = {
  baseline: "#5eead4",
  surprise_weighted: "#818cf8",
  vol_adjusted: "#fbbf24",
  trailing_stop: "#fb7185",
  full: "#c084fc",
  spy: "#60a5fa",
  equal_weight: "#94a3b8",
};

const NAMES = {
  baseline: "Baseline",
  surprise_weighted: "Surprise-weighted",
  vol_adjusted: "Volatility-adjusted",
  trailing_stop: "Trailing stop",
  full: "Full model",
  spy: "SPY buy & hold",
  equal_weight: "Equal-weight universe",
};

const fmtInt = (v) => Math.round(v).toLocaleString("en-US");
const fmtMoney = (v) => "$" + Math.round(v).toLocaleString("en-US");
const fmtMoneyK = (v) =>
  v >= 1e6 ? "$" + (v / 1e6).toFixed(2) + "M" : "$" + Math.round(v / 1000) + "k";
const fmtPct = (v, d = 1) => (v * 100).toFixed(d) + "%";
const fmtSignedPct = (v, d = 2) => (v >= 0 ? "+" : "") + v.toFixed(d) + "%";
const cls = (v) => (v >= 0 ? "pos" : "neg");

const tooltip = $("#tooltip");
function showTooltip(html, x, y) {
  tooltip.innerHTML = html;
  tooltip.style.left = Math.min(Math.max(x, 110), window.innerWidth - 110) + "px";
  tooltip.style.top = Math.max(y - 12, 60) + "px";
  tooltip.classList.add("show");
}
function hideTooltip() {
  tooltip.classList.remove("show");
}

function svgEl(tag, attrs = {}, text) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  if (text !== undefined) el.textContent = text;
  return el;
}

function makeSvg(width, height) {
  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    preserveAspectRatio: "xMidYMid meet",
    role: "img",
  });
  return svg;
}

/* ------------------------------------------------------------------ nav */

function setupRail() {
  const nav = $("#rail-nav");
  const sections = $$("main section[data-nav], header[data-nav]");
  sections.forEach((section) => {
    const link = document.createElement("a");
    link.href = "#" + section.id;
    link.textContent = section.dataset.nav;
    nav.appendChild(link);
  });

  const links = $$("a", nav);
  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const id = entry.target.id;
        links.forEach((link) => {
          link.classList.toggle("active", link.getAttribute("href") === "#" + id);
        });
      });
    },
    { rootMargin: "-45% 0px -50% 0px", threshold: 0 }
  );
  sections.forEach((section) => observer.observe(section));
}

function setupProgress() {
  const bar = $("#progress-bar");
  const update = () => {
    const max = document.documentElement.scrollHeight - window.innerHeight;
    const value = max > 0 ? (window.scrollY / max) * 100 : 0;
    bar.style.width = Math.min(Math.max(value, 0), 100) + "%";
  };
  window.addEventListener("scroll", update, { passive: true });
  window.addEventListener("resize", update);
  update();
}

/* --------------------------------------------------------------- reveal */

function showAllReveals() {
  $$(".reveal").forEach((item) => item.classList.add("in"));
  $$("[data-count]").forEach((el) => animateCounter(el));
}

function setupReveal() {
  const items = $$(".reveal");

  if (!("IntersectionObserver" in window)) {
    showAllReveals();
    return;
  }

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("in");
        observer.unobserve(entry.target);
        $$("[data-count]", entry.target).forEach(animateCounter);
      });
    },
    { rootMargin: "0px 0px -8% 0px", threshold: 0.08 }
  );
  items.forEach((item) => observer.observe(item));

  // Counters that are not inside a .reveal element (hero, stat cards).
  const standalone = $$("[data-count]").filter((el) => !el.closest(".reveal"));
  const counterObserver = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        animateCounter(entry.target);
        counterObserver.unobserve(entry.target);
      });
    },
    { threshold: 0.2 }
  );
  standalone.forEach((el) => counterObserver.observe(el));
}

function animateCounter(el) {
  if (el.dataset.done === "1") return;
  el.dataset.done = "1";

  const target = parseFloat(el.dataset.count);
  const decimals = parseInt(el.dataset.decimals || "0", 10);
  const prefix = el.dataset.prefix || "";
  const suffix = el.dataset.suffix || "";
  const duration = 1100;
  const start = performance.now();
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const render = (value) => {
    let text;
    if (decimals > 0) {
      text = value.toFixed(decimals);
    } else {
      text = Math.round(value).toLocaleString("en-US");
    }
    el.textContent = prefix + text + suffix;
  };

  if (reduceMotion) {
    render(target);
    return;
  }

  function frame(now) {
    const t = Math.min((now - start) / duration, 1);
    const eased = 1 - Math.pow(1 - t, 3);
    render(target * eased);
    if (t < 1) requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

function counter(target, decimals = 0, prefix = "", suffix = "") {
  return `<b data-count="${target}" data-decimals="${decimals}" data-prefix="${prefix}" data-suffix="${suffix}">0</b>`;
}

/* ---------------------------------------------------------------- hero */

function renderHero(data) {
  const { meta, signals, variants, benchmarks } = data;
  const baseline = variants[0].metrics;
  const years = benchmarks.spy.years;

  $("#hero-meta").textContent =
    `${meta.common_start} → ${meta.common_end} · ${fmtMoney(meta.starting_capital)} start`;

  $("#hero-stats").innerHTML = `
    <div class="hero-stat">${counter(signals.events)}<span>earnings events</span></div>
    <div class="hero-stat">${counter(signals.signals)}<span>signals</span></div>
    <div class="hero-stat">${counter(data.data.stocks_requested)}<span>stocks</span></div>
    <div class="hero-stat">${counter(years, 1, "", " yrs")}<span>tested</span></div>
  `;
  $("#rail-date").textContent = data.meta.generated_at.split(" ")[0];

  // Background chart: baseline equity vs SPY, animated stroke draw.
  const curve = variants[0].curve;
  const width = 1400;
  const height = 720;
  const svg = makeSvg(width, height);
  svg.setAttribute("preserveAspectRatio", "none");

  const spy = curve.map((p) => p.spy);
  const base = curve.map((p) => p.equity);
  const max = Math.max(...spy, ...base) * 1.06;
  const min = Math.min(...base, ...spy) * 0.96;

  const toPath = (values) =>
    values
      .map((v, i) => {
        const x = (i / (values.length - 1)) * width;
        const y = height - ((v - min) / (max - min)) * height;
        return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");

  const defs = svgEl("defs");
  defs.innerHTML = `
    <linearGradient id="hero-teal" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#5eead4" stop-opacity="0.15"/>
      <stop offset="100%" stop-color="#5eead4" stop-opacity="0.95"/>
    </linearGradient>
    <linearGradient id="hero-blue" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#60a5fa" stop-opacity="0.08"/>
      <stop offset="100%" stop-color="#60a5fa" stop-opacity="0.65"/>
    </linearGradient>
    <linearGradient id="hero-fill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#60a5fa" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#60a5fa" stop-opacity="0"/>
    </linearGradient>
  `;
  svg.appendChild(defs);

  const spyPath = toPath(spy);
  const area = svgEl("path", {
    d: `${spyPath} L${width},${height} L0,${height} Z`,
    fill: "url(#hero-fill)",
  });
  svg.appendChild(area);

  const spyLine = svgEl("path", {
    d: spyPath,
    fill: "none",
    stroke: "url(#hero-blue)",
    "stroke-width": 3,
    "stroke-dasharray": "2400",
    "stroke-dashoffset": "2400",
  });
  spyLine.style.animation = "heroDraw 2.8s cubic-bezier(.2,.8,.2,1) 0.2s forwards";
  svg.appendChild(spyLine);

  const baseLine = svgEl("path", {
    d: toPath(base),
    fill: "none",
    stroke: "url(#hero-teal)",
    "stroke-width": 3,
    "stroke-dasharray": "2400",
    "stroke-dashoffset": "2400",
  });
  baseLine.style.animation = "heroDraw 2.4s cubic-bezier(.2,.8,.2,1) 0.5s forwards";
  svg.appendChild(baseLine);

  const style = document.createElement("style");
  style.textContent = "@keyframes heroDraw { to { stroke-dashoffset: 0; } }";
  document.head.appendChild(style);

  $("#hero-chart").appendChild(svg);
}

/* ----------------------------------------------------------------- data */

function renderDataSection(data) {
  const d = data.data;
  $("#data-stats").innerHTML = `
    <div class="stat-card accent">${counter(d.stocks_requested)}<span>stocks in universe</span><small>${d.stocks_with_earnings} with earnings data</small></div>
    <div class="stat-card">${counter(d.price_rows)}<span>daily price rows</span><small>${d.price_start} → ${d.price_end}</small></div>
    <div class="stat-card">${counter(d.earnings_rows)}<span>earnings rows</span><small>${d.earnings_start} → ${d.earnings_end}</small></div>
    <div class="stat-card accent">${counter(d.events_rows)}<span>usable events</span><small>prices on both sides</small></div>
  `;

  $("#universe-count").textContent = `— ${d.universe.length} tickers`;
  const cloud = $("#ticker-cloud");
  cloud.innerHTML = d.universe
    .map(
      (ticker, i) =>
        `<span class="ticker-chip" style="transition-delay:${(i % 24) * 22}ms">${ticker}</span>`
    )
    .join("");

  renderHistogram($("#surprise-hist"), data.signals.histogram);

  $("#data-callout").innerHTML = `
    <b>Two caveats up front.</b> BKH has prices but Yahoo has no earnings history for it,
    so it is left out of event trading (it stays in the equal-weight benchmark). Prices
    are raw: no dividend or split adjustment.
  `;
}

function renderHistogram(container, histogram) {
  const width = 560;
  const height = 240;
  const margin = { top: 16, right: 8, bottom: 34, left: 34 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;
  const max = Math.max(...histogram.map((h) => h.count));
  const step = innerW / histogram.length;
  const barW = step * 0.58;

  const svg = makeSvg(width, height);
  const g = svgEl("g", { transform: `translate(${margin.left},${margin.top})` });

  for (let i = 0; i <= 3; i++) {
    const y = innerH - (i / 3) * innerH;
    g.appendChild(svgEl("line", { x1: 0, y1: y, x2: innerW, y2: y, class: "grid-line" }));
    g.appendChild(
      svgEl("text", { x: -8, y: y + 3, "text-anchor": "end", class: "axis-label" }, Math.round((max / 3) * i))
    );
  }

  histogram.forEach((item, i) => {
    const h = (item.count / max) * innerH;
    const x = i * step + (step - barW) / 2;
    const y = innerH - h;
    const rect = svgEl("rect", {
      x,
      y,
      width: barW,
      height: h,
      rx: 5,
      fill: "url(#histFill)",
    });
    rect.style.transform = "scaleY(0)";
    rect.style.transformBox = "fill-box";
    rect.style.transformOrigin = "bottom";
    rect.style.transition = `transform .8s cubic-bezier(.2,.8,.2,1) ${i * 60}ms`;
    const title = svgEl("title", {}, `${item.bin}: ${item.count} events`);
    rect.appendChild(title);
    g.appendChild(rect);
    setTimeout(() => (rect.style.transform = "scaleY(1)"), 120);

    g.appendChild(
      svgEl("text", { x: x + barW / 2, y: innerH - h - 6, "text-anchor": "middle", class: "axis-label" }, item.count)
    );
    g.appendChild(
      svgEl(
        "text",
        { x: x + barW / 2, y: innerH + 18, "text-anchor": "middle", class: "axis-label" },
        item.bin
      )
    );
  });

  const defs = svgEl("defs");
  defs.innerHTML = `
    <linearGradient id="histFill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#818cf8" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#818cf8" stop-opacity="0.35"/>
    </linearGradient>`;
  svg.insertBefore(defs, svg.firstChild);
  svg.appendChild(g);

  container.innerHTML = "";
  container.appendChild(svg);
}

/* --------------------------------------------------------------- events */

function renderEvents(data) {
  const tbody = $("#events-table tbody");
  tbody.innerHTML = data.events_sample
    .map((e) => {
      const badge =
        e.outcome === "LONG"
          ? '<span class="badge long">LONG</span>'
          : e.outcome === "SHORT"
          ? '<span class="badge short">SHORT</span>'
          : '<span class="badge none">NO TRADE</span>';
      return `<tr>
        <td class="ticker">${e.ticker}</td>
        <td>${e.earnings_date}</td>
        <td>${e.market_timing}</td>
        <td class="num">${e.eps_estimate.toFixed(2)}</td>
        <td class="num">${e.eps_actual.toFixed(2)}</td>
        <td class="num ${cls(e.eps_surprise)}">${fmtSignedPct(e.eps_surprise)}</td>
        <td class="num">${e.previous_close.toFixed(2)}</td>
        <td class="num">${e.next_close.toFixed(2)}</td>
        <td class="num ${cls(e.confirmation_return)}">${fmtSignedPct(e.confirmation_return)}</td>
        <td>${badge}</td>
      </tr>`;
    })
    .join("");
}

/* -------------------------------------------------------------- signals */

function renderSignals(data) {
  const s = data.signals;
  const full = data.variants[data.variants.length - 1];
  const filtered = s.events - s.signals;

  const rows = [
    { label: "All events", value: s.events, total: s.events, negative: false },
    { label: "Signals", value: s.signals, total: s.events, negative: false },
    { label: "No confirmation", value: s.rejections.no_confirmation, total: s.events, negative: true },
    { label: "No future prices", value: s.rejections.no_exit_dates, total: s.events, negative: true },
  ];

  $("#signals-funnel").innerHTML = rows
    .map(
      (row) => `
      <div class="funnel-row ${row.negative ? "neg" : ""}">
        <span class="label">${row.label}</span>
        <div class="funnel-track"><div class="funnel-fill" data-width="${(row.value / row.total) * 100}"></div></div>
        <span class="val">${fmtInt(row.value)}</span>
      </div>`
    )
    .join("");

  const longPct = (s.long / s.signals) * 100;
  const shortPct = (s.short / s.signals) * 100;
  $("#signals-split").innerHTML = `
    <div class="split-bar">
      <div class="split-long" data-width="${longPct}"></div>
      <div class="split-short" data-width="${shortPct}"></div>
    </div>
    <div class="split-labels">
      <span style="color:var(--up)">LONG ${s.long} · ${longPct.toFixed(0)}%</span>
      <span style="color:var(--down)">SHORT ${s.short} · ${shortPct.toFixed(0)}%</span>
    </div>
  `;

  renderYearChart($("#year-chart"), s.by_year);

  const timingLabels = { before: "Before open", during: "During session", after: "After close" };
  $("#signals-timing").innerHTML = Object.entries(s.timing)
    .map(
      ([key, value]) =>
        `<span class="timing-chip">${timingLabels[key] || key} <b>${value}</b></span>`
    )
    .join("");

  const belowThreshold = full.rejections.below_threshold;
  $("#signals-callout").innerHTML = `
    <b>Threshold check.</b> The full model also requires |EPS surprise| ≥ ${data.meta.threshold}%.
    That removes ${fmtInt(belowThreshold)} more events and leaves ${fmtInt(full.counts.signals)} signals.
    Of the ${fmtInt(filtered)} rejected baseline events, ${fmtInt(s.rejections.no_confirmation)} had no price
    confirmation and ${fmtInt(s.rejections.no_exit_dates)} were too late in the sample to complete a 60-day hold.
  `;

  // Animate widths once the section is revealed.
  const section = $("#signals");
  const animate = () => {
    $$("[data-width]", section).forEach((el) => {
      el.style.width = el.dataset.width + "%";
    });
  };
  if ("IntersectionObserver" in window) {
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          animate();
          obs.disconnect();
        }
      },
      { threshold: 0.25 }
    );
    obs.observe(section);
  } else {
    animate();
  }
}

function renderYearChart(container, byYear) {
  const width = 560;
  const height = 250;
  const margin = { top: 18, right: 8, bottom: 34, left: 34 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;
  const max = Math.max(...byYear.map((y) => y.long + y.short));
  const step = innerW / byYear.length;
  const barW = Math.min(step * 0.58, 42);
  const svg = makeSvg(width, height);
  const g = svgEl("g", { transform: `translate(${margin.left},${margin.top})` });

  for (let i = 0; i <= 3; i++) {
    const y = innerH - (i / 3) * innerH;
    g.appendChild(svgEl("line", { x1: 0, y1: y, x2: innerW, y2: y, class: "grid-line" }));
    g.appendChild(
      svgEl("text", { x: -8, y: y + 3, "text-anchor": "end", class: "axis-label" }, Math.round((max / 3) * i))
    );
  }

  byYear.forEach((y, i) => {
    const x = i * step + (step - barW) / 2;
    const total = y.long + y.short;
    const totalH = (total / max) * innerH;
    const longH = (y.long / max) * innerH;
    const shortH = (y.short / max) * innerH;
    const yTop = innerH - totalH;

    const longRect = svgEl("rect", {
      x,
      y: innerH - longH,
      width: barW,
      height: longH,
      fill: "rgba(52, 211, 153, 0.78)",
    });
    const shortRect = svgEl("rect", {
      x,
      y: yTop,
      width: barW,
      height: shortH,
      fill: "rgba(251, 113, 133, 0.82)",
    });
    const title = svgEl("title", {}, `${y.year} · long ${y.long} · short ${y.short}`);
    shortRect.appendChild(title);

    [longRect, shortRect].forEach((rect, idx) => {
      rect.style.transform = "scaleY(0)";
      rect.style.transformBox = "fill-box";
      rect.style.transformOrigin = "bottom";
      rect.style.transition = `transform .7s cubic-bezier(.2,.8,.2,1) ${i * 50 + idx * 40}ms`;
      setTimeout(() => (rect.style.transform = "scaleY(1)"), 100);
    });

    g.appendChild(longRect);
    g.appendChild(shortRect);
    g.appendChild(
      svgEl(
        "text",
        { x: x + barW / 2, y: innerH + 18, "text-anchor": "middle", class: "axis-label" },
        y.year.slice(2)
      )
    );
  });

  svg.appendChild(g);
  container.innerHTML = "";
  container.appendChild(svg);
}

/* ------------------------------------------------------------ execution */

function renderExecution(data) {
  const t = data.walkthrough_trade;
  const costs = data.meta.costs;

  $("#cost-stats").innerHTML = `
    <div class="stat-card warn">${counter(costs.slippage * 100, 2, "", "%")}<span>slippage per side</span><small>price moves against the trade on entry and exit</small></div>
    <div class="stat-card warn">${counter(costs.commission * 100, 2, "", "%")}<span>commission per side</span><small>charged on entry and exit notional</small></div>
    <div class="stat-card accent">${counter(data.meta.holding_period)}<span>trading day hold</span><small>or earlier if the trailing stop fires</small></div>
  `;

  $("#trade-title").textContent = `Example trade — ${t.ticker} ${t.direction}`;
  $("#trade-subtitle").textContent =
    `First trade taken by the full model (${t.event_date}). Shown as-is, not picked as a winner.`;
  const badge = $("#trade-badge");
  badge.className = `badge ${t.net_return >= 0 ? "long" : "short"}`;
  badge.textContent = `${t.direction} · ${fmtSignedPct(t.net_return)} net`;

  renderTradeChart($("#trade-chart"), t);

  // Peak close during the hold and the stop level derived from it.
  const entryIdx = t.path.findIndex((p) => p.phase === "entry");
  const exitIdx = t.path.findIndex((p) => p.phase === "exit");
  let peak = -Infinity;
  let peakDate = t.entry_date;
  for (let i = entryIdx; i <= exitIdx; i++) {
    if (t.path[i].close > peak) {
      peak = t.path[i].close;
      peakDate = t.path[i].date;
    }
  }
  const stopLevel = peak * (1 - data.meta.trailing_stop);
  const alloc = t.capital_allocated;
  const entryComm = alloc * costs.commission;
  const netDollars = (t.net_return / 100) * alloc;
  const holdingDays = t.path.slice(entryIdx, exitIdx + 1).length - 1;

  const stepData = [
    {
      label: "1 · Signal",
      title: t.direction === "LONG" ? "Beat + closed higher" : "Missed + closed lower",
      text: `EPS surprise ${fmtSignedPct(t.eps_surprise)}. Day +1 return ${fmtSignedPct(
        t.confirmation_return * 100
      )} (close $${t.previous_close.toFixed(2)} → $${t.next_close.toFixed(2)}).`,
    },
    {
      label: "2 · Entry",
      title: `Buy at close $${t.entry_price.toFixed(2)}`,
      text: `${t.entry_date}. With 0.20% slippage the fill is $${t.entry_fill.toFixed(2)} per share.`,
    },
    {
      label: "3 · Size",
      title: `${fmtMoney(alloc)} allocated`,
      text: `2% of $100,000 equity. Entry commission $${entryComm.toFixed(2)} at 0.05%.`,
    },
    {
      label: "4 · Hold",
      title: `Peak close $${peak.toFixed(2)} on ${peakDate}`,
      text: `From that peak the 10% trailing stop sits at $${stopLevel.toFixed(2)}. Planned exit was ${t.planned_exit_date}.`,
    },
    {
      label: "5 · Exit",
      title:
        t.exit_reason === "trailing_stop"
          ? `Trailing stop at $${t.exit_price.toFixed(2)}`
          : `Scheduled exit at $${t.exit_price.toFixed(2)}`,
      text: `${t.exit_date} close, after ${holdingDays} trading days. Exit fill $${t.exit_fill.toFixed(
        2
      )} after slippage, minus 0.05% commission.`,
      negative: t.net_return < 0,
    },
    {
      label: "6 · Result",
      title: `${fmtSignedPct(t.net_return)} net`,
      text: `Gross ${fmtSignedPct(t.gross_return)}. Costs take it to ${fmtSignedPct(
        t.net_return
      )}, a ${netDollars >= 0 ? "gain" : "loss"} of $${Math.abs(netDollars).toFixed(2)}.`,
      negative: t.net_return < 0,
    },
  ];

  $("#trade-steps").innerHTML = stepData
    .map(
      (step) => `
      <div class="trade-step ${step.negative ? "neg" : ""}">
        <span>${step.label}</span>
        <b>${step.title}</b>
        <small>${step.text}</small>
      </div>`
    )
    .join("");
}

function renderTradeChart(container, trade) {
  const path = trade.path;
  const width = 960;
  const height = 320;
  const margin = { top: 30, right: 22, bottom: 34, left: 56 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const closes = path.map((p) => p.close);
  let min = Math.min(...closes);
  let max = Math.max(...closes);
  const pad = (max - min) * 0.16 || 2;
  min -= pad;
  max += pad;

  const xAt = (i) => margin.left + (i / (path.length - 1)) * innerW;
  const yAt = (v) => margin.top + innerH - ((v - min) / (max - min)) * innerH;

  const svg = makeSvg(width, height);
  const g = svgEl("g");

  const entryIdx = path.findIndex((p) => p.phase === "entry");
  const exitIdx = path.findIndex((p) => p.phase === "exit");
  const earningsIdx = path.findIndex((p) => p.phase === "earnings");
  const confirmIdx = path.findIndex((p) => p.phase === "confirmation");

  // Grid + y axis
  const ticks = 5;
  for (let i = 0; i <= ticks; i++) {
    const value = min + ((max - min) * i) / ticks;
    const y = yAt(value);
    g.appendChild(svgEl("line", { x1: margin.left, y1: y, x2: width - margin.right, y2: y, class: "grid-line" }));
    g.appendChild(
      svgEl("text", { x: margin.left - 10, y: y + 3, "text-anchor": "end", class: "axis-label" }, "$" + value.toFixed(0))
    );
  }

  // X labels every ~8 points
  path.forEach((p, i) => {
    if (i % 8 === 0 || i === path.length - 1) {
      g.appendChild(
        svgEl(
          "text",
          { x: xAt(i), y: height - 10, "text-anchor": i === path.length - 1 ? "end" : "middle", class: "axis-label" },
          p.date.slice(5)
        )
      );
    }
  });

  // Confirmation window + holding window
  g.appendChild(
    svgEl("rect", {
      x: xAt(earningsIdx),
      y: margin.top,
      width: xAt(entryIdx) - xAt(earningsIdx),
      height: innerH,
      fill: "rgba(251, 191, 36, 0.08)",
    })
  );
  g.appendChild(
    svgEl("rect", {
      x: xAt(entryIdx),
      y: margin.top,
      width: xAt(exitIdx) - xAt(entryIdx),
      height: innerH,
      fill: "rgba(94, 234, 212, 0.07)",
    })
  );

  // Trailing stop level (running peak close × (1 - stop))
  const stop = trade.stop_fraction ?? window.__PEAD__.meta.trailing_stop;
  let runningPeak = -Infinity;
  const stopPoints = [];
  for (let i = entryIdx; i <= exitIdx; i++) {
    runningPeak = Math.max(runningPeak, path[i].close);
    stopPoints.push([xAt(i), yAt(runningPeak * (1 - stop))]);
  }
  if (stopPoints.length > 1) {
    g.appendChild(
      svgEl("path", {
        d: stopPoints.map((p, i) => `${i === 0 ? "M" : "L"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" "),
        fill: "none",
        stroke: "#fb7185",
        "stroke-width": 1.6,
        "stroke-dasharray": "5 5",
        opacity: 0.85,
      })
    );
    const last = stopPoints[stopPoints.length - 1];
    g.appendChild(
      svgEl("text", { x: last[0] + 6, y: last[1] - 6, class: "axis-label", fill: "#fb7185" }, "10% stop")
    );
  }

  // Price line
  const linePath = path
    .map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(p.close).toFixed(1)}`)
    .join(" ");
  const line = svgEl("path", {
    d: linePath,
    fill: "none",
    stroke: "#e9eef9",
    "stroke-width": 2.2,
    "stroke-linejoin": "round",
    "stroke-linecap": "round",
  });
  line.style.strokeDasharray = "2200";
  line.style.strokeDashoffset = "2200";
  line.style.transition = "stroke-dashoffset 1.6s cubic-bezier(.2,.8,.2,1)";
  setTimeout(() => (line.style.strokeDashoffset = "0"), 150);
  g.appendChild(line);

  // Dots
  path.forEach((p, i) => {
    if (i === earningsIdx || i === entryIdx || i === exitIdx) return;
    g.appendChild(svgEl("circle", { cx: xAt(i), cy: yAt(p.close), r: 2.1, fill: "#cbd5e1", opacity: 0.65 }));
  });

  // Markers
  const markers = [
    { idx: earningsIdx, color: "#fbbf24", label: "Earnings", shape: "circle" },
    { idx: entryIdx, color: "#5eead4", label: "Entry", shape: "triangle" },
    { idx: exitIdx, color: "#fb7185", label: trade.exit_reason === "trailing_stop" ? "Stop exit" : "Exit", shape: "triangle-down" },
  ];
  const labelOffsets = { Earnings: -10, Entry: -10, "Stop exit": 10, Exit: 10 };
  markers.forEach((m) => {
    const x = xAt(m.idx);
    const y = yAt(path[m.idx].close);
    g.appendChild(
      svgEl("line", {
        x1: x,
        y1: margin.top,
        x2: x,
        y2: margin.top + innerH,
        stroke: m.color,
        "stroke-width": 1,
        "stroke-dasharray": "3 4",
        opacity: 0.55,
      })
    );
    if (m.shape === "circle") {
      g.appendChild(svgEl("circle", { cx: x, cy: y, r: 5.5, fill: m.color, stroke: "#0a101d", "stroke-width": 2 }));
    } else if (m.shape === "triangle") {
      g.appendChild(
        svgEl("path", {
          d: `M${x},${y - 7} L${x - 6},${y + 5} L${x + 6},${y + 5} Z`,
          fill: m.color,
          stroke: "#0a101d",
          "stroke-width": 1.5,
        })
      );
    } else {
      g.appendChild(
        svgEl("path", {
          d: `M${x},${y + 7} L${x - 6},${y - 5} L${x + 6},${y - 5} Z`,
          fill: m.color,
          stroke: "#0a101d",
          "stroke-width": 1.5,
        })
      );
    }
    const dx = m.label === "Entry" ? 4 : m.label === "Earnings" ? -4 : m.label === "Stop exit" ? -6 : 6;
    g.appendChild(
      svgEl(
        "text",
        {
          x: x + dx,
          y: margin.top - 10 + (labelOffsets[m.label] > 0 ? 0 : 0),
          "text-anchor": dx < 0 ? "end" : "start",
          class: "axis-label",
          fill: m.color,
          "font-size": 11.5,
        },
        m.label
      )
    );
  });

  g.appendChild(
    svgEl(
      "text",
      { x: xAt(confirmIdx) - 4, y: margin.top + innerH - 8, "text-anchor": "end", class: "axis-label", fill: "#fbbf24" },
      "confirm"
    )
  );

  // Hover capture
  const crosshair = svgEl("line", {
    y1: margin.top,
    y2: margin.top + innerH,
    stroke: "rgba(233,238,249,0.35)",
    "stroke-width": 1,
    visibility: "hidden",
  });
  const dot = svgEl("circle", { r: 5, fill: "#5eead4", stroke: "#0a101d", "stroke-width": 2, visibility: "hidden" });
  g.appendChild(crosshair);
  g.appendChild(dot);

  const overlay = svgEl("rect", {
    x: margin.left,
    y: margin.top,
    width: innerW,
    height: innerH,
    fill: "transparent",
    style: "cursor: crosshair",
  });

  overlay.addEventListener("mousemove", (event) => {
    const rect = svg.getBoundingClientRect();
    const svgX = ((event.clientX - rect.left) / rect.width) * width;
    const fraction = Math.min(Math.max((svgX - margin.left) / innerW, 0), 1);
    const idx = Math.round(fraction * (path.length - 1));
    const point = path[idx];
    const x = xAt(idx);
    const y = yAt(point.close);

    crosshair.setAttribute("x1", x);
    crosshair.setAttribute("x2", x);
    crosshair.setAttribute("visibility", "visible");
    dot.setAttribute("cx", x);
    dot.setAttribute("cy", y);
    dot.setAttribute("visibility", "visible");

    showTooltip(
      `<div class="tt-date">${point.date} · ${point.phase}</div>
       <div class="tt-row"><span><i style="--c:#e9eef9"></i>Close</span><b>$${point.close.toFixed(2)}</b></div>`,
      event.clientX,
      event.clientY
    );
  });
  overlay.addEventListener("mouseleave", () => {
    crosshair.setAttribute("visibility", "hidden");
    dot.setAttribute("visibility", "hidden");
    hideTooltip();
  });

  g.appendChild(overlay);
  svg.appendChild(g);

  container.innerHTML = "";
  container.appendChild(svg);
}

/* ------------------------------------------------------------- portfolio */

function renderPortfolio(data) {
  const baseline = data.variants[0];
  const m = baseline.metrics;

  $("#portfolio-stats").innerHTML = `
    <div class="stat-card">${counter(m.exposure_avg * 100, 1, "", "%")}<span>average exposure</span><small>share of equity invested on an average day</small></div>
    <div class="stat-card">${counter(m.trades)}<span>closed trades</span><small>${m.long_trades} long · ${m.short_trades} short</small></div>
    <div class="stat-card">${counter(m.avg_holding_days, 0)}<span>average hold (days)</span><small>about ${data.meta.holding_period} trading days</small></div>
    <div class="stat-card accent">${counter(m.max_open_positions)}<span>max open positions</span><small>2% per position, cash-capped</small></div>
  `;

  const dates = baseline.curve.map((p) => p.date);
  const series = {};
  data.variants.forEach((v) => {
    series[v.id] = v.curve.map((p) => p.equity);
  });
  series.spy = baseline.curve.map((p) => p.spy);
  series.equal_weight = baseline.curve.map((p) => p.equal_weight);

  const visible = new Set(["baseline", "spy", "equal_weight"]);
  const legend = $("#equity-legend");
  const keys = [...data.variants.map((v) => v.id), "spy", "equal_weight"];

  legend.innerHTML = keys
    .map(
      (key) =>
        `<button data-key="${key}" style="--c:${COLORS[key]}" class="${visible.has(key) ? "active" : ""}">
          <i></i>${NAMES[key]}
        </button>`
    )
    .join("");

  const draw = () => renderEquityChart($("#equity-chart"), dates, series, visible);

  $$("button", legend).forEach((button) => {
    button.addEventListener("click", () => {
      const key = button.dataset.key;
      if (visible.has(key)) {
        if (visible.size === 1) return; // keep at least one line
        visible.delete(key);
        button.classList.remove("active");
      } else {
        visible.add(key);
        button.classList.add("active");
      }
      draw();
    });
  });

  draw();
  renderDrawdownChart($("#drawdown-chart"), dates, baseline.curve, series.spy);
  renderExposureChart($("#exposure-chart"), dates, baseline.curve);
}

function niceTicks(min, max, count) {
  const span = max - min;
  const raw = span / count;
  const magnitude = Math.pow(10, Math.floor(Math.log10(raw)));
  const residual = raw / magnitude;
  const step = residual > 5 ? 10 * magnitude : residual > 2 ? 5 * magnitude : residual > 1 ? 2 * magnitude : magnitude;
  const ticks = [];
  for (let v = Math.ceil(min / step) * step; v <= max; v += step) ticks.push(v);
  return ticks;
}

function renderEquityChart(container, dates, series, visible) {
  const width = 1040;
  const height = 400;
  const margin = { top: 18, right: 20, bottom: 34, left: 62 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const shown = [...visible];
  const all = shown.flatMap((key) => series[key]);
  let min = Math.min(...all);
  let max = Math.max(...all);
  const pad = (max - min) * 0.06 || 1000;
  min = Math.max(0, min - pad);
  max += pad;

  const xAt = (i) => margin.left + (i / (dates.length - 1)) * innerW;
  const yAt = (v) => margin.top + innerH - ((v - min) / (max - min)) * innerH;

  const svg = makeSvg(width, height);
  const g = svgEl("g");

  const ticks = niceTicks(min, max, 5);
  ticks.forEach((tick) => {
    const y = yAt(tick);
    if (y < margin.top - 1 || y > margin.top + innerH + 1) return;
    g.appendChild(svgEl("line", { x1: margin.left, y1: y, x2: width - margin.right, y2: y, class: "grid-line" }));
    g.appendChild(
      svgEl("text", { x: margin.left - 10, y: y + 3, "text-anchor": "end", class: "axis-label" }, fmtMoneyK(tick))
    );
  });

  let lastYear = "";
  let lastLabelX = -Infinity;
  dates.forEach((d, i) => {
    const year = d.slice(0, 4);
    if (year !== lastYear) {
      lastYear = year;
      const x = xAt(i);
      g.appendChild(
        svgEl("line", {
          x1: x,
          y1: margin.top,
          x2: x,
          y2: margin.top + innerH,
          stroke: "rgba(148,163,184,0.07)",
          "stroke-width": 1,
        })
      );
      if (x - lastLabelX > 46) {
        g.appendChild(svgEl("text", { x: x + 4, y: height - 10, class: "axis-label" }, year));
        lastLabelX = x;
      }
    }
  });

  // SPY + equal-weight behind the strategy lines for depth.
  const order = [...shown].sort((a, b) => {
    const rank = (k) => (k === "spy" || k === "equal_weight" ? 0 : 1);
    return rank(a) - rank(b);
  });

  order.forEach((key) => {
    const values = series[key];
    const d = values
      .map((v, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`)
      .join(" ");
    const isBenchmark = key === "spy" || key === "equal_weight";
    const path = svgEl("path", {
      d,
      fill: "none",
      stroke: COLORS[key],
      "stroke-width": isBenchmark ? 1.8 : 2.4,
      "stroke-dasharray": isBenchmark ? "6 5" : "none",
      "stroke-linejoin": "round",
      opacity: isBenchmark ? 0.85 : 1,
    });
    if (!isBenchmark) {
      path.style.strokeDasharray = "2400";
      path.style.strokeDashoffset = "2400";
      path.style.transition = "stroke-dashoffset 1.2s cubic-bezier(.2,.8,.2,1)";
      requestAnimationFrame(() => (path.style.strokeDashoffset = "0"));
    }
    g.appendChild(path);
  });

  const crosshair = svgEl("line", {
    y1: margin.top,
    y2: margin.top + innerH,
    stroke: "rgba(233,238,249,0.35)",
    "stroke-width": 1,
    visibility: "hidden",
  });
  g.appendChild(crosshair);

  const dots = order.map((key) => {
    const dot = svgEl("circle", { r: 4.5, fill: COLORS[key], stroke: "#0a101d", "stroke-width": 2, visibility: "hidden" });
    g.appendChild(dot);
    return { key, dot };
  });

  const overlay = svgEl("rect", {
    x: margin.left,
    y: margin.top,
    width: innerW,
    height: innerH,
    fill: "transparent",
    style: "cursor: crosshair",
  });

  overlay.addEventListener("mousemove", (event) => {
    const rect = svg.getBoundingClientRect();
    const svgX = ((event.clientX - rect.left) / rect.width) * width;
    const fraction = Math.min(Math.max((svgX - margin.left) / innerW, 0), 1);
    const idx = Math.round(fraction * (dates.length - 1));
    const x = xAt(idx);

    crosshair.setAttribute("x1", x);
    crosshair.setAttribute("x2", x);
    crosshair.setAttribute("visibility", "visible");

    const rows = order
      .map((key) => {
        const value = series[key][idx];
        const entry = dots.find((d) => d.key === key);
        entry.dot.setAttribute("cx", x);
        entry.dot.setAttribute("cy", yAt(value));
        entry.dot.setAttribute("visibility", "visible");
        return `<div class="tt-row"><span><i style="--c:${COLORS[key]}"></i>${NAMES[key]}</span><b>${fmtMoney(value)}</b></div>`;
      })
      .join("");

    showTooltip(`<div class="tt-date">${dates[idx]}</div>${rows}`, event.clientX, event.clientY);
  });

  overlay.addEventListener("mouseleave", () => {
    crosshair.setAttribute("visibility", "hidden");
    dots.forEach((d) => d.dot.setAttribute("visibility", "hidden"));
    hideTooltip();
  });

  g.appendChild(overlay);
  svg.appendChild(g);
  container.innerHTML = "";
  container.appendChild(svg);
}

function renderDrawdownChart(container, dates, curve, spySeries) {
  const width = 520;
  const height = 230;
  const margin = { top: 16, right: 12, bottom: 30, left: 48 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;
  const drawdowns = curve.map((p) => p.drawdown);
  // SPY drawdown from the sampled equity series
  let peak = -Infinity;
  const spyDD = spySeries.map((v) => {
    peak = Math.max(peak, v);
    return v / peak - 1;
  });
  const min = Math.min(Math.min(...drawdowns), Math.min(...spyDD)) * 1.08;

  const xAt = (i) => margin.left + (i / (dates.length - 1)) * innerW;
  const yAt = (v) => margin.top + (v / min) * innerH;

  const svg = makeSvg(width, height);
  const g = svgEl("g");

  [0, min / 2, min].forEach((tick) => {
    const y = yAt(tick);
    g.appendChild(svgEl("line", { x1: margin.left, y1: y, x2: width - margin.right, y2: y, class: "grid-line" }));
    g.appendChild(
      svgEl("text", { x: margin.left - 8, y: y + 3, "text-anchor": "end", class: "axis-label" }, (tick * 100).toFixed(0) + "%")
    );
  });

  const spyPath = spyDD.map((v, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`).join(" ");
  g.appendChild(
    svgEl("path", { d: spyPath, fill: "none", stroke: COLORS.spy, "stroke-width": 1.6, opacity: 0.8 })
  );

  const ddPath = drawdowns.map((v, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`).join(" ");
  g.appendChild(
    svgEl("path", {
      d: `${ddPath} L${xAt(dates.length - 1)},${yAt(0)} L${xAt(0)},${yAt(0)} Z`,
      fill: "rgba(94, 234, 212, 0.16)",
    })
  );
  g.appendChild(svgEl("path", { d: ddPath, fill: "none", stroke: COLORS.baseline, "stroke-width": 2 }));

  let lastYear = "";
  let lastLabelX = -Infinity;
  dates.forEach((d, i) => {
    const year = d.slice(0, 4);
    if (year !== lastYear) {
      lastYear = year;
      const x = xAt(i);
      if (x - lastLabelX > 46) {
        g.appendChild(svgEl("text", { x: x + 3, y: height - 8, class: "axis-label" }, year));
        lastLabelX = x;
      }
    }
  });

  svg.appendChild(g);
  container.innerHTML = "";
  container.appendChild(svg);
}

function renderExposureChart(container, dates, curve) {
  const width = 520;
  const height = 230;
  const margin = { top: 16, right: 12, bottom: 30, left: 48 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const xAt = (i) => margin.left + (i / (dates.length - 1)) * innerW;
  const yAt = (v) => margin.top + innerH - v * innerH;

  const svg = makeSvg(width, height);
  const g = svgEl("g");

  [0, 0.25, 0.5, 0.75, 1].forEach((tick) => {
    const y = yAt(tick);
    g.appendChild(svgEl("line", { x1: margin.left, y1: y, x2: width - margin.right, y2: y, class: "grid-line" }));
    g.appendChild(
      svgEl("text", { x: margin.left - 8, y: y + 3, "text-anchor": "end", class: "axis-label" }, Math.round(tick * 100) + "%")
    );
  });

  const pts = curve.map((p, i) => [xAt(i), yAt(p.exposure)]);
  const line = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  g.appendChild(
    svgEl("path", {
      d: `${line} L${xAt(dates.length - 1)},${yAt(0)} L${xAt(0)},${yAt(0)} Z`,
      fill: "url(#expoFill)",
    })
  );
  g.appendChild(svgEl("path", { d: line, fill: "none", stroke: COLORS.baseline, "stroke-width": 2 }));

  const defs = svgEl("defs");
  defs.innerHTML = `
    <linearGradient id="expoFill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#5eead4" stop-opacity="0.32"/>
      <stop offset="100%" stop-color="#5eead4" stop-opacity="0.02"/>
    </linearGradient>`;
  svg.insertBefore(defs, svg.firstChild);

  let lastYear = "";
  let lastLabelX = -Infinity;
  dates.forEach((d, i) => {
    const year = d.slice(0, 4);
    if (year !== lastYear) {
      lastYear = year;
      const x = xAt(i);
      if (x - lastLabelX > 46) {
        g.appendChild(svgEl("text", { x: x + 3, y: height - 8, class: "axis-label" }, year));
        lastLabelX = x;
      }
    }
  });

  svg.appendChild(g);
  container.innerHTML = "";
  container.appendChild(svg);
}

/* --------------------------------------------------------------- results */

function renderResults(data) {
  const variants = data.variants;
  const spy = data.benchmarks.spy;
  const ew = data.benchmarks.equal_weight;
  const baseline = variants[0].metrics;
  const vol = variants.find((v) => v.id === "vol_adjusted");
  const trailing = variants.find((v) => v.id === "trailing_stop");
  const full = variants[variants.length - 1].metrics;

  $("#verdict-cards").innerHTML = `
    <div class="verdict mid reveal">
      <span>Baseline</span>
      <b>${fmtPct(baseline.cagr, 2)} CAGR</b>
      <p>Ends at ${fmtMoney(baseline.final_equity)} with ${fmtPct(baseline.win_rate, 1)} winners and a ${fmtPct(
    baseline.max_drawdown,
    1
  )} worst drawdown. Positive, careful, and far behind SPY.</p>
    </div>
    <div class="verdict good reveal">
      <span>Best variant</span>
      <b>${vol.metrics.sharpe.toFixed(2)} Sharpe</b>
      <p>Volatility-adjusted sizing. It lifts CAGR to ${fmtPct(vol.metrics.cagr, 2)} and keeps max drawdown at ${fmtPct(
    vol.metrics.max_drawdown,
    1
  )}. A small gain over the baseline, still under SPY (${spy.sharpe.toFixed(2)}).</p>
    </div>
    <div class="verdict bad reveal">
      <span>What hurt most</span>
      <b>${fmtPct(trailing.metrics.cagr, 2)} CAGR</b>
      <p>The 10% trailing stop cut ${trailing.metrics.trailing_stop_exits} of ${trailing.metrics.trades} trades early. Win rate fell to ${fmtPct(
    trailing.metrics.win_rate,
    1
  )} and the portfolio lost money.</p>
    </div>
  `;

  const barModels = [
    ...variants.map((v) => ({ name: v.name, metrics: v.metrics, color: COLORS[v.id], benchmark: false })),
    { name: "SPY buy & hold", metrics: spy, color: COLORS.spy, benchmark: true },
    { name: "Equal-weight universe", metrics: ew, color: COLORS.equal_weight, benchmark: true },
  ];

  const barGroup = (title, accessor, formatter, forceMax = null) => {
    const values = barModels.map((m) => accessor(m.metrics));
    const maxAbs = forceMax ?? Math.max(...values.map((v) => Math.abs(v)));
    return `
      <div class="bar-group">
        <h4>${title}</h4>
        ${barModels
          .map((m) => {
            const value = accessor(m.metrics);
            const width = Math.min((Math.abs(value) / maxAbs) * 100, 100);
            return `<div class="bar-row ${m.benchmark ? "bench" : ""}">
              <span class="name ${m.benchmark ? "bench" : ""}">${m.name}</span>
              <div class="bar-track"><div class="bar-fill ${value < 0 ? "negative" : ""}" style="--c:${m.color}" data-width="${width}"></div></div>
              <span class="value">${formatter(value)}</span>
            </div>`;
          })
          .join("")}
      </div>`;
  };

  $("#result-bars").innerHTML =
    barGroup("CAGR", (m) => m.cagr, (v) => fmtPct(v, 2)) +
    barGroup("Sharpe ratio", (m) => m.sharpe, (v) => v.toFixed(2)) +
    barGroup("Worst drawdown", (m) => m.max_drawdown, (v) => fmtPct(v, 1)) +
    barGroup("Win rate (closed trades)", (m) => m.win_rate || 0, (v) => (v ? fmtPct(v, 1) : "—"));

  const barsSection = $("#results");
  const animateBars = () => {
    $$(".bar-fill", barsSection).forEach((el) => (el.style.width = el.dataset.width + "%"));
  };
  const obs = new IntersectionObserver(
    (entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        animateBars();
        obs.disconnect();
      }
    },
    { threshold: 0.15 }
  );
  obs.observe($("#result-bars"));

  const rows = [
    ...variants.map((v) => ({ name: v.name, metrics: v.metrics, benchmark: false })),
    { name: "SPY buy & hold", metrics: spy, benchmark: true },
    { name: "Equal-weight universe", metrics: ew, benchmark: true },
  ];

  $("#metrics-table tbody").innerHTML = rows
    .map((row) => {
      const m = row.metrics;
      const isBench = row.benchmark;
      const trades = isBench ? "—" : fmtInt(m.trades);
      const winRate = isBench ? "—" : fmtPct(m.win_rate, 1);
      const avgTrade = isBench ? "—" : fmtSignedPct(m.avg_trade_return, 2);
      const pf = isBench ? "—" : m.profit_factor.toFixed(2);
      const exposure = isBench ? "—" : fmtPct(m.exposure_avg, 1);
      return `<tr>
        <td class="ticker" style="${isBench ? "color:var(--blue)" : ""}">${row.name}</td>
        <td class="num">${fmtMoney(m.final_equity)}</td>
        <td class="num ${cls(m.cagr)}">${fmtPct(m.cagr, 2)}</td>
        <td class="num">${m.sharpe.toFixed(2)}</td>
        <td class="num">${m.sortino.toFixed(2)}</td>
        <td class="num neg">${fmtPct(m.max_drawdown, 1)}</td>
        <td class="num">${fmtPct(m.volatility, 1)}</td>
        <td class="num">${trades}</td>
        <td class="num">${winRate}</td>
        <td class="num ${isBench ? "" : cls(m.avg_trade_return)}">${avgTrade}</td>
        <td class="num">${pf}</td>
        <td class="num">${exposure}</td>
      </tr>`;
    })
    .join("");

  const fullVariant = variants[variants.length - 1];
  $("#trades-table tbody").innerHTML = fullVariant.trades_sample
    .map(
      (t) => `<tr>
        <td class="ticker">${t.ticker}</td>
        <td><span class="badge ${t.direction === "LONG" ? "long" : "short"}">${t.direction}</span></td>
        <td>${t.event_date}</td>
        <td>${t.entry_date}</td>
        <td>${t.exit_date}</td>
        <td class="num ${cls(t.eps_surprise)}">${fmtSignedPct(t.eps_surprise)}</td>
        <td class="num">${fmtPct(t.volatility, 1)}</td>
        <td class="num">$${t.entry_price.toFixed(2)}</td>
        <td class="num">$${t.exit_price.toFixed(2)}</td>
        <td class="num ${cls(t.net_return)}">${fmtSignedPct(t.net_return)}</td>
        <td>${t.exit_reason === "trailing_stop" ? "trailing stop" : "scheduled"}</td>
      </tr>`
    )
    .join("");

}

/* ---------------------------------------------------------------- limits */

function renderLimits(data) {
  const limits = [
    {
      title: "Unadjusted prices",
      text: "The Stooq files have no adjusted close. Dividends are not modeled. A scan of the window found no split-like jumps.",
    },
    {
      title: "Estimates can be revised",
      text: "Yahoo shows today's EPS estimates and surprise %. If estimates changed after the report, the signal has some look-ahead.",
    },
    {
      title: "Small universe",
      text: `${data.data.stocks_requested} U.S. small and mid-caps from one hand-made list. One (BKH) has no earnings data and is left out of events.`,
    },
    {
      title: "Short sample, bull market",
      text: `${data.benchmarks.spy.years} years from ${data.meta.common_start}. One crash and one bear year. The long side dominates.`,
    },
    {
      title: "Simple execution",
      text: "Close-only fills with fixed slippage. No borrow fees on shorts, no market impact, no taxes, stops checked on closes only.",
    },
    {
      title: "In-sample, one parameter set",
      text: "No walk-forward split, no out-of-sample test, no significance tests. Parameters were fixed before the run, not tuned.",
    },
  ];

  $("#limits-grid").innerHTML = limits
    .map(
      (item, i) => `
      <article class="card reveal" style="transition-delay:${i * 60}ms">
        <span class="card-num">${String(i + 1).padStart(2, "0")}</span>
        <h3>${item.title}</h3>
        <p>${item.text}</p>
      </article>`
    )
    .join("");

  $("#sources").innerHTML = `
    <span>Stooq daily prices</span>
    <span>Yahoo Finance earnings</span>
    <span>${data.data.price_rows.toLocaleString()} price rows</span>
    <span>${data.data.earnings_rows.toLocaleString()} earnings rows</span>
  `;

  $("#footer-meta").textContent = `Data through ${data.meta.common_end} · built ${data.meta.generated_at}`;
}

/* ------------------------------------------------------------------ init */

async function init() {
  try {
    const response = await fetch("data/results.json");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    window.__PEAD__ = data;

    setupRail();
    setupProgress();
    renderHero(data);
    renderDataSection(data);
    renderEvents(data);
    renderSignals(data);
    renderExecution(data);
    renderPortfolio(data);
    renderResults(data);
    renderLimits(data);
    setupReveal();
  } catch (error) {
    console.error(error);
    document.body.insertAdjacentHTML(
      "afterbegin",
      `<div style="position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:99;background:#3b0d16;color:#fecdd3;padding:10px 16px;border-radius:10px;font-family:monospace">Could not load data/results.json — run <b>python backtest/engine.py</b> and serve the web folder over HTTP.</div>`
    );
  }
}

init();
