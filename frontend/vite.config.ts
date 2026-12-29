import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import app from "../package.json";

const API = "http://127.0.0.1:8765";
const DEV_PAGE_ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"];

// In dev, Vite serves the UI on 5173 and forwards /api to the Python backend.
// In production, the backend serves the built files itself, so there is no proxy.
export default defineConfig({
  plugins: [react()],
  define: { __APP_VERSION__: JSON.stringify(app.version) },
  // Inline PostCSS config (we use plain CSS): stops Vite from picking up a stray
  // postcss.config.js from a parent folder such as the user's home directory.
  css: { postcss: { plugins: [] } },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: API,
        changeOrigin: true, // the backend only answers requests addressed to itself (Host check)
        configure: (proxy) => {
          // The backend refuses data-changing requests whose Origin is not its own address.
          // Requests from the dev page get that address; anything else is passed on untouched,
          // so a hostile site is still refused in dev.
          proxy.on("proxyReq", (proxyReq) => {
            if (DEV_PAGE_ORIGINS.includes(String(proxyReq.getHeader("origin")))) proxyReq.setHeader("origin", API);
          });
        },
      },
    },
  },
});
