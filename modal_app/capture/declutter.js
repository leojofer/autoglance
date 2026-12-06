// Runs in the page before collection and screenshots. Hides consent banners,
// popups and floating widgets, and releases the scroll locks they set, so the
// capture shows the page a visitor sees after dismissing them.
() => {
  const OVERLAYS = [
    "#onetrust-consent-sdk", "#CybotCookiebotDialog", "#usercentrics-root", "#didomi-host",
    ".cc-window", "#cookie-law-info-bar", "#truste-consent-track", ".fc-consent-root",
    "[aria-modal='true']", "[role='dialog']", "[role='alertdialog']",
  ].join(",");
  const vh = innerHeight;
  let hidden = 0;
  const hide = (el) => {
    el.style.setProperty("display", "none", "important");
    hidden++;
  };
  for (const el of document.querySelectorAll(OVERLAYS)) if (el.checkVisibility()) hide(el);
  for (const el of document.querySelectorAll("body *")) {
    if (getComputedStyle(el).position !== "fixed" || !el.checkVisibility()) continue;
    const r = el.getBoundingClientRect();
    const topBar = r.top <= 1 && r.height < vh * 0.25;
    if (r.width > 0 && r.height > 0 && !topBar) hide(el);
  }
  for (const el of [document.documentElement, document.body]) {
    const cs = getComputedStyle(el);
    if (cs.overflowY === "hidden") el.style.setProperty("overflow-y", "visible", "important");
    if (cs.position === "fixed") el.style.setProperty("position", "static", "important");
  }
  return hidden;
}
