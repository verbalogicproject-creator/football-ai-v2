import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
  base: "/pack/",
  root: "pack",
  plugins: [react()],
  build: { outDir: "../dist-pack", emptyOutDir: true },
});
