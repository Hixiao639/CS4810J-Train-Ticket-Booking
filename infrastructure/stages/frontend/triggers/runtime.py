"""Step 12 lowering: bind each DOM trigger to its implementation.

Compiler-owned TypeScript strings provide UI state, canonical API calls, navigation,
and event registration. The model implements each trigger's business logic; the
compiler activates only the triggers accepted or currently being implemented."""

from hashlib import sha256
import json

from infrastructure.stages.frontend.ui.design import page_variables
from infrastructure.stages.frontend.ui.runtime import UI_RUNTIME
from infrastructure.shared.project.entrypoints import import_path, implementation_entrypoint, selected_path, remember_path
from infrastructure.utils.files import save_text
from infrastructure.shared.project.routes import runtime_route

TRIGGER_REGISTRY = "frontend/src/ui-triggers.ts"
API_CLIENT = "frontend/src/ui-api.ts"


def prepare_trigger_paths(output, identities):
    """Reserve writable targets so one edits list can implement a complete requirement."""
    paths = {}
    for tid in sorted(identities):
        relative = selected_path(output, "trigger", tid)
        if relative is None:
            relative = "frontend/src/triggers/trigger-" + sha256(tid.encode()).hexdigest()[:16] + ".ts"
            remember_path(output, "trigger", tid, relative)
        paths[tid] = relative
    return paths

CLIENT_SOURCE = '''
export async function callApi(apiId: string, request: UiApiRequest = {}): Promise<UiApiResponse> {
  const signature = catalog[apiId];
  if (!signature) throw new Error(`Unknown backend API: ${apiId}`);
  const path = signature.path.replace(/:([A-Za-z_][A-Za-z0-9_]*)/g, (_, key: string) => {
    if (request.params?.[key] == null) throw new Error(`Missing route parameter: ${key}`);
    return encodeURIComponent(String(request.params[key]));
  });
  const url = new URL(path, window.location.origin);
  for (const [key, value] of Object.entries(request.query ?? {})) {
    if (value == null) continue;
    for (const item of Array.isArray(value) ? value : [value]) url.searchParams.append(key, String(item));
  }
  const headers = new Headers(request.headers);
  headers.delete("cookie"); headers.delete("set-cookie");
  const init: RequestInit = { method: signature.method, credentials: request.credentials ?? "same-origin", headers };
  if (signature.method !== "GET") {
    headers.set("content-type", "application/json");
    init.body = JSON.stringify(request.body ?? {});
  }
  const response = await fetch(url, init);
  const body = response.status === 204 ? null : await response.json();
  return { status: response.status, body, headers: Object.fromEntries(response.headers.entries()) };
}
'''

APP_SOURCE = '''
const normalizedBinding = (value: string) => value.replace(/[^a-zA-Z0-9]/g, "").toLowerCase();
const routeVariable = (page: { variables: string[] }, name: string) => {
  const keys = page.variables.filter(key => normalizedBinding(key) === normalizedBinding(name));
  return keys.length === 1 ? keys[0] : undefined;
};
function routeMatch(path: string) {
  const actual = path.split("/").filter(Boolean);
  const ordered = [...pages].sort((a, b) =>
    b.route.split("/").filter(part => part && !part.startsWith(":")).length -
    a.route.split("/").filter(part => part && !part.startsWith(":")).length);
  for (const page of ordered) {
    const pattern = page.route.split("/").filter(Boolean);
    if (pattern.length !== actual.length) continue;
    const params: Record<string, string> = {};
    if (pattern.every((part, index) => {
      if (!part.startsWith(":")) return part === actual[index];
      try { params[part.slice(1)] = decodeURIComponent(actual[index]); return true; }
      catch { return false; }
    })) return { page, params };
  }
}
function routeData(path: string) {
  const matched = routeMatch(path);
  const patch: Record<string, unknown> = {};
  if (!matched || initialPageData(matched.page.id, defaults) !== defaults) return patch;
  for (const [name, value] of Object.entries(matched.params)) {
    const key = routeVariable(matched.page, name);
    if (key) patch[key] = value;
  }
  return patch;
}
export function App() {
  const [data, setData] = useState<Record<string, unknown>>(() => ({ ...defaults, ...routeData(window.location.pathname) }));
  const live = useRef(data);
  const host = useRef<HTMLDivElement>(null);
  const [navigation, setNavigation] = useState(0);
  const entered = useRef("");
  const epoch = useRef(0);
  const route = window.location.pathname;
  const selected = routeMatch(route)?.page;
  const pageId = selected?.id ?? "";
  const display = initialPageData(pageId, data);
  const fixture = display !== data;

  const update = (patch: Record<string, unknown>) => {
    live.current = { ...live.current, ...patch };
    setData(live.current);
  };
  const navigate = (id: string, params: Record<string, string> = {}) => {
    const page = pages.find(item => item.id === id);
    if (!page) throw new Error(`Unknown page: ${id}`);
    epoch.current += 1;
    const path = page.route.replace(/:([A-Za-z_][A-Za-z0-9_]*)/g, (_, name: string) => {
      if (params[name] != null) return encodeURIComponent(params[name]);
      const key = routeVariable(page, name);
      if (!key || live.current[key] == null) throw new Error(`No unique state binding for route parameter: ${name}`);
      return encodeURIComponent(String(live.current[key]));
    });
    window.history.pushState({}, "", path);
    // The URL is the target page's identity; explicit params must reach its mount triggers.
    update(routeData(path));
    setNavigation(value => value + 1);
  };
  const invoke = async (trigger: Trigger, input: UiTriggerContext["input"]) => {
    const handler = handlers[trigger.id];
    if (!handler) return;
    let started = epoch.current;
    const context: UiTriggerContext = {
      get data() { return live.current; }, input,
      params: routeMatch(window.location.pathname)?.params ?? {},
      trigger: { id: trigger.id, source: trigger.source, event: trigger.event },
      update: patch => {
        if (started === epoch.current) update(patch);
      },
      navigate: (id, params) => {
        if (started === epoch.current) { navigate(id, params); started = epoch.current; }
      },
      api: (id, request) => {
        return callApi(id, request);
      },
    };
    await handler(context);
  };
  const report = (error: unknown) => { setTimeout(() => { throw error; }, 0); };
  const capture = (kind: string, event: SyntheticEvent) => {
    if (!fixture && (kind === "input" || kind === "change")) syncInput(event.target, inputBindings, update);
    if (kind === "submit") event.preventDefault();
    if (fixture) return;
    let target = event.target instanceof Element ? event.target : null;
    const sources: string[] = [];
    const sourceElements = new Map<string, Element>();
    while (target && target !== event.currentTarget) {
      const id = target.getAttribute("data-testid");
      if (id) { sources.push(id); sourceElements.set(id, target); }
      target = target.parentElement;
    }
    const matches = sources.flatMap(source => triggers.filter(trigger => trigger.source === source && trigger.event === kind));
    if (matches.length && ["click", "submit", "keydown"].includes(kind)) event.preventDefault();
    // An in-app link written as href={`/items/${title}`} leaves a title's "?" or "#"
    // unencoded, and the browser then cuts the path there. Match the raw attribute
    // against the routes and navigate with encoded parameters instead.
    const anchor = kind === "click" && !matches.length && event.target instanceof Element
      ? event.target.closest("a[href]") : null;
    const raw = anchor?.getAttribute("href") ?? "";
    const mouse = event as unknown as MouseEvent;
    if (anchor && raw.startsWith("/") && !raw.startsWith("//") && !anchor.getAttribute("target")
        && !mouse.metaKey && !mouse.ctrlKey && !mouse.shiftKey && !mouse.altKey) {
      const target = routeMatch(raw.split("#", 1)[0]) ?? routeMatch(raw.split(/[?#]/, 1)[0]);
      if (target) { event.preventDefault(); navigate(target.page.id, target.params); return; }
    }
    const control = event.target as HTMLInputElement;
    const input = { value: control.value, checked: control.checked, key: (event as KeyboardEvent).key };
    void (async () => {
      for (const trigger of matches) {
        const source = sourceElements.get(trigger.source);
        const native = source instanceof HTMLInputElement || source instanceof HTMLTextAreaElement || source instanceof HTMLSelectElement;
        // A trigger may sit on a container such as a list, where the container's own
        // text is every item concatenated. Prefer the text of the element actually
        // clicked inside it, so the value names the activated entry rather than the
        // whole list.
        const clicked = event.target instanceof Element ? event.target : null;
        const clickedText = clicked && source && clicked !== source && source.contains(clicked)
          ? clicked.textContent?.trim() : undefined;
        const value = kind === "click" && source && !native
          ? source.getAttribute("data-value") ?? ((source instanceof HTMLButtonElement && source.value) || clickedText || source.textContent?.trim() || input.value)
          : input.value;
        await invoke(trigger, { ...input, value });
      }
    })().catch(report);
  };
  useEffect(() => {
    const pop = () => { epoch.current += 1; update(routeData(window.location.pathname)); setNavigation(value => value + 1); };
    window.addEventListener("popstate", pop);
    return () => window.removeEventListener("popstate", pop);
  }, []);
  useEffect(() => {
    if (fixture || !selected) return;
    const key = `${navigation}:${pageId}`;
    if (entered.current === key) return;
    entered.current = key;
    void (async () => {
      for (const trigger of triggers) if (trigger.source === selected.root && trigger.event === "mount") await invoke(trigger, {});
    })().catch(report);
  }, [navigation, pageId, fixture]);
  useLayoutEffect(() => { syncControlValues(host.current, displayBindings, display); }, [display, pageId]);
  const Component = selected ? components[selected.id] : undefined;
  return <div ref={host} onClickCapture={event => capture("click", event)} onChangeCapture={event => capture("change", event)}
    onInputCapture={event => capture("input", event)} onSubmitCapture={event => capture("submit", event)}
    onKeyDownCapture={event => capture("keydown", event)} onKeyUpCapture={event => capture("keyup", event)}>
    {Component ? <Component key={pageId} data={display} /> : <main><h1>Page not found</h1></main>}
  </div>;
}
'''


def sync_triggers(output, ui, design, backend, active_triggers):
    """Import fixed handle exports directly; placeholders never touch their source."""
    active = set(active_triggers)
    active.intersection_update(design["triggers"])
    save_text(output / "frontend/src/ui-runtime.ts", UI_RUNTIME)
    client = 'import type { UiApiRequest, UiApiResponse } from "./ui-runtime";\n'
    client += "const catalog: Record<string, { method: string; path: string }> = " + json.dumps({aid: {"method": api["signature"]["method"], "path": runtime_route(api["signature"]["path"])} for aid, api in backend["apis"].items()}) + ";\n"
    save_text(output / API_CLIENT, client + CLIENT_SOURCE)
    imports = ['import type { UiTriggerHandler } from "./ui-runtime";']
    registrations = []
    for number, tid in enumerate(sorted(active)):
        entry = implementation_entrypoint(output, "trigger", tid)
        if entry:
            imported = import_path(TRIGGER_REGISTRY, entry["path"], extension="")
            imports.append(f'import {{ {entry["export"]} as trigger{number} }} from {json.dumps(imported)};')
            registrations.append(f"  {json.dumps(tid)}: trigger{number},")
    save_text(output / TRIGGER_REGISTRY, "\n".join([*imports, "", "export const handlers: Record<string, UiTriggerHandler> = {", *registrations, "};", ""]))
    imports = ['import { useEffect, useLayoutEffect, useRef, useState } from "react";',
        'import type { ComponentType, SyntheticEvent, KeyboardEvent } from "react";',
        'import type { UiPageProps, UiTriggerContext } from "./ui-runtime";',
        'import { initialPageData, syncInput, syncControlValues } from "./ui-runtime";', 'import { callApi } from "./ui-api";', 'import { handlers } from "./ui-triggers";']
    pages, components = [], []
    for number, (pid, page) in enumerate(ui["pages"].items()):
        entry = implementation_entrypoint(output, "page", pid)
        if entry:
            imports.append(f'import {{ {entry["export"]} as Page{number} }} from {json.dumps(import_path("frontend/src/App.tsx", entry["path"], extension=""))};')
        else:
            imports.append(f'const Page{number} = (_props: UiPageProps) => <main><h1>UI implementation pending</h1></main>;')
        pages.append({"id": pid, "route": runtime_route(page["route"]), "root": page["root"],
            "variables": page_variables(ui, pid)})
        components.append(f"{json.dumps(pid)}: Page{number}")
    triggers = [{"id": tid, "source": trigger["source"], "event": trigger["event"]}
        for tid, trigger in design["triggers"].items() if tid in active]
    source = "// Compiler-owned interaction state and trigger registration.\n" + "\n".join(imports) + "\n"
    source += "type Trigger = { id: string; source: string; event: string };\n"
    source += "const defaults: Record<string, unknown> = " + json.dumps({var: binding["initial"] for var, binding in ui["bindings"].items()}) + ";\n"
    source += "const displayBindings: Record<string, string[]> = " + json.dumps({uid: node["data"] for uid, node in ui["elements"].items() if node.get("type") in {"input", "checkbox", "select"} and node.get("data")}) + ";\n"
    source += "const inputBindings: Record<string, string[]> = " + json.dumps({uid: node["data"] for uid, node in ui["elements"].items() if "user_write" in node.get("mode", []) and node.get("data")}) + ";\n"
    source += "const pages = " + json.dumps(pages) + ";\nconst components: Record<string, ComponentType<UiPageProps>> = {" + ", ".join(components) + "};\n"
    source += "const triggers: Trigger[] = " + json.dumps(triggers) + ";\n"
    save_text(output / "frontend/src/App.tsx", source + APP_SOURCE)


def write_compiler_triggers(output, design):
    """Implement compiler-owned navigation triggers; they need no model and no test.

    Returns their IDs so the caller keeps them active from the first requirement on.
    """
    owned = {tid: trigger["compiler_owned"] for tid, trigger in design["triggers"].items()
        if isinstance(trigger.get("compiler_owned"), dict) and trigger["compiler_owned"].get("navigate")}
    for tid, relative in prepare_trigger_paths(output, owned).items():
        save_text(output / relative, "// Compiler-owned navigation for a designed destination.\n"
            "import type { UiTriggerContext } from \"../ui-runtime\";\n\n"
            "export function handle(context: UiTriggerContext): void {\n"
            f"  context.navigate({json.dumps(owned[tid]['navigate'])});\n}}\n")
    return set(owned)
