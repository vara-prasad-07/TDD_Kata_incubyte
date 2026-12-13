import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
export default defineConfig({
  publicDir: "public/assets",
  plugins: [react(), tailwindcss()],
  server: { proxy: { "/api": process.env.IRL_API || "http://127.0.0.1:8000" } },
  test: {
    environment: "jsdom",
    coverage: {
      include: ["src/**/*.{js,jsx}"],
      reportsDirectory: "reports/coverage",
      reporter: ["text", "html"],
      thresholds: { lines: 75 },
    },
  },
});
