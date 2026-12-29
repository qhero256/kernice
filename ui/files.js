// Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";
// Files: getting back what was deleted, mending what does not open, making it smaller and destroying it for good.

const last = (path) => path.split(/[\\/]/).filter(Boolean).pop() || path;
/** The two buttons every page of files starts with. */
const picker = (what, got) => {
  const pick = async (kind) => { const paths = await pickPath(kind); if (paths.length) got(paths); };
  return card(h("p", { text: what }), h("div", { class: "bar", style: "margin-top:12px" }, btn(t("ui.pick.file"), () => pick("files"), "main"), btn(t("ui.pick.folder"), () => pick("folder"))));
};

const WHOLE = { yes: "good", maybe: "warn", no: "bad" };
PAGES.undelete = (main) => {
  const place = h("div", { class: "page" }), out = h("div", { class: "page" });
  const show = (d) => {
    const find = h("input", { type: "search", placeholder: t("ud.find"), "aria-label": t("ud.find"), oninput: () => draw() }), list = h("div"), chosen = new Set(), many = h("span", { class: "dim" });
    const count = () => { const some = d.rows.filter((r) => chosen.has(r.id)); many.textContent = some.length ? bidi(t("ud.chosen", { n: some.length, size: some.reduce((s, r) => s + (r.size || 0), 0) })) : ""; };
    const draw = () => {
      const word = plain(find.value.trim()), some = d.rows.filter((r) => plain(`${r.name} ${r.path || ""}`).includes(word));
      list.replaceChildren(rows(some.slice(0, 300).map((r) => {
        const c = h("input", { type: "checkbox", onchange: () => { if (c.checked) chosen.add(r.id); else chosen.delete(r.id); count(); } });
        c.checked = chosen.has(r.id);
        return h("label", { class: "row" }, c, h("span", { class: "grow" }, h("b", { text: r.name }), h("span", { text: [r.path, r.when ? day(r.when) : "", t(`ud.from.${r.from}`)].filter(Boolean).join(" · ") })), tag(t(`ud.whole.${r.whole}`), WHOLE[r.whole]), h("span", { class: "num dim", text: r.size ? size(r.size) : "" }));
      })), some.length > 300 ? h("p", { class: "dim", text: t("ud.more", { n: some.length - 300 }) }) : "");
    };
    const save = async () => {
      if (!chosen.size) return toast(t("err.pick"), true);
      if (!await ask({ title: t("ud.save"), body: t("ud.save.why"), yes: t("ud.save.pick") })) return;
      const [to] = await pickPath("folder");
      if (!to) return;
      const r = await job("undelete", { scan: d.scan, ids: [...chosen], to }, { slow: true });
      out.prepend(...[note(t("ud.done", { n: r.n, to: r.to }), "good"), r.hurt ? note(t("ud.hurt", { n: r.hurt }), "warn") : null, r.failed.length ? note(t("ud.failed", { names: r.failed }), "bad") : null].filter(Boolean));
      out.scrollIntoView({ block: "start" });
    };
    draw();
    return [...(d.note || []).map((n) => note(why(n), "warn")), d.rows.length ? card(h("div", { class: "bar" }, find, many, btn(t("ud.save"), save, "main act")), list, d.more ? h("p", { class: "dim", text: t("ud.more", { n: d.more }) }) : null) : nothing("ud.none")];
  };
  fill(place, () => api("disks"), (all) => {
    const parts = all.flatMap((d) => d.parts.filter((p) => p.fs && p.fs !== "swap" && (p.size > 1 << 30 || d.usb)).map((p) => ({ ...p, disk: d }))), home = parts.find((p) => p.at === "/home" || p.at === "C:\\" || p.at === "/System/Volumes/Data") || parts.find((p) => p.at === "/") || parts[0];
    if (!home) return nothing("err.nodisk");
    const where = h("select", { class: "field", "aria-label": t("ud.where") }, parts.map((p) => h("option", { value: p.id, text: `${partName(p)} · ${size(p.size)} · ${p.disk.name}` })));
    where.value = home.id;
    const what = choice(["photo", "video", "audio", "doc", "all"].map((k) => [k, t(`ud.${k}`)]), "photo", null, t("ud.what"));
    const look = (deep) => scan(out, "undelete_look", { part: where.value, kinds: [what.value], deep }, show, { slow: deep });
    return [note(t("ud.stop"), "warn"), card(h("h3", { text: t("ud.where") }), h("div", { class: "bar", style: "margin:8px 0 16px" }, where), h("h3", { text: t("ud.what") }), what,
      h("div", { class: "bar", style: "margin-top:16px" }, btn(t("ud.look"), () => look(false), "main act"), btn(t("ud.deep"), () => look(true), "act"), h("span", { class: "dim", text: t("ud.deep.s") })))];
  });
  main.append(head("undelete"), place, out);
};

const HEALED = { ok: "good", broken: "warn", hopeless: "bad", unknown: "" };
PAGES.mend = (main) => {
  const place = h("div", { class: "page" });
  const look = (paths) => scan(place, "mend_look", { paths }, (d) => {
    const can = d.rows.filter((r) => r.can);
    const go = async () => {
      const r = await job("mend", { paths: can.map((x) => x.path) }, { slow: true });
      place.replaceChildren(card(h("h2", { text: t("md.result") }), rows(r.rows.map((x) => line(last(x.path), [x.out ? t("md.at", { path: x.out }) : t("md.nothing"), ...(x.notes || []).map(why)], x.out ? tag(t("md.saved", { n: x.saved }), x.saved >= 95 ? "good" : x.saved >= 40 ? "warn" : "bad") : tag(t("md.is.hopeless"), "bad"))))),
        r.rows.some((x) => x.out) ? note(t("md.check")) : "");
    };
    return [d.more ? note(t("md.many", { n: d.more }), "warn") : null, card(rows(d.rows.map((r) => line(r.name, r.what.map(why), tag(t(`md.is.${r.state}`), HEALED[r.state]))))),
      can.length ? h("div", { class: "go" }, btn(t("md.go"), go, "main big act"), h("p", { class: "dim", text: t("md.safe") })) : null];
  });
  main.append(head("mend"), picker(t("md.how"), look), place);
};

PAGES.pack = (main) => {
  const place = h("div", { class: "page" }), isPacked = (p) => /\.(zip|7z|rar|tar|tgz|txz|tbz2?|gz|xz|bz2|zst|cab|lzma)$/i.test(p);
  const open = async (path) => { const r = await job("unpack", { path }, { slow: true });
    place.replaceChildren(note(t("pk.opened", { n: r.files, size: r.size, to: r.to }), "good"), r.left.length ? note(t("pk.out", { names: r.left.map(last) }), "warn") : "");
  };
  const look = (paths) => scan(place, "pack_look", { paths }, (d) => {
    const power = choice(["fast", "good", "max"].map((k) => [k, t(`pk.${k}`), t(`pk.${k}.s`)]), "good", null, t("pk.power"));
    const go = async () => {
      const r = await job("pack", { paths, power: power.value }, { slow: true });
      place.prepend(note(t("pk.packed", { size: r.size, have: r.left, n: r.ratio, to: r.to }), "good"), r.skipped.length ? note(t("pk.skipped", { names: r.skipped.map(last) }), "warn") : "");
    };
    const less = async () => {
      if (!await ask({ title: t("pk.live"), body: t("pk.live.ask"), yes: t("pk.live.go") })) return;
      const r = await job("shrink", { path: paths[0] }, { slow: true });
      place.prepend(note(r.freed ? t("pk.freed", { size: r.freed }) : t("pk.nofreed"), r.freed ? "good" : ""));
    };
    return [card(h("div", { class: "versus" }, h("div", {}, h("span", { text: t("pk.now") }), h("div", { class: "meter tall" }, h("i", { style: "width:100%" })), h("b", { class: "num", text: size(d.size) })),
      h("div", {}, h("span", { text: t("pk.then") }), h("div", { class: "meter tall ice" }, h("i", { style: `width:${Math.max(1, d.left / Math.max(1, d.size) * 100)}%` })), h("b", { class: "num", text: `≈ ${size(d.left)}` }))),
    h("p", { class: "dim", text: [t("pk.files", { n: d.files }), d.same ? t("pk.same", { size: d.same }) : ""].filter(Boolean).join(" · ") }), d.done > d.size * 0.6 ? note(t("pk.already"), "warn") : null,
    h("h3", { style: "margin-top:14px", text: t("pk.power") }), power, h("div", { class: "bar", style: "margin-top:14px" }, btn(t("pk.go"), go, "main big act"), h("span", { class: "dim", text: t("pk.kept") }))),
    paths.length === 1 && !d.live ? card(h("div", { class: "go" }, h("div", { class: "grow" }, h("h2", { text: t("pk.live") }), h("p", { class: "dim", text: t("pk.live.s") })), btn(t("pk.live.go"), less, "act"))) : null];
  });
  main.append(head("pack"), picker(t("pk.how"), (paths) => paths.length === 1 && isPacked(paths[0]) ? open(paths[0]) : look(paths)), place);
};

PAGES.shred = (main) => {
  const place = h("div", { class: "page" }), trace = h("div");
  const look = (paths) => scan(place, "shred_look", { paths }, (d) => {
    const go = async () => {
      if (!await ask({ title: t("sd.ask", { n: d.files }), body: [h("ul", {}, d.names.slice(0, 12).map((p) => h("li", { style: "overflow-wrap:anywhere", text: p }))), note(t("sd.never"), "bad")], yes: t("sd.go"), cls: "danger" })) return;
      const r = await job("shred", { paths: d.names, sure: true }, { slow: true });
      place.replaceChildren(...[note(t("sd.done", { n: r.files, size: r.size }), "good"), r.shared.length ? note(t("sd.shared", { names: r.shared.map(last) }), "warn") : null, failures(r.failed, (f) => last(f.name))].filter(Boolean));
    };
    return [d.no.length ? note(t("sd.no", { names: d.no }), "bad") : null,
      d.names.length ? card(rows(d.names.slice(0, 100).map((p) => line(last(p), p))), h("p", { class: "dim", text: `${t("pk.files", { n: d.files })} · ${size(d.size)}` }), note(t(`sd.w.${d.where}`), d.where === "good" ? "good" : "warn"),
        h("div", { class: "bar", style: "margin-top:14px" }, btn(t("sd.go"), go, "danger big act"))) : null];
  });
  main.append(head("shred"), picker(t("sd.how"), look), place, trace);
  fill(trace, () => api("disks"), (all) => {
    const parts = all.flatMap((d) => d.state === "bad" ? [] : d.parts.filter((p) => p.at && p.fs !== "swap").map((p) => ({ ...p, ssd: d.ssd })));
    if (!parts.length) return null;
    const go = async (p) => {
      if (!await ask({ title: t("sd.trace"), body: t(p.ssd ? "sd.trace.ssd" : "sd.trace.hdd"), yes: t("sd.trace.go") })) return;
      await job("shred_free", { part: p.id }, { slow: true });
      toast(t("sd.traced"));
    };
    return card(h("h2", { text: t("sd.trace") }), h("p", { class: "dim", text: t("sd.trace.s") }), rows(parts.map((p) => line(partName(p), p.at, btn(t("sd.trace.go"), () => go(p), "small act")))));
  });
};
