import { defineConfig } from "vite";
export default defineConfig({ build: { outDir: "dist-desktop", rollupOptions: { input: "desktop.html" } } });
