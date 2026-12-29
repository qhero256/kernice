// Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";

// Kernice · Internet and safety: the connection, its speed, who is in the network, which programs go out, the protection and the safe zone.
const thousandth = (n) => `${Math.round(n).toLocaleString(ME.lang)} ms`;

PAGES.link = (main) => {
  const top = h("div"), out = h("div", { class: "page" });
  const check = () => scan(out, "net_check", {}, (d) => {
    const bad = d.fail;
    return [note(t(bad ? `${bad}.bad` : "nt.allgood"), bad ? "bad" : "good"), card(rows(d.steps.map((s) => {
      const a = { ...s.a };
      for (const k of ["ms", "jitter"]) if (typeof a[k] === "number") a[k] = Math.round(a[k]);
      return line(t(s.k), t(`${s.k}.${s.ok ? "ok" : "bad"}`, a), tag(t(s.ok ? "nt.ok" : "nt.fails"), s.ok ? "good" : "bad"));
    }))), bad ? h("div", { class: "bar" }, bad === "nt.link" ? link("devices", t("nt.see.wifi")) : btn(t("nt.better"), better, "main act"), btn(t("nt.again"), check, "small act")) : null];
  });
  const better = async () => {
    if (!await ask({ title: t("nt.better"), body: [t("nt.better.how"), t("nt.better.cut")], yes: t("nt.better.go") })) return;
    const r = await job("net_better"), helped = r.did.filter((x) => x.on);
    out.replaceChildren(card(h("h2", { text: t(helped.length ? "nt.did" : "nt.best") }), r.did.length ? rows(r.did.map((x) => line(t(x.key), x.on ? [x.who, x.old && x.new && t("nt.from", { name: thousandth(x.old), now: thousandth(x.new) })].filter(Boolean).join(" · ") : t("nt.undone"), tag(t(x.on ? "nt.kept" : "nt.same"), x.on ? "good" : "")))) : h("p", { class: "dim", text: t("nt.best.s") })));
    show();
  };
  const show = () => fill(top, () => api("net"), (d) => {
    const { here, history } = d, last = history[history.length - 1];
    if (!here || !here.dev) return note(t("nt.link.bad"), "bad");
    return [h("div", { class: "dials" }, dial(t("nt.kind"), t(here.virtual ? "nt.vpn" : here.wifi ? "lv.wifi" : "lv.cable"), d.signal === null ? null : d.signal / 100, d.signal === null ? "" : d.signal < 40 ? "bad" : d.signal < 60 ? "warn" : "good", d.signal === null ? "" : t("nt.signal.n", { n: d.signal })),
      dial(t("sp.down"), last ? rate(last.down) : "—", null, "", last ? day(last.t) : t("nt.never")), dial(t("nt.names"), d.dns || t("nt.dns.own"), null, "", t("nt.names.s"))),
      d.proxy && !d.proxy.alive ? note(t("nt.proxy.bad", { at: d.proxy.at }), "bad") : null,
      card(h("div", { class: "go" }, btn(t("nt.check"), check, "main big"), btn(t("nt.better"), better, "big act"), h("p", { class: "dim", text: t("nt.promise") })),
        d.changed.length ? h("div", { class: "bar", style: "margin-top:12px" }, h("span", { class: "dim grow", text: t("nt.changed", { name: d.changed.map((k) => t(k)).join(", ") }) }), btn(t("nt.back"), async () => { const r = await job("net_back"); toast(t(r.failed.length ? "err.some" : "nt.backed"), !!r.failed.length); show(); }, "small act")) : null),
      here.wifi ? h("details", { class: "card" }, h("summary", { text: t("nt.tips") }), h("ul", {}, t("nt.tips.text").split("\n").map((x) => h("li", { text: x })))) : null].flat();
  });
  main.append(head("link", link("speed", t("p.speed"))), top, out);
  show();
};

PAGES.speed = (main) => {
  const face = h("div", { class: "dials" }), out = h("div", { class: "page" }), past = h("div");
  const draw = (r) => {
    face.replaceChildren(dial(t("sp.down"), rate(r.down), null), dial(t("sp.up"), rate(r.up), null), dial(t("sp.ms"), r.ms === null || r.ms === undefined ? "—" : thousandth(r.ms), null, r.ms > 100 ? "warn" : "", t("sp.ms.s")),
      dial(t("sp.busy"), r.busy === null || r.busy === undefined ? "—" : thousandth(r.busy), null, r.busy > r.ms * 4 + 60 ? "warn" : "", t("sp.busy.s")));
  };
  const go = async () => {
    let part = "sp.down";
    const r = await job("net_speed", {}, { free: true, on: (e) => { if (e.k === "nt.up") part = "sp.up"; if (e.rate) face.replaceChildren(dial(t(part), rate(e.rate), null)); } });
    draw(r);
    out.replaceChildren(card(h("h2", { text: t("sp.for") }), rows(Object.entries(r.good).map(([k, ok]) => line(t(k === "busy" ? "sp.busy.ok" : `sp.${k}`), "", tag(t(ok ? "sp.yes" : "sp.no"), ok ? "good" : "warn"))))), r.busy > r.ms * 4 + 60 ? note(t("sp.swollen"), "warn") : "", r.lost > 2 ? note(t("sp.lost", { n: Math.round(r.lost) }), "warn") : "", r.wifi ? note(t("sp.wifi")) : "");
    before();
  };
  const before = () => api("net").then((d) => {
    const all = d.history.slice(-10).reverse();
    if (all[0] && !face.childElementCount) draw(all[0]);
    past.replaceChildren(all.length ? card(h("h2", { text: t("sp.past") }), rows(all.map((x) => line(day(x.t, true), t(x.wifi ? "lv.wifi" : "lv.cable"), h("span", { class: "num", text: `↓ ${rate(x.down)} · ↑ ${rate(x.up)} · ${thousandth(x.ms || 0)}` }))))) : "");
  }).catch(() => {});
  main.append(head("speed"), h("div", { class: "go" }, btn(t("sp.go"), go, "main big act"), h("p", { class: "dim", text: t("sp.uses") })), face, out, past);
  before();
};

const FACES = { phone: "devices", tablet: "devices", computer: "pc", tv: "pc", printer: "files", console: "games", camera: "hidden", router: "net", storage: "disks" };
PAGES.lan = (main) => {
  const place = h("div", { class: "page" });
  const show = (d) => {
    const strange = d.rows.filter((r) => r.new && !r.me && !r.gate), named = (r) => r.said || r.name || r.maker || t(`ln.is.${r.what || "home"}`);
    const one = (r, away) => {
      const about = [r.what && t(`ln.is.${r.what}`) + (r.maybe ? "?" : ""), r.maker, r.model, r.ip, r.hidden && t("ln.hidden"), away && r.last && t("ln.last", { name: day(r.last, true) })].filter(Boolean).join(" · ");
      const baptize = async () => {
        const i = h("input", { type: "text", class: "field", style: "width:100%", value: r.said || "", maxlength: "60", "aria-label": t("ln.name"), placeholder: t("ln.example") });
        if (await ask({ title: t("ln.name"), body: [`${named(r)} · ${r.ip || r.mac}`, i], yes: t("ui.ok") })) { await job("lan_name", { net: d.net, mac: r.mac, name: i.value }, { quiet: true }); r.said = i.value.trim(); r.new = false; place.replaceChildren(...[show(d)].flat(2).filter(Boolean)); }
      };
      return h("div", { class: "row" }, icon(FACES[r.what] || "net"), h("span", { class: "grow" }, h("b", { text: named(r) }), h("span", { text: about })), r.me ? tag(t("ln.me"), "ice") : r.gate ? tag(t("ln.gate"), "ice") : r.new ? tag(t("ln.new"), "warn") : null, r.me ? null : btn(t(r.new ? "ln.known" : "ln.rename"), baptize, "small"));
    };
    return [d.public ? note(t("ln.public"), "warn") : strange.length ? note(t("ln.strange", { n: strange.length }), "warn") : note(t("ln.fine", { n: d.rows.length }), "good"),
      card(h("h2", { text: t("ln.now", { n: d.rows.length }) }), rows(d.rows.map((r) => one(r, false)))),
      d.away.length ? h("details", { class: "card" }, h("summary", { text: t("ln.away", { n: d.away.length }) }), rows(d.away.map((r) => one(r, true)))) : null,
      card(h("div", { class: "row" }, h("span", { class: "grow" }, h("b", { text: t("ln.watch") }), h("span", { text: t("ln.watch.s") })), sw(!!d.watch, t("ln.watch"), async (on) => { await job("lan_watch", { net: on ? d.net : "" }, { quiet: true }); }))),
      h("details", { class: "card", open: strange.length > 0 }, h("summary", { text: t("ln.out") }), h("ol", {}, t("ln.out.text", { name: d.gate || "192.168.1.1" }).split("\n").map((x) => h("li", { text: x }))))];
  };
  const load = () => scan(place, "lan_look", {}, show, { slow: true });
  main.append(head("lan"), h("div", { class: "go" }, btn(t("ln.look"), load, "main big"), h("p", { class: "dim", text: t("ln.only") })), place);
};

PAGES.wall = (main) => {
  const place = h("div", { class: "page" });
  const load = () => fill(place, () => api("wall"), (d) => {
    if (!d.can) return note(t(d.why || "wl.off"), "warn");
    const list = h("div", { class: "rows" }), find = h("input", { type: "search", class: "field grow", placeholder: t("remove.find"), "aria-label": t("remove.find") }), shut = (x) => !x.on;
    const draw = () => {
      const want = plain(find.value), some = d.rows.filter((x) => !want || plain(x.name).includes(want)).sort((a, b) => shut(b) - shut(a) || a.name.localeCompare(b.name));
      list.replaceChildren(...some.slice(0, 200).map((x) => line(x.name, t(x.on ? "wl.free" : "wl.shut"), sw(x.on, x.name, async (on) => {
        const r = await job("wall", { id: x.id, name: x.name, on }, { quiet: true });
        x.on = r.on ?? on;
        toast(t(x.on ? "wl.opened" : "wl.closed", { name: x.name }));
        draw();
      }))), some.length ? "" : h("p", { class: "empty", text: t("remove.none") }));
    };
    find.addEventListener("input", draw);
    draw();
    return [d.why ? note(t(d.why)) : null, card(h("div", { class: "bar" }, find, h("span", { class: "dim", text: t("wl.count", { n: d.rows.filter(shut).length }) })), list)];
  });
  main.append(head("wall"), place);
  load();
};

const LEVELS = { good: "good", warn: "warn", bad: "bad", info: "" };
PAGES.guard = (main) => {
  const place = h("div", { class: "page" }), out = h("div");
  const look = () => scan(place, "guard_look", {}, (d) => {
    const fix = async (ids) => {
      const r = await job("guard_fix", { ids });
      await look();
      place.prepend(...repaired((r.done || ids).length, r.failed, (f) => t(`sh.${f.id}`, (d.rows.find((r) => r.id === f.id) || {}).a)));
    };
    const todo = d.rows.filter((r) => r.level !== "good"), fine = d.rows.filter((r) => r.level === "good"), sure = todo.filter((r) => r.fix && r.level !== "info").map((r) => r.id).filter((x) => x !== "decoy");
    const act = (r) => r.id === "decoy" || r.id === "decoys" ? btn(t(r.id === "decoy" ? "sh.decoy.ok" : "sh.put"), async () => { if (r.id === "decoy") await job("guard_decoys", { on: false }); await job("guard_decoys", { on: true }); look(); }, "small act") : r.fix ? btn(t(r.id === "noengine" ? "sh.install" : "sh.fix"), () => fix([r.id]), "small act") : null;
    return [note(t(`sh.level.${d.level}`), LEVELS[d.level]), todo.length ? card(sure.length > 1 ? h("div", { class: "go" }, btn(t("sh.fixall", { n: sure.length }), () => fix(sure), "main act"), h("p", { class: "dim", text: t("sh.fixall.s") })) : null, rows(todo.map((r) => line(t(`sh.${r.id}`, r.a), t(`sh.${r.id}.why`, r.a), tag(t(`sh.t.${r.level}`), LEVELS[r.level]), act(r))))) : null,
      d.odd.length ? card(h("h2", { text: t("sh.odd") }), h("p", { class: "dim", text: t("sh.odd.s") }), rows(d.odd.map((x) => line(x.name, [t("sh.odd.why", { name: x.why.map((y) => t(`sh.y.${y}`)).join(" · ") }), h("span", { class: "dim", style: "overflow-wrap:anywhere", text: x.exe || x.cmd || "" })], tag(t(x.points >= 3 ? "sh.t.bad" : "sh.t.warn"), x.points >= 3 ? "bad" : "warn"),
        btn(t("sh.stop"), async () => { if (!await ask({ title: t("sh.stop.ask", { name: x.name }), body: t("sh.stop.s"), yes: t("sh.stop") })) return; const r = await job("guard_stop", { ids: [x.id] }); await look(); place.prepend(failures(r.failed, (f) => f.id) || ""); }, "small act danger"))))) : null,
      d.doors.length ? h("details", { class: "card" }, h("summary", { text: t("sh.doors", { n: d.doors.length }) }), h("p", { class: "dim", text: t("sh.doors.s") }), rows(d.doors.map((x) => line(t(`sh.d.${x.what}`), x.by || "", h("span", { class: "dim num", text: String(x.port) }))))) : null,
      fine.length ? h("details", { class: "card" }, h("summary", { text: t("sh.fine", { n: fine.length }) }), rows(fine.map((r) => line(t(`sh.${r.id}`, r.a), "", tag(t("sh.t.good"), "good"))))) : null];
  });
  const seek = async (how, path) => {
    if (how === "before" && !await ask({ title: t("of.virus"), body: t("of.virus.s"), yes: t("of.virus.go") })) return;
    const seen = h("ul"), r = await job("guard_scan", { how, path }, { slow: true, on: (e) => { if (e.k === "sh.found") { seen.append(h("li", { text: t(e.k, e.a) })); out.replaceChildren(card(seen)); } } });
    if (r.restart) return;
    out.replaceChildren(note(t(r.found ? r.clean ? "sh.cleaned" : "sh.left" : "sh.none", { n: r.found }), r.found && !r.clean ? "bad" : r.blind?.length ? "warn" : "good"), seen.childElementCount ? card(seen) : "",
      r.blind?.length ? card(rows([line(t("sh.blind"), [t("sh.blind.why"), h("span", { class: "dim", style: "overflow-wrap:anywhere", text: r.blind.join(" · ") })], btn(t("sh.fix"), async () => { const x = await job("guard_fix", { ids: ["blind"] }); out.replaceChildren(...repaired(x.done.length, x.failed, () => t("sh.blind"))); }, "small act"))])) : "");
  };
  main.append(head("guard", btn(t("repair.look"), look)), card(h("h2", { text: t("sh.scan") }), h("p", { class: "dim", text: t("sh.scan.s") }), h("div", { class: "bar" }, btn(t("sh.quick"), () => seek("quick"), "main act"), btn(t("sh.path"), async () => { const [path] = await pickPath("folder"); if (path) await seek("path", path); }, "act"), btn(t("sh.full"), () => seek("full"), "act"), ME.os === "windows" ? btn(t("sh.before"), () => seek("before"), "act") : null), out), place);
  look();
};

PAGES.box = (main) => {
  const place = h("div", { class: "page" }), out = h("div", { class: "page" });
  const done = (path, r) => {
    const burn = async () => { await job("box_burn", { id: r.id }, { quiet: true }); out.replaceChildren(note(t("bx.burnt"), "good")); };
    if (r.machine) return out.replaceChildren(note(t("bx.machine"), "good"));
    const pick = boxes(r.left, (x) => ({ name: x.name, sub: [size(x.size), x.stay && t("bx.stay"), x.program && t("bx.program")].filter(Boolean).join(" · "), on: false, tag: x.stay || x.program ? tag(t("sh.t.warn"), "warn") : null }));
    out.replaceChildren(card(h("h2", { text: t("bx.over") }), h("ul", { class: "signs" }, r.many && h("li", { class: "bad", text: t("bx.many") }), r.keys && h("li", { class: "bad", text: t("bx.keys") }), r.full && h("li", { class: "warn", text: t("bx.full") }), r.code && r.took < 4 && !r.full && h("li", { class: "warn", text: t("bx.died") }), r.left.some((x) => x.stay) && h("li", { class: "bad", text: t("bx.wanted") }), h("li", { text: t("bx.took", { name: long(r.took), n: r.left.length }) })),
      r.left.length ? h("details", { open: r.left.length < 12 }, h("summary", { text: t("bx.left", { n: r.left.length }) }), pick, h("div", { class: "bar", style: "margin-top:12px" }, btn(t("bx.keep"), async () => { const names = pick.chosen().map((x) => x.name); if (!names.length) return toast(t("err.nothing"), true); const k = await job("box_keep", { id: r.id, names }); toast(t("bx.kept", { n: k.done.length })); }, "small act"))) : null,
      r.said ? h("details", {}, h("summary", { text: t("bx.said") }), h("pre", { text: r.said })) : null, h("div", { class: "bar" }, btn(t("bx.burn"), burn, "main act"), btn(t("bx.again"), () => look(path), "small act"))));
  };
  const look = async (path) => {
    const d = await job("box_look", { path }, { quiet: true }), net = h("input", { type: "checkbox" }), can = d.can;
    const run = async () => done(path, await job("box_run", { path, net: net.checked }, { slow: true, free: true }));
    out.replaceChildren(card(h("h2", { style: "overflow-wrap:anywhere", text: d.name }), h("p", { class: "dim", text: `${t(`bx.k.${d.kind}`)} · ${size(d.size)}` }), h("ul", { class: "signs" }, d.liar && h("li", { class: "bad", text: t("bx.liar") }), d.signed ? h("li", { class: "good", text: t("bx.signed", { name: d.signed }) }) : d.signed === "" ? h("li", { class: "warn", text: t("bx.unsigned") }) : null),
      can ? [d.wall.how === "machine" || d.wall.net !== false ? h("label", { class: "row" }, net, h("span", { class: "grow" }, h("b", { text: t("bx.net") }), h("span", { text: t("bx.net.s") }))) : null, h("div", { class: "bar" }, btn(t("bx.go"), run, "main big act"), btn(t("bx.scan"), async () => { const r = await job("guard_scan", { how: "path", path }); toast(t(r.found ? "sh.left" : "sh.none", { n: r.found }), !!r.found); }, "act"))] : note(t(d.why || "err.boxkind"), "warn")));
  };
  const load = () => fill(place, () => api("box"), (d) => [card(h("div", { class: "go" }, btn(t("bx.pick"), async () => { const [path] = await pickPath("file"); if (path) await look(path); }, "main big"), h("p", { class: "dim", text: t("bx.pick.s") }))),
    d.need && (d.need !== "machine" || d.how !== "machine") ? card(h("div", { class: "go" }, h("div", { class: "grow" }, h("h2", { text: t(`bx.need.${d.need}`) }), h("p", { class: "dim", text: t(`bx.need.${d.need}.s`) })), btn(t("bx.ready"), async () => { const r = await job("box_on"); load(); if (r.restart) place.prepend(restartNote()); }, "act"))) : null,
    h("details", { class: "card" }, h("summary", { text: t("bx.how") }), h("p", { text: t(`bx.how.${d.how}`) }), h("p", { text: t("bx.how.limits") }))]);
  main.append(head("box"), place, out);
  load();
};
