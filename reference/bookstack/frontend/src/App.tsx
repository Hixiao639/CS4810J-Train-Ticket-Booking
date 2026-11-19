// Compiler-owned interaction state and trigger registration.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { ComponentType, SyntheticEvent, KeyboardEvent } from "react";
import type { UiPageProps, UiTriggerContext } from "./ui-runtime";
import { initialPageData, syncInput, syncControlValues } from "./ui-runtime";
import { callApi } from "./ui-api";
import { handlers } from "./ui-triggers";
import { Page as page_book } from "./page-book";
import { Page as page_books } from "./page-books";
import { Page as page_chapter } from "./page-chapter";
import { Page as page_editor } from "./page-editor";
import { Page as page_favorites } from "./page-favorites";
import { Page as page_home } from "./page-home";
import { Page as page_login } from "./page-login";
import { Page as page_page } from "./page-page";
import { Page as page_shelf } from "./page-shelf";
import { Page as page_shelves } from "./page-shelves";
import { form } from "./page-form";
const Form: Record<string, ComponentType<UiPageProps>> = Object.fromEntries(["shelf-new", "shelf-edit", "book-new", "book-edit", "chapter-new"].map(kind => [kind, form(kind)]));
type Trigger = { id: string; source: string; event: string };
const defaults: Record<string, unknown> = {"user": null, "dashboard": null, "shelves": [], "books": [], "shelf": null, "book": null, "chapter": null, "pageItem": null, "favorites": [], "confirm.open": false, "form.id": "", "form.name": "", "form.description": "", "form.tags": "", "form.title": "", "form.body": "", "form.draft": false, "form.error": "", "form.bookId": "", "form.chapterId": "", "login.email": "", "login.password": "", "login.remember": false, "login.error": "", "search.text": "", "shelfId": "", "bookId": "", "chapterId": "", "pageId": ""};
const displayBindings: Record<string, string[]> = {"UI-form-name": ["form.name"], "UI-form-description": ["form.description"], "UI-form-tags": ["form.tags"], "UI-page-title": ["form.title"], "UI-page-body": ["form.body"], "UI-login-email": ["login.email"], "UI-login-password": ["login.password"], "UI-search": ["search.text"]};
const inputBindings: Record<string, string[]> = {"UI-form-name": ["form.name"], "UI-form-description": ["form.description"], "UI-form-tags": ["form.tags"], "UI-page-title": ["form.title"], "UI-page-body": ["form.body"], "UI-login-email": ["login.email"], "UI-login-password": ["login.password"], "UI-search": ["search.text"], "UI-login-remember": ["login.remember"]};
const pages = [{"id": "home", "route": "/", "root": "UI-home-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text"]}, {"id": "login", "route": "/login", "root": "UI-login-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text"]}, {"id": "shelves", "route": "/shelves", "root": "UI-shelves-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text"]}, {"id": "shelf-new", "route": "/shelves/new", "root": "UI-shelf-new-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text"]}, {"id": "shelf", "route": "/shelves/:shelfId", "root": "UI-shelf-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text", "shelfId"]}, {"id": "shelf-edit", "route": "/shelves/:shelfId/edit", "root": "UI-shelf-edit-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text", "shelfId"]}, {"id": "shelf-book-new", "route": "/shelves/:shelfId/create-book", "root": "UI-book-new-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text", "shelfId"]}, {"id": "books", "route": "/books", "root": "UI-books-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text"]}, {"id": "book-new", "route": "/books/new", "root": "UI-book-new-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text"]}, {"id": "book", "route": "/books/:bookId", "root": "UI-book-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text", "bookId"]}, {"id": "book-edit", "route": "/books/:bookId/edit", "root": "UI-book-edit-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text", "bookId"]}, {"id": "chapter-new", "route": "/books/:bookId/create-chapter", "root": "UI-chapter-new-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text", "bookId"]}, {"id": "editor-new", "route": "/books/:bookId/create-page", "root": "UI-editor-new-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text", "bookId"]}, {"id": "chapter", "route": "/chapters/:chapterId", "root": "UI-chapter-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text", "chapterId"]}, {"id": "page", "route": "/pages/:pageId", "root": "UI-page-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text", "pageId"]}, {"id": "editor", "route": "/pages/:pageId/edit", "root": "UI-editor-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text", "pageId"]}, {"id": "favorites", "route": "/favorites", "root": "UI-favorites-page", "variables": ["user", "dashboard", "shelves", "books", "shelf", "book", "chapter", "pageItem", "favorites", "confirm.open", "form.id", "form.name", "form.description", "form.tags", "form.title", "form.body", "form.draft", "form.error", "form.bookId", "form.chapterId", "login.email", "login.password", "login.remember", "login.error", "search.text"]}];
const components: Record<string, ComponentType<UiPageProps>> = {"home": page_home, "login": page_login, "shelves": page_shelves, "shelf-new": Form["shelf-new"], "shelf": page_shelf, "shelf-edit": Form["shelf-edit"], "shelf-book-new": Form["book-new"], "books": page_books, "book-new": Form["book-new"], "book": page_book, "book-edit": Form["book-edit"], "chapter-new": Form["chapter-new"], "editor-new": page_editor, "chapter": page_chapter, "page": page_page, "editor": page_editor, "favorites": page_favorites};
const triggers: Trigger[] = [{"id": "TR-book-confirm-delete", "source": "UI-book-confirm-delete", "event": "click"}, {"id": "TR-book-create-cancel", "source": "UI-book-create-cancel", "event": "click"}, {"id": "TR-book-create-save", "source": "UI-book-create-save", "event": "click"}, {"id": "TR-book-edit", "source": "UI-book-edit", "event": "click"}, {"id": "TR-book-edit-cancel", "source": "UI-book-edit-cancel", "event": "click"}, {"id": "TR-book-edit-save", "source": "UI-book-edit-save", "event": "click"}, {"id": "TR-chapter-create-cancel", "source": "UI-chapter-create-cancel", "event": "click"}, {"id": "TR-chapter-create-save", "source": "UI-chapter-create-save", "event": "click"}, {"id": "TR-chapter-new-page", "source": "UI-chapter-new-page", "event": "click"}, {"id": "TR-confirm-cancel", "source": "UI-confirm-cancel", "event": "click"}, {"id": "TR-draft-confirm-delete", "source": "UI-draft-confirm-delete", "event": "click"}, {"id": "TR-favorite", "source": "UI-favorite", "event": "click"}, {"id": "TR-load-book", "source": "UI-book-page", "event": "mount"}, {"id": "TR-load-book-edit", "source": "UI-book-edit-page", "event": "mount"}, {"id": "TR-load-books", "source": "UI-books-page", "event": "mount"}, {"id": "TR-load-chapter", "source": "UI-chapter-page", "event": "mount"}, {"id": "TR-load-favorites", "source": "UI-favorites-page", "event": "mount"}, {"id": "TR-load-home", "source": "UI-home-page", "event": "mount"}, {"id": "TR-load-page", "source": "UI-page-page", "event": "mount"}, {"id": "TR-load-page-edit", "source": "UI-editor-page", "event": "mount"}, {"id": "TR-load-session", "source": "UI-login-page", "event": "mount"}, {"id": "TR-load-session", "source": "UI-shelf-new-page", "event": "mount"}, {"id": "TR-load-session", "source": "UI-book-new-page", "event": "mount"}, {"id": "TR-load-session", "source": "UI-chapter-new-page", "event": "mount"}, {"id": "TR-load-session", "source": "UI-editor-new-page", "event": "mount"}, {"id": "TR-load-shelf", "source": "UI-shelf-page", "event": "mount"}, {"id": "TR-load-shelf-edit", "source": "UI-shelf-edit-page", "event": "mount"}, {"id": "TR-load-shelves", "source": "UI-shelves-page", "event": "mount"}, {"id": "TR-login", "source": "UI-login-submit", "event": "click"}, {"id": "TR-logout", "source": "UI-logout", "event": "click"}, {"id": "TR-new-book", "source": "UI-new-book", "event": "click"}, {"id": "TR-new-chapter", "source": "UI-new-chapter", "event": "click"}, {"id": "TR-new-page", "source": "UI-new-page", "event": "click"}, {"id": "TR-new-shelf", "source": "UI-new-shelf", "event": "click"}, {"id": "TR-page-cancel", "source": "UI-page-cancel", "event": "click"}, {"id": "TR-page-edit", "source": "UI-page-edit", "event": "click"}, {"id": "TR-page-save", "source": "UI-page-save", "event": "click"}, {"id": "TR-page-save", "source": "UI-page-save-draft", "event": "click"}, {"id": "TR-shelf-confirm-delete", "source": "UI-shelf-confirm-delete", "event": "click"}, {"id": "TR-shelf-create-book", "source": "UI-shelf-create-book", "event": "click"}, {"id": "TR-shelf-create-cancel", "source": "UI-shelf-create-cancel", "event": "click"}, {"id": "TR-shelf-create-save", "source": "UI-shelf-create-save", "event": "click"}, {"id": "TR-shelf-delete", "source": "UI-shelf-delete", "event": "click"}, {"id": "TR-shelf-delete", "source": "UI-book-delete", "event": "click"}, {"id": "TR-shelf-delete", "source": "UI-draft-delete", "event": "click"}, {"id": "TR-shelf-edit", "source": "UI-shelf-edit", "event": "click"}, {"id": "TR-shelf-edit-cancel", "source": "UI-shelf-edit-cancel", "event": "click"}, {"id": "TR-shelf-edit-save", "source": "UI-shelf-edit-save", "event": "click"}];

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
