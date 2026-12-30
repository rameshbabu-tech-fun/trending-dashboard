"use strict";
const $ = (id) => document.getElementById(id);
const ICONS = {
  home: "M3 17l6-6 4 4 8-9M15 6h6v6",
  news: "M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M8 9h5M8 13h5",
  sports: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M5.6 5.6c4 3.500 4 9.300 0 12.800M18.400 5.600c-4 3.500-4 9.300 0 12.800",
  entertainment: "M4 10h16v10H4zM4 10l1-5 15-1v4zM9 9l2-4M14 9l2-5",
  education: "M2 9l10-5 10 5-10 5zM6 11v5c3 3 9 3 12 0v-5M22 9v6",
  technology: "M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4",
  business: "M4 8h16v12H4zM9 8V5h6v3M4 13h16",
  health: "M12 20C5 15 3 12 3 8.500A4.500 4.500 0 0 1 12 7a4.500 4.500 0 0 1 9 1.500C21 12 19 15 12 20z",
  science: "M9 3h6M10 3v6L4 19a1.500 1.500 0 0 0 1 2h14a1.500 1.500 0 0 0 1-2L14 9V3M7 15h10",
};
let menu = [];
let request = 0;
let updated = 0;

// Feed text is only ever added as text, never as HTML.
function el(tag, props = {}, ...kids) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids.filter(Boolean));
  return node;
}
const link = (item) => el("a", { href: item.link, target: "_blank", rel: "noopener noreferrer", textContent: item.title });

function ago(seconds) {
  if (!seconds) return "";
  const min = Math.max(0, Math.round((Date.now() / 1000 - seconds) / 60));
  if (min < 1) return "just now";
  if (min < 60) return `${min} min ago`;
  const h = Math.round(min / 60);
  if (h < 48) return h === 1 ? "1 hour ago" : `${h} hours ago`;
  return `${Math.round(h / 24)} days ago`;
}

// The address holds the place: #sports, #sports/tennis or #topic/anything
function place() {
  const [a = "", ...rest] = location.hash.slice(1).split("/");
  let b = rest.join("/");
  try { b = decodeURIComponent(b); } catch { b = ""; }
  if (a === "topic" && b) return { topic: b };
  const category = menu.find((c) => c.id === a);
  if (!category) return {};
  return { category, sub: category.subs.find((s) => s.id === b) };
}

function drawMenu(p) {
  document.body.dataset.c = p.category ? p.category.id : "";
  $("cats").replaceChildren(...[{ id: "", name: "Now" }, ...menu].map((c) => {
    const icon = el("i");
    icon.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[c.id || "home"] || ICONS.home}"/></svg>`;
    const b = el("button", { type: "button", onclick: () => { location.hash = c.id; } }, icon, c.name);
    b.dataset.c = c.id || "home";
    if (!p.topic && c.id === (p.category ? p.category.id : "")) b.setAttribute("aria-current", "page");
    return b;
  }));
  const subs = p.category ? [{ id: "", name: "Top stories" }, ...p.category.subs] : [];
  $("subs").replaceChildren(...subs.map((s) => {
    const b = el("button", { type: "button", textContent: s.name, onclick: () => { location.hash = p.category.id + (s.id && "/" + s.id); } });
    b.setAttribute("aria-pressed", s.id === (p.sub ? p.sub.id : ""));
    return b;
  }));
  $("topic").value = p.topic || "";
  $("title").textContent = p.topic || (p.sub || p.category || { name: "Trending now" }).name;
}

function drawSearches(data) {
  $("view").className = "";
  $("view").replaceChildren(
    el("h2", { textContent: "What people in the US are searching for" }),
    el("ul", { className: "searches" }, ...data.searches.map((s) => el("li", {},
      el("button", { type: "button", textContent: s.title, onclick: () => openTopic(s.title) }),
      el("p", { textContent: [s.traffic && `${s.traffic} searches`, ago(s.time)].filter(Boolean).join(", ") }),
      s.story && el("p", {}, link(s.story), s.story.source && ` (${s.story.source})`)))));
}

function drawStories(data) {
  const story = (s) => el("li", {}, link(s),
    el("p", {}, s.outlets > 1 && el("b", { textContent: `${s.outlets} outlets` }), [s.source, ago(s.time)].filter(Boolean).join(", ")),
    s.coverage.length > 0 && el("details", {}, el("summary", { textContent: "Other coverage" }),
      el("ul", {}, ...s.coverage.map((c) => el("li", {}, link(c), ` (${c.source})`)))));
  const talk = data.discussions.length > 0;
  $("view").className = talk ? "split" : "";
  $("view").replaceChildren(...[
    data.stories.length
      ? el("section", {}, el("h2", { textContent: "Most covered stories" }), el("ol", { className: "stories" }, ...data.stories.map(story)))
      : el("section", {}, el("h2", { textContent: "Nothing recent here" }), el("p", { textContent: "Try another sub-category or a broader topic." })),
    talk && el("section", {}, el("h2", { textContent: "What people are discussing" }),
      el("ul", { className: "talk" }, ...data.discussions.map((d) => el("li", {}, link(d), el("p", { textContent: d.note }))))),
  ].filter(Boolean));
}

async function get(path) {
  let response;
  try { response = await fetch(path); } catch { throw new Error("The dashboard has stopped. Start it again with python3 app.py."); }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

async function load(fresh = false) {
  const mine = ++request;
  const p = place();
  drawMenu(p);
  const q = new URLSearchParams(fresh ? { fresh: "1" } : {});
  let path = "/api/searches";
  if (p.topic) { path = "/api/topic"; q.set("q", p.topic); }
  if (p.category) { path = "/api/trending"; q.set("category", p.category.id); if (p.sub) q.set("sub", p.sub.id); }
  updated = 0;
  $("status").textContent = "Getting the latest...";
  $("view").classList.add("wait");
  $("refresh").disabled = true;
  try {
    const data = await get(`${path}?${q}`);
    if (mine !== request) return; // another place was clicked meanwhile
    (data.searches ? drawSearches : drawStories)(data);
    updated = data.updated;
    showAge();
  } catch (e) {
    if (mine !== request) return;
    $("status").textContent = "";
    $("view").className = "";
    $("view").replaceChildren(el("h2", { textContent: "Couldn't load this" }), el("p", { textContent: e.message }));
  } finally {
    if (mine === request) { $("view").classList.remove("wait"); $("refresh").disabled = false; }
  }
}

function showAge() { if (updated) $("status").textContent = `Updated ${ago(updated)}`; }
function openTopic(text) { location.hash = "topic/" + encodeURIComponent(text); }

$("find").onsubmit = (e) => { e.preventDefault(); const t = $("topic").value.trim(); if (t) openTopic(t); };
$("refresh").onclick = () => load(true);
addEventListener("hashchange", () => load());
setInterval(showAge, 30000);
get("/api/menu").then((m) => { menu = m; load(); }).catch((e) => { $("status").textContent = e.message; });
