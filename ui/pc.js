// Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";

// Kernice · My PC: how it is right now, its battery, what to change in it, its clock and whether its SSD is a real one.
const HEAT = { ok: "good", warm: "warn", hot: "bad" }, HEALTH = { ok: "good", warn: "warn", bad: "bad", unknown: "" };
const rate = (bits) => bits === null || bits === undefined ? "—" : bits >= 1e6 ? `${(bits / 1e6).toLocaleString(ME.lang, { maximumFractionDigits: bits < 1e8 ? 1 : 0 })} Mbps` : `${Math.round(bits / 1e3).toLocaleString(ME.lang)} kbps`;
const flow = (bytes) => bytes === null || bytes === undefined ? "—" : `${size(bytes)}/s`;
const degrees = (c) => ME.lang === "en" ? `${Math.round(c)} °C · ${Math.round(c * 1.8 + 32)} °F` : `${Math.round(c)} °C`;
/** A number that has to be seen from afar, with its bar. */
const dial = (name, value, part, cls = "", sub = "") => h("div", { class: `dial ${cls}` }, h("span", { text: name }), h("b", { class: "num", text: value }), part === null || part === undefined ? null : h("div", { class: "meter" }, h("i", { style: `width:${Math.max(2, Math.min(100, part * 100))}%` })), sub && h("span", { class: "dim", text: sub }));
function long(s) {
  const d = Math.floor(s / 86400), o = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return [d && `${d} d`, (d || o) && `${o} h`, !d && `${m} min`].filter(Boolean).join(" ");
}

PAGES.state = (main) => {
  const top = h("div", { class: "dials" }), heat = h("div"), disks = h("div"), net = h("div"), health = h("div"), said = h("div", { class: "alerts" });
  main.append(head("state"), said, top, h("div", { class: "two" }, card(h("h2", { text: t("lv.temps") }), heat), card(h("h2", { text: t("lv.disks") }), disks, health)), card(h("h2", { text: t("lv.net") }), net));
  top.append(spin());
  let names = {};
  live((d) => {
    const { mem } = d, b = d.battery, worry = ["hot", "warm"], rank = (x) => worry.includes(x.state) ? 2 - worry.indexOf(x.state) : 0, hottest = [...d.temps].sort((x, y) => rank(y) - rank(x) || y.c - x.c)[0];
    top.replaceChildren(...[
      d.cpu === null ? null : dial(t("lv.cpu"), pct(d.cpu / 100), d.cpu / 100, d.cpu > 90 ? "warn" : "", d.mhz ? `${(d.mhz / 1000).toLocaleString(ME.lang, { maximumFractionDigits: 1 })} GHz` : ""),
      mem && dial(t("nav.memory"), pct(mem.used / mem.total), mem.used / mem.total, mem.used / mem.total > 0.9 ? "warn" : "", `${size(mem.used)} / ${size(mem.total)}`),
      hottest && dial(t("lv.heat"), degrees(hottest.c), hottest.c / (hottest.max || 100), HEAT[hottest.state], t(`lv.${hottest.part}`)),
      b && b.pct !== null && dial(t("p.battery"), pct(b.pct / 100), b.pct / 100, b.pct < 15 && !b.charging ? "bad" : "", t(b.charging ? "lv.plugged" : "lv.unplugged")),
      dial(t("lv.up"), long(d.uptime), null, "", d.uptime > 14 * 86400 ? t("lv.up.long") : ""),
    ].filter(Boolean));
    said.replaceChildren(...[d.temps.some((x) => x.state === "hot") && h("div", { class: "alert bad" }, h("p", { class: "grow", text: t("lv.hot") })), (d.slowed > 100 || d.slowed && ME.os !== "linux") && h("div", { class: "alert warn" }, h("p", { class: "grow", text: t("lv.slowed") }))].filter(Boolean));
    heat.replaceChildren(d.temps.length ? rows(d.temps.map((x) => line(t(`lv.${x.part}`), ["gpu", "disk"].includes(x.part) ? x.name : "", tag(t(x.state === "hot" ? "lv.hot.short" : `lv.${x.state}`), HEAT[x.state]), h("span", { class: "num", text: degrees(x.c) })))) : h("p", { class: "dim", text: t("lv.nosensor") }),
      d.fans.length ? rows(d.fans.map((x) => line(t("lv.fan"), x.name || "", h("span", { class: "num", text: `${(x.rpm ?? x.n ?? 0).toLocaleString(ME.lang)} rpm` })))) : "");
    disks.replaceChildren(rows(d.disks.map((x) => line(names[x.id] || t("lv.disk"), [`${t("lv.read")} ${flow(x.read)} · ${t("lv.write")} ${flow(x.write)}`, h("div", { class: "meter" }, h("i", { style: `width:${Math.min(100, x.busy || 0)}%` }))], h("span", { class: "num dim", text: t("lv.busy", { n: Math.round(x.busy || 0) }) })))));
    net.replaceChildren(rows(line(t("lv.now"), `↓ ${rate(d.net.down)} · ↑ ${rate(d.net.up)}`, link("speed", t("p.speed"))), d.net.links.map((x) => line(d.net.links.filter((y) => y.kind === x.kind).length > 1 ? `${t(`lv.${x.kind}`)} · ${x.name}` : t(`lv.${x.kind}`), [t(x.up ? "lv.on" : "lv.off"), x.up && x.mbps ? `${x.mbps.toLocaleString(ME.lang)} Mbps` : "", x.signal ? t("lv.signal", { n: x.signal }) : ""].filter(Boolean).join(" · "), x.bad > 100 ? tag(t("lv.badcable"), "warn") : null))));
  }, 2500, "live", (e) => top.replaceChildren(note(e.message, "bad")));
  api("disks").then((all) => {
    names = Object.fromEntries(all.map((x) => [x.id, x.name]));
    health.replaceChildren(h("h3", { text: t("lv.health") }), rows(all.map((x) => line(x.name, [`${size(x.size)} · ${t(x.usb ? "dk.usb" : x.ssd ? "dk.ssd" : "dk.hdd")}`, x.temp ? degrees(x.temp) : ""].filter(Boolean).join(" · "), tag(t(`dk.${x.state}`), HEALTH[x.state])))), h("p", {}, link("disks", t("p.disks"))));
  }).catch(() => {});
};

PAGES.battery = (main) => {
  const place = h("div", { class: "page" });
  const load = () => fill(place, () => api("battery"), (d) => {
    if (!d.there) return d.laptop ? [note(t("bt.gone"), "warn"), card(h("p", { text: t("do.refit") }))] : nothing("bt.none");
    const steps = (d.steps && d.steps.length ? d.steps : [60, 80, 100]), set = async (args, ok) => { await job("battery", args); toast(t(ok)); load(); };
    const pick = choice(steps.map((n) => [n, `${n} %`, t(n >= 100 ? "bt.s100" : n >= 90 ? "bt.s90" : n >= 80 ? "bt.s80" : "bt.s60")]), d.limit || 100, async (n) => { try { await set({ limit: n }, "bt.saved"); } catch (e) { load(); throw e; } }, t("bt.pick"));
    return [h("div", { class: "dials" }, dial(t("bt.now"), pct((d.pct || 0) / 100), (d.pct || 0) / 100, d.pct < 15 && !d.charging ? "bad" : "", t(d.away ? "lv.unplugged" : "lv.plugged")),
      d.health ? dial(t("bt.health"), pct(d.health / 100), d.health / 100, d.health < 60 ? "bad" : d.health < 80 ? "warn" : "good", t(d.health < 60 ? "bt.h.old" : d.health < 80 ? "bt.h.used" : "bt.h.good")) : null,
      d.cycles ? dial(t("bt.cycles"), d.cycles.toLocaleString(ME.lang), null, "", t("bt.cycles.s")) : null, d.temp ? dial(t("lv.heat"), degrees(d.temp), d.temp / 60, d.temp >= 45 ? "bad" : d.temp >= 38 ? "warn" : "good") : null),
      note(t(d.advice, { n: d.habit ?? 0, m: d.limit ?? 0 }), d.advice === "bt.kept" || d.advice === "bt.fine" ? "good" : "warn"),
      d.can === "yes" || d.can === "maybe" ? card(h("h2", { text: t("bt.pick") }), h("p", { class: "dim", text: t(d.can === "yes" ? "bt.pick.why" : "bt.maybe") }), pick, d.limit && d.limit < 100 ? h("p", { class: "bar", style: "margin-top:12px" }, d.once ? tag(t("bt.once.on"), "ice") : btn(t("bt.once"), () => set({ limit: d.limit, once: true }, "bt.once.on"), "small act"), h("span", { class: "dim", text: t("bt.once.why") })) : null)
        : card(h("h2", { text: t("bt.pick") }), h("p", { text: t(`bt.can.${d.can}`, { name: d.app || t("bt.maker") }) }), h("label", { class: "row" }, h("span", { class: "grow" }, h("b", { text: t("bt.tell") }), h("span", { text: t("bt.tell.why") })), sw(!!d.tell, t("bt.tell"), (on) => api("keep", { battery_tell: on })))),
      h("details", { class: "card" }, h("summary", { text: t("bt.tips") }), t("bt.tips.text").split("\n").map((x) => h("p", { text: x })))];
  });
  main.append(head("battery", link("modes", t("p.modes"))), place);
  load();
};

PAGES.upgrade = (main) => {
  const place = h("div", { class: "page" });
  main.append(head("upgrade"), place);
  fill(place, () => api("upgrade"), (d) => {
    const { ram, disk } = d, top = d.todo.filter((x) => x.level > 0), rest = d.todo.filter((x) => !x.level);
    return [card(h("h2", { text: d.pc || t("up.pc") }), h("p", { class: "dim", text: [d.cpu, ...d.gpus].filter(Boolean).join(" · ") })),
      card(h("h2", { text: t("up.first") }), top.length ? h("ol", { class: "steps" }, top.map((x) => h("li", { class: x.level > 2 ? "bad" : "" }, h("b", { text: t(x.key, x.a) }), h("p", { text: t(`${x.key}.why`, x.a) })))) : h("p", { class: "note good", text: t("up.none") }), rest.map((x) => h("p", { class: "dim", text: [t(x.key, x.a), has(`${x.key}.why`) ? t(`${x.key}.why`, x.a) : ""].filter(Boolean).join(". ") }))),
      h("div", { class: "two" },
        card(h("h2", { text: t("nav.memory") }), h("div", { class: "dials" }, dial(t("up.have"), size(ram.have), ram.max ? ram.have / ram.max : null), ram.max ? dial(t("up.max"), size(ram.max), null) : null, ram.slots ? dial(t("up.slots"), `${ram.used} / ${ram.slots}`, ram.used / ram.slots) : null),
          rows(ram.modules.map((m) => line(m.slot || t("up.slot"), m.size ? [size(m.size), m.type, m.form, m.speed ? `${m.speed} MHz` : "", m.maker, m.part].filter(Boolean).join(" · ") : t("up.empty"), m.welded ? tag(t("up.welded")) : m.low ? tag(t("up.low"), "warn") : null)))),
        card(h("h2", { text: t("up.disks") }), rows(disk.list.map((x) => line(x.name, `${size(x.size)} · ${t(x.ssd ? "dk.ssd" : "dk.hdd")}${x.bus ? ` · ${x.bus.toUpperCase()}` : ""}`, tag(t(`dk.${x.state}`), HEALTH[x.state])))), h("p", { class: "dim", text: disk.m2 ? t(disk.m2.free ? "up.m2.free" : "up.m2.full") : t("up.m2.unknown") }))),
      note(t("up.check"))];
  });
};

PAGES.hour = (main) => {
  const place = h("div", { class: "page" }), clock = h("b", { class: "num clock" }), page = PAGE;
  let off = 0;
  const tick = () => { if (page !== PAGE) return; clock.textContent = new Date(Date.now() + off * 1000).toLocaleTimeString(ME.lang); setTimeout(tick, 1000 - (Date.now() + off * 1000) % 1000); };
  const load = () => fill(place, () => api("clock"), (d) => {
    off = d.off || 0;
    const wrong = Math.abs(off) > 30, how = d.net ? t(wrong ? "ck.wrong" : "ck.right", { n: Math.round(Math.abs(off)) }) : t("ck.nonet");
    return [card(h("div", { class: "go" }, h("div", { class: "grow" }, clock, h("p", { class: "dim", text: `${new Date(Date.now() + off * 1000).toLocaleDateString(ME.lang, { dateStyle: "full" })} · ${d.zone || ""}` })), btn(t("ck.fix"), async () => { const r = await job("clock"); toast(t(r.how === "net" ? "ck.done.net" : r.how === "sum" ? "ck.done.guess" : "ck.nonet")); load(); }, `act ${wrong ? "main" : ""}`)), note(how, wrong ? "bad" : d.net ? "good" : "")),
      d.dead.length ? card(h("h2", { text: t("ck.dead") }), h("ul", {}, d.dead.map((k) => h("li", { text: t(k) }))), h("p", { text: t(d.laptop ? "ck.pile.laptop" : "ck.pile") })) : note(t(d.own ? "ck.alive" : "ck.none"), d.own ? "good" : ""),
      d.fixed.length ? card(h("h2", { text: t("ck.log") }), rows([...d.fixed].reverse().map((x) => line(day(x.t, true), t(x.how === "net" ? "ck.done.net" : "ck.done.guess"), h("span", { class: "num dim", text: long(Math.abs(x.by)) }))))) : null,
      d.kept ? note(t("ck.kept"), "good") : card(h("div", { class: "go" }, h("div", { class: "grow" }, h("b", { text: t("ck.keep") }), h("p", { class: "dim", text: t("ck.keep.why") })), link("rules", t("p.rules"))))];
  });
  main.append(head("hour"), place);
  tick();
  load();
};

PAGES.ssd = (main) => {
  const place = h("div", { class: "page" });
  const show = (d, x) => {
    const more = h("div"), cls = { fake: "bad", doubt: "warn", fine: "good", unknown: "", disk: "" }[x.verdict];
    const count = async (full) => {
      if (full && !await ask({ title: t("gn.full"), body: t("gn.full.why"), yes: t("gn.full") })) return;
      const r = await job("genuine_size", { part: x.part, full }, { slow: true });
      if (r.needfull) return more.replaceChildren(note(t("gn.needfull"), "warn"), btn(t("gn.full"), () => count(true), "act"));
      more.replaceChildren(note(t(r.verdict === "fake" ? "gn.small" : r.stopped ? "gn.part" : "gn.whole", { size: r.checked, have: r.holds || 0, best: r.size }), r.verdict === "fake" ? "bad" : "good"));
    };
    return card(h("div", { class: "go" }, tag(t(`gn.v.${x.verdict}`), cls), h("div", { class: "grow" }, h("h2", { text: x.name }), h("p", { text: t(`gn.v.${x.verdict}.why`) }))),
      x.signs.length ? h("ul", { class: "signs" }, x.signs.map((s) => h("li", { class: ["good", "", "warn", "bad"][s.level], text: t(s.k, s.a) }))) : null,
      x.speed ? h("div", { class: "dials" }, dial(t("lv.write"), `${x.speed.write.toLocaleString(ME.lang)} MB/s`), dial(t("lv.read"), `${x.speed.read.toLocaleString(ME.lang)} MB/s`)) : null,
      x.part && x.verdict !== "disk" ? h("div", { class: "bar", style: "margin-top:14px" }, btn(t("gn.count"), () => count(false), "act"), h("span", { class: "dim", text: t("gn.count.why") })) : null, more);
  };
  main.append(head("ssd"), place);
  fill(place, () => api("disks"), (all) => all.length ? all.map((d) => {
    const out = h("div", { class: "page" });
    return [card(h("div", { class: "go" }, h("div", { class: "grow" }, h("h2", { text: d.name }), h("p", { class: "dim", text: `${size(d.size)} · ${t(d.usb ? "dk.usb" : d.ssd ? "dk.ssd" : "dk.hdd")}` })), btn(t("gn.look"), () => scan(out, "genuine_look", { id: d.id }, (x) => show(d, x)), "act"))), out];
  }) : nothing("err.nodisk"));
};
