import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The dev server listens on loopback only and forwards /api to the Control
// Plane (crates/control-plane, default 127.0.0.1:8090), so the UI and the API
// share one origin and need no CORS.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": "http://127.0.0.1:8090" },
  },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true },
  build: { sourcemap: false },
  test: { environment: "jsdom" },
});
