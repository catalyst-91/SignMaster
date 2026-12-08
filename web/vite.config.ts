import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: fileURLToPath(new URL("../server/signmaster/static/web", import.meta.url)),
    emptyOutDir: true,
    chunkSizeWarningLimit: 1500,
  },
  server: {
    fs: { allow: [".."] },
    proxy: { "/api": { target: "http://localhost:8080", ws: true }, "/player": "http://localhost:8080" },
  },
  test: { environment: "node" },
});
