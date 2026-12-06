// Runs in the page via page.evaluate. Walks the DOM, keeps visible elements,
// stamps each with data-ag-id, and returns them as a flat list in document
// order. Classification happens in Python (tree.py), not here.
() => {
  const SKIP = new Set([
    "SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "HEAD", "META", "LINK", "TITLE", "BASE",
  ]);
  // Replaced or interactive elements: always their own node, never descended
  // into for text merging.
  const ATOMIC = new Set([
    "A", "BUTTON", "IMG", "SVG", "INPUT", "SELECT", "TEXTAREA", "VIDEO", "IFRAME",
    "PICTURE", "CANVAS", "LABEL", "SUMMARY",
  ]);
  const LEAF = new Set(["SVG", "IMG", "VIDEO", "IFRAME", "CANVAS", "SELECT", "TEXTAREA"]);
  const ATTRS = ["href", "src", "alt", "type", "placeholder", "aria-label", "name"];
  const viewportW = document.documentElement.clientWidth;

  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  const colorCache = new Map();
  // Computed colors can be oklch(), lab(), color(...): let the browser
  // rasterize them so Python only ever sees rgba().
  const rgba = (c) => {
    if (!c || c === "transparent" || c === "rgba(0, 0, 0, 0)") return null;
    if (colorCache.has(c)) return colorCache.get(c);
    ctx.clearRect(0, 0, 1, 1);
    ctx.fillStyle = "#000";
    ctx.fillStyle = c;
    ctx.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
    const out = a === 0 ? null : `rgba(${r},${g},${b},${+(a / 255).toFixed(3)})`;
    colorCache.set(c, out);
    return out;
  };

  const hidden = (cs) =>
    cs.display === "none" || cs.visibility === "hidden" || cs.visibility === "collapse" ||
    parseFloat(cs.opacity) === 0;

  // An inline element whose whole subtree is inline text reads as part of its
  // parent's text (<p>Save <strong>50%</strong> today</p>).
  const isInlineText = (el) => {
    const tag = el.tagName.toUpperCase();
    if (ATOMIC.has(tag) || SKIP.has(tag)) return false;
    const cs = getComputedStyle(el);
    if (cs.display !== "inline" || hidden(cs)) return false;
    for (const c of el.children) if (!isInlineText(c)) return false;
    return true;
  };

  const collapse = (s) => s.replace(/\s+/g, " ").trim();

  const ownText = (el) => {
    let s = "";
    for (const c of el.childNodes) {
      if (c.nodeType === Node.TEXT_NODE) s += c.textContent;
      else if (c.nodeType === Node.ELEMENT_NODE && c.tagName === "BR") s += " ";
      else if (c.nodeType === Node.ELEMENT_NODE && isInlineText(c)) s += c.textContent;
    }
    return collapse(s);
  };

  const out = [];
  let next = 0;
  const sx = window.scrollX, sy = window.scrollY;

  const walk = (el, parent) => {
    const tag = el.tagName.toUpperCase();
    if (SKIP.has(tag)) return;
    const cs = getComputedStyle(el);
    // A display: contents wrapper has no box of its own, so checkVisibility
    // says false, but its children render. Pass straight through it.
    if (cs.display === "contents") {
      for (const c of el.children) walk(c, parent);
      return;
    }
    if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return;
    const r = el.getBoundingClientRect();
    const box = { x: r.left + sx, y: r.top + sy, w: r.width, h: r.height };
    const visible = r.width >= 2 && r.height >= 2 && box.x + box.w > 0 && box.x < viewportW &&
      box.y + box.h > 0;
    let id = parent;
    if (visible && !(parent !== null && isInlineText(el))) {
      id = `n${next++}`;
      el.setAttribute("data-ag-id", id);
      const attrs = {};
      for (const a of ATTRS) {
        const v = el.getAttribute(a);
        if (v !== null && v !== "") attrs[a] = a === "href" || a === "src" ? el[a] || v : v;
      }
      if (tag === "IMG" && el.currentSrc) attrs.src = el.currentSrc;
      out.push({
        id,
        parent,
        tag: el.tagName.toLowerCase(),
        aria_role: el.getAttribute("role"),
        text: LEAF.has(tag) ? "" : ownText(el),
        attrs,
        box,
        style: {
          color: rgba(cs.color),
          background: rgba(cs.backgroundColor),
          font_family: cs.fontFamily,
          font_size: parseFloat(cs.fontSize) || 0,
          font_weight: parseInt(cs.fontWeight, 10) || 400,
          line_height: cs.lineHeight,
          radius: cs.borderTopLeftRadius,
        },
      });
    }
    if (LEAF.has(tag)) return;
    for (const c of el.children) walk(c, id);
  };

  walk(document.body, null);
  return out;
}
