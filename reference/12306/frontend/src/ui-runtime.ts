// Compiler-owned UI types shared by presentation and interaction stages.
export interface UiPageProps { data: Readonly<Record<string, unknown>> }

declare global {
  interface Window {
    __ARC_UI_FIXTURE__?: { page: string; data: Record<string, unknown> };
  }
}

export function initialPageData(page: string, defaults: Record<string, unknown>) {
  const development = (import.meta as ImportMeta & { env: { DEV: boolean } }).env.DEV;
  const fixture = development ? window.__ARC_UI_FIXTURE__ : undefined;
  return fixture?.page === page ? { ...defaults, ...fixture.data } : defaults;
}

export function syncInput(target: EventTarget | null, bindings: Record<string, string[]>, update: (patch: Record<string, unknown>) => void) {
  if (!(target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement)) return;
  const variables = bindings[target.getAttribute("data-testid") ?? ""] ?? [];
  const value = target instanceof HTMLInputElement && target.type === "checkbox" ? target.checked : target.value;
  if (variables.length) update(Object.fromEntries(variables.map(name => [name, value])));
}

// Keep uncontrolled native fields in sync with async API/mount state updates.
export function syncControlValues(root: ParentNode | null, bindings: Record<string, string[]>, values: Readonly<Record<string, unknown>>) {
  if (!root) return;
  for (const control of root.querySelectorAll<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>("input[data-testid], textarea[data-testid], select[data-testid]")) {
    const variable = bindings[control.getAttribute("data-testid") ?? ""]?.[0];
    if (!variable || !(variable in values)) continue;
    const value = values[variable];
    if (control instanceof HTMLInputElement && control.type === "checkbox") {
      if (typeof value === "boolean" && control.checked !== value) control.checked = value;
    } else if (!(control instanceof HTMLInputElement && control.type === "file") && (value == null || ["string", "number"].includes(typeof value))) {
      const text = value == null ? "" : String(value);
      if (control.value !== text) control.value = text;
    }
  }
}

export interface UiApiRequest {
  params?: Record<string, unknown>; query?: Record<string, unknown>;
  body?: Record<string, unknown>; headers?: Record<string, string>;
  credentials?: RequestCredentials;
}
export interface UiApiResponse { status: number; body: unknown; headers: Record<string, string> }
export interface UiTriggerContext {
  readonly data: Readonly<Record<string, unknown>>;
  // item: the source element's data-item, identifying the row a native control belongs to.
  readonly input: { value?: string; checked?: boolean; key?: string; item?: string };
  readonly params: Readonly<Record<string, string>>;
  readonly trigger: { id: string; source: string; event: string };
  update(patch: Record<string, unknown>): void;
  navigate(pageId: string, params?: Record<string, string>): void;
  api(apiId: string, request?: UiApiRequest): Promise<UiApiResponse>;
}
export type UiTriggerHandler = (context: UiTriggerContext) => void | Promise<void>;
