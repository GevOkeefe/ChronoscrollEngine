import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { applyReader, readerStore } from "./reader";
import "./styles.css";

applyReader(readerStore.read()); // before the first paint, so there is no flash

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
