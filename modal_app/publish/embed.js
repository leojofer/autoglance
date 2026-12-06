// autoglance auto-apply. Served per site by modal_app/publish/server.py at
// /embed/<site>.js, included with a plain script tag at the top of <head>. On a page whose path the site publishes, it finds the
// captured nodes on the live DOM (the anchors) and runs the same plan
// render/apply.js runs on the snapshot. Ops whose nodes it can't find exactly
// are skipped, never guessed. `?autoglance=off` turns it off for one load;
// `window.autoglance` says what it did.
(() => {
  "use strict";
  const SITE = /*__SITE__*/;
  const APPLY = /*__APPLY__*/;

  const HIDE_MAX_MS = 2500;
  const WAIT_MS = 1500;

  if (window.autoglance && window.autoglance.site) return;
  let hideStyle = null;
  let timer = null;
  const reveal = () => {
    clearTimeout(timer);
    if (hideStyle) hideStyle.remove();
  };
  const state = (window.autoglance = { site: SITE.site_id, status: "idle", path: null, applied: [], skipped: [] });
  const done = (status) => {
    state.status = status;
    reveal();
    document.dispatchEvent(new CustomEvent("autoglance:done", { detail: state }));
  };

  // ---- locate: kept in step with modal_app/publish/anchors.py -------------
  const SKIP = new Set(["script", "style", "link", "noscript", "template", "meta", "base", "object", "embed", "source", "title"]);
  const NO_TEXT = new Set(["script", "style", "noscript", "template"]);
  const WS = /\s+/g;
  const tagOf = (el) => el.localName.toLowerCase();
  const textOf = (el) => {
    let s = "";
    const walk = (n) => {
      for (const c of n.childNodes) {
        if (c.nodeType === 3) s += c.data;
        else if (c.nodeType === 1 && !NO_TEXT.has(tagOf(c))) walk(c);
      }
    };
    walk(el);
    return s.replace(WS, " ").trim();
  };
  const hash = (s) => {
    let h = 0x811c9dc5;
    for (let i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 0x01000193) >>> 0;
    }
    return h.toString(16).padStart(8, "0");
  };
  const byPath = (path) => {
    let el = document.body;
    for (const [tag, n] of path) {
      let k = 0;
      let hit = null;
      for (const c of el.children) {
        if (tagOf(c) !== tag || SKIP.has(tag)) continue;
        if (k++ === n) {
          hit = c;
          break;
        }
      }
      if (!hit) return null;
      el = hit;
    }
    return el;
  };
  const matches = (el, a) => !!el && tagOf(el) === a.tag && hash(textOf(el)) === a.text_hash;
  const EMPTY = hash("");
  const locate = (a) => {
    if (!document.body) return null;
    if (a.dom_id) {
      const el = document.getElementById(a.dom_id);
      if (matches(el, a)) return el;
    }
    const el = byPath(a.path);
    if (matches(el, a)) return el;
    // The page moved things around: accept a unique exact text match.
    if (a.text_hash === EMPTY) return null;
    let only = null;
    for (const c of document.getElementsByTagName(a.tag)) {
      if (!matches(c, a)) continue;
      if (only) return null;
      only = c;
    }
    return only;
  };

  // ---- which page ----------------------------------------------------------
  const host = location.hostname.toLowerCase().replace(/^www\./, "");
  const hostOk = SITE.hosts.some((h) => h.replace(/^www\./, "") === host);
  const norm = (p) => (p.length > 1 ? p.replace(/\/+$/, "") : p);
  const glob = (pattern) =>
    new RegExp("^" + norm(pattern).split("*").map((s) => s.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join(".*") + "$");
  const path = norm(location.pathname);
  // An exact path beats a pattern; otherwise the first rule wins.
  const rule =
    SITE.pages.find((r) => !r.path.includes("*") && norm(r.path) === path) ||
    SITE.pages.find((r) => r.path.includes("*") && glob(r.path).test(path));

  if (new URLSearchParams(location.search).get("autoglance") === "off") return done("off");
  if (!hostOk) return done("other_host");
  if (!rule) return done("no_page");
  state.path = rule.path;

  // Hide the page until the changes land, so nobody sees the old version
  // flash. Revealed after HIDE_MAX_MS whatever happens.
  hideStyle = document.createElement("style");
  hideStyle.setAttribute("data-autoglance", "");
  hideStyle.textContent = "html{opacity:0!important}";
  (document.head || document.documentElement).appendChild(hideStyle);
  timer = setTimeout(reveal, HIDE_MAX_MS);

  // ---- apply ---------------------------------------------------------------
  const blockIds = (b) => [b.id, ...b.children.flatMap(blockIds)];
  const likes = (b) => [...(b.like ? [b.like] : []), ...b.children.flatMap(likes)];
  const refs = (s) =>
    s.k === "move" || s.k === "clone" ? [s.id, s.after] : s.k === "insert" ? [s.after, ...likes(s.block)] : [s.id];
  const created = (s) => (s.k === "clone" ? Object.values(s.ids) : s.k === "insert" ? blockIds(s.block) : []);

  const patch = rule.patch;
  const find = () => {
    const found = new Map();
    for (const a of patch.anchors) {
      const el = locate(a);
      if (el) found.set(a.id, el);
    }
    return found;
  };

  let ran = false;
  const run = (found) => {
    if (ran) return;
    ran = true;
    for (const [id, el] of found) el.setAttribute("data-ag-id", id);
    const have = new Set(found.keys());
    const steps = [];
    for (const s of patch.plan.steps) {
      const missing = refs(s).filter((id) => !have.has(id));
      if (missing.length) {
        state.skipped.push({ op: s.op, missing });
        continue;
      }
      steps.push(s);
      for (const id of created(s)) have.add(id);
    }
    let status = state.skipped.length ? "partial" : "applied";
    try {
      if (steps.length) APPLY({ keep: [...found.keys()], steps });
      state.applied = steps.map((s) => s.op);
    } catch (e) {
      // apply.js stops at the first step that throws; earlier steps stay.
      state.error = String(e);
      status = "error";
    }
    for (const el of document.querySelectorAll("[data-ag-id]")) el.removeAttribute("data-ag-id");
    done(status);
  };

  // Client-rendered pages fill in after DOMContentLoaded: wait for every
  // anchor up to WAIT_MS, then apply what was found.
  const start = () => {
    let found = find();
    if (found.size === patch.anchors.length) return run(found);
    const deadline = setTimeout(() => {
      obs.disconnect();
      run(find());
    }, WAIT_MS);
    let queued = false;
    const check = () => {
      queued = false;
      found = find();
      if (found.size !== patch.anchors.length) return;
      obs.disconnect();
      clearTimeout(deadline);
      run(found);
    };
    // At most one look per frame, however busy the page is.
    const obs = new MutationObserver(() => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(check);
    });
    obs.observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
  else start();
})();
