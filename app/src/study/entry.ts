// Load the instrument only on the fixture build and only in an opted-in tab.
const key = "b2p.study.v1";

export function enableStudy(): boolean {
  if (document.documentElement.hasAttribute("data-figma-gate")) return false;
  const flag = new URLSearchParams(window.location.search).get("study");
  try {
    if (flag === "0") {
      sessionStorage.removeItem(key);
      return false;
    }
    if (flag === "1" && sessionStorage.getItem(key) === null) {
      sessionStorage.setItem(key, '{"version":1,"events":[]}');
    }
    return sessionStorage.getItem(key) !== null;
  } catch {
    return false;
  }
}
