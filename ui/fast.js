// Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";

// Kernice · Make it faster: memory, what starts with the PC, modes, games, tweaks and what Windows brought.
PAGES.memory = (main) => {
  const place = h("div"), list = h("div", { class: "rows" }), deep = h("input", { type: "checkbox" });
  let bar = null, names = "";
  main.append(head("memory", btn(t("memory.go"), async () => { const r = await job("squeeze", { deep: deep.checked }); toast(t("memory.freed", { size: r.freed, free: r.after.total - r.after.used })); }, "main act")), place,
    ME.os === "linux" ? h("label", { class: "bar" }, deep, h("span", { text: t("memory.deep") })) : "", card(h("h2", { text: t("memory.apps") }), h("p", { class: "dim", text: t("memory.apps.why") }), list));
  live((d) => {
    if (bar) bar = recore(bar, d); else place.replaceChildren(bar = core(d));
    const now = d.apps.slice(0, 25), key = now.map((a) => a.name + a.asleep + Math.round(a.mem / 2e7)).join();
    if (key === names || list.contains(document.activeElement)) return;
    names = key;
    list.replaceChildren(...now.map((a) => h("div", { class: "row" }, h("span", { class: "grow" }, h("b", { text: a.name }), h("div", { class: "meter" }, h("i", { style: `width:${Math.min(100, a.mem * 100 / d.mem.total)}%` }))), a.asleep && tag(t("mem.asleep"), "ice"), h("span", { class: "num dim", text: size(a.mem) }),
      a.can ? btn(t(a.asleep ? "memory.wake" : "memory.sleep"), async () => { names = ""; await job(a.asleep ? "wake" : "sleep", { names: [a.name] }, { quiet: true }); }, "small") : null)));
  }, undefined, undefined, (e) => place.replaceChildren(note(e.message, "bad")));
};

/** What a program is and whether it is missed: the same words in what starts and in what is uninstalled. */
const SAY = { keep: "warn", can: "", go: "good" };
const about = (a) => !a ? [] : [a.kind === "unknown" && a.said ? null : h("span", { text: `${t(`kn.${a.kind}`)} ${t(`kn.${a.kind}.s`)}` }), a.said ? h("span", { class: a.kind === "unknown" ? "" : "said", text: t("kn.said", { said: a.said }) }) : null].filter(Boolean);

PAGES.startup = (main) => {
  const place = h("div", { class: "page" });
  const load = () => fill(place, () => api("startup"), (list) => {
    if (!list.length) return nothing("st.none");
    const row = (s) => line(s.name, about(s.about), s.needed ? tag(t("st.needed"), "warn") : s.about ? tag(t(`kn.${s.about.say}`), SAY[s.about.say]) : null, s.ram ? h("span", { class: "num dim", text: size(s.ram) }) : null, Object.assign(sw(s.on, s.name, (on) => job("startup", { id: s.id, on })), { disabled: s.needed }));
    const on = list.filter((s) => s.on && !s.needed), off = list.filter((s) => !s.on), stay = list.filter((s) => s.on && s.needed);
    return [on.length ? card(h("h2", { text: t("st.on", { n: on.length }) }), rows(on.map(row))) : null, stay.length ? h("details", { class: "card" }, h("summary", { text: t("st.stay", { n: stay.length }) }), rows(stay.map(row))) : null, off.length ? card(h("h2", { text: t("st.off", { n: off.length }) }), rows(off.map(row))) : null];
  });
  main.append(head("startup", btn(t("st.add"), async () => { const [path] = await pickPath("app"); if (path) { const r = await job("startup_add", { path }); toast(t("st.added", { name: r.name })); load(); } })), place);
  load();
};

PAGES.modes = (main) => {
  const place = h("div", { class: "page" });
  const load = (did) => fill(place, () => api("modes"), (d) => {
    const all = (did || d.did || []).filter((k) => has(k));
    const pick = choice(["even", "read", "save", "max"].map((m) => [m, t(`md.${m}`), t(`md.${m}.s`)]), d.mode, async (to) => { try { load((await job("mode", { to })).did); } catch (e) { load(); throw e; } }, t("md.t"));
    return [card(h("h2", { text: t("md.t") }), pick), all.length ? card(rows(all.map((k) => h("div", { class: "row" }, h("span", { class: "grow", text: t(k) }))))) : null, d.battery ? note(t("md.max.w")) : null];
  });
  main.append(head("modes"), place);
  load();
};

PAGES.games = (main) => {
  const shelf = h("div"), art = (g, e) => { e.textContent = g.name.slice(0, 1).toUpperCase(); fetch(`/api/cover?id=${encodeURIComponent(g.id)}`, { headers: { "X-Kernice": KEY } }).then((r) => r.ok ? r.blob() : null).then((b) => b && e.replaceChildren(h("img", { src: URL.createObjectURL(b), alt: "" }))).catch(() => {}); return e; };
  const add = async () => {
    const [path] = await pickPath("app");
    if (path) { await api("add", { path }); list(); }
  };
  const list = () => { main.replaceChildren(head("games", btn(t("games.add"), add)), shelf); return fill(shelf, () => api("games"), (rows) => rows.length ? h("div", { class: "shelf" }, rows.map((g) => h("button", { class: "game", type: "button", onclick: () => show(g) }, art(g, h("div", { class: "art" })), h("span", {}, h("b", { text: g.name }), h("small", { text: [shop(g), g.size ? size(g.size) : ""].filter(Boolean).join(" · ") })))))
    : h("p", { class: "empty card", text: t("games.none") })); };
  const show = (g) => {
    const place = h("div", { class: "page" });
    main.replaceChildren(h("div", {}, btn(`← ${t("games.all")}`, list, "small")), h("div", { class: "hero" }, art(g, h("div", { class: "art" })), h("div", {}, h("h1", { text: g.name }), h("p", { class: "dim", text: shop(g) }))), place);
    fill(place, () => api("study", { id: g.id, lang: ME.lang }), (s) => {
      const sleep = boxes(s.sleep, (a) => ({ name: a.name, on: a.pick, right: size(a.mem) })), boost = h("input", { type: "checkbox", checked: true }), whole = h("input", { type: "checkbox" });
      const start = async () => {
        const on = sleep.chosen().map((a) => a.name), off = s.sleep.map((a) => a.name.toLowerCase()).filter((n) => !on.some((x) => x.toLowerCase() === n));
        api("keep", { awake: off }).catch(() => {});
        const r = await job("play", { id: g.id, sleep: on, boost: boost.checked, whole: whole.checked }, { free: true });
        toast(t("play.over", { n: Math.max(1, Math.round((r.played || 0) / 60)) }));
      };
      const cls = { below: "bad", fine: "ice", great: "good" }[s.verdict] || "";
      const lines = (k) => (s.need[k] || []).map((x) => h("li", { text: x }));
      return [card(h("div", { class: "go" }, btn(`▶ ${t("games.play")}`, start, "main big"), h("div", { class: "grow" }, tag(t(`ga.v.${s.verdict}.short`), cls), h("p", { text: t(`ga.v.${s.verdict}`) }))), s.advice.length ? h("ul", { style: "margin-top:12px" }, s.advice.map((x) => h("li", { text: t(x.k, x.a) }))) : null),
        h("div", { class: "two" },
          card(h("h2", { text: t("ga.compare") }), h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, ["", "ga.need", "ga.best", "ga.have"].map((k) => h("th", { text: k ? t(k) : "" })))), h("tbody", {}, s.checks.map((c) => h("tr", {}, h("th", { text: t(`ga.${c.k}`) }), h("td", { class: "num", text: c.need ? size(c.need) : "–" }), h("td", { class: "num", text: c.best ? size(c.best) : "–" }), h("td", { class: "num" }, h("b", { text: size(c.have) }), " ", c.need ? tag(c.ok ? "✓" : "✕", c.ok ? "good" : "bad") : null)))))),
            h("p", { style: "margin-top:12px", text: `${t("ga.cpu")}: ${s.pc.cpu}` }), s.pc.gpus.map((x) => h("p", { text: `${t("ga.gpu")}: ${x.name}${x.vram ? ` · ${size(x.vram)}` : ""}` })),
            lines("minimum").length ? h("details", {}, h("summary", { text: t("ga.lines") }), h("h3", { text: t("ga.need") }), h("ul", {}, lines("minimum")), lines("recommended").length ? [h("h3", { text: t("ga.best") }), h("ul", {}, lines("recommended"))] : null) : null),
          card(h("h2", { text: t("ga.stop") }), h("p", { class: "dim", text: t("ga.stop.why") }), h("label", { class: "row" }, boost, h("span", { class: "grow" }, h("b", { text: t("ga.boost") }), h("span", { text: t("ga.boost.why") }))),
            ME.os === "windows" ? h("label", { class: "row" }, whole, h("span", { class: "grow" }, h("b", { text: t("ga.whole") }), h("span", { text: t("ga.whole.why") }))) : null, s.sleep.length ? sleep : h("p", { class: "empty", text: t("ga.nothing") }))),
        g.shop === "own" ? h("div", {}, btn(t("games.forget"), async () => { await api("forget", { id: g.id }); list(); }, "small danger")) : null];
    });
  };
  list();
};

PAGES.tweaks = (main) => {
  const place = h("div");
  main.append(head("tweaks"), place);
  fill(place, () => api("tweaks"), (list) => card(rows(list.map((x) => line(t(`tw.${x.id}`), t(`tw.${x.id}.why`), x.advised && !x.on ? tag(t("ui.advised"), "ice") : null,
    sw(x.on, t(`tw.${x.id}`), async (on) => {
      const r = await job(on ? "boost" : "unboost", { ids: [x.id] }), f = (r.failed || [])[0];
      if (f) throw f.key && has(f.key) ? new Fail(f.key, f.a) : new Fail("err.failed", { why: f.why || "" });
      if (x.restart) toast(t("ui.restart"));
      else if ((r.already || []).length) toast(t("tw.already"));
    }))))));
};

PAGES.extras = (main) => {
  const place = h("div", { class: "page" });
  const load = () => scan(place, "debloat_look", {}, (d) => {
    if (!d.rows.length) return nothing("db.clean");
    const groups = [...new Set(d.rows.map((x) => x.group))].map((g) => {
      const some = d.rows.filter((x) => x.group === g);
      return { g, list: boxes(some, (x) => ({ name: x.name, sub: x.mine ? t("db.mine", { size: x.mine }) : t(`db.${x.back}`), on: x.advised, right: x.size ? size(x.size) : "" })) };
    });
    const go = async () => {
      const ids = groups.flatMap((x) => x.list.chosen()).map((x) => x.id);
      if (!ids.length) return toast(t("err.nothing"), true);
      const r = await job("debloat", { ids });
      await load();
      place.prepend(note(t("db.done", { n: r.done.length }), "good"), failures(r.failed, (f) => (d.rows.find((x) => x.id === f.id) || {}).name || f.id) || "");
    };
    return [h("div", { class: "go" }, btn(t("db.go"), go, "main act"), h("p", { class: "dim", text: t("db.safe") })), groups.map(({ g, list }) => card(h("h2", { text: t(`db.${g}`) }), h("p", { class: "dim", text: t(`db.${g}.s`) }), list))];
  });
  main.append(head("extras"), place);
  load();
};
