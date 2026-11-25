// Browser entry point that loads the Atlas tokens and bundled fonts, then mounts the routed App into the root element.
// Session 09; fonts come from @fontsource through tokens.css, so no request leaves the app for Google Fonts.
import "./kit/tokens.css";
import "./kit/components.css";
import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import App from "./App";
import { setStaticLatest } from "./data/defaultRun";
import { APP_BASENAME } from "./routes/basename";
import { installFigmaMode } from "./figma/install";
import { enableStudy } from "./study/entry";
import { applyStoredTheme } from "./kit/theme";

// Session F1: the FIGMA PIXEL GATE bootstrap exists only in `vite build --mode figma`; other builds fold this away.
if (import.meta.env.MODE === "figma") installFigmaMode();
// Team lead 2026-11-25: the remembered Light, Dark or System choice is applied before the first render (figma mode keeps its own).
else applyStoredTheme();

const study = import.meta.env.MODE === "figma" && enableStudy();
const Study = study ? lazy(() => import("./study/Study")) : null;
if (study) document.documentElement.dataset.studyActive = "";

const rootElement = document.getElementById("root");
if (!rootElement) throw new Error("Root element #root is missing from index.html");

const app = (
  <StrictMode>
    <BrowserRouter basename={APP_BASENAME}>
      <App />
      {Study && <Suspense fallback={null}><Study /></Suspense>}
    </BrowserRouter>
  </StrictMode>
);

// Session V27 (static adapter, D-4.12): the judged static build reads the published site's index first (lazy chunk), so pages
// without ?run_hash= open the latest published run; every other build renders at once (the branch folds away, adding no bytes).
if (import.meta.env.MODE === "static") {
  // Gate audit 5.7 (b): a run page needs the lazy V09 validator after its run file; start it with the index, not after it.
  if (location.pathname.startsWith(`${import.meta.env.BASE_URL}fl/`)) void import("./api/validate");
  void import("./data/staticSource")
    .then((s) => s.boot(setStaticLatest))
    .finally(() => createRoot(rootElement).render(app));
} else createRoot(rootElement).render(app);
