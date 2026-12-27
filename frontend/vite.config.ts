import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "src"),
    },
  },
  server: {
    host: "0.0.0.0",
    port: 5173,
    // Preview traffic arrives via the *.e2b.app proxy host; allow it (and any
    // sandbox preview subdomain) so the iframe can load the dev server.
    allowedHosts: [".e2b.app"],
    proxy: {
      // The browser only ever calls /api on the dev server; Vite proxies to the
      // backend. No credentials or hosts are hard-coded in application code.
      "/api": {
        target: "http://127.0.0.1:8765",
        changeOrigin: true,
      },
    },
  },
});
