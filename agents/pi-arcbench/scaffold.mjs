import { mkdir, readdir, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";

const output = resolve(process.argv[2] ?? ".");
if ((await readdir(output)).length) {
  throw new Error("Scaffold requires an empty output directory");
}

const files = {
  "frontend/package.json": {
    private: true,
    type: "module",
    scripts: { build: "node build.mjs" },
  },
  "backend/package.json": {
    private: true,
    type: "module",
    scripts: { start: "node server.mjs" },
  },
  "frontend/build.mjs": `import { cp, rm } from "node:fs/promises";

await rm(new URL("./dist/", import.meta.url), { recursive: true, force: true });
await cp(new URL("./site/", import.meta.url), new URL("./dist/", import.meta.url), { recursive: true });
`,
  "frontend/site/index.html": `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Application</title>
    <link rel="stylesheet" href="/styles.css">
  </head>
  <body>
    <main id="app"></main>
    <script type="module" src="/app.js"></script>
  </body>
</html>
`,
  "frontend/site/app.js": "// Implement the application here.",
  "frontend/site/styles.css": `[hidden] { display: none !important; }
body { margin: 0; font: 1rem/1.5 system-ui, sans-serif; }
button, input, select, textarea { font: inherit; }
img { max-width: 100%; }
`,
  "backend/server.mjs": `import { readFile, realpath, stat } from "node:fs/promises";
import { createServer } from "node:http";
import { extname, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const root = await realpath(fileURLToPath(new URL("../frontend/dist/", import.meta.url)));
const mime = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".svg": "image/svg+xml",
  ".webp": "image/webp",
};

createServer(async (request, response) => {
  if (request.method !== "GET" && request.method !== "HEAD") {
    response.writeHead(405, { Allow: "GET, HEAD" }).end();
    return;
  }
  try {
    const pathname = decodeURIComponent(new URL(request.url, "http://localhost").pathname);
    if (pathname === "/api" || pathname.startsWith("/api/")) {
      response.writeHead(404).end();
      return;
    }
    let file = resolve(root, "." + pathname);
    if (!extname(file) && !(await stat(file).catch(() => undefined))?.isFile()) {
      file = resolve(root, "index.html");
    }
    file = await realpath(file);
    if (!file.startsWith(root + sep)) {
      response.writeHead(404).end();
      return;
    }
    const body = await readFile(file);
    response.writeHead(200, { "Content-Type": mime[extname(file)] ?? "application/octet-stream" });
    response.end(request.method === "HEAD" ? undefined : body);
  } catch (error) {
    const missing = error.code === "ENOENT" || error.code === "EISDIR";
    response.writeHead(missing ? 404 : error instanceof URIError ? 400 : 500).end();
  }
}).listen(Number(process.env.PORT ?? 3000), "0.0.0.0");
`,
};

await mkdir(join(output, "frontend", "site"), { recursive: true });
await mkdir(join(output, "backend"));
await Promise.all(
  Object.entries(files).map(([file, data]) =>
    writeFile(
      join(output, file),
      typeof data === "string" ? data : JSON.stringify(data, null, 2) + "\n",
      { flag: "wx" },
    ),
  ),
);
