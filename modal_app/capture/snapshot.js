// Runs in the page via page.evaluate after collect.js stamped data-ag-id.
// Returns a static copy of the DOM: styles inlined from the CSSOM, URLs made
// absolute, scripts and handlers removed. Stylesheets the CSSOM won't expose
// (cross-origin) come back as `pending` placeholders for Python to fetch.
() => {
  const base = document.baseURI;
  const abs = (u, from = base) => {
    try {
      return new URL(u, from).href;
    } catch {
      return u;
    }
  };
  const fixCssUrls = (css, from) =>
    css.replace(/url\(\s*(['"]?)([^'")]+)\1\s*\)/g, (m, q, u) =>
      u.startsWith("data:") ? m : `url("${abs(u, from)}")`);

  const sheets = [...document.styleSheets];
  sheets.forEach((s, i) => s.ownerNode && s.ownerNode.setAttribute("data-ag-sheet", String(i)));
  const clone = document.documentElement.cloneNode(true);
  sheets.forEach((s) => s.ownerNode && s.ownerNode.removeAttribute("data-ag-sheet"));

  // Pin each image to the file the browser picked (lazy loaders often leave
  // it in currentSrc only), so render asks for a URL the asset bundle has.
  const liveImgs = document.querySelectorAll("img");
  clone.querySelectorAll("img").forEach((img, i) => {
    const src = liveImgs[i] && liveImgs[i].currentSrc;
    if (src) {
      img.setAttribute("src", src);
      img.removeAttribute("srcset");
      img.removeAttribute("sizes");
    }
  });

  // Prefer each sheet's original text: the CSSOM serializes a shorthand set
  // from var() (`font: var(--title)`) as empty longhands, losing the rule.
  // Linked sheets are fetched by Python; the CSSOM text is the fallback when
  // that fetch fails, and the only source for rules a script inserted.
  const pending = [];
  const cssomText = (s) => {
    try {
      return fixCssUrls([...s.cssRules].map((r) => r.cssText).join("\n"), s.href || base);
    } catch {
      return "";
    }
  };
  const sheetText = (s, i) => {
    if (s.href) {
      pending.push({ key: `/*ag-sheet-${i}*/`, href: s.href, fallback: cssomText(s) });
      return `/*ag-sheet-${i}*/`;
    }
    const own = s.ownerNode && s.ownerNode.tagName === "STYLE" ? s.ownerNode.textContent : "";
    let ruleCount = 0;
    try {
      ruleCount = s.cssRules.length;
    } catch {}
    // A CSS-in-JS sheet fills an empty <style> through insertRule.
    return own.trim() && ruleCount > 0 ? fixCssUrls(own, base) : cssomText(s);
  };

  for (const el of clone.querySelectorAll("[data-ag-sheet]")) {
    const i = +el.getAttribute("data-ag-sheet");
    const s = sheets[i];
    const style = document.createElement("style");
    if (s.media && s.media.mediaText) style.setAttribute("media", s.media.mediaText);
    style.textContent = s.disabled ? "" : sheetText(s, i);
    el.replaceWith(style);
  }
  // Remaining <link rel=stylesheet> are ones the CSSOM never loaded.
  for (const el of clone.querySelectorAll("link")) {
    const rel = (el.getAttribute("rel") || "").toLowerCase();
    if (!rel.includes("icon")) el.remove();
    else el.setAttribute("href", abs(el.getAttribute("href")));
  }
  const head = clone.querySelector("head") || clone;
  for (const s of document.adoptedStyleSheets || []) {
    const style = document.createElement("style");
    style.textContent = fixCssUrls([...s.cssRules].map((r) => r.cssText).join("\n"), base);
    head.appendChild(style);
  }

  clone.querySelectorAll("script, noscript, template, base, object, embed, meta[http-equiv]").forEach((e) => e.remove());

  const URL_ATTRS = ["src", "href", "poster", "action", "data"];
  for (const el of clone.querySelectorAll("*")) {
    for (const a of [...el.attributes]) {
      const name = a.name.toLowerCase();
      if (name.startsWith("on") || name === "srcdoc") el.removeAttribute(a.name);
      else if (URL_ATTRS.includes(name)) {
        if (/^\s*javascript:/i.test(a.value)) el.removeAttribute(a.name);
        else if (!a.value.startsWith("#") && !a.value.startsWith("data:")) el.setAttribute(a.name, abs(a.value));
      } else if (name === "srcset") {
        el.setAttribute(name, a.value.split(",").map((part) => {
          const [u, ...rest] = part.trim().split(/\s+/);
          return [abs(u), ...rest].join(" ");
        }).join(", "));
      } else if (name === "style") {
        el.setAttribute(name, fixCssUrls(a.value, base));
      } else if (name === "loading") {
        el.removeAttribute(a.name);
      }
    }
  }
  clone.querySelectorAll("source[srcset]").forEach((s) => s.closest("picture") && s.remove());

  const meta = document.createElement("meta");
  meta.setAttribute("charset", "utf-8");
  head.prepend(meta);
  return { html: "<!doctype html>\n" + clone.outerHTML, pending };
}
