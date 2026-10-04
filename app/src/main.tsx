// Browser entry point that loads the Atlas tokens and bundled fonts, then mounts the routed App into the root element.
// Session 09; fonts come from @fontsource through tokens.css, so no request leaves the app for Google Fonts.
import "./kit/tokens.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import App from "./App";

const rootElement = document.getElementById("root");
if (!rootElement) throw new Error("Root element #root is missing from index.html");

createRoot(rootElement).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
