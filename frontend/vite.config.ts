import { defineConfig } from "vite";

export default defineConfig({
  plugins: [{
    name: "pathodesk-component-playground",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use("/component-playground", async (request, response, next) => {
        if (request.method !== "GET" || !/^\/?(?:\?.*)?$/.test(request.url ?? "")) return next();
        try {
          const html = await server.transformIndexHtml("/component-playground", `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>PathoDesk component playground</title></head>
<body><div id="root"></div><script type="module" src="/src/playground/main.tsx"></script></body></html>`);
          response.setHeader("Content-Type", "text/html; charset=utf-8");
          response.setHeader("Cache-Control", "no-store");
          response.end(html);
        } catch (error) {
          next(error);
        }
      });
    },
  }],
  server: {
    host: "127.0.0.1",
    port: Number(process.env.PATHODESK_WEB_PORT ?? 5173),
    strictPort: true,
    proxy: { "/api": `http://127.0.0.1:${Number(process.env.PATHODESK_API_PORT ?? 8000)}` },
  },
});
