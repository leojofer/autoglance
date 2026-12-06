// Runs in the page after collect.js. Embedded players render as an error
// screen in a headless capture and can't play in a snapshot, so each one
// becomes a still <img> in the same box, keeping its data-ag-id.
//
// Called twice. With null: marks every player and returns
// [{key, provider, id}] for Python to look up thumbnails. With {key: url}:
// replaces each marked player with its thumbnail, or a dark poster with a
// play glyph when there is none, and waits for the images to load.
(posters) => {
  const KEY = "data-ag-video";
  const HOSTS = /youtube|youtu\.be|vimeo|wistia|loom|vidyard|videoask/i;

  if (!posters) {
    const found = [];
    const players = [...document.querySelectorAll("iframe, video")].filter((el) =>
      el.tagName === "VIDEO" ? !el.getAttribute("poster") : HOSTS.test(el.src || el.dataset.src || ""));
    players.forEach((el, i) => {
      const src = el.tagName === "VIDEO" ? "" : el.src || el.dataset.src || "";
      const yt = src.match(/(?:youtube(?:-nocookie)?\.com\/embed\/|youtu\.be\/)([\w-]{6,})/);
      const vimeo = src.match(/player\.vimeo\.com\/video\/(\d+)/);
      el.setAttribute(KEY, String(i));
      found.push({
        key: String(i),
        provider: yt ? "youtube" : vimeo ? "vimeo" : el.tagName === "VIDEO" ? "video" : "embed",
        id: yt ? yt[1] : vimeo ? vimeo[1] : null,
      });
    });
    return found;
  }

  const darkPoster = (w, h) => {
    const r = Math.max(18, Math.min(w, h) * 0.09);
    const cx = w / 2, cy = h / 2;
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">` +
      `<rect width="100%" height="100%" fill="#1f2125"/>` +
      `<circle cx="${cx}" cy="${cy}" r="${r}" fill="#ffffff" fill-opacity="0.92"/>` +
      `<path d="M${cx - r * 0.3} ${cy - r * 0.45} L${cx + r * 0.5} ${cy} L${cx - r * 0.3} ${cy + r * 0.45}Z" fill="#1f2125"/>` +
      `</svg>`;
    return "data:image/svg+xml," + encodeURIComponent(svg);
  };
  // A <video> that already shows a frame keeps that frame, unless it is cross-origin.
  const frame = (v) => {
    if (v.tagName !== "VIDEO" || v.readyState < 2 || !v.videoWidth) return null;
    try {
      const c = document.createElement("canvas");
      c.width = v.videoWidth;
      c.height = v.videoHeight;
      c.getContext("2d").drawImage(v, 0, 0);
      return c.toDataURL("image/jpeg", 0.8);
    } catch {
      return null;
    }
  };

  const loads = [];
  for (const el of document.querySelectorAll(`[${KEY}]`)) {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    const w = Math.max(1, Math.round(r.width)), h = Math.max(1, Math.round(r.height));
    const img = document.createElement("img");
    for (const a of ["data-ag-id", "class", "id", "title"]) {
      if (el.hasAttribute(a)) img.setAttribute(a, el.getAttribute(a));
    }
    img.alt = el.getAttribute("title") || "Video";
    img.src = posters[el.getAttribute(KEY)] || frame(el) || darkPoster(w, h);
    // Same box: absolutely placed players fill their wrapper, others keep
    // their width and aspect ratio so they still shrink on narrow screens.
    const fixed = cs.position === "absolute" || cs.position === "fixed";
    const box = fixed
      ? { position: cs.position, top: cs.top, left: cs.left, width: cs.width, height: cs.height }
      : { width: `${w}px`, "max-width": "100%", height: "auto", "aspect-ratio": `${w} / ${h}` };
    const parent = el.parentElement;
    if (fixed && parent && Math.abs(r.width - parent.clientWidth) < 1) box.width = "100%";
    if (fixed && parent && Math.abs(r.height - parent.clientHeight) < 1) box.height = "100%";
    Object.assign(box, {
      display: cs.display === "inline" ? "inline-block" : cs.display,
      margin: cs.margin, "border-radius": cs.borderRadius, "object-fit": "cover", "background-color": "#1f2125",
    });
    for (const [k, v] of Object.entries(box)) img.style.setProperty(k, v);
    el.replaceWith(img);
    loads.push(img.decode().catch(() => {}));
  }
  return Promise.race([Promise.all(loads), new Promise((r) => setTimeout(r, 5000))]).then(() => loads.length);
}
