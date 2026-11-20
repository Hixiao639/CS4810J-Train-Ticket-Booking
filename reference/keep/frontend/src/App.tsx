// Compiler-owned interaction state and trigger registration.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { ComponentType, SyntheticEvent, KeyboardEvent } from "react";
import type { UiPageProps, UiTriggerContext } from "./ui-runtime";
import { initialPageData, syncInput, syncControlValues } from "./ui-runtime";
import { callApi } from "./ui-api";
import { handlers } from "./ui-triggers";
import { Page as Page0 } from "./page-notes";
import { Page as Page1 } from "./page-label";
import { Page as Page2 } from "./page-archive";
import { Page as Page3 } from "./page-trash";
type Trigger = { id: string; source: string; event: string };
const defaults: Record<string, unknown> = {"notes": [], "labels": [], "sidebar.expanded": true, "layout": "grid", "search.text": "", "search.label": "", "search.focused": false, "notice.text": "", "notice.kind": "", "notice.note": "", "menu.note": "", "palette.note": "", "editor.open": false, "editor.id": "", "editor.title": "", "editor.content": "", "editor.pinned": false, "editor.color": "Default", "editor.labels": [], "editor.palette": false, "noteLabels.open": false, "noteLabels.target": "", "noteLabels.selection": [], "labelManager.open": false, "labelManager.new": "", "labelManager.draft": "", "settings.menu": false, "settings.open": false, "settings.draft": {}, "settings.session": 0, "labelName": ""};
const displayBindings: Record<string, string[]> = {"UI-editor-title": ["editor.title"], "UI-editor-content": ["editor.content"], "UI-search": ["search.text"], "UI-labels-new": ["labelManager.new"]};
const inputBindings: Record<string, string[]> = {"UI-editor-title": ["editor.title"], "UI-editor-content": ["editor.content"], "UI-search": ["search.text"], "UI-labels-new": ["labelManager.new"], "UI-labels-name": ["labelManager.draft"]};
const pages = [{"id": "notes", "route": "/", "root": "UI-notes-page", "variables": ["notes", "labels", "sidebar.expanded", "layout", "search.text", "search.label", "search.focused", "notice.text", "notice.kind", "notice.note", "menu.note", "palette.note", "editor.open", "editor.id", "editor.title", "editor.content", "editor.pinned", "editor.color", "editor.labels", "editor.palette", "noteLabels.open", "noteLabels.target", "noteLabels.selection", "labelManager.open", "labelManager.new", "labelManager.draft", "settings.menu", "settings.open", "settings.draft", "settings.session"]}, {"id": "label", "route": "/label/:labelName", "root": "UI-label-page", "variables": ["notes", "labels", "sidebar.expanded", "layout", "search.text", "search.label", "search.focused", "notice.text", "notice.kind", "notice.note", "menu.note", "palette.note", "editor.open", "editor.id", "editor.title", "editor.content", "editor.pinned", "editor.color", "editor.labels", "editor.palette", "noteLabels.open", "noteLabels.target", "noteLabels.selection", "labelManager.open", "labelManager.new", "labelManager.draft", "settings.menu", "settings.open", "settings.draft", "settings.session", "labelName"]}, {"id": "archive", "route": "/archive", "root": "UI-archive-page", "variables": ["notes", "labels", "sidebar.expanded", "layout", "search.text", "search.label", "search.focused", "notice.text", "notice.kind", "notice.note", "menu.note", "palette.note", "editor.open", "editor.id", "editor.title", "editor.content", "editor.pinned", "editor.color", "editor.labels", "editor.palette", "noteLabels.open", "noteLabels.target", "noteLabels.selection", "labelManager.open", "labelManager.new", "labelManager.draft", "settings.menu", "settings.open", "settings.draft", "settings.session"]}, {"id": "trash", "route": "/trash", "root": "UI-trash-page", "variables": ["notes", "labels", "sidebar.expanded", "layout", "search.text", "search.label", "search.focused", "notice.text", "notice.kind", "notice.note", "menu.note", "palette.note", "editor.open", "editor.id", "editor.title", "editor.content", "editor.pinned", "editor.color", "editor.labels", "editor.palette", "noteLabels.open", "noteLabels.target", "noteLabels.selection", "labelManager.open", "labelManager.new", "labelManager.draft", "settings.menu", "settings.open", "settings.draft", "settings.session"]}];
const components: Record<string, ComponentType<UiPageProps>> = {"notes": Page0, "label": Page1, "archive": Page2, "trash": Page3};
const triggers: Trigger[] = [{"id": "TR-editor-close", "source": "UI-editor-close", "event": "click"}, {"id": "TR-editor-color", "source": "UI-editor-color", "event": "click"}, {"id": "TR-editor-labels", "source": "UI-editor-labels", "event": "click"}, {"id": "TR-editor-pin", "source": "UI-editor-pin", "event": "click"}, {"id": "TR-empty-trash", "source": "UI-empty-trash", "event": "click"}, {"id": "TR-label-create", "source": "UI-labels-create", "event": "click"}, {"id": "TR-label-delete", "source": "UI-labels-delete", "event": "click"}, {"id": "TR-label-save", "source": "UI-labels-save", "event": "click"}, {"id": "TR-labels-done", "source": "UI-labels-done", "event": "click"}, {"id": "TR-load-workspace", "source": "UI-notes-page", "event": "mount"}, {"id": "TR-load-workspace", "source": "UI-label-page", "event": "mount"}, {"id": "TR-load-workspace", "source": "UI-archive-page", "event": "mount"}, {"id": "TR-load-workspace", "source": "UI-trash-page", "event": "mount"}, {"id": "TR-menu-delete", "source": "UI-menu-delete", "event": "click"}, {"id": "TR-menu-labels", "source": "UI-menu-labels", "event": "click"}, {"id": "TR-nav-archived", "source": "UI-nav-archived", "event": "click"}, {"id": "TR-nav-label", "source": "UI-nav-label", "event": "click"}, {"id": "TR-nav-notes", "source": "UI-nav-notes", "event": "click"}, {"id": "TR-nav-trash", "source": "UI-nav-trash", "event": "click"}, {"id": "TR-note-archive", "source": "UI-note-archive", "event": "click"}, {"id": "TR-note-color", "source": "UI-note-color", "event": "click"}, {"id": "TR-note-labels-done", "source": "UI-note-labels-done", "event": "click"}, {"id": "TR-note-labels-option", "source": "UI-note-labels-option", "event": "change"}, {"id": "TR-note-more", "source": "UI-note-more", "event": "click"}, {"id": "TR-note-pin", "source": "UI-note-pin", "event": "click"}, {"id": "TR-note-restore", "source": "UI-note-restore", "event": "click"}, {"id": "TR-note-unarchive", "source": "UI-note-unarchive", "event": "click"}, {"id": "TR-notice-dismiss", "source": "UI-notice-dismiss", "event": "click"}, {"id": "TR-notice-undo", "source": "UI-notice-undo", "event": "click"}, {"id": "TR-open-label-manager", "source": "UI-nav-edit-labels", "event": "click"}, {"id": "TR-open-note", "source": "UI-note-open", "event": "click"}, {"id": "TR-open-settings", "source": "UI-settings-item", "event": "click"}, {"id": "TR-pick-color", "source": "UI-palette-color", "event": "click"}, {"id": "TR-search-focus", "source": "UI-search", "event": "click"}, {"id": "TR-settings-cancel", "source": "UI-settings-cancel", "event": "click"}, {"id": "TR-settings-menu", "source": "UI-settings-menu", "event": "click"}, {"id": "TR-settings-option", "source": "UI-settings-option", "event": "change"}, {"id": "TR-settings-save", "source": "UI-settings-save", "event": "click"}, {"id": "TR-suggested-filter", "source": "UI-suggested-filter", "event": "click"}, {"id": "TR-take-note", "source": "UI-take-note", "event": "click"}, {"id": "TR-toggle-layout", "source": "UI-layout-toggle", "event": "click"}, {"id": "TR-toggle-sidebar", "source": "UI-toggle-sidebar", "event": "click"}];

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
