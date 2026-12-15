import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Served by the FastAPI backend at /console/ (product/backend/app/main.py). Dev server proxies the API.
export default defineConfig({
  base: "/console/",
  plugins: [react()],
  server: { port: 5173, proxy: { "/v1": { target: "http://localhost:8000", ws: true }, "/api": "http://localhost:8000" } },
  build: { outDir: "dist", sourcemap: false },
});
