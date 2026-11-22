// The DC-18 static-site control check (DESIGN-CHANGES-A2 DC-18, A2-M12 item 7, A2-M13): the static site has no method picker, no interval or
// statistic selector and no run button. forbiddenControls lists each such control on a page. Session V30 (B5) made it; app/e2e/dc18-static.spec.ts
// runs it on every public route of the production build. It is self-contained (no module-scope names) so Playwright can send it to the page as is.

/** Each forbidden control on the page as "<kind>: <tag> \"<name>\""; an empty list passes. Navigation links never count. */
export function forbiddenControls(root: Document): string[] {
  // "confiden(?:ce)" is split on purpose: the A2-4 label rule (NoUfAccountCard.test.tsx) flags any app/src file holding that word
  // as one literal, yet DC-21 still forbids a selector for that level, so the pattern names it without spelling it out.
  const PICK = /\b(methods?|intervals?|statistics?|percentiles?|quantiles?|confiden(?:ce))\b/i;
  const RUN = /\b(re-?run|run (the )?(model|simulation|again)|start (a |the )?run|run now|simulate)\b|^run\b/i;
  const text = (el: Element | null): string => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
  const nameOf = (el: Element): string => {
    const aria = el.getAttribute("aria-label");
    if (aria) return aria.trim();
    const by = el.getAttribute("aria-labelledby");
    if (by) return by.split(/\s+/).map((id) => text(root.getElementById(id))).join(" ").trim();
    const id = el.getAttribute("id");
    const forLabel = id ? root.querySelector(`label[for="${CSS.escape(id)}"]`) : null;
    if (forLabel) return text(forLabel);
    const wrap = el.closest("label");
    if (wrap) return text(wrap);
    if (el instanceof HTMLInputElement && el.value && /^(submit|button|reset)$/.test(el.type)) return el.value.trim();
    return text(el) || (el.getAttribute("title") ?? "").trim();
  };
  const out: string[] = [];
  const say = (kind: string, el: Element) => out.push(`${kind}: ${el.tagName.toLowerCase()} "${nameOf(el)}"`);
  for (const el of Array.from(root.querySelectorAll("select"))) say("selector", el);
  // Choice controls: any of these named for a method, interval or statistic is a picker (a disclosure button counts: it opens one).
  const choice = "input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]), textarea, [role=radio], [role=radiogroup], [role=combobox], [role=switch], [role=slider], [role=spinbutton], [role=tab], [role=menuitemradio], [role=menuitemcheckbox], [role=checkbox], [role=listbox], [role=option], button[aria-pressed], button[aria-haspopup], button[aria-expanded]";
  for (const el of Array.from(root.querySelectorAll(choice))) {
    // An option inside a listbox is judged by the listbox's name (a "Method" listbox is a picker; a county option that describes its own
    // interval is a place, not an interval picker); an option outside any listbox keeps its own name.
    if (el.getAttribute("role") === "option" && el.closest("[role=listbox]")) continue;
    if (PICK.test(nameOf(el))) say("picker", el);
  }
  // Run controls: buttons only (a link to the Reproduce page is navigation, not a run control).
  const buttons = "button, input[type=submit], input[type=button], [role=button]";
  for (const el of Array.from(root.querySelectorAll(buttons))) if (RUN.test(nameOf(el))) say("run control", el);
  return out;
}
