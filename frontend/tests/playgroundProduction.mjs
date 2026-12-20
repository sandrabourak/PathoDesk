import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { preview } from "vite";

const root = fileURLToPath(new URL("../", import.meta.url));
const artifacts = await readdir(new URL("../dist/", import.meta.url), { recursive: true });
assert(!artifacts.some(name => /playground/i.test(name)));
for (const name of artifacts.filter(name => /\.(?:html|css|js)$/.test(name))) {
  const content = await readFile(new URL(`../dist/${name.replaceAll("\\", "/")}`, import.meta.url), "utf8");
  assert(!/component-playground|save-example|Example saved in this preview|playground-controls|Synthetic case workspace|Example patient registration|name:"(?:microscope|flask-conical)"/i.test(content), name);
}

const server = await preview({ root, preview: { host: "127.0.0.1", port: 0, strictPort: true, proxy: {} } });
try {
  const address = server.httpServer.address();
  assert.equal(address.address, "127.0.0.1");
  const origin = `http://127.0.0.1:${address.port}`;
  const main = await fetch(origin);
  assert.equal(main.status, 200);
  const html = await main.text();
  const route = await fetch(`${origin}/component-playground`, { headers: { Accept: "text/html" } });
  if (route.ok) assert.equal(await route.text(), html, "The production route can only return the regular SPA fallback");
  else assert.equal(route.status, 404);
  const source = await fetch(`${origin}/src/playground/main.tsx`, {
    headers: { Accept: "application/javascript" },
  });
  assert.equal(source.status, 404);
  console.log("The production build and preview exclude the component playground.");
} finally {
  await server.close();
}
