import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { setUpMouse } from "./mouse";
import "./styles.css";

setUpMouse();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
