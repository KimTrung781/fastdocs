import React from "react";
import ReactDOM from "react-dom/client";
import { api } from "./api";
import App from "./App";
import { setLanguage } from "./i18n";
import { setUpMouse } from "./mouse";
import "./styles.css";

setUpMouse();

const show = () =>
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>
  );

// the language is known before the first word is shown
void api
  .language()
  .then(({ language }) => setLanguage(language))
  .catch(() => setLanguage("vi")) // the first page will say what is wrong
  .then(show);
