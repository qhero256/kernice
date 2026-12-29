// Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";

// Kernice · Repair: which part is broken, what failed, the devices, the disks, the drivers and the system like new.
/** The buttons of an advice: go.<page> takes there; do.<x> is something for the hands of the person. */
const steps = (list) => list.filter((a) => a.startsWith("go.")).map((a) => link(GO[a.slice(3)] || a.slice(3), t(a)));
const hints = (list) => { const all = list.filter((a) => a.startsWith("do.")); return all.length ? h("ul", {}, all.map((a) => h("li", { text: t(a) }))) : null; };
const PART = { good: "good", watch: "warn", bad: "bad", unknown: "" };

PAGES.doctor = (main) => {
  const place = h("div", { class: "page" }), tests = h("div");
  const load = () => scan(place, "doctor_look", {}, (d) => {
    const sick = d.rows.filter((r) => r.state === "bad" || r.state === "watch"), fine = d.rows.filter((r) => r.state === "good" || r.state === "unknown");
    return [h("p", { class: `note ${sick.some((r) => r.state === "bad") ? "bad" : sick.length ? "warn" : "good"}`, text: t(sick.length ? "dr.sick" : "dr.allgood", { n: sick.length }) }),
      sick.map((r) => card(h("div", { class: "go" }, h("h2", { class: "grow", text: t(`part.${r.part}`) }), tag(t(`dr.s.${r.state}`), PART[r.state])), h("ul", { class: "signs" }, r.why.map((w) => h("li", { class: { bad: "bad", watch: "warn" }[w.level] || "", text: why(w) }))), hints(r.do), h("div", { class: "bar" }, steps(r.do)))),
      fine.length ? card(rows(fine.map((r) => line(t(`part.${r.part}`), r.why.map(why), tag(t(`dr.s.${r.state}`), PART[r.state]))))) : null];
  });
  const test = (name, action, draw) => { const out = h("div"); return [h("div", { class: "row" }, h("span", { class: "grow" }, h("b", { text: t(`test.${name}`) }), h("span", { text: t(`test.${name}.s`) }), out), btn(t("test.go"), async () => { out.replaceChildren(draw(await job(action, {}, { slow: true }))); }, "act"))]; };
  tests.append(card(h("h2", { text: t("dr.tests") }), h("p", { class: "dim", text: t("dr.tests.s") }), rows(
    test("ram", "doctor_ram", (r) => note(t(r.bad ? "test.ram.bad" : "test.ram.ok", { n: r.bad, size: r.tested }), r.bad ? "bad" : "good")),
    test("cpu", "doctor_cpu", (r) => note(t(r.bad ? "test.cpu.bad" : r.slowed ? "test.cpu.slow" : "test.cpu.ok", { n: Math.round(r.top || 0) }), r.bad ? "bad" : r.slowed ? "warn" : "good")),
    line(t("test.screen"), t("test.screen.s"), link("devices", t("ui.see"))), line(t("test.disk"), t("test.disk.s"), link("disks", t("ui.see"))))));
  main.append(head("doctor", btn(t("repair.look"), load, "")), place, tests);
  load();
};

PAGES.faults = (main) => {
  const place = h("div", { class: "page" });
  const mend = async (ids) => {
    const r = await job("repair", { ids });
    await load();
    place.prepend(...repaired(r.done.length, r.failed, (f) => t(`rp.${f.id}`)), r.restart ? restartNote() : "");
  };
  const what = (e, d) => {
    const steps = e.advice.map((a) => a.startsWith("go.") ? link(GO[a.slice(3)] || a.slice(3), t(a)) : a.startsWith("rp.") ? (d.repairs.some((r) => r.id === a.slice(3)) ? btn(t(a), () => mend([a.slice(3)]), "small act") : null) : null).filter(Boolean);
    return h("details", { class: "card" }, h("summary", {}, t(`ev.${e.kind}`), e.what || e.code ? ` · ${[e.code, e.what, e.name].filter(Boolean).join(" · ")}` : "", " ", tag(e.times > 1 ? t("repair.times", { n: e.times }) : day(e.when), e.weight > 2 ? "bad" : e.weight > 1 ? "warn" : "")),
      h("p", { text: t(`ev.${e.kind}.why`) }), has(`fam.${e.family}`) ? h("p", { text: t(`fam.${e.family}`) }) : null, h("ul", {}, e.advice.filter((a) => a.startsWith("do.")).map((a) => h("li", { text: t(a) }))), h("div", { class: "bar", style: "margin-top:10px" }, steps),
      h("p", { class: "dim", text: `${t("repair.last")}: ${e.dates.slice(0, 5).map((x) => day(x, true)).join(" · ")}` }), e.detail ? h("p", { class: "dim", style: "overflow-wrap:anywhere", text: e.detail }) : null);
  };
  const load = () => scan(place, "scan_repair", {}, (d) => {
    const sick = d.disks.filter((x) => x.bad || x.warn), list = boxes(d.repairs, (r) => ({ name: t(`rp.${r.id}`), sub: t(`rp.${r.id}.why`), on: r.state === "needed", tag: r.state === "needed" ? tag(t("repair.needed"), "warn") : r.state === "ok" ? tag(t("repair.ok"), "good") : null, right: t("repair.min", { n: r.min }) }));
    const dumps = h("div");
    return [sick.map((x) => h("p", { class: `note ${x.bad ? "bad" : "warn"}`, text: `${x.name}: ${t(x.bad ? "rp.bad" : "rp.warn")}${x.sectors ? ` (${t("repair.sectors", { n: x.sectors })})` : ""}` })),
      h("h2", { text: t("rp.events") }), d.events.length ? d.events.map((e) => what(e, d)) : h("p", { class: "note good", text: t("repair.clean") }),
      d.dumps ? h("div", {}, btn(t("repair.dumps"), async () => { const r = await job("dumps"); dumps.replaceChildren(r.dumps.length ? h("div", { class: "rows card" }, r.dumps.map((x) => h("div", { class: "row" }, h("span", { class: "grow" }, h("b", { text: `${x.code} ${x.name}` }), h("span", { text: x.driver ? t("repair.driver", { name: [x.driver, x.about, x.maker].filter(Boolean).join(" · ") }) : t("repair.nodriver") })), h("span", { class: "dim", text: day(x.when) })))) : h("p", { class: "note", text: t("repair.nodumps") })); }, "act"), dumps) : null,
      card(h("div", { class: "go" }, h("div", { class: "grow" }, h("h2", { text: t("rp.list") }), h("p", { class: "dim", text: t("repair.safe") })), btn(t("repair.go"), () => { const ids = list.chosen().map((r) => r.id); return ids.length ? mend(ids) : toast(t("err.nothing"), true); }, "main act")), list)];
  });
  const open = h("div");
  main.append(head("faults", btn(t("repair.look"), load)), open, place);
  missing(open);
  load();
};

/** A program that does not open, or a PC that starts badly: the pieces that are missing. */
function missing(place) {
  const out = h("div");
  const show = (d) => {
    const libs = d.libs || [], boot = d.boot || [];
    if (!libs.length && !boot.length) return note(t("ms.none"), "good");
    const pick = boxes(libs, (x) => ({ name: x.name, sub: [x.for && t("ms.for", { name: x.for }), t(x.id === "directx" ? "ms.stays" : `ms.${x.how}`)].filter(Boolean).join(" · "), on: x.how === "install" })), fix = async (ids) => {
      const r = await job("missing_fix", { ids });
      out.replaceChildren(...repaired(r.done.length, r.failed, (f) => (libs.find((x) => x.id === f.id) || {}).name || t("ms.boot")));
    };
    return [libs.length ? [h("h3", { text: t("ms.t") }), pick, h("div", { class: "bar", style: "margin-top:12px" }, btn(t("ms.go"), () => { const ids = pick.chosen().map((x) => x.id); return ids.length ? fix(ids) : toast(t("err.nothing"), true); }, "main act")), h("p", { class: "dim", text: t("ms.never") })] : null,
      boot.length ? [h("h3", { text: t("ms.boot") }), rows(boot.map((x) => line(why(x), "", x.how === "files" ? null : btn(t("repair.go1"), () => fix([x.id]), "small act"))))] : null];
  };
  place.append(card(h("div", { class: "go" }, h("div", { class: "grow" }, h("h2", { text: t("ms.title") }), h("p", { class: "dim", text: t("ms.title.s") })), btn(t("ms.pick"), async () => { const [path] = await pickPath("app"); if (path) scan(out, "missing_look", { path }, show); }), btn(t("ms.all"), () => scan(out, "missing_look", {}, show), "main")), out));
}

const KINDS = { sound: "devices", mic: "devices", camera: "state", bluetooth: "link", printer: "files", usb: "ssd", screen: "pc", wifi: "link", keys: "tweaks" }, FIT = { ok: "good", none: "", fix: "bad", you: "warn" };
PAGES.devices = (main) => {
  const place = h("div", { class: "page" }), hands = h("div");
  const load = () => scan(place, "dev_look", {}, (d) => card(rows(d.rows.map((r) => {
    const out = h("div"), said = r.why.map((w) => { const s = why(w); return s; });
    const fix = async (more) => {
      const x = await job("dev_fix", { id: r.id, more });
      const left = (x.left || []).map((w) => h("p", { text: why(w) }));
      const did = x.done.filter((d) => !(x.left || []).some((w) => w.k === d.k && w.a.name === d.a.name)).length;      // what is still there has not been fixed
      out.replaceChildren(h("div", { class: "note" }, did ? h("p", { text: t("dv.did", { n: did }) }) : null, left, x.failed.length || did < x.done.length ? h("p", { text: t("dv.nofix") }) : null,
        x.ask ? h("div", { class: "bar" }, h("b", { text: t("dv.ask") }), r.id === "sound" ? btn(`♪ ${t("dv.listen")}`, () => tone(0), "small") : null, btn(t("dv.yes"), () => { out.replaceChildren(note(t("dv.great"), "good")); }, "small"), more ? null : btn(t("dv.no"), () => fix(true), "small act")) : null, more && x.ask ? h("p", { text: t("dv.shop") }) : null));
    };
    const go = r.why.find((w) => w.a && w.a.open);
    return h("div", { class: "row" }, icon(KINDS[r.id]), h("span", { class: "grow" }, h("b", { text: t(`dv.n.${r.id}`) }), said.map((x) => h("span", { text: x })), out), tag(t(`dv.s.${r.state}`), FIT[r.state]),
      go ? btn(t("ui.open"), () => api("open", { url: go.a.open }), "small") : r.state === "fix" ? btn(t("dv.fix"), () => fix(false), "main small act") : r.state === "ok" ? btn(t("dv.still"), () => fix(true), "small act") : null);
  }))));
  main.append(head("devices", btn(t("repair.look"), load)), place, trials(), hands);
  load();
  fill(hands, () => api("hands"), (d) => {
    const key = h("p", { class: "note", hidden: true });
    return card(h("h2", { text: t("hd.title") }), h("p", { class: "dim", text: t("hd.s") }), rows(Object.entries(d.state).filter(([, x]) => x.can).map(([k, x]) => {
      const put = async (on) => { const r = await job("hands", { what: k, on }, { quiet: true }); key.hidden = !r.key; if (r.key) key.textContent = bidi(t(r.key, { name: x.name || "" })); return r; };
      return line(t(`hd.${k}`), x.lasts === false ? t("hd.session") : "", x.can === "switch" ? sw(!!x.on, t(`hd.${k}`), put) : btn(t("ui.open"), () => put(true), "small"));
    })), key, h("details", {}, h("summary", { text: t("hd.help") }), h("ul", {}, d.help.map((k) => h("li", { text: t(k) })))));
  });
};

/** A note for the left ear, for the right one or for both. */
function tone(side) {
  const a = new AudioContext(), o = a.createOscillator(), g = a.createGain(), p = a.createStereoPanner(), now = a.currentTime;
  p.pan.value = side;
  o.type = "triangle";
  [523, 659, 784].forEach((f, n) => o.frequency.setValueAtTime(f, now + n * 0.25));
  g.gain.setValueAtTime(0.0001, now);
  g.gain.exponentialRampToValueAtTime(0.25, now + 0.04);
  g.gain.setValueAtTime(0.25, now + 0.8);
  g.gain.exponentialRampToValueAtTime(0.0001, now + 1.1);
  o.connect(g).connect(p).connect(a.destination);
  o.start(now);
  o.stop(now + 1.15);
  o.onended = () => a.close();
}
/** The tests that need eyes, ears and fingers. Nothing of this is recorded or sent. */
function trials() {
  const out = h("div");
  let off = () => {};
  const show = (...x) => { off(); off = () => {}; out.replaceChildren(...x); };
  const hear = async (video) => {
    let s;
    try { s = await navigator.mediaDevices.getUserMedia(video ? { video: true } : { audio: true }); } catch { return show(note(t(video ? "tr.nocam" : "tr.nomic"), "warn")); }
    if (video) {
      const v = h("video", { autoplay: true, muted: true, playsinline: true, class: "seen" });
      v.srcObject = s;
      show(h("p", { text: t("tr.see") }), v);
      off = () => s.getTracks().forEach((x) => x.stop());
    } else {
      const a = new AudioContext(), n = a.createAnalyser(), bar = h("i"), data = new Uint8Array(512), page = PAGE;
      let on = true, best = 0;
      a.createMediaStreamSource(s).connect(n);
      const verdict = h("p", { text: t("tr.talk") });
      show(verdict, h("div", { class: "meter tall ice" }, bar));
      off = () => { on = false; s.getTracks().forEach((x) => x.stop()); a.close(); };
      const look = () => {
        if (page !== PAGE) off();
        if (!on) return;
        n.getByteTimeDomainData(data);
        const top = Math.max(...data.map((x) => Math.abs(x - 128))) / 128;
        bar.style.width = `${Math.min(100, top * 160)}%`;
        if (top > 0.15 && ++best === 12) verdict.textContent = t("tr.heard");
        requestAnimationFrame(look);
      };
      look();
    }
    setTimeout(() => off(), 60000);
    addEventListener("hashchange", () => off(), { once: true });
  };
  const keys = () => {
    const seen = new Map(), list = h("div", { class: "keys" }), count = h("p", { text: t("tr.press") });
    const hit = (code, name) => { const e = seen.get(code) || h("kbd", { text: name }); e.dataset.n = +(e.dataset.n || 0) + 1; e.title = e.dataset.n; if (!seen.has(code)) { seen.set(code, e); list.append(e); } count.textContent = t("tr.keys", { n: seen.size }); };
    const down = (e) => { if (e.key === "Escape" && seen.has("Escape")) return show(); e.preventDefault(); if (!e.repeat) hit(e.code || e.key, e.key.length === 1 ? e.key.toUpperCase() : e.code || e.key); }, press = (e) => hit(`m${e.button}`, t(`tr.m${Math.min(2, e.button)}`));
    document.activeElement && document.activeElement.blur();
    show(count, list, h("p", { class: "dim", text: t("tr.keys.end") }));
    addEventListener("keydown", down, true);
    addEventListener("mousedown", press, true);
    off = () => { removeEventListener("keydown", down, true); removeEventListener("mousedown", press, true); };
    addEventListener("hashchange", () => off(), { once: true });
  };
  const one = (name, ...b) => line(t(`tr.${name}`), t(`tr.${name}.s`), h("div", { class: "bar" }, b));
  return card(h("h2", { text: t("tr.t") }), h("p", { class: "dim", text: t("tr.s") }), rows(
    one("pixels", btn(t("tr.look"), () => pixels(), "small main"), btn(t("tr.wake"), wake, "small")),
    one("sound", btn(t("tr.left"), () => tone(-1), "small"), btn(t("tr.right"), () => tone(1), "small")),
    one("mic", btn(t("test.go"), () => hear(false), "small")), one("camera", btn(t("test.go"), () => hear(true), "small")), one("keyboard", btn(t("test.go"), keys, "small"))), out);
}
/** The whole screen in one colour after another: a bad point is seen at once. */
async function pixels() {
  const colours = ["#000", "#fff", "#f00", "#0f0", "#00f", "#808080"];
  let n = 0;
  const say = h("p", { text: t("px.how") }), e = h("div", { class: "whole", tabindex: "0", role: "dialog", "aria-label": t("tr.pixels") }, say);
  const end = async () => {
    removeEventListener("keydown", key, true);
    e.remove();
    if (document.fullscreenElement) await document.exitFullscreen().catch(() => {});
    const kind = choice(["none", "colour", "black", "line"].map((k) => [k, t(`px.${k}`)]), "", (v) => { said.replaceChildren(note(t(`px.${v}.do`), v === "none" ? "good" : "")); }, t("px.what")), said = h("div");
    if (await ask({ title: t("px.what"), body: [kind, said], yes: t("ui.ok"), no: t("ui.close") }) && kind.value === "colour") wake();
  };
  const next = () => { if (++n > colours.length) return end(); say.hidden = true; e.style.background = colours[n - 1]; };
  const key = (ev) => { ev.preventDefault(); ev.stopPropagation(); if (ev.key === "Escape") end(); else next(); };
  e.addEventListener("click", next);
  addEventListener("keydown", key, true);
  document.body.append(e);
  await e.requestFullscreen().catch(() => {});
  e.focus();
}
/** A stuck point usually wakes up when it is made to change very fast. The square is small on purpose: a big one could harm people with epilepsy. */
async function wake() {
  if (!await ask({ title: t("px.wake"), body: [t("px.wake.how"), h("p", { class: "note warn", text: t("px.wake.care") })], yes: t("test.go") })) return;
  const c = h("canvas", { width: 32, height: 32 }), say = h("p", { text: t("px.drag") }), e = h("div", { class: "whole wake", tabindex: "0", role: "dialog", "aria-label": t("px.wake") }, say, c), g = c.getContext("2d"), began = Date.now();
  let on = true;
  const move = (x, y) => { c.style.left = `${x - 48}px`; c.style.top = `${y - 48}px`; };
  const end = () => { if (!on) return; on = false; removeEventListener("keydown", key, true); e.remove(); if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); toast(t("px.wake.end")); };
  const key = (ev) => { if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); end(); } };
  e.addEventListener("pointerdown", (ev) => { move(ev.clientX, ev.clientY); say.hidden = true; });
  e.addEventListener("pointermove", (ev) => { if (ev.buttons) move(ev.clientX, ev.clientY); });
  addEventListener("keydown", key, true);
  document.body.append(e);
  await e.requestFullscreen().catch(() => {});
  e.focus();
  move(innerWidth / 2, innerHeight / 2);
  const draw = () => {
    if (!on) return;
    if (Date.now() - began > 20 * 60000) return end();
    const d = g.createImageData(32, 32);
    for (let i = 0; i < d.data.length; i += 4) { const x = Math.floor(Math.random() * 8); d.data.set([x & 1 ? 255 : 0, x & 2 ? 255 : 0, x & 4 ? 255 : 0, 255], i); }
    g.putImageData(d, 0, 0);
    requestAnimationFrame(draw);
  };
  draw();
}

const SPOT = ["", "ok", "slow", "bad"];
/** The surface of a disk, square by square. */
const map = (cells) => h("div", { class: "map", role: "img", "aria-label": t("dk.map") }, cells.map((c) => h("i", { class: SPOT[c] || "" })));
PAGES.disks = (main) => {
  const place = h("div", { class: "page" }), before = h("div");
  const safe = async (d) => d.state !== "bad" || await ask({ title: t("dk.first"), body: [t("dk.first.why", { name: d.name })], yes: t("dk.first.ok"), cls: "danger" });
  const show = (d) => {
    const out = h("div"), cls = HEALTH[d.state];
    const look = async (whole) => {
      if (whole && !await safe(d)) return;
      let m = map(Array(240).fill(0));
      out.replaceChildren(m);
      const r = await job("disk_scan", { id: d.id, whole, copied: whole }, { slow: true, on: (e) => { if (e.map) { const n = map(e.map); m.replaceWith(n); m = n; } } });
      m.replaceWith(map(r.map));
      out.append(h("p", { class: "legend" }, ["ok", "slow", "bad"].map((k) => h("span", {}, h("i", { class: k }), t(`dk.m.${k}`)))), note(t(r.bad ? "dk.r.bad" : r.slow > 20 ? "dk.r.slow" : "dk.r.ok", { n: r.bad, m: r.slow }), r.bad ? "bad" : r.slow > 20 ? "warn" : "good"),
        r.files && r.files.length ? h("details", { open: true }, h("summary", { text: t("dk.files", { n: r.files.length }) }), h("ul", {}, r.files.map((f) => h("li", { style: "overflow-wrap:anywhere", text: f })))) : "", h("p", { class: "dim", text: t(r.whole ? "dk.whole" : "dk.some", { n: r.mbs }) }));
    };
    const part = (p) => {
      const said = h("div"), name = partName(p);
      const check = async () => { const r = await job("disk_check", { part: p.id }); said.replaceChildren(note(t(r.clean ? "dk.clean" : "dk.dirty"), r.clean ? "good" : "warn")); };
      const mend = async () => {
        if (!await safe(d) || !await ask({ title: t("dk.mend"), body: [t(p.how === "boot" ? "dk.mend.boot" : "dk.mend.live", { name }), t("dk.mend.safe")], yes: t("dk.mend") })) return;
        const r = await job("disk_repair", { part: p.id, deep: true, copied: true });
        said.replaceChildren(note(t(r.boot ? "dk.boot" : r.fixed ? "dk.fixed" : "dk.clean"), "good"));
        if (r.boot) load();
      };
      const tidy = async () => { const r = await job("disk_tidy", { part: p.id }, { slow: true }); said.replaceChildren(note(t(r.ssd ? "dk.trimmed" : r.fine ? "dk.tidy.fine" : "dk.tidied", { size: r.size || 0 }), "good")); };
      const fast = async () => {
        const r = await job("disk_speed", { part: p.id });
        said.replaceChildren(h("div", { class: "dials" }, dial(t("lv.read"), `${r.read.toLocaleString(ME.lang)} MB/s`), dial(t("lv.write"), `${r.write.toLocaleString(ME.lang)} MB/s`), dial(t("dk.jumps"), r.iops.toLocaleString(ME.lang), null, "", t("dk.jumps.s"))), note(t(r.verdict === "slow" ? r.usb ? "dk.v.usb" : "dk.v.slow" : "dk.v.fine"), r.verdict === "slow" ? "warn" : "good"));
      };
      return h("details", { class: "part" }, h("summary", {}, `${name} · ${p.fs || "?"} · ${size(p.size)}`, p.free === null || p.free === undefined ? "" : ` · ${t("mem.free")}: ${size(p.free)}`, p.waits ? [" ", tag(t("dk.waits"), "ice")] : ""), h("div", { class: "bar" }, btn(t("dk.check"), check, "small act"), p.how === "windows" ? null : p.how ? btn(t("dk.mend"), mend, "small act") : null, btn(t(d.ssd ? "dk.trim" : "dk.tidy"), tidy, "small act"), p.at ? btn(t("dk.fast"), fast, "small act") : null), p.how === "windows" ? h("p", { class: "dim", text: t("dk.windows") }) : null, said);
    };
    return card(h("div", { class: "go" }, h("div", { class: "grow" }, h("h2", { text: d.name }), h("p", { class: "dim", text: [size(d.size), t(d.usb ? "dk.usb" : d.ssd ? "dk.ssd" : "dk.hdd"), d.system && t("dk.system"), d.hours && t("dk.hours", { n: d.hours }), d.temp && degrees(d.temp)].filter(Boolean).join(" · ") })), tag(t(`dk.${d.state}`), cls)),
      d.why.length ? h("ul", { class: "signs" }, d.why.map((w) => h("li", { class: { 3: "bad", 2: "warn" }[w.level] || "", text: why(w) }))) : null,
      d.state === "bad" ? note(t("dk.copy"), "bad") : null, h("div", { class: "bar", style: "margin:12px 0" }, btn(t("dk.scan"), () => look(false), "act"), btn(t("dk.scan.whole"), () => look(true), "act"), h("span", { class: "dim", text: t("dk.scan.why") })), out, d.parts.map(part));
  };
  const load = () => fill(place, () => api("disks"), (all) => all.length ? all.map(show) : nothing("err.nodisk"));
  main.append(head("disks", btn(t("repair.look"), load)), before, place);
  load();
  sunrise(before);
};

/** What is done before the system starts, with nothing open: what it offers, what waits and what it did last time. */
function sunrise(place) {
  const load = () => fill(place, () => api("waiting"), (d) => {
    const { offers, waits, report } = d, name = (w) => t(`of.n.${w.name}`) + (w.part ? ` · ${w.part}` : "");
    if (!d.can && !report) return null;
    const pick = boxes(offers.filter((o) => o.name !== "virus" && o.name !== "disk"), (o) => ({ name: name(o), sub: t(`of.${o.name}.s`), on: !!o.now, right: t("repair.min", { n: o.min }) }), ME.os === "windows"), virus = offers.find((o) => o.name === "virus");
    const want = async () => { const names = pick.chosen().map((o) => o.name); if (!names.length) return toast(t("err.nothing"), true); await job("offline_want", { names }); load(); };
    return card(h("h2", { text: t("of.t") }), h("p", { class: "dim", text: t("of.s") }),
      report ? h("div", { class: `note ${report.jobs.every((j) => j.ok) ? "good" : "warn"}` }, h("p", {}, h("b", { text: t("of.report", { name: day(report.t, true) }) })), report.jobs.map((j) => h("p", { text: `${name(j)}: ${j.bad ? t("of.found", { n: j.bad }) : t({ done: "of.did", ill: "of.ill" }[j.how] || (j.ok ? "of.ok" : "of.no"))}` })),
        report.jobs.some((j) => j.how === "done") ? btn(t("of.how"), async () => { await job("offline_how"); load(); }, "small act") : btn(t("ui.ok"), async () => { await job("offline_seen", {}, { quiet: true }); load(); }, "small")) : null,
      waits.length ? h("div", { class: "note" }, h("p", {}, h("b", { text: t("of.waits") })), waits.map((w) => h("p", { text: name(w) })), h("div", { class: "bar" }, h("span", { text: t("of.when") }), btn(t("of.cancel"), async () => { await job("offline_cancel"); if (waits.some((w) => w.name === "check")) await job("disk_cancel"); load(); }, "small act"))) : null,
      pick.childElementCount ? h("details", { open: offers.some((o) => o.now) }, h("summary", { text: t("of.pick") }), pick, h("div", { class: "bar", style: "margin-top:12px" }, btn(t("of.want"), want, "act"), virus ? btn(t("of.virus"), async () => { if (await ask({ title: t("of.virus"), body: t("of.virus.s"), yes: t("of.virus.go") })) await job("offline_virus"); }, "act") : null)) : null);
  });
  load();
}

PAGES.drivers = (main) => {
  const place = h("div", { class: "page" });
  const load = () => scan(place, "scan_drivers", {}, (d) => {
    const got = d.devices.filter((x) => x.found), other = d.devices.filter((x) => !x.found && x.state !== "ok"), fine = d.devices.filter((x) => x.state === "ok"), cls = { missing: "bad", wrong: "bad", update: "ice", off: "", ok: "good" };
    const now = (x) => x.driver && (x.driver.version || x.driver.date) ? t("drivers.now", { name: [x.driver.version, x.driver.date && day(x.driver.date)].filter(Boolean).join(" · ") }) : t("drivers.without");
    const found = (x) => t("drivers.found", { name: [x.found.name, x.found.version, x.found.date && day(x.found.date), x.found.maker].filter(Boolean).join(" · ") }) + (x.found.old ? ` ${t("drivers.old")}` : "");
    const list = boxes(got, (x) => ({ name: x.name, sub: `${now(x)} → ${found(x)}`, on: true, tag: tag(t(`dr.${x.state}`), cls[x.state]), right: x.found.size ? size(x.found.size) : "" }));
    const put = async () => {
      const items = list.chosen().map((x) => ({ id: x.found.id, from: x.found.from, name: x.found.name }));
      if (!items.length) return toast(t("err.nothing"), true);
      const r = await job("drivers", { items });
      await load();
      place.prepend(h("p", { class: "note good", text: t("drivers.done", { n: r.done.length }) }), failures(r.failed, (f) => (items.find((i) => i.id === f.id) || {}).name || "") || "", r.restart ? restartNote() : "");
    };
    return [got.length ? card(h("div", { class: "go" }, btn(t("drivers.put"), put, "main act"), h("p", { class: "dim", text: t("drivers.safe") })), list) : h("p", { class: "note good", text: t(other.length ? "drivers.nomore" : "dr.fine", { n: d.devices.length }) }),
      other.length ? card(h("h2", { text: t("drivers.other") }), h("div", { class: "rows" }, other.map((x) => h("div", { class: "row" }, h("span", { class: "grow" }, h("b", { text: x.name }), h("span", { text: t(`dr.${x.state}.why`) })), tag(t(`dr.${x.state}`), cls[x.state]), x.link ? btn(t("ui.more"), () => api("open", { url: x.link }), "small") : null)))) : null,
      !d.exact ? h("p", { class: "note", text: t("drivers.linux") }) : null,
      fine.length ? h("details", { class: "card" }, h("summary", { text: t("drivers.fine", { n: fine.length }) }), h("div", { class: "rows" }, fine.map((x) => h("div", { class: "row" }, h("span", { class: "grow" }, h("b", { text: x.name }), h("span", { text: now(x) })))))) : null];
  });
  main.append(head("drivers", btn(t("drivers.look"), load, "main")), place);
  place.append(h("p", { class: "empty card", text: t("drivers.first") }));
};

PAGES.renew = (main) => {
  const place = h("div", { class: "page" });
  main.append(head("renew"), place);
  scan(place, "renew_look", {}, (d) => {
    const said = h("div"), copied = h("input", { type: "checkbox" });
    const run = async (s, args = {}) => {
      if ((s.id === "again" || s.id === "reset") && !copied.checked) { said.replaceChildren(note(t("err.copyfirst"), "warn")); return copied.focus(); }
      const r = await job("renew", { id: s.id, copied: copied.checked, ...args });
      const left = r.left || [];
      said.replaceChildren(...(left.length && !r.pieces ? [] : [note(r.opened ? t(`rn.o.${r.opened}`) : t(!r.pieces ? "rn.none" : r.pieces < 0 ? "rn.some" : "rn.fixed", { n: r.pieces }), "good")]),
        ...(left.length ? [note(t("rn.left", { names: left.slice(0, 20).join(", ") }), "warn")] : []));
      said.scrollIntoView({ block: "center" });
    };
    const act = (s) => s.id === "again" && ME.os === "windows" ? [btn(t("rn.again.pick"), async () => { const [path] = await pickPath("iso"); if (path) await run(s, { path }); }, "small act"), btn(t("rn.go"), () => run(s), "act")]
      : ["kernel", "safe", "recovery"].includes(s.id) ? [] : [btn(t(s.id === "newcopy" ? "rn.site" : "rn.go"), () => run(s), `act ${s.id === d.first ? "main" : ""}`)];
    return [note(t("rn.pc", { name: [d.pc.called, d.pc.arch].filter(Boolean).join(" · ") })), d.locked ? note(t("rn.locked"), "warn") : null, said,
      card(h("h2", { text: t("rn.t") }), h("p", { class: "dim", text: t("rn.s") }), h("ol", { class: "steps" }, d.steps.map((s) => h("li", { class: s.can ? "" : "off" }, h("div", { class: "go" }, h("div", { class: "grow" }, h("b", { text: t(`rn.${s.id}`) }), " ", s.id === d.first ? tag(t("rn.first"), "ice") : null, h("p", { text: t(`rn.${s.id}.s`, s.a) }), h("p", { class: s.keeps === "none" ? "warnt" : "dim", text: t(`rn.keeps.${s.keeps}`) }), s.can ? null : h("p", { class: "dim", text: s.a && s.a.need ? t("err.space", { need: s.a.need, free: s.a.have }) : t("rn.cannot") })), s.can ? act(s) : null))))),
      h("label", { class: "row card" }, copied, h("span", { class: "grow" }, h("b", { text: t("rn.copied") }), h("span", { text: t("rn.copied.s") })))];
  });
};
