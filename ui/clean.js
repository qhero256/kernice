// Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";
// Clean: what is left over, the programs, what the gone ones forgot and what refuses to be deleted.

PAGES.junk = (main) => {
  const place = h("div");
  const load = () => fill(place, () => api("clean"), (all) => {
    if (!all.length) return nothing("clean.none");
    const total = h("p"), groups = ["own", "net", "system"].map((g) => [g, all.filter((r) => (r.group || "own") === g)]).filter(([, some]) => some.length);
    const lists = groups.map(([, some]) => boxes(some, (r) => ({ name: t(`cl.${r.id}`), sub: t(`cl.${r.id}.why`), on: r.advised, right: r.size ? size(r.size) : "" }), () => sum()));
    const chosen = () => lists.flatMap((x) => x.chosen()), sum = () => { total.textContent = bidi(t("clean.total", { size: chosen().reduce((s, r) => s + (r.size || 0), 0) })); };
    sum();
    const go = async () => {
      if (!chosen().length) return toast(t("err.pick"), true);
      const r = await job("clean", { ids: chosen().map((x) => x.id) });
      toast(t("home.space", { size: r.freed || 0 }));
      load();
    };
    return [card(h("div", { class: "go" }, btn(t("clean.go"), go, "main big act"), h("div", {}, total, h("p", { class: "dim", text: t("clean.text") })))), ...groups.map(([g], n) => card(h("h2", { text: t(`cl.g.${g}`) }), lists[n]))];
  });
  place.className = "page";
  main.append(head("junk"), place);
  load();
};

PAGES.apps = (main) => {
  const place = h("div", { class: "page" }), find = h("input", { type: "search", placeholder: t("remove.find"), "aria-label": t("remove.find"), oninput: () => draw() });
  const by = h("select", { class: "field", "aria-label": t("remove.by"), onchange: () => draw() }, ["name", "size", "date"].map((k) => h("option", { value: k, text: t(`remove.by.${k}`) })));
  let all = [], kind = "";
  const kinds = h("div", { class: "bar" });
  const sweep = async (app, items) => {
    const r = await job("sweep", { name: app.name, items });
    await load();
    place.prepend(note(t("remove.done", { name: app.name, size: r.freed || 0, n: r.taken || 0 }), "good"), failures(r.failed, (f) => f.name || f.at || f.id || "") || "");
  };
  const take = async (x) => {
    const p = await job("remove_plan", { id: x.id }), extra = [...p.with, ...p.orphans];
    if (!await ask({ title: t("remove.ask", { name: x.name }), body: [x.about && x.about.say === "keep" ? note(t("kn.keep.ask"), "warn") : null, t("remove.how"), ...(extra.length ? [h("p", { text: t("remove.with") }), h("p", { class: "dim", text: extra.join(", ") })] : [])].filter(Boolean), yes: t("remove.go"), cls: "main" })) return;
    await job("leftovers", { id: x.id });
    const r = await job("remove", { id: x.id, with: p.with, orphans: p.orphans });
    if (!r.removed && !r.broken) { await load(); return toast(t("cli.stays", { name: x.name }), true); }
    const stays = () => { if (r.stays) place.prepend(note(t("remove.stays", { at: r.stays }), "warn")); };
    const left = (await job("leftovers", { id: x.id })).items, view = (i) => ({ name: i.at.split(/[\\/]/).pop() + (i.name ? ` · ${i.name}` : ""), sub: i.at, on: i.sure, right: i.size ? size(i.size) : "", tag: i.own ? tag(t("rm.own.short"), "warn") : null });
    if (!left.length) { await load(); return r.stays ? stays() : toast(t("remove.clean", { name: x.name })); }
    const sure = boxes(left.filter((i) => i.sure), view), maybe = boxes(left.filter((i) => !i.sure && !i.own), view), own = boxes(left.filter((i) => i.own), view);
    const yes = await ask({ title: t("remove.left", { name: x.name }), body: [t("remove.left.why"), sure.childElementCount ? sure : null, ...(maybe.childElementCount ? [h("h3", { text: t("remove.maybe") }), maybe] : []), ...(own.childElementCount ? [h("h3", { text: t("rm.own") }), own] : [])].filter(Boolean), yes: t("remove.sweep"), no: t("remove.keep") });
    const items = [...sure.chosen(), ...maybe.chosen(), ...own.chosen()];
    if (yes && items.length) await sweep(x, items); else await load();
    stays();
  };
  const draw = () => {
    const word = plain(find.value.trim()), k = by.value, order = { name: (a, b) => a.name.localeCompare(b.name, ME.lang), size: (a, b) => (b.size || 0) - (a.size || 0), date: (a, b) => String(b.date || "").localeCompare(String(a.date || "")) }[k];
    const some = all.filter((x) => plain(`${x.name} ${x.maker || ""}`).includes(word) && (!kind || (x.about && x.about.say === kind))).sort(order);
    kinds.replaceChildren(...["", "can", "go", "keep"].map((s) => {
      const n = s ? all.filter((x) => x.about && x.about.say === s).length : all.length;
      return n ? h("button", { class: "small", type: "button", "aria-pressed": String(kind === s), text: `${t(s ? `kn.${s}` : "remove.all")} · ${n}`, onclick: () => { kind = s; draw(); } }) : null;
    }).filter(Boolean));
    place.replaceChildren(some.length ? card(rows(some.map((x) => line(x.name, [about(x.about), [x.version, x.maker].filter(Boolean).join(" · ")].filter(Boolean),
      x.about ? tag(t(`kn.${x.about.say}`), SAY[x.about.say]) : null, h("span", { class: "num dim", text: x.size ? size(x.size) : "" }), btn(t("remove.one"), () => take(x), "small act"))))) : nothing("remove.none"));
  };
  const load = () => fill(place, () => api("apps"), (d) => { all = d; draw(); return [...place.children]; });
  const watch = async () => {
    if (!await ask({ title: t("remove.watch"), body: t("remove.watch.why"), yes: t("remove.watch.start") })) return;
    await job("watch", { start: true });
    const go = await ask({ title: t("remove.watch.now"), body: t("remove.watch.how"), yes: t("remove.watch.end") });
    const r = await job("watch", { start: false });
    if (go) toast(r.new.length ? t("remove.watch.done", { names: r.new, n: r.paths }) : t("remove.watch.none"));
    load();
  };
  main.append(head("apps", btn(t("remove.watch"), watch)), h("div", { class: "bar" }, find, by), kinds, place);
  load();
};

PAGES.orphans = (main) => {
  const place = h("div", { class: "page" });
  const load = () => scan(place, "orphans_look", {}, (d) => {
    if (!d.rows.length) return nothing("or.none");
    const view = (r) => ({ name: r.title, sub: [t(r.why.k, r.why.a), r.at.split(":")[0] === r.title ? "" : r.at].filter(Boolean).join("\n"), on: r.sure, right: r.size ? size(r.size) : "" });
    const sure = boxes(d.rows.filter((r) => r.sure), view), maybe = boxes(d.rows.filter((r) => !r.sure), view);
    const go = async () => {
      const ids = [...sure.chosen(), ...maybe.chosen()].map((r) => r.id);
      if (!ids.length) return toast(t("err.pick"), true);
      const r = await job("orphans_clean", { ids });
      await load();
      place.prepend(note(t("or.done", { n: r.n, size: r.size }), "good"), failures(r.failed, (f) => f.name || f.at || f.id || "") || "");
    };
    return [card(h("div", { class: "go" }, btn(t("or.go"), go, "main big act"), h("p", { class: "dim", text: t("or.safe") }))),
      sure.childElementCount ? card(h("h2", { text: t("or.sure", { n: sure.childElementCount }) }), sure) : null,
      maybe.childElementCount ? card(h("h2", { text: t("or.maybe", { n: maybe.childElementCount }) }), h("p", { class: "dim", text: t("or.maybe.s") }), maybe) : null];
  });
  main.append(head("orphans"), place);
  load();
};

PAGES.stuck = (main) => {
  const place = h("div", { class: "page" });
  let paths = [];
  const pick = async (what) => { const got = await pickPath(what); if (got.length) { paths = got; look(); } };
  const look = () => scan(place, "stuck_look", { paths }, (d) => {
    const go = async () => {
      const some = d.rows.filter((r) => r.can).map((r) => r.path);
      if (!await ask({ title: t("sk.ask"), body: t("sk.safe"), yes: t("sk.go"), cls: "danger" })) return;
      const r = await job("stuck_go", { paths: some });
      place.replaceChildren(...[r.gone.length ? note(t("sk.gone", { n: r.gone.length }), "good") : null, r.boot.length ? note(t("sk.boot", { n: r.boot.length }), "warn") : null, failures(r.failed, (f) => f.name)].filter(Boolean));
    };
    return [card(rows(d.rows.map((r) => line(r.path.split(/[\\/]/).filter(Boolean).pop() || r.path, [r.path, ...r.why.map(why)], h("span", { class: "num dim", text: size(r.size) }), r.can ? null : tag(t("sk.no"), "bad"))))),
      d.rows.some((r) => r.can) ? h("div", { class: "go" }, btn(t("sk.go"), go, "danger big act"), h("p", { class: "dim", text: t("sk.safe") })) : null];
  });
  main.append(head("stuck"), card(h("p", { text: t("sk.how") }), h("div", { class: "bar" }, btn(t("ui.pick.file"), () => pick("files"), "main"), btn(t("ui.pick.folder"), () => pick("folder")))), place);
};
