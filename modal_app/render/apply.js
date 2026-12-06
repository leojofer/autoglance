// Runs in the snapshot via page.evaluate. Executes a plan from plan.py and
// returns the box of every remaining node, in document coordinates.
(plan) => {
  const ID = "data-ag-id";
  const q = (id) => {
    const el = document.querySelector(`[${ID}="${id}"]`);
    if (!el) throw new Error(`no element ${id}`);
    return el;
  };

  // Only tree nodes stay addressable, so new ids can't collide with stray ones.
  const keep = new Set(plan.keep);
  for (const el of document.querySelectorAll(`[${ID}]`)) {
    if (!keep.has(el.getAttribute(ID))) el.removeAttribute(ID);
  }

  // Clones copy the page as captured, whatever other steps do to the source.
  const pristine = new Map();
  for (const s of plan.steps) if (s.k === "clone") pristine.set(s.op, q(s.id).cloneNode(true));

  // The element that actually holds the text: walk down single-child wrappers.
  const holder = (el) => {
    for (;;) {
      const ownText = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
      if (el.children.length !== 1 || ownText) return el;
      el = el.children[0];
    }
  };
  const setCss = (el, css) => {
    for (const [k, v] of Object.entries(css)) el.style.setProperty(k, v, "important");
  };
  const restyle = (el, box, textCss) => {
    setCss(el, box);
    for (const e of [el, ...el.querySelectorAll("*")]) setCss(e, textCss);
  };

  // A placed node lines up with its anchor: centred under a centred anchor,
  // else on the same left edge. Flex and grid parents place children themselves.
  const place = (el, anchorId) => {
    const anchor = q(anchorId);
    anchor.after(el);
    const parent = el.parentElement;
    if (/flex|grid/.test(getComputedStyle(parent).display)) return;
    const a = anchor.getBoundingClientRect();
    const p = parent.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    if (Math.abs(r.left - a.left) < 1 && Math.abs(r.width - a.width) < 1) return;
    if (Math.abs((a.left + a.right) / 2 - (p.left + p.right) / 2) < 2) {
      el.style.setProperty("display", "block", "important");
      el.style.setProperty("width", "fit-content", "important");
      el.style.setProperty("margin-left", "auto", "important");
      el.style.setProperty("margin-right", "auto", "important");
    } else {
      const ml = parseFloat(getComputedStyle(el).marginLeft) || 0;
      el.style.setProperty("margin-left", `${ml + a.left - r.left}px`, "important");
    }
  };

  const build = (b) => {
    const el = document.createElement(b.tag);
    if (b.like) {
      const cls = q(b.like).getAttribute("class");
      if (cls) el.setAttribute("class", cls);
    }
    el.setAttribute(ID, b.id);
    if (b.href) el.setAttribute("href", b.href);
    if (b.text) el.textContent = b.text;
    for (const c of b.children) el.appendChild(build(c));
    for (const [k, v] of Object.entries(b.box)) el.style.setProperty(k, v);
    for (const e of [el, ...el.querySelectorAll("*")]) setCss(e, b.textCss);
    return el;
  };

  for (const s of plan.steps) {
    switch (s.k) {
      case "text":
        holder(q(s.id)).textContent = s.text;
        break;
      case "style":
        restyle(q(s.id), s.box, s.textCss);
        break;
      case "move":
        place(q(s.id), s.after);
        break;
      case "clone": {
        const el = pristine.get(s.op).cloneNode(true);
        for (const e of [el, ...el.querySelectorAll("*")]) {
          e.removeAttribute("id");
          const old = e.getAttribute(ID);
          if (old !== null && s.ids[old]) e.setAttribute(ID, s.ids[old]);
          else e.removeAttribute(ID);
        }
        if (s.text !== null) holder(el).textContent = s.text;
        restyle(el, s.box, s.textCss);
        place(el, s.after);
        break;
      }
      case "insert":
        place(build(s.block), s.after);
        break;
      case "remove":
        q(s.id).remove();
        break;
      default:
        throw new Error(`unknown step ${s.k}`);
    }
  }

  const boxes = {};
  for (const el of document.querySelectorAll(`[${ID}]`)) {
    const r = el.getBoundingClientRect();
    boxes[el.getAttribute(ID)] = { x: r.x + scrollX, y: r.y + scrollY, w: r.width, h: r.height };
  }
  const page = {
    w: document.documentElement.clientWidth,
    h: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight),
  };
  return { boxes, page };
}
