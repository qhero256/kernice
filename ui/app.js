// Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";
const $ = (id) => document.getElementById(id);
const NAMES = { en: "English", es: "Español", pt: "Português", fr: "Français", it: "Italiano", de: "Deutsch", ru: "Русский", ar: "العربية", hi: "हिन्दी", ja: "日本語", ko: "한국어", zh: "中文" };
let KEY = "", ME = {}, WORDS = {}, ENGLISH = {}, PAGE = 0;

// ------------------------------------------------------------------------------------------------------------------- small tools
/** In Arabic, each piece in our letters («98 °C», a path, the name of a program) is kept in its own order inside the line. */
function bidi(text) {
  if (document.documentElement.dir !== "rtl" || typeof text !== "string" || !/[A-Za-z°]/.test(text)) return text;
  return text.replace(/(?:(?! · )[^\u0590-\u08ff\u2066-\u2069«»\n])+/g, (run) => {
    const open = /[([]/.test(run), close = /[)\]]/.test(run), a = open && !close ? /[\s.,:;!?·—([]/ : /[\s.,:;!?·—]/, b = close && !open ? /[\s.,:;!?·—)\]]/ : /[\s.,:;!?·—]/;
    let i = 0, j = run.length;
    while (i < j && a.test(run[i])) i++;
    while (j > i && b.test(run[j - 1])) j--;
    if (run[j] === ":" && /(^|[^A-Za-z])[A-Z]$/.test(run.slice(i, j))) j++;      // a disk of Windows
    const x = run.slice(i, j);
    return /[A-Za-z°]/.test(x) ? `${run.slice(0, i)}\u2066${x}\u2069${run.slice(j)}` : run;
  });
}
function h(tag, more = {}, ...inside) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(more)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "text") e.textContent = bidi(v);
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && typeof v !== "string") e[k] = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...inside.flat(3).filter((x) => x !== undefined && x !== null && x !== false).map(bidi));
  return e;
}
const SIZES = new Set(["size", "free", "need", "have", "best"]);
function t(key, a = {}) {
  return (WORDS[key] ?? ENGLISH[key] ?? key).replace(/\{(\w+)\}/g, (all, k) => {
    const v = a[k];
    if (v === undefined || v === null) return all;
    if (typeof v === "object" && v.key) return t(v.key, v.a);
    if (Array.isArray(v)) return v.join(", ");
    return typeof v === "number" ? (SIZES.has(k) ? size(v) : v.toLocaleString(ME.lang)) : v;
  });
}
const has = (key) => key in WORDS || key in ENGLISH;
function size(n) {
  const u = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (Math.abs(n) >= 1024 && i < 4) { n /= 1024; i++; }
  return `${n.toLocaleString(ME.lang, { maximumFractionDigits: i > 1 && n < 100 ? 1 : 0 })} ${u[i]}`;
}
const pct = (x) => x.toLocaleString(ME.lang, { style: "percent", maximumFractionDigits: 0 });
function day(x, hour) {
  const d = typeof x === "number" ? new Date(x * 1000) : new Date(`${x}T12:00:00`);
  return isNaN(d) ? String(x || "") : d.toLocaleString(ME.lang, hour ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" });
}
class Fail extends Error { constructor(key, a) { super(t(key, a)); this.key = key; this.a = a; } }
async function api(path, body = {}) {
  let r;
  try { r = await fetch(`/api/${path}`, { method: "POST", headers: { "X-Kernice": KEY, "Content-Type": "application/json" }, body: JSON.stringify(body), keepalive: path === "bye" }); } catch { throw new Fail("err.gone"); }
  if (!r.ok) throw new Fail("err.gone");
  const d = await r.json();
  if (d && d.error) throw new Fail(d.error, d.a);
  return d;
}
function toast(text, bad) {
  const p = h("p", { class: bad ? "bad" : "", text });
  $("toast").append(p);
  setTimeout(() => p.remove(), bad ? 9000 : 5000);
}
const oops = (e) => { if (e.quiet) return; if (!(e instanceof Fail)) console.error(e); toast(e.message, true); };
const btn = (text, onclick, cls = "") => h("button", { class: `btn ${cls}`, type: "button", text, onclick: async (ev) => {
  const b = ev.currentTarget;
  if (b.classList.contains("act") && document.body.classList.contains("busy")) return toast(t("err.busy"), true);
  b.disabled = true;
  try { await onclick(ev); } catch (e) { oops(e); } finally { b.disabled = false; if (document.activeElement === document.body && b.isConnected) b.focus(); }
} });
function sw(on, label, change) {
  const b = h("button", { class: "sw", type: "button", role: "switch", "aria-checked": String(on), "aria-label": label, onclick: async () => {
    const to = b.getAttribute("aria-checked") !== "true";
    b.setAttribute("aria-checked", String(to));
    b.disabled = true;
    try { await change(to); } catch (e) { b.setAttribute("aria-checked", String(!to)); oops(e); } finally { b.disabled = false; }
  } });
  return b;
}
/** Rows with a box to tick: .chosen() gives the ones that are ticked. */
function boxes(rows, view, only) {     // only: one at a time
  const all = rows.map((r) => {
    const v = view(r), box = h("input", { type: "checkbox", checked: !!v.on, onchange: () => only && box.checked && all.forEach((x) => { if (x.box !== box) x.box.checked = false; }) });
    return { r, box, line: h("label", { class: "row" }, box, h("span", { class: "grow" }, h("b", { text: v.name }), v.sub && h("span", { text: v.sub })), v.tag, v.right && h("span", { class: "num dim", text: v.right })) };
  });
  const e = h("div", { class: "rows" }, all.map((x) => x.line));
  e.chosen = () => all.filter((x) => x.box.checked).map((x) => x.r);
  return e;
}
const tag = (text, cls = "") => h("span", { class: `tag ${cls}`, text });
const card = (...x) => h("section", { class: "card" }, ...x);
const note = (text, cls = "") => h("p", { class: `note ${cls}`, text });
const link = (to, text, cls = "btn small") => h("a", { class: cls, href: `#${to}`, text });
/** The title of a page, what it is for and its buttons. */
const head = (name, ...right) => h("div", { class: "head" }, h("div", {}, h("h1", { text: t(`p.${name}`) }), h("p", { text: t(`p.${name}.s`) })), right.length ? h("div", { class: "bar" }, right) : null);
/** One thing of a list: what it is, what it means and its button. */
const line = (name, sub, ...right) => h("div", { class: "row" }, h("span", { class: "grow" }, h("b", { text: name }), [sub].flat().filter(Boolean).map((x) => typeof x === "string" ? h("span", { text: x }) : x)), right);
const rows = (...x) => h("div", { class: "rows" }, ...x);
const why = (w) => t(w.k, w.a);
const nothing = (key) => h("p", { class: "empty card", text: t(key) });
/** Something to choose from a few: .value is the one that is chosen. */
function choice(list, now, change, label) {
  const e = h("div", { class: "choice", role: "radiogroup", "aria-label": label });
  e.value = now;
  e.append(...list.map(([v, text, sub]) => h("button", { type: "button", role: "radio", "aria-checked": String(v === now), onclick: (ev) => {
    [...e.children].forEach((x) => x.setAttribute("aria-checked", String(x === ev.currentTarget)));
    e.value = v;
    if (change) Promise.resolve(change(v)).catch(oops);
  } }, h("b", { text }), sub && h("span", { text: sub }))));
  return e;
}
/** Asks for a file or a folder with the window of the system; if there is none, it is written. */
async function pickPath(kind) {
  const { paths, type } = await api("choose", { kind });
  if (!type) return paths;
  const i = h("input", { type: "text", class: "field", style: "width:100%", "aria-label": t("ui.path"), placeholder: ME.os === "windows" ? "C:\\…" : "/…" });
  return await ask({ title: t(kind === "folder" ? "ui.folder" : "ui.file"), body: [t("ui.path"), i], yes: t("ui.ok") }) && i.value.trim() ? [i.value.trim()] : [];
}
const spin = (text) => h("div", { class: "bar empty" }, h("span", { class: "wait" }), h("span", { text: text || t("ui.looking") }));
/** Shows the wait and then what comes; if the page changed meanwhile, nothing. */
async function fill(place, load, draw) {
  const page = PAGE;
  place.replaceChildren(spin());
  try { const d = await load(); if (page === PAGE) place.replaceChildren(...[draw(d)].flat(2).filter(Boolean)); } catch (e) { if (page === PAGE) place.replaceChildren(h("p", { class: "note bad", text: e.message })); }
}
function ask({ title, body = [], yes, cls = "main", no }) {
  return new Promise((done) => {
    const d = h("dialog", { "aria-label": title, onclose: () => { done(d.returnValue === "yes"); d.remove(); setTimeout(() => { if (document.activeElement === document.body) $("main").focus({ preventScroll: true }); }); } }, h("h2", { text: title }), [body].flat().map((x) => typeof x === "string" ? h("p", { text: x }) : x),
      h("div", { class: "bar" }, h("button", { class: "btn", type: "button", text: no || t("ui.cancel"), onclick: () => d.close("no") }), yes && h("button", { class: `btn ${cls}`, type: "button", text: yes, onclick: () => d.close("yes") })));
    document.body.append(d);
    d.showModal();
  });
}

// ------------------------------------------------------------------------------------------------------------------------ the jobs
let WORKING = 0;
const LOOKS = new Map();
/** «look» is for what only looks: the rest can go on, and it stops when the page is left. «slow» is for what takes long and can be stopped. */
const job = async (action, args = {}, how = {}) => follow((await api("do", { action, args })).job, how);
async function follow(id, { quiet = false, free = false, look = false, slow = false, on } = {}) {
  const page = PAGE, alone = free || look || slow;
  const say = h("b", { text: t("ui.working") }), i = h("i", { style: "width:0" }), log = h("pre", { hidden: true }), more = h("button", { class: "btn small", type: "button", text: t("ui.details"), hidden: true, onclick: () => { log.hidden = !log.hidden; } });
  const row = h("div", { class: "job" }, say, h("div", { class: "bar" }, more, alone && btn(t(free ? "play.stop" : "ui.stop"), () => api("stop", { id }), "small")), h("div", { class: "meter" }, i), log);
  if (!quiet) $("dock").append(row);
  if (look) LOOKS.set(id, row);
  if (!alone) { WORKING++; document.body.classList.add("busy"); }
  try {
    for (let from = 0; ;) {
      const { events } = await api("job", { id, from });
      from += events.length;
      for (const e of events) {
        if ("end" in e) {
          if (e.error) throw Object.assign(new Fail(e.error, e.a), { quiet: look && page !== PAGE });
          return e.end || {};
        }
        if (on) on(e);
        if (e.k) say.textContent = bidi(t(e.k, e.a));
        if ("p" in e) i.style.width = `${e.p * 100}%`;
        if (e.raw) { more.hidden = false; log.append(`${e.raw}\n`); log.scrollTop = log.scrollHeight; }
      }
    }
  } finally {
    row.remove();
    LOOKS.delete(id);
    if (!alone && !--WORKING) document.body.classList.remove("busy");
  }
}
/** Looks for something with a job and draws what it finds. */
const scan = (place, action, args, draw, how) => fill(place, () => job(action, args, { look: true, ...how }), draw);
/** What could not be done, in words. */
const failures = (rows, name) => rows && rows.length ? h("div", { class: "note bad" }, rows.map((f) => h("p", { text: `${name(f)}: ${f.key && has(f.key) ? t(f.key, f.a) : f.why || ""}` }))) : null;
/** How many repairs ended: in green only if none failed. */
const repaired = (n, failed, name) => [n || !(failed || []).length ? note(t("repair.done", { n }), (failed || []).length ? "warn" : "good") : "", failures(failed, name) || ""];
const restartNote = () => h("p", { class: "note warn", text: t("ui.restart") });

/** What a person calls a part of a disk. */
const partName = (p) => p.label || (p.at === "/" || p.at === "C:\\" ? t("dk.sys") + (p.at === "/" ? "" : ` (${p.at})`) : p.at || p.id);
const shop = (g) => has(`shop.${g.shop}`) ? t(`shop.${g.shop}`) : g.shop;
/** The name of something that was changed. */
function called(r) {
  if (r.group === "boost" && r.key.startsWith("gpu:")) return t("ga.gpu.fast");
  const k = r.group === "boost" ? `tw.${r.key}` : r.group === "repair" && !has(r.key) ? `rp.${r.key}` : ["mode", "battery"].includes(r.group) ? `hi.${r.group}` : r.key;
  return has(k) ? t(k) : r.key.startsWith("start:") ? r.key.slice(6).split("|").pop().replace(/\.desktop$/, "") : r.key.replace(/^wall:/, "");
}

// ------------------------------------------------------------------------------------------------------------------------ the core
function core(d) {
  const { mem, apps } = d, e = h("div", { class: "core", role: "img", "aria-label": t("mem.now", { have: mem.used, size: mem.total }) });
  const shown = apps.filter((a) => a.mem > mem.total * 0.012).slice(0, 14), rest = Math.max(0, mem.used - shown.reduce((s, a) => s + a.mem, 0));
  const put = (name, n, cls, title) => h("div", { class: `${cls} ${n / mem.total < 0.075 ? "thin" : ""}`, style: `flex-grow:${n / mem.total}`, title: `${title || name} · ${size(n)}` }, h("b", { text: name }), h("span", { class: "num", text: size(n) }));
  shown.forEach((a, n) => e.append(put(a.name, a.mem, `c${Math.min(5, 1 + Math.floor(n / 2))} ${a.asleep ? "sleeps" : ""}`)));
  e.append(put(t("mem.system"), rest, "rest"), put(t("mem.free"), Math.max(0, mem.total - mem.used), "free"));
  return e;
}
/** Keeps the picture of the memory alive while it is being looked at. */
function live(draw, every = 4000, path = "memory", lost) {
  const page = PAGE;
  const go = async () => {
    if (page !== PAGE) return;
    if (document.visibilityState === "visible") { try { const d = await api(path); if (page === PAGE) draw(d); lost = null; } catch (e) { if (page === PAGE && lost) lost(e); lost = null; } }
    setTimeout(go, every);
  };
  return go();
}
function recore(old, d) {     // the same pieces move instead of being drawn again
  const now = core(d);
  if (old.childElementCount === now.childElementCount && [...old.children].every((x, n) => x.title.split(" · ")[0] === now.children[n].title.split(" · ")[0])) {
    [...now.children].forEach((x, n) => { const o = old.children[n]; o.style.cssText = x.style.cssText; o.className = x.className; o.title = x.title; o.lastChild.textContent = x.lastChild.textContent; });
    return old;
  }
  old.replaceWith(now);
  return now;
}


// ------------------------------------------------------------------------------------------------------------------ where things are
const MODULES = {
  fast: ["memory", "startup", "modes", "games", "tweaks", "extras"],
  pc: ["state", "battery", "upgrade", "hour", "ssd"],
  fix: ["doctor", "faults", "devices", "disks", "drivers", "renew"],
  net: ["link", "speed", "lan", "wall", "guard", "box"],
  clean: ["junk", "apps", "orphans", "stuck"],
  files: ["undelete", "mend", "pack", "shred"],
  auto: ["rules", "power", "back"],
};
const WHERE = Object.fromEntries(Object.entries(MODULES).flatMap(([m, list]) => list.map((x) => [x, m])));
const tabs = (m) => MODULES[m].filter((x) => x !== "extras" || ME.os === "windows");
/** What somebody would say, and the page that solves it. */
const TROUBLES = { slow: "fast", crash: "faults", part: "doctor", net: "link", sound: "devices", open: "faults", space: "junk", quit: "apps", lost: "undelete", broken: "mend", virus: "guard", keys: "devices" };
/** The buttons that the advice of a fault can carry. */
const GO = { drivers: "drivers", memory: "memory", disks: "disks", clock: "hour", net: "link", repair: "faults" };
const ICONS = {
  home: "M4 11l8-7 8 7M6 10v9h12v-9", fast: "M13 3L5 14h6l-1 7 8-11h-6z", pc: "M4 5h16v11H4zM9 20h6M12 16v4", fix: "M14.5 6.5a4 4 0 0 0-5 5L4 17l3 3 5.5-5.5a4 4 0 0 0 5-5L15 12l-3-3z",
  net: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM4 12h16M12 4c3 3 3 13 0 16M12 4c-3 3-3 13 0 16", clean: "M13 4l-3 8M6 12h9l1.5 8h-12z", files: "M6 3h8l4 4v14H6zM14 3v4h4",
  auto: "M12 7v5l3 2M4.5 12a7.5 7.5 0 1 1 2.5 5.6M4 19v-4h4", guide: "M12 6c-2-1.5-5-2-8-1.5v14c3-.5 6 0 8 1.5 2-1.5 5-2 8-1.5v-14C17 4 14 4.5 12 6zM12 6v14",
  memory: "M4 7h16v10H4zM8 7v10M12 7v10M16 7v10M7 20v-3M12 20v-3M17 20v-3", startup: "M5 4v16M9 6l10 6-10 6z", modes: "M12 3a9 9 0 1 0 9 9 7 7 0 0 1-9-9z",
  games: "M7 8h10a4 4 0 0 1 4 4.6l-.6 3.2a2.3 2.3 0 0 1-4 1L14.6 15H9.4l-1.8 1.8a2.3 2.3 0 0 1-4-1L3 12.6A4 4 0 0 1 7 8zM8 10.5v3M6.5 12h3M16 12h.01",
  tweaks: "M5 6h14M5 12h14M5 18h14M9 4v4M15 10v4M8 16v4", extras: "M4 5h6v6H4zM14 5h6v6h-6zM4 15h6v5H4zM14.5 15l5 5M19.5 15l-5 5", state: "M3 12h4l3-7 4 14 3-7h4",
  battery: "M3 8h15v8H3zM18 11h3v2h-3M6 11v2M9 11v2M12 11v2", upgrade: "M12 20V5M6 11l6-6 6 6", hour: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4l3 2",
  ssd: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5L20 20M8 10.5l2 2 3.5-4", doctor: "M9 4h6v5h5v6h-5v5H9v-5H4V9h5z", faults: "M12 4l9 16H3zM12 10v4M12 17h.01",
  devices: "M4 9h4l5-4v14l-5-4H4zM16 9c1.5 1.5 1.5 4.5 0 6M18.5 6.5c3 3 3 8 0 11", disks: "M4 7c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 7v10c0 1.7 3.6 3 8 3s8-1.3 8-3V7M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
  drivers: "M7 7h10v10H7zM10 4v3M14 4v3M10 17v3M14 17v3M4 10h3M4 14h3M17 10h3M17 14h3", renew: "M20 12a8 8 0 1 1-2.5-5.8M20 4v5h-5", link: "M3 9c5-5 13-5 18 0M6 12.5c3.5-3.5 8.5-3.5 12 0M9 16c2-2 4-2 6 0M12 19.5h.01",
  speed: "M4 17a8.5 8.5 0 1 1 16 0M12 14l4-5", lan: "M9 4h6v5H9zM3 15h6v5H3zM15 15h6v5h-6zM12 9v3M6 15v-3h12v3", wall: "M4 5h16v14H4zM4 9.7h16M4 14.3h16M10 5v4.7M15 9.7v4.6M9 14.3V19",
  guard: "M12 3l8 3v6c0 5-3.5 7.5-8 9-4.5-1.5-8-4-8-9V6zM8.5 12l2.5 2.5 4.5-5", box: "M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3", junk: "M13 4l-3 8M6 12h9l1.5 8h-12z", apps: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10 11v5M14 11v5",
  orphans: "M5 20V10a7 7 0 0 1 14 0v10l-2.3-2-2.4 2-2.3-2-2.3 2-2.4-2zM9.5 10h.01M14.5 10h.01", stuck: "M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3M10 14l4 3M14 14l-4 3", undelete: "M6 3h8l4 4v14H6zM14 3v4h4M12 17v-6M9.5 13.5L12 11l2.5 2.5",
  mend: "M6 3h8l4 4v14H6zM14 3v4h4M9 14h6M12 11v6", pack: "M12 3v6M9 6l3 3 3-3M12 21v-6M9 18l3-3 3 3M4 12h16", shred: "M5 4h14v8H5zM3 12h18M7 15v5M11 15v3M15 15v5M18 15v3", rules: "M5 7h2M10 7h9M5 12h2M10 12h9M5 17h2M10 17h9", power: "M12 4v8M7.5 6.8a7.5 7.5 0 1 0 9 0",
  back: "M9 7L4 12l5 5M4 12h11a5 5 0 0 1 0 10", find: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5L20 20",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", ICONS[name] || ICONS.guide);
  svg.append(path);
  return svg;
}
/** A big door to a page. */
const tile = (to, ic, name, sub, cls = "") => h("a", { class: `tile ${cls}`, href: `#${to}` }, h("span", { class: "sign" }, icon(ic)), h("span", { class: "grow" }, h("b", { text: name }), sub && h("span", { text: sub })));

// ----------------------------------------------------------------------------------------------------------------------- the search
const plain = (s) => String(s).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
let INDEX = null;
function everything() {
  const list = [], add = (to, ic, name, sub, words = "") => list.push({ to, ic, name, sub, one: plain(name), two: plain(`${sub} ${words}`) });
  for (const [w, to] of Object.entries(TROUBLES)) add(to, to, t(`w.${w}`), t(WHERE[to] ? `p.${to}` : `nav.${to}`), t(`w.${w}.k`));
  for (const m of Object.keys(MODULES)) for (const x of tabs(m)) add(x, x, t(`p.${x}`), t(`p.${x}.s`), t(`p.${x}.k`));
  const more = (start, to) => Object.keys(ENGLISH).filter((k) => k.startsWith(start) && `${k}.why` in ENGLISH).forEach((k) => add(to, to, t(k), t(`${k}.why`)));
  more("tw.", "tweaks");
  more("rp.", "faults");
  more("cl.", "junk");
  Object.keys(ENGLISH).filter((k) => k.startsWith("gd.") && !k.endsWith(".text")).forEach((k) => add(`guide/${k.slice(3)}`, "guide", t(k), t(`${k}.text`)));
  return list;
}
/** What was written, in words. Chinese and Japanese do not put spaces between them, so they go two letters at a time. */
const SHORT = /^[\u0000-\u024f]{1,2}$/;
function cut(text) {
  const all = plain(text).split(/[\s,.;:¿?¡!]+/).filter(Boolean).flatMap((w) => /[\u3040-\u30ff\u3400-\u9fff]/.test(w) && w.length > 2 ? [...w].slice(1).map((c, i) => [...w][i] + c) : [w]), long = all.filter((w) => !SHORT.test(w));
  return long.length ? long : all;
}
function search(text) {
  INDEX = INDEX || everything();
  // “ip” or “7z” are words by themselves, and not a piece of “zip”.
  const near = (where, w) => SHORT.test(w) ? Number(where.split(/[^\p{L}\p{N}]+/u).includes(w)) : where.includes(w) ? 1 : w.length > 5 && where.includes(w.slice(0, -2)) ? 0.7 : 0;
  // A word that is everywhere ("a", "my", "una") says nothing about what is wanted.
  const all = cut(text), rare = all.filter((w) => INDEX.filter((x) => near(x.one, w) || near(x.two, w)).length < INDEX.length / 5), words = rare.length ? rare : all;
  if (!words.length) return [];
  const worth = (x) => words.reduce((s, w) => s + Math.max(near(x.one, w) * (x.one.startsWith(w) ? 4 : 3), near(x.two, w)), 0) / words.length * (x.ic === "guide" ? 0.6 : 1);
  return INDEX.map((x) => ({ ...x, n: worth(x) })).filter((x) => x.n >= 0.5).sort((a, b) => b.n - a.n).slice(0, 8);
}
function finder() {
  const box = $("find"), list = $("found");
  let on = -1;
  const close = () => { list.hidden = true; box.setAttribute("aria-expanded", "false"); box.removeAttribute("aria-activedescendant"); on = -1; };
  const mark = (n) => {
    const all = [...list.querySelectorAll("a")];
    if (!all.length) return;
    on = (n + all.length) % all.length;
    all.forEach((x, i) => x.setAttribute("aria-selected", String(i === on)));
    box.setAttribute("aria-activedescendant", all[on].id);
    all[on].scrollIntoView({ block: "nearest" });
  };
  const show = () => {
    const got = search(box.value);
    on = -1;
    if (!box.value.trim()) return close();
    list.replaceChildren(...(got.length ? got.map((x, i) => h("a", { id: `f${i}`, role: "option", tabindex: "-1", href: `#${x.to}`, "aria-selected": "false", onclick: () => { box.value = ""; close(); } }, icon(x.ic), h("span", { class: "grow" }, h("b", { text: x.name }), h("span", { text: x.sub })))) : [h("p", { class: "empty", text: t("find.none") })]));
    list.hidden = false;
    box.setAttribute("aria-expanded", "true");
  };
  box.addEventListener("input", show);
  box.addEventListener("focus", show);
  box.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); mark(on + (e.key === "ArrowDown" ? 1 : -1)); }
    else if (e.key === "Enter") { const a = list.querySelectorAll("a")[Math.max(0, on)]; if (a && !list.hidden) a.click(); }
    else if (e.key === "Escape") { if (box.value) { box.value = ""; close(); } else box.blur(); }
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".find")) close(); });
  document.addEventListener("keydown", (e) => {
    const writing = e.target.closest && e.target.closest("input, select, textarea, dialog");
    if ((e.key === "/" && !writing) || (e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey))) { e.preventDefault(); box.focus(); box.select(); }
  });
}

// ----------------------------------------------------------------------------------------------------------------------- the pages
const PAGES = {};
/** Two bars, how it was and how it is. */
const versus = (a, b) => h("div", { class: "versus" }, [["home.before", a, ""], ["home.after", b, "ice"]].map(([k, x, cls]) => h("div", {}, h("span", { text: t(k) }), h("div", { class: `meter tall ${cls}` }, h("i", { style: `width:${Math.min(100, x.used * 100 / x.total)}%` })), h("b", { class: "num", text: t("mem.now", { have: x.used, size: x.total }) }))));
let NEWS = null;
/** What the user has to know today, looked at after everything is on the screen. */
async function news(place) {
  const page = PAGE, look = async (path) => { try { return await api(path); } catch { return null; } };
  if (!NEWS || Date.now() - NEWS.t > 300000) {
    const out = [], disks = await look("disks");
    (disks || []).filter((d) => d.state === "bad").forEach((d) => out.push(["bad", t("al.disk", { name: d.name }), "disks", "p.disks"]));
    const now = await look("live"), hot = now && now.temps.find((x) => x.state === "hot");
    if (hot) out.push(["warn", t("al.hot", { n: Math.round(hot.c) }), "state", "p.state"]);
    const hour = await look("clock");
    if (hour && hour.dead.length && !hour.kept) out.push(["warn", t("al.clock"), "hour", "p.hour"]);
    const later = await look("waiting");
    if (later && later.report) out.push([later.report.jobs.every((j) => j.ok) ? "good" : "warn", t("al.report", { n: later.report.jobs.length }), "disks", "ui.more"]);
    NEWS = { t: Date.now(), out };
  }
  if (page === PAGE) place.replaceChildren(...NEWS.out.map(([cls, text, to, k]) => h("div", { class: `alert ${cls}` }, h("p", { class: "grow", text }), link(to, t(k)))));
}
PAGES.home = (main) => {
  const title = h("h1", { text: "Kernice" }), sub = h("p"), place = h("div"), plan = h("div"), said = h("div", { class: "alerts" }), result = h("div", { hidden: true });
  let bar = null, everything = false;
  live((d) => {
    title.textContent = bidi(t("mem.now", { have: d.mem.used, size: d.mem.total }));
    sub.textContent = t("home.text");
    if (bar) bar = recore(bar, d); else place.replaceChildren(bar = core(d));
  }, undefined, undefined, (e) => place.replaceChildren(note(e.message, "bad")));
  const draw = () => fill(plan, () => Promise.all([api("plan", { all: everything }), api("auto")]), ([p, auto]) => {
    if (p.paused) return card(h("div", { class: "go" }, btn(t("home.resume"), async () => { await job("resume"); draw(); }, "main big act"), h("p", { text: t("home.paused") })));
    const boost = boxes(p.boost, (i) => ({ name: t(`tw.${i}`), sub: t(`tw.${i}.why`), on: true })), start = boxes(p.startup, (s) => ({ name: s.name, sub: t("home.nostart"), on: true, right: s.ram ? size(s.ram) : "" }));
    const clean = boxes(p.clean, (i) => ({ name: t(`cl.${i}`), sub: t(`cl.${i}.why`), on: true })), keep = h("input", { type: "checkbox", checked: true });
    const run = async () => {
      const args = { boost: boost.chosen(), startup: start.chosen().map((s) => s.id), clean: clean.chosen(), deep: everything };
      if (auto.can && !auto.on && keep.checked) args.auto = await api("turn", { on: true });
      const r = await job("optimize", args), freed = r.before ? Math.max(0, r.before.used - r.after.used) : 0;
      result.hidden = false;
      result.replaceChildren(card(h("h2", { text: t("home.done") }), r.before ? versus(r.before, r.after) : null, h("p", { text: t("home.result", { size: freed, free: r.after ? r.after.total - r.after.used : 0, n: (r.done || []).length }) }), r.space ? h("p", { class: "dim", text: t("home.space", { size: r.space }) }) : null,
        failures(r.failed, (f) => f.id === "startup" ? t("p.startup") : t(`tw.${f.id}`)), p.restart && args.boost.length ? restartNote() : null, h("p", {}, h("a", { href: "#back", text: t("home.undo") }))));
      draw();
    };
    const none = !p.boost.length && !p.startup.length && !p.clean.length;
    return card(h("div", { class: "go" }, btn(t("home.go"), run, "main big act"), h("p", { text: none ? t("home.ready") : t("home.plan", { n: p.boost.length + p.startup.length, size: p.size }) })),
      h("div", { style: "margin-top:14px" }, h("label", { class: "row" }, h("input", { type: "checkbox", checked: everything, onchange: (e) => { everything = e.target.checked; draw(); } }), h("span", { class: "grow" }, h("b", { text: t("home.max") }), h("span", { text: t("home.max.why") }))),
        auto.can && !auto.on && h("label", { class: "row" }, keep, h("span", { class: "grow" }, h("b", { text: t("home.auto") }), h("span", { text: t("home.auto.why") }))),
        none ? null : h("details", {}, h("summary", { text: t("home.choose") }), p.boost.length ? [h("h3", { text: t("p.tweaks") }), boost] : null, p.startup.length ? [h("h3", { text: t("p.startup") }), start] : null, p.clean.length ? [h("h3", { text: t("p.junk") }), clean] : null)));
  });
  main.append(h("div", { class: "head" }, h("div", {}, title, sub)), place, said, result, plan,
    h("section", {}, h("h2", { text: t("home.what") }), h("div", { class: "tiles small" }, Object.entries(TROUBLES).map(([w, to]) => tile(to, to, t(`w.${w}`))))));
  draw().then(() => news(said));
};
const report = () => api("open", { url: "https://qhero.net/contactanos/" }).catch(oops);
PAGES.guide = (main, open) => {
  const topics = ["start", "fast", "games", "pc", "repair", "drivers", "net", "guard", "clean", "remove", "files", "auto", "back", "tiny", "console", "privacy"], first = topics.includes(open) ? open : "start";
  main.append(h("div", { class: "head" }, h("div", {}, h("h1", { text: t("nav.guide") }), h("p", { text: t("m.guide.s") }))), ...topics.map((k) => h("details", { class: "card", id: `gd-${k}`, open: k === first }, h("summary", { text: t(`gd.${k}`) }), t(`gd.${k}.text`).split("\n").map((x) => h("p", { text: x })))),
    h("p", { class: "dim" }, `Kernice ${ME.version} · © 2026 Qhero · GPL-3.0-or-later · `, h("a", { href: "https://github.com/qhero256/kernice", target: "_blank", rel: "noreferrer", text: "GitHub" }), " · ", h("a", { href: "https://github.com/qhero256/kernice/blob/main/LEGAL.md", target: "_blank", rel: "noreferrer", text: t("guide.legal") })),
    h("div", {}, btn(t("guide.new"), async () => { const r = await api("new"); if (!r.new) return toast(t("guide.last")); if (await ask({ title: t("guide.there", { name: r.new }), body: t("guide.get"), yes: t("ui.more") })) api("open", { url: "https://github.com/qhero256/kernice/releases/latest" }); }, "small"), " ", btn(t("ui.report"), report, "small")));
  if (first !== "start") requestAnimationFrame(() => $(`gd-${first}`)?.scrollIntoView());
};

// ------------------------------------------------------------------------------------------------------------------------- donations
const WALLETS = [["Bitcoin (BTC)", "13Umy2A2GhnmQUPDZnHzjof5SxhGTRgyot"], ["Ethereum (ETH)", "0x8222f011dff418454908674a58ecc9e53d447187"], ["Solana (SOL)", "6ingErDkFdGAcr9nJgCXSQSEMdm2nnqqVWdUAGgZ57Va"], ["BNB (BEP20)", "0x8222f011dff418454908674a58ecc9e53d447187"], ["USDT (TRC20)", "TNdAQhbHEwZWthxHDEyefYPLzMJKXkZrvN"], ["USDC (Solana)", "6ingErDkFdGAcr9nJgCXSQSEMdm2nnqqVWdUAGgZ57Va"]];
let TOUCHED = false;
["pointerdown", "keydown"].forEach((k) => addEventListener(k, () => { TOUCHED = true; }, { capture: true, once: true }));
function donate(all) {
  const never = h("input", { type: "checkbox", checked: !!ME.hide_donate });
  const copy = (text) => btn(t("ui.copy"), async (ev) => { const code = ev.currentTarget.parentNode.querySelector("code"); getSelection().selectAllChildren(code); try { await navigator.clipboard.writeText(text); toast(t("ui.copied")); } catch { toast(t("ui.copyhand")); } }, "small");
  const wallet = ([name, code]) => h("div", { class: "wallet" }, h("span", { text: name }), h("code", { text: code }), copy(code));
  const d = h("dialog", { "aria-label": t("don.title"), onclose: () => { d.remove(); ME.hide_donate = never.checked; ME.donate_seen = ME.now; api("keep", { hide_donate: never.checked, donate_seen: Math.floor(Date.now() / 1000) }).catch(() => {}); } },
    h("h2", { text: `❤️ ${t("don.title")}` }), h("p", { text: t("don.text") }), h("h3", { text: t("don.pay") }), h("p", { class: "dim", text: t("don.pay.why") }),
    btn(t("don.go"), async () => { await api("open", { url: "https://www.paypal.com/donate/?hosted_button_id=JKCLBWLEKAQ88" }); d.close(); }, "main"),
    h("details", { open: all }, h("summary", { text: t("don.more") }), h("h3", { text: "Binance Pay" }), h("p", { text: t("don.binance") }), h("img", { src: "binance-pay.jpg", alt: t("don.qr"), width: "300", height: "391" }), wallet(["Binance Pay ID", "352090370"]), wallet(["Nickname", "qhero256"]), h("h3", { text: t("don.crypto") }), h("p", { class: "dim", text: t("don.crypto.why") }), WALLETS.map(wallet)),
    h("div", { class: "bar", style: "justify-content:space-between" }, h("label", { class: "bar" }, never, t("don.never")), h("button", { class: "btn", type: "button", text: t("ui.close"), onclick: () => d.close() })));
  document.body.append(d);
  d.showModal();
  d.scrollTop = 0;
}

// ----------------------------------------------------------------------------------------------------------------------------- start
function where() {
  let to = location.hash.slice(1);
  try { to = decodeURIComponent(to); } catch { /* written by hand */ }
  const [a, b] = to.split("/");
  if (a === "guide") return [a, b];
  for (const x of [b, a]) if (WHERE[x] && tabs(WHERE[x]).includes(x)) return [WHERE[x], x];
  return a in MODULES ? [a, b] : ["home"];
}
function go() {
  const [module, tab] = where(), page = h("div", { class: "page" }), inside = MODULES[module] && WHERE[tab] ? tab : "";
  PAGE++;
  LOOKS.forEach((row, id) => { row.remove(); api("stop", { id }).catch(() => {}); });
  $("nav").replaceChildren(...["home", ...Object.keys(MODULES), "guide"].map((k) => h("a", { href: `#${k}`, "aria-current": k === module ? "page" : null, class: k === "guide" ? "low" : "" }, icon(k), h("span", { text: t(`nav.${k}`) }))));
  $("main").replaceChildren(page);
  document.title = `${inside ? t(`p.${inside}`) : t(`nav.${module}`)} · Kernice`;
  if (inside) {
    const tool = h("div", { class: "page" });
    page.append(h("nav", { class: "tabs", "aria-label": t(`nav.${module}`) }, tabs(module).map((x) => h("a", { href: `#${x}`, "aria-current": x === inside ? "page" : null, text: t(`p.${x}`) }))), tool);
    page.querySelector(".tabs [aria-current]").scrollIntoView({ block: "nearest", inline: "center" });
    PAGES[inside](tool);
  } else if (MODULES[module]) page.append(h("div", { class: "head" }, h("div", {}, h("h1", { text: t(`nav.${module}`) }), h("p", { text: t(`m.${module}.s`) }))), h("div", { class: "tiles" }, tabs(module).map((x) => tile(x, x, t(`p.${x}`), t(`p.${x}.s`)))));
  else PAGES[module](page, tab);
  scrollTo(0, 0);
}
async function speak(lang) {
  const get = async (x) => { try { const r = await fetch(`lang/${x}.json`); return r.ok ? await r.json() : {}; } catch { return {}; } };
  if (!Object.keys(ENGLISH).length) ENGLISH = await get("en");
  WORDS = lang === "en" ? ENGLISH : await get(lang);
  ME.lang = lang;
  INDEX = null;
  NEWS = null;
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  $("lang").replaceChildren(...ME.langs.map((x) => h("option", { value: x, text: NAMES[x], lang: x, selected: x === lang })));
  $("lang").setAttribute("aria-label", t("ui.lang"));
  $("heart").lastElementChild.textContent = t("don.button");
  $("report").textContent = t("ui.report");
  $("find").placeholder = t("find.what");
  $("find").setAttribute("aria-label", t("find.what"));
  $("theme").title = t("ui.theme");
  $("theme").setAttribute("aria-label", t("ui.theme"));
}
async function start() {
  const [first, ...page] = location.hash.slice(1).split("/"), once = first.length > 25 ? first : "";      // the key that opens this window, and the page that was asked for
  try { KEY = sessionStorage.getItem("key") || ""; } catch { /* without storage it only lasts until it is reloaded */ }
  if (once) {
    history.replaceState(null, "", page.length ? `/#${page.join("/")}` : "/");
    const r = await fetch("/api/enter", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ once }) });
    if (r.ok) { KEY = (await r.json()).key; try { sessionStorage.setItem("key", KEY); } catch { /* the same */ } }
  }
  try { ME = await api("hello"); } catch { ME = { lang: "en", langs: [] }; await speak((navigator.language || "en").slice(0, 2) in NAMES ? navigator.language.slice(0, 2) : "en"); $("main").replaceChildren(h("p", { class: "empty", text: t("err.gone") })); return; }
  const paint = () => ME.theme ? document.documentElement.setAttribute("data-theme", ME.theme) : document.documentElement.removeAttribute("data-theme");
  paint();
  await speak(ME.lang);
  $("lang").addEventListener("change", async (e) => { await speak(e.target.value); api("keep", { lang: ME.lang }).catch(oops); go(); });
  $("theme").addEventListener("click", () => { const dark = ME.theme ? ME.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches; ME.theme = dark ? "light" : "dark"; paint(); api("keep", { theme: ME.theme }).catch(oops); });
  $("heart").addEventListener("click", () => donate(true));
  $("report").addEventListener("click", report);
  addEventListener("hashchange", () => { go(); $("main").focus({ preventScroll: true }); });
  finder();
  addEventListener("pagehide", () => { api("bye").catch(() => {}); });
  document.addEventListener("click", (e) => { const a = e.target.closest('a[href^="https:"]'); if (a) { e.preventDefault(); api("open", { url: a.href }).catch(oops); } });
  setInterval(() => api("jobs").catch(() => {}), 50000);
  go();
  api("jobs").then((all) => all.forEach((j) => follow(j.id, { free: j.name === "play" }).catch(oops))).catch(() => {});     // the page was loaded again in the middle of something
  if (ME.uses > 1 && (!ME.hide_donate || ME.now - ME.donate_seen > 30 * 86400)) setTimeout(() => { if (!TOUCHED && !document.querySelector("dialog[open]") && !WORKING) donate(false); }, 1500);
}
addEventListener("DOMContentLoaded", start);
