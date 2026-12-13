import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
export default defineConfig(({ mode }) => {
  const { IRL_API } = loadEnv(mode, process.cwd(), "IRL_");
  const target = new URL(IRL_API || "http://127.0.0.1:8000");
  if (
    !["http:", "https:"].includes(target.protocol) ||
    target.href !== target.origin + "/"
  ) {
    throw new Error(
      "IRL_API must be an HTTP(S) origin without a path or credentials",
    );
  }
  const proxy = { "/api": { target: target.origin, changeOrigin: true } };
  return {
    publicDir: "public/assets",
    plugins: [
      react(),
      tailwindcss(),
      {
        name: "netlify-redirects",
        apply: "build",
        generateBundle() {
          // Docker serves the SPA and API together without a Netlify proxy.
          if (!IRL_API) return;
          this.emitFile({
            type: "asset",
            fileName: "_redirects",
            source: `/api/*  ${target.origin}/api/:splat  200\n/*  /index.html  200\n`,
          });
        },
      },
    ],
    server: { proxy },
    preview: { proxy },
    test: {
      environment: "jsdom",
      coverage: {
        include: ["src/**/*.{js,jsx}"],
        reportsDirectory: "reports/coverage",
        reporter: ["text", "html"],
        thresholds: { lines: 75 },
      },
    },
  };
});
