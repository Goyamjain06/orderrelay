import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    // The home page shows numbers from ../benchmarks/results.
    fs: { allow: [".."] },
    // `npm run dev` uses the API from Docker Compose, like nginx does.
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
