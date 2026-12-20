import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

export default defineConfig({
  plugins: [react()],
  build: { rollupOptions: { input: { home: fileURLToPath(new URL("./index.html", import.meta.url)), studio: fileURLToPath(new URL("./simple.html", import.meta.url)), classic: fileURLToPath(new URL("./classic.html", import.meta.url)) } } },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
