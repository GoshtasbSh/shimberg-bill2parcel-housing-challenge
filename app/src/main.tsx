// Browser entry point that loads the Atlas tokens and bundled fonts, then mounts the routed App into the root element.
// Session 09; fonts come from @fontsource through tokens.css, so no request leaves the app for Google Fonts.
import "./kit/tokens.css";
import "./kit/components.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import App from "./App";
import { installFigmaMode } from "./figma/install";

// Session F1: the FIGMA PIXEL GATE bootstrap exists only in `vite build --mode figma`; other builds fold this away.
if (import.meta.env.MODE === "figma") installFigmaMode();

const rootElement = document.getElementById("root");
if (!rootElement) throw new Error("Root element #root is missing from index.html");

createRoot(rootElement).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
