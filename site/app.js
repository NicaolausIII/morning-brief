"use strict";
// 所有來自新聞來源的文字都用 textContent 放進頁面，不使用 innerHTML，避免來源內容注入腳本。

const state = { index: null, brief: null, region: null, industry: null };
const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else n.setAttribute(k, v);
  }
  for (const c of children) if (c != null) n.append(c);
  return n;
}
function safeUrl(u) {
  try { const x = new URL(u); return x.protocol === "https:" || x.protocol === "http:" ? x.href : null; } catch { return null; }
}
function link(url, text) {
  const href = safeUrl(url);
  return href ? el("a", { href, target: "_blank", rel: "noopener noreferrer", text }) : document.createTextNode(text);
}

function fmtDateTime(iso, withDate = true) {
  if (!iso) return "未標示";
  const tz = state.index?.timezone || "America/Los_Angeles";
  const d = new Date(iso);
  const opts = { timeZone: tz, hour: "2-digit", minute: "2-digit", hour12: false };
  if (withDate) Object.assign(opts, { month: "numeric", day: "numeric" });
  return new Intl.DateTimeFormat("zh-TW", opts).format(d);
}
function fmtLongDate(dateStr) {
  const [y, m, d] = dateStr.split("-").map(Number);
  const wd = "日一二三四五六"[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
  return `${y} 年 ${m} 月 ${d} 日 星期${wd}`;
}
function todayLocal() {
  const tz = state.index?.timezone || "America/Los_Angeles";
  return new Intl.DateTimeFormat("en-CA", { timeZone: tz }).format(new Date());
}
const LANG = { en: "英文", "zh-Hant": "中文", zh: "中文", ja: "日文" };

async function getJSON(path) {
  const r = await fetch(path, { cache: "no-store" });
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
}

async function init() {
  try {
    state.index = await getJSON("data/index.json");
  } catch (e) {
    $("overview").textContent = "還沒有任何晨報資料。請先執行一次收集（見 README）。";
    return;
  }
  const idx = state.index;
  const sel = $("dateSelect");
  for (const d of idx.dates) sel.append(el("option", { value: d, text: d }));
  sel.addEventListener("change", () => { setParam(sel.value); load(sel.value); });
  window.addEventListener("popstate", () => load(param() || idx.latest));

  $("updated").textContent = idx.last_success_at
    ? `最後一次成功更新：${fmtDateTime(idx.last_success_at)}（${idx.timezone}）`
    : "尚無成功更新紀錄";
  renderSources();
  const want = param();
  await load(want && idx.dates.includes(want) ? want : idx.latest);
}

function param() { return new URLSearchParams(location.search).get("date"); }
function setParam(d) {
  const u = new URL(location.href);
  if (d === state.index.latest) u.searchParams.delete("date"); else u.searchParams.set("date", d);
  history.pushState(null, "", u);
}

async function load(date) {
  if (!date) return;
  $("dateSelect").value = date;
  try {
    state.brief = await getJSON(`data/briefs/${date}.json`);
  } catch (e) {
    $("overview").textContent = `讀取 ${date} 晨報失敗：${e.message}`;
    return;
  }
  state.region = null; state.industry = null;
  render();
  window.scrollTo(0, 0);
}

function render() {
  const b = state.brief, idx = state.index;
  $("dateline").textContent = `${fmtLongDate(b.brief_date)} · 收錄 ${fmtDateTime(b.window_start)} 至 ${fmtDateTime(b.window_end)} 的新聞`;

  const stale = $("stale");
  const today = todayLocal();
  if (b.brief_date === idx.latest && idx.latest !== today) {
    stale.hidden = false;
    stale.textContent = `今天（${today}）的晨報尚未生成或更新失敗，以下顯示的是 ${b.brief_date} 的晨報。`;
  } else if (b.brief_date !== idx.latest) {
    stale.hidden = false;
    stale.textContent = `你正在看 ${b.brief_date} 的歷史晨報。`;
  } else stale.hidden = true;

  $("overview").textContent = b.overview;

  const top = $("top3"); top.replaceChildren();
  for (const e of b.events.filter((x) => x.is_top)) {
    const a = el("a", { href: `#ev-${e.event_id}`, text: e.title });
    a.addEventListener("click", (ev) => { ev.preventDefault(); openCard(e.event_id); });
    top.append(el("li", {}, el("div", {}, a, el("span", { class: "why", text: `${e.region} · ${e.industry} · ${sourceCount(e)}` }))));
  }
  renderChips();
  renderEvents();
}

function sourceCount(e) {
  const orgs = new Set(e.sources.map((s) => s.org));
  return orgs.size > 1 ? `${orgs.size} 家來源報導` : [...orgs][0];
}

function renderChips() {
  const evs = state.brief.events;
  const mk = (box, values, key) => {
    box.replaceChildren();
    const counts = {};
    for (const e of evs) counts[e[key]] = (counts[e[key]] || 0) + 1;
    const all = el("button", { class: "chip", type: "button", "aria-pressed": String(state[key] == null), text: key === "region" ? "全部地區" : "全部行業" });
    all.addEventListener("click", () => { state[key] = null; renderChips(); renderEvents(); });
    box.append(all);
    for (const v of values) {
      if (!counts[v]) continue;
      const c = el("button", { class: "chip", type: "button", "aria-pressed": String(state[key] === v) }, v, el("span", { class: "n", text: counts[v] }));
      c.addEventListener("click", () => { state[key] = state[key] === v ? null : v; renderChips(); renderEvents(); });
      box.append(c);
    }
  };
  const withExtras = (base, key) => base.concat([...new Set(evs.map((e) => e[key]))].filter((v) => !base.includes(v)));
  mk($("regionChips"), withExtras(state.index.regions, "region"), "region");
  mk($("industryChips"), withExtras(state.index.industries, "industry"), "industry");
}

function renderEvents() {
  const box = $("events"); box.replaceChildren();
  const list = state.brief.events.filter((e) => (!state.region || e.region === state.region) && (!state.industry || e.industry === state.industry));
  $("count").textContent = `（${list.length}）`;
  $("empty").hidden = list.length > 0 || state.brief.events.length === 0;
  if (state.brief.events.length === 0) box.append(el("p", { class: "muted", text: "今天沒有符合收錄標準的事件。" }));
  for (const e of list) box.append(card(e));
}

function card(e) {
  const node = document.getElementById("cardTpl").content.firstElementChild.cloneNode(true);
  node.id = `ev-${e.event_id}`;
  const meta = node.querySelector(".card-meta");
  meta.append(el("span", { class: "tag", text: e.region }), el("span", { class: "tag", text: e.industry }));
  if (e.sources.some((s) => s.kind === "official")) meta.append(el("span", { class: "tag official", text: "官方公告" }));
  if (e.sources.some((s) => s.kind === "press_release")) meta.append(el("span", { class: "tag", text: "公司新聞稿" }));
  if (e.ongoing) meta.append(el("span", { class: "tag ongoing", text: `持續事件 · 始於 ${fmtDateTime(e.origin_at)}` }));

  node.querySelector(".card-title").textContent = e.title;
  if (e.summary_kind === "zh_model" && e.original_title !== e.title) {
    node.querySelector(".orig-title").textContent = `原文標題：${e.original_title}`;
  } else if (!String(e.lang).startsWith("zh")) {
    node.querySelector(".orig-title").textContent = `${LANG[e.lang] || e.lang}原文標題（中文摘要需設定模型）`;
  }
  const sum = node.querySelector(".card-summary");
  if (e.summary_kind === "rss_original") {
    sum.append(el("span", { class: "lab", text: `${LANG[e.lang] || e.lang}原文摘要` }), e.summary);
  } else if (e.summary_kind === "title_only") {
    sum.append(el("span", { class: "lab", text: "僅有標題" }), "來源只提供標題，未讀取到內文。");
  } else sum.textContent = e.summary;

  const src = node.querySelector(".card-sources");
  src.append("來源：");
  const seen = new Set();
  e.sources.forEach((s) => {
    if (seen.has(s.org)) return;
    if (seen.size) src.append("、");
    seen.add(s.org);
    src.append(link(s.url, s.org));
  });
  src.append(` · ${fmtDateTime(e.sources[0]?.published_at)}`);

  const btn = node.querySelector(".toggle"), det = node.querySelector(".detail");
  btn.addEventListener("click", () => {
    const open = det.hidden;
    if (open && !det.childElementCount) det.append(...detail(e));
    det.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
    btn.textContent = open ? "收起" : "展開分析";
  });
  return node;
}

function openCard(id) {
  state.region = null; state.industry = null; renderChips(); renderEvents();
  const c = document.getElementById(`ev-${id}`);
  if (!c) return;
  const btn = c.querySelector(".toggle");
  if (c.querySelector(".detail").hidden) btn.click();
  c.scrollIntoView({ behavior: "smooth", block: "start" });
}

function section(title, ...content) {
  return [el("h4", { text: title }), ...content];
}
function para(t) { return el("p", { text: t || "報導未提及" }); }

function detail(e) {
  const out = [];
  const a = e.analysis;
  if (a) {
    out.push(...section("發生了什麼", para(a.what)));
    if (a.terms?.length) out.push(el("ul", {}, ...a.terms.map((t) => el("li", { text: `${t.term}：${t.explain}` }))));
    out.push(...section("為什麼重要", para(a.why)));
    const mk = (a.market || []).map((m) => el("li", {}, el("span", { class: `mk ${m.type === "已觀察" ? "obs" : "pos"}`, text: m.type === "已觀察" ? "已觀察" : "可能" }), m.text));
    out.push(...section("和市場有什麼關係", mk.length ? el("ul", {}, ...mk) : para("目前沒有明確的市場關聯。")));
    out.push(...section("下一步看什麼", el("ul", {}, ...(a.watch || []).map((w) => el("li", { text: w })))));
    if (a.known_before || a.new_today) {
      out.push(...section("之前已知 vs 今天新增", para(`之前：${a.known_before || "（新事件）"}`), para(`今天：${a.new_today || "—"}`)));
    }
    if (a.disagreement) out.push(...section("來源分歧", para(a.disagreement)));
  } else {
    out.push(el("p", { class: "nomodel", text: "中文分析尚未啟用：目前沒有設定模型金鑰，以下列出原始報導，可點擊核對原文。設定金鑰後，這裡會顯示「發生了什麼／為什麼重要／和市場的關係／下一步看什麼」。" }));
  }
  out.push(...section(`事件時間線 · 首次報導 ${fmtDateTime(e.origin_at)}`));
  if (e.prior_articles.length) {
    out.push(el("p", { class: "small muted", text: "之前已經知道：" }),
      el("ul", {}, ...e.prior_articles.map((p) => el("li", {}, link(p.url, p.title), el("span", { class: "small muted", text: ` · ${p.org} · ${fmtDateTime(p.published_at || p.first_seen_at)}` })))));
  }
  out.push(...section("證據在哪裡"));
  out.push(el("ul", { class: "evidence" }, ...e.new_articles.map((s) => el("li", {},
    link(s.url, s.title),
    el("span", { class: "src", text: `${s.org} · ${s.kind_label} · ${s.date_estimated ? "發布時間未標示，抓取於 " + fmtDateTime(s.first_seen_at) : "發布於 " + fmtDateTime(s.published_at)} · ${LANG[s.lang] || s.lang} · ${s.access}` }),
    s.summary ? el("span", { class: "snip", text: s.summary }) : null))));
  return out;
}

function renderSources() {
  const idx = state.index;
  const ok = idx.sources.filter((s) => s.last_status === "ok").length;
  $("srcIntro").textContent = `共 ${idx.sources.length} 個來源，最近一次 ${ok} 個成功。每天 ${idx.publish_time}（${idx.timezone}）生成晨報。${idx.llm_enabled ? "已啟用模型摘要。" : "未啟用模型摘要。"}`;
  const ul = $("sourceList"); ul.replaceChildren();
  for (const s of idx.sources) {
    const mark = s.last_status === "ok" ? "✓" : s.last_status ? "✗" : "–";
    ul.append(el("li", {}, el("span", { text: mark }), el("span", {}, link(s.url, s.name), el("span", { class: "muted", text: ` · ${s.region} · ${s.kind_label}` }),
      s.last_status && s.last_status !== "ok" ? el("span", { class: "err", text: s.last_error || s.last_status }) : null)));
  }
  if (idx.refresh_url) {
    $("refresh").append("需要手動重新整理？到 ", link(idx.refresh_url, "GitHub Actions"), " 按「Run workflow」，勾選 force。");
  }
}

init();
