"""Browser probe: does route identity reach a page's mount trigger after navigate and reload?

Usage: route_identity_probe.py <compiler-repo> <app-with-node_modules> <result.json>
Builds a two-page app with the given compiler's sync_triggers, no model calls.
"""
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

repo, app, result_path = (Path(arg).resolve() for arg in sys.argv[1:4])
sys.path.insert(0, str(repo))
from infrastructure.shared.project.entrypoints import remember_path  # noqa: E402
from infrastructure.stages.frontend.triggers.runtime import sync_triggers  # noqa: E402

UI = {
    "bindings": {"detail.item.name": {"dtype": "string", "constraints": [], "initial": "A", "source": "sample"},
                 "detail.loaded": {"dtype": "string", "constraints": [], "initial": "", "source": "mount"}},
    "elements": {"list-root": {"type": "page", "parent": None, "mode": [], "data": [], "prop": {}},
                 "open": {"type": "button", "parent": "list-root", "mode": [], "data": [], "prop": {"text": "Open B"}},
                 "detail-root": {"type": "page", "parent": None, "mode": [], "data": [], "prop": {}},
                 "title": {"type": "heading", "parent": "detail-root", "mode": ["user_read"], "data": ["detail.item.name"], "prop": {}},
                 "loaded": {"type": "text", "parent": "detail-root", "mode": ["user_read"], "data": ["detail.loaded"], "prop": {}}},
    "pages": {"list": {"name": "List", "route": "/items", "root": "list-root", "images": [], "fixtures": {"default": {}}},
              "detail": {"name": "Detail", "route": "/items/:detailItemName", "root": "detail-root", "images": [], "fixtures": {"default": {}}}},
}
TRIGGERS = {"triggers": {"open-click": {"source": "open", "event": "click"},
                         "detail-mount": {"source": "detail-root", "event": "mount"}}}
SOURCES = {
    ("page", "list", "frontend/src/list.tsx"): 'import type { UiPageProps } from "./ui-runtime";\n'
        'export function Page(_props: UiPageProps) { return <main data-testid="list-root"><button data-testid="open" data-value="B">Open B</button></main>; }\n',
    ("page", "detail", "frontend/src/detail.tsx"): 'import type { UiPageProps } from "./ui-runtime";\n'
        'export function Page({ data }: UiPageProps) { return <main data-testid="detail-root"><h1 data-testid="title">{String(data["detail.item.name"])}</h1>'
        '<p data-testid="loaded">{String(data["detail.loaded"])}</p></main>; }\n',
    ("trigger", "open-click", "frontend/src/triggers/open.ts"): 'import type { UiTriggerContext } from "../ui-runtime";\n'
        'export function handle(context: UiTriggerContext) { context.navigate("detail", { detailItemName: context.input.value ?? "" }); }\n',
    ("trigger", "detail-mount", "frontend/src/triggers/mount.ts"): 'import type { UiTriggerContext } from "../ui-runtime";\n'
        'export function handle(context: UiTriggerContext) { context.update({ "detail.loaded": "loaded:" + String(context.data["detail.item.name"]) }); }\n',
}
MAIN = 'import { createRoot } from "react-dom/client";\nimport { App } from "./App";\ncreateRoot(document.getElementById("root")!).render(<App />);\n'
PROBE = '''import { chromium } from "playwright";
const base = process.argv[2], out = {};
const browser = await chromium.launch();
const page = await browser.newPage();
const errors = []; page.on("pageerror", e => errors.push(e.message));
const read = async () => ({ url: new URL(page.url()).pathname, title: await page.getByTestId("title").textContent(),
  loaded: await page.getByTestId("loaded").textContent() });
await page.goto(base + "/items"); await page.getByTestId("open").click();
await page.waitForURL("**/items/B"); await page.waitForTimeout(300); out.navigate = await read();
await page.goto(base + "/items/C"); await page.waitForTimeout(300); out.reload = await read();
out.errors = errors; console.log(JSON.stringify(out)); await browser.close();
'''

with tempfile.TemporaryDirectory(prefix="route-probe-", dir="/private/tmp") as work:
    root = Path(work)
    (root / "frontend/src/triggers").mkdir(parents=True)
    (root / ".arc").mkdir()
    (root / "node_modules").symlink_to(app / "node_modules")
    (root / "frontend/node_modules").symlink_to(app / "frontend/node_modules")
    for name in ("index.html", "tsconfig.json"):
        shutil.copy(app / "frontend" / name, root / "frontend" / name)
    (root / "frontend/vite.config.ts").write_text('import { defineConfig } from "vite";\nimport react from "@vitejs/plugin-react";\nexport default defineConfig({ plugins: [react()] });\n')
    (root / "frontend/src/main.tsx").write_text(MAIN)
    for (kind, identity, relative), source in SOURCES.items():
        (root / relative).write_text(source)
        remember_path(root, kind, identity, relative)
    sync_triggers(root, UI, TRIGGERS, {"apis": {}}, list(TRIGGERS["triggers"]))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    server = subprocess.Popen(["node", str(app / "node_modules/vite/bin/vite.js"), "--host", "127.0.0.1", "--port", str(port), "--strictPort"],
        cwd=root / "frontend", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(3)
        (root / "probe.mjs").write_text(PROBE)
        run = subprocess.run(["node", str(root / "probe.mjs"), f"http://127.0.0.1:{port}"], cwd=root,
            capture_output=True, text=True, timeout=120, env={"NODE_PATH": str(app / "node_modules"), "PATH": __import__("os").environ["PATH"]})
    finally:
        server.terminate()
        server.wait(timeout=10)
    if run.returncode:
        raise SystemExit(run.stderr)
    observed = json.loads(run.stdout.strip().splitlines()[-1])
    result = {"compiler": str(repo), "observed": observed,
        "navigate_identity_ok": observed["navigate"]["loaded"] == "loaded:B",
        "reload_identity_ok": observed["reload"]["loaded"] == "loaded:C"}
    result_path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
