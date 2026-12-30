// Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";
// Automatic: what it does by itself, the time to turn off and the way back.

/** Whether the PC is still as fast as the first weeks, and what the updates of the system took away. */
function weeks(place) {
  const load = () => scan(place, "keep_look", {}, (d) => {
    const { first, now } = d, bars = first && first.ram && d.weeks.length > 1;
    const put = (again) => async () => { const ids = d.changed.map((x) => x.id), r = await job("keep", again ? { again: ids } : { leave: ids }); await load(); if (again) place.prepend(note(t("kp.done", { n: r.done.length }), "good"), failures(r.failed, (f) => t(`tw.${f.id}`)) || ""); };
    return card(h("h2", { text: t("kp.title") }), h("p", { class: "dim", text: t("kp.s") }),
      d.worse.length ? h("div", { class: "alerts" }, d.worse.map((w) => h("div", { class: "alert warn" }, h("p", { class: "grow", text: t(w.key, w.a) }), link(w.key === "kp.disk" ? "junk" : "startup", t(w.key === "kp.disk" ? "p.junk" : "p.startup"))))) : note(t(d.weeks.length ? "kp.good" : "kp.none"), d.weeks.length ? "good" : ""),
      bars ? h("div", { class: "dials" }, dial(t("kp.first"), size(first.ram), first.ram / first.total, "", t("kp.use")), dial(t("kp.now"), size(now.ram), now.ram / now.total, now.ram > first.ram * 1.2 ? "warn" : "good", t("kp.use"))) : null,
      d.changed.length ? [h("h3", { text: t("kp.lost", { n: d.changed.length }) }), rows(d.changed.map((x) => line(t(`tw.${x.id}`), t(`tw.${x.id}.why`)))), h("div", { class: "bar" }, btn(t("kp.again"), put(true), "main act"), btn(t("kp.leave"), put(false), "act"))] : null);
  });
  return load();
}

PAGES.rules = (main) => {
  const place = h("div", { class: "page" }), WHEN = { ram: "%", disk: "%", game: "", app: "app", battery: "", day: "h", week: "h", month: "h" }, FIRST = { ram: 15, disk: 8, day: 12, week: 12, month: 12 }, LAST = ["full", "save", "sleep"], STATES = ["game", "app", "battery"];
  const DO = ["squeeze", "clean", "check", "drivers", "keep", "full", "save", "sleep"], keep = h("div");
  const load = () => fill(place, () => Promise.all([api("auto"), api("icon")]), ([s, ic]) => {
    let list = s.rules.map((r) => ({ ...r }));
    const all = h("div", { class: "rows" }), save = btn(t("auto.save"), async () => { await job("auto", await api("turn", { on: s.on, rules: list })); toast(t("auto.saved")); load(); }, "main act");
    save.hidden = true;
    const dirty = () => { save.hidden = false; };
    const one = (r) => {
      const pick = (keys, k, group) => h("select", { class: "field", "aria-label": t(`auto.${group}`), onchange: (e) => {
        r[k] = e.target.value;
        if (LAST.includes(r.do) && !STATES.includes(r.when)) { if (k === "do") r.when = "game"; else r.do = "clean"; }     // «full power» lasts while something is going on
        r.value = FIRST[r.when] ?? "";
        dirty();
        draw();
      } }, keys.map((x) => h("option", { value: x, text: t(`${group}.${x}.pick`), selected: r[k] === x })));
      const kind = WHEN[r.when], change = (k, f) => (e) => { r[k] = f(e.target.value); dirty(); };
      const value = kind === "%" ? [h("input", { type: "number", min: "2", max: "60", value: String(r.value), "aria-label": "%", onchange: change("value", Number) }), "%"]
        : kind === "h" ? h("select", { class: "field", "aria-label": t("auto.hour"), onchange: change("value", Number) }, [...Array(24).keys()].map((n) => h("option", { value: String(n), text: `${n}:00`, selected: r.value === n })))
          : kind === "app" ? h("input", { type: "text", value: r.value || "", placeholder: t("auto.app"), "aria-label": t("auto.app"), onchange: change("value", String) }) : null;
      return h("div", { class: "row rule" }, sw(r.on, t(`do.${r.do}`), async (on) => { r.on = on; dirty(); }),
        h("div", { class: "bar grow" }, pick(Object.keys(WHEN), "when", "when"), value, h("span", { "aria-hidden": "true", class: "arrow", text: "→" }), pick(DO, "do", "do"),
          r.do === "sleep" ? h("input", { type: "text", value: (r.names || []).join(", "), placeholder: t("auto.names"), "aria-label": t("auto.names"), onchange: change("names", (v) => v.split(",").map((x) => x.trim()).filter(Boolean)) }) : null),
        h("button", { class: "soft", type: "button", text: "✕", "aria-label": t("auto.drop"), title: t("auto.drop"), onclick: () => { list = list.filter((x) => x !== r); dirty(); draw(); } }));
    };
    const draw = () => all.replaceChildren(...list.map(one));
    draw();
    const turn = async (on) => { await job("auto", await api("turn", { on, rules: list })); load(); };
    return [s.can ? null : note(t("err.install"), "warn"),
      card(h("div", { class: "row" }, h("span", { class: "grow" }, h("b", { text: t(s.on ? "cli.auto.on" : "cli.auto.off") }), h("span", { text: t("auto.cost") })), Object.assign(sw(s.on, t("p.rules"), turn), { disabled: !s.can && !s.on })),
        ic.can ? h("div", { class: "row" }, h("span", { class: "grow" }, h("b", { text: t("ic.title") }), h("span", { text: t("ic.s") })), sw(ic.on, t("ic.title"), (on) => api("icon", { on }))) : null),
      card(h("h2", { text: t("auto.rules") }), all, h("div", { class: "bar" }, btn(t("auto.add"), () => { list.push({ id: Math.random().toString(36).slice(2, 10), on: true, when: "day", value: 12, do: "clean" }); dirty(); draw(); }), save)),
      s.said.length ? card(h("h2", { text: t("auto.said") }), rows(s.said.sort((a, b) => b.t - a.t).slice(0, 25).map((x) => line(t(x.k, x.a), "", h("span", { class: "dim num", text: day(x.t, true) }))))) : null];
  });
  main.append(head("rules"), place, keep);
  load().then(() => weeks(keep));
};

PAGES.power = (main) => {
  const place = h("div", { class: "page" });
  let tick = 0;
  const load = () => fill(place, () => api("power"), ({ state: s, can }) => {
    clearInterval(tick);
    if (s.on) {
      const [[kind, value]] = Object.entries(s.when), left = h("p", { class: "clock num" }), end = s.left === null ? null : Date.now() + s.left * 1000, page = PAGE;
      const show = () => {
        if (page !== PAGE) return clearInterval(tick);
        const n = Math.max(0, Math.round((end - Date.now()) / 1000));
        left.textContent = [Math.floor(n / 3600), Math.floor(n / 60) % 60, n % 60].map((x) => String(x).padStart(2, "0")).join(":");
        if (!n) { clearInterval(tick); setTimeout(() => page === PAGE && load(), 1500); }
      };
      if (end) { show(); tick = setInterval(show, 1000); }
      return card(h("h2", { text: t(`pw.what.${s.what}`) }), h("p", { text: t(`pw.now.${kind}`, { at: value, n: value, name: value }) }), end ? left : null, s.last ? note(t(`pw.soon.${s.what}`), "warn") : null, btn(t("pw.cancel"), async () => { await job("power_cancel", {}, { quiet: true }); load(); }, "main big"));
    }
    if (!can.what.length) return note(t("pw.cannot"), "warn");
    const failed = s.failed ? note(t(s.failed.key, s.failed.a), "warn") : null, how = h("div", { class: "bar" });
    let value = () => "";
    const what = choice(can.what.map((x) => [x, t(`pw.what.${x}`)]), can.what[0], null, t("pw.do"));
    const minutes = (first, list) => {
      const own = h("input", { type: "number", min: "2", max: "1440", value: String(first), "aria-label": t("pw.minutes"), oninput: () => mark() }), quick = list.map((n) => h("button", { class: "small", type: "button", text: n < 60 ? t("pw.min", { n }) : t("pw.hour", { n: n / 60 }), onclick: () => { own.value = String(n); mark(); } }));
      const mark = () => quick.forEach((b, i) => b.setAttribute("aria-pressed", String(+own.value === list[i])));
      mark();
      value = () => +own.value;
      how.replaceChildren(...quick, own, h("span", { text: t("pw.minutes") }));
    };
    const ways = {
      in: () => minutes(60, [15, 30, 60, 120]), idle: () => minutes(30, [15, 30, 60]), net_quiet: () => minutes(5, [5, 10, 20]),
      at: () => { const at = h("input", { type: "time", value: "23:30", "aria-label": t("pw.when.at") }); value = () => at.value; how.replaceChildren(at); },
      closes: async () => {
        const list = h("select", { class: "field", "aria-label": t("pw.when.closes") });
        value = () => list.value;
        how.replaceChildren(list);
        list.replaceChildren(...(await api("memory")).apps.map((a) => h("option", { value: a.name, text: a.name })));
      },
    };
    const when = choice(can.when.map((x) => [x, t(`pw.when.${x}`)]), "in", (x) => ways[x](), t("auto.when"));
    ways.in();
    const start = async () => { await job("power", { what: what.value, when: { [when.value]: value() } }, { quiet: true }); load(); };
    return [failed, card(h("h2", { text: t("pw.do") }), what, h("h2", { text: t("auto.when") }), when, how), h("div", { class: "go" }, btn(t("pw.go"), start, "main big act"), h("p", { class: "dim", text: t("pw.warn") }))];
  });
  main.append(head("power"), place);
  load();
};

PAGES.back = (main) => {
  const place = h("div", { class: "page" });
  const load = () => fill(place, () => api("history"), (list) => {
    const most = h("input", { type: "checkbox" });
    const all = async () => {
      if (!await ask({ title: t("back.all"), body: [t("un.what"), t("back.not")], yes: t("back.go") })) return;
      const r = await job("restore", { remove: most.checked });
      await load();
      place.prepend(note(t("un.done", { n: r.undone }), "good"), r.restart ? restartNote() : "", failures((r.failed || []).map((f) => ({ name: called(f), key: f.why, a: f.a, why: f.why })), (f) => f.name) || "");
    };
    const one = (r) => line(called(r), [t(`hi.${r.group}`), day(r.t, true), r.size ? size(r.size) : "", r.days !== undefined ? t("back.days", { n: r.days }) : ""].filter(Boolean).join(" · "), btn(t("back.one"), async () => {
      const x = await job("undo", { ids: r.ids });
      if (x.failed && x.failed.length) toast(t("err.undo", { n: x.failed.length }), true);
      else if (x.restart) toast(t("ui.restart"));
      load();
    }, "small act"));
    const bye = async () => {
      if (!await ask({ title: t("back.bye"), body: t("un.kernice"), yes: t("back.bye.go"), cls: "danger" })) return;
      let end;
      try { end = await job("uninstall"); } catch (e) {
        if (e.key !== "err.undo" || !await ask({ title: t("err.undo", e.a), body: t("un.anyway"), yes: t("un.anyway.go"), cls: "danger" })) throw e;
        end = await job("uninstall", { anyway: true });
      }
      const { how } = end;
      PAGE++;
      document.body.replaceChildren(h("main", {}, h("div", { class: "page" }, h("h1", { text: t(how === "folder" ? "un.folder" : "un.bye") }))));
    };
    return [card(h("div", { class: "go" }, btn(t("back.all"), all, "main big act"), h("p", { text: t("back.all.why") })), list.some((r) => ["remove", "stuck"].includes(r.group)) ? h("label", { class: "row" }, most, h("span", { class: "grow" }, h("b", { text: t("back.removed") }))) : null),
      list.length ? card(h("h2", { text: t("back.list") }), rows(list.map(one))) : nothing("cli.nochange"),
      card(h("div", { class: "go" }, h("div", { class: "grow" }, h("h2", { text: t("back.bye") }), h("p", { class: "dim", text: t("un.kernice") })), btn(t("back.bye"), bye, "danger act")))];
  });
  main.append(head("back"), place);
  load();
};
