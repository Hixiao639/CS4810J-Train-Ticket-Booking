import type { ReactNode } from "react";
import type { UiPageProps } from "./ui-runtime";

// Presentation for every workspace route (stage 10). Interactions are bound by data-testid
// to the trigger table in App.tsx; this file renders from page data only.

export type View = "notes" | "label" | "archive" | "trash";
type Note = { id: number; title: string; content: string; pinned: boolean; color: string; state: string; labels: string[] };
type Label = { id: number; name: string; isDefault: boolean };

export const COLORS: Record<string, string> = {
  Default: "#ffffff", Coral: "#faafa8", Peach: "#f39f76", Sand: "#fff8b8", "Light green": "#e2f6d3",
  Sage: "#b4ddd3", Fog: "#d4e4ed", Storm: "#aeccdc", Dusk: "#d3bfdb", Blossom: "#f6e2dd", Clay: "#e9e3d4", Chalk: "#efeff1",
};

const text = (value: unknown) => (value == null ? "" : String(value));
const list = <T,>(value: unknown) => (Array.isArray(value) ? (value as T[]) : []);
const iconButton = "inline-flex h-8 w-8 items-center justify-center rounded-full text-slate-600 hover:bg-black/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-400";

function Icon({ d }: { d: string }) {
  return <svg aria-hidden="true" viewBox="0 0 24 24" className="h-5 w-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d={d} /></svg>;
}
const ICONS = {
  menu: "M4 6h16M4 12h16M4 18h16",
  notes: "M9 18h6M10 21h4M12 3a6 6 0 0 0-3 11v2h6v-2a6 6 0 0 0-3-11Z",
  bell: "M18 8a6 6 0 1 0-12 0c0 7-3 8-3 8h18s-3-1-3-8M10 21h4",
  label: "M20 12 12 20l-8-8V4h8l8 8ZM8 8h.01",
  edit: "m4 20 4-1 10-10-3-3L5 16l-1 4ZM14 6l3 3",
  archive: "M4 7h16M5 7v12h14V7M9 7V5h6v2M10 12h4",
  unarchive: "M4 7h16M5 7v12h14V7M12 16v-6M9 13l3-3 3 3",
  trash: "M4 7h16M9 7V5h6v2M6 7v13h12V7M10 11v5M14 11v5",
  restore: "M3 12a9 9 0 1 0 3-6.7M3 4v5h5",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM20 20l-3.5-3.5",
  settings: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 0 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 0 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 0 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 0 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z",
  list: "M4 6h16M4 12h16M4 18h16",
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  pin: "M12 17v5M9 3h6l-1 6 3 3v2H7v-2l3-3-1-6Z",
  palette: "M12 3a9 9 0 0 0 0 18c1 0 1.5-.7 1.5-1.5 0-.4-.2-.8-.4-1-.3-.3-.4-.6-.4-1 0-.8.7-1.5 1.5-1.5H16a5 5 0 0 0 5-5c0-4.4-4-8-9-8ZM7.5 12h.01M10 7.5h.01M14 7.5h.01M16.5 12h.01",
  more: "M12 5h.01M12 12h.01M12 19h.01",
  close: "M6 6l12 12M18 6 6 18",
  check: "M5 12l5 5L20 7",
  plus: "M12 5v14M5 12h14",
};

// Each case-insensitive keyword match becomes a named highlight region (REQ-4.1).
function Highlighted({ value, keyword }: { value: string; keyword: string }) {
  if (!keyword) return <>{value}</>;
  const parts: ReactNode[] = [];
  const lower = value.toLowerCase(), needle = keyword.toLowerCase();
  let start = 0, index = lower.indexOf(needle), key = 0;
  while (index >= 0) {
    if (index > start) parts.push(value.slice(start, index));
    parts.push(<span key={key++} role="region" aria-label={`Highlight ${keyword}`} className="rounded-sm bg-amber-300 font-semibold">{value.slice(index, index + needle.length)}</span>);
    start = index + needle.length;
    index = lower.indexOf(needle, start);
  }
  if (start < value.length) parts.push(value.slice(start));
  return <>{parts}</>;
}

function Palette() {
  return (
    <div data-testid="UI-palette" className="absolute left-0 top-full z-40 mt-1 flex flex-wrap gap-1 rounded-lg bg-white p-2 shadow-lg ring-1 ring-black/10" style={{ width: 232 }}>
      {Object.entries(COLORS).map(([name, color]) => (
        <button key={name} data-testid="UI-palette-color" data-value={name} type="button" aria-label={name} title={name}
          className="h-8 w-8 rounded-full border border-slate-300 hover:border-slate-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-400" style={{ backgroundColor: color }} />
      ))}
    </div>
  );
}

function NoteCard({ note, view, keyword, data }: { note: Note; view: View; keyword: string; data: UiPageProps["data"] }) {
  const id = String(note.id);
  const menuOpen = text(data["menu.note"]) === id;
  const paletteOpen = text(data["palette.note"]) === id;
  const colorName = note.color && note.color !== "Default" ? note.color : "";
  return (
    <div data-testid="UI-note" role="region" aria-label={note.title}
      className="group relative flex min-h-[7rem] flex-col rounded-lg border border-slate-200 shadow-sm hover:shadow-md"
      style={{ backgroundColor: COLORS[note.color] ?? COLORS.Default }}>
      {view !== "trash" && view !== "archive" && (
        <button data-testid="UI-note-open" data-value={id} type="button" aria-label={`Open ${note.title}`}
          className="absolute inset-0 z-0 rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-400" />
      )}
      <div className="pointer-events-none relative z-10 flex flex-1 flex-col gap-2 px-4 pb-2 pt-3">
        <h3 className="pr-8 text-base font-medium break-words text-slate-900"><Highlighted value={note.title} keyword={keyword} /></h3>
        <p className="whitespace-pre-wrap break-words text-sm text-slate-700"><Highlighted value={note.content} keyword={keyword} /></p>
        {note.labels.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {note.labels.map(label => <span key={label} className="rounded-full bg-black/10 px-2 py-0.5 text-xs text-slate-700">{label}</span>)}
          </div>
        )}
      </div>
      {view !== "trash" && view !== "archive" && (
        <button data-testid="UI-note-pin" data-value={id} type="button" aria-label={`${note.pinned ? "Unpin" : "Pin"} ${note.title}`} aria-pressed={note.pinned}
          className={`${iconButton} absolute right-2 top-2 z-20 ${note.pinned ? "text-slate-900" : ""}`}><Icon d={ICONS.pin} /></button>
      )}
      <div className="relative z-20 flex items-center gap-1 px-2 pb-2">
        {view === "trash" ? (
          <button data-testid="UI-note-restore" data-value={id} type="button" aria-label={`Restore ${note.title}`} className={iconButton}><Icon d={ICONS.restore} /></button>
        ) : (
          <>
            <div className="relative">
              <button data-testid="UI-note-color" data-value={id} type="button"
                aria-label={colorName ? `Background color ${note.title}: ${colorName}` : `Background color ${note.title}`} aria-expanded={paletteOpen} className={iconButton}><Icon d={ICONS.palette} /></button>
              {paletteOpen && <Palette />}
            </div>
            {view === "archive" ? (
              <button data-testid="UI-note-unarchive" data-value={id} type="button" aria-label={`Unarchive ${note.title}`} className={iconButton}><Icon d={ICONS.unarchive} /></button>
            ) : (
              <button data-testid="UI-note-archive" data-value={id} type="button" aria-label={`Archive ${note.title}`} className={iconButton}><Icon d={ICONS.archive} /></button>
            )}
            <div className="relative">
              <button data-testid="UI-note-more" data-value={id} type="button" aria-label={`More options ${note.title}`} aria-haspopup="menu" aria-expanded={menuOpen} className={iconButton}><Icon d={ICONS.more} /></button>
              {menuOpen && (
                <div role="menu" aria-label={`Note options ${note.title}`} className="absolute left-0 top-full z-40 mt-1 w-44 rounded-md bg-white py-1 shadow-lg ring-1 ring-black/10">
                  <button data-testid="UI-menu-delete" data-value={id} type="button" role="menuitem" className="block w-full px-4 py-2 text-left text-sm hover:bg-slate-100">Delete Note</button>
                  <button data-testid="UI-menu-labels" data-value={id} type="button" role="menuitem" className="block w-full px-4 py-2 text-left text-sm hover:bg-slate-100">Change labels</button>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

function NoteGrid({ notes, layout, view, keyword, data }: { notes: Note[]; layout: string; view: View; keyword: string; data: UiPageProps["data"] }) {
  const className = layout === "list"
    ? "mx-auto flex w-full max-w-2xl flex-col gap-3"
    : "grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(15rem,1fr))]";
  return <div className={className}>{notes.map(note => <NoteCard key={note.id} note={note} view={view} keyword={keyword} data={data} />)}</div>;
}

function Section({ name, heading, children }: { name: string; heading: string; children: ReactNode }) {
  return (
    <section data-testid={`UI-section-${name.toLowerCase().replace(/\s+/g, "-")}`} role="region" aria-label={name} className="mt-6">
      <h2 className="mb-2 px-1 text-xs font-medium uppercase tracking-wider text-slate-500">{heading}</h2>
      {children}
    </section>
  );
}

function NavButton({ testid, name, icon, current, expanded, value }: { testid: string; name: string; icon: string; current: boolean; expanded: boolean; value?: string }) {
  return (
    <button data-testid={testid} data-value={value} type="button" aria-label={name} aria-current={current ? "true" : undefined} title={name}
      className={`flex h-12 items-center gap-5 rounded-r-full px-6 text-left text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-400 ${current ? "bg-amber-100 text-slate-900" : "text-slate-700 hover:bg-slate-100"} ${expanded ? "w-full" : "w-[4.5rem]"}`}>
      <Icon d={icon} />
      {expanded && <span className="truncate">{name}</span>}
    </button>
  );
}

export function Workspace({ data, view }: UiPageProps & { view: View }) {
  const notes = list<Note>(data.notes);
  const labels = list<Label>(data.labels);
  const expanded = data["sidebar.expanded"] !== false;
  const layout = text(data.layout) || "grid";
  const routeLabel = text(data.labelName);
  const searchText = text(data["search.text"]);
  const searchLabel = text(data["search.label"]);
  const searching = view === "notes" && (searchText !== "" || searchLabel !== "");
  const noticeText = text(data["notice.text"]);
  const noticeUndo = text(data["notice.kind"]) !== "";

  const active = notes.filter(note => note.state === "active");
  let shown: Note[];
  if (view === "archive") shown = notes.filter(note => note.state === "archived");
  else if (view === "trash") shown = notes.filter(note => note.state === "trashed");
  else if (view === "label") shown = active.filter(note => note.labels.includes(routeLabel));
  else shown = active;
  if (searching) {
    const needle = searchText.toLowerCase();
    shown = shown.filter(note => (!needle || note.title.toLowerCase().includes(needle) || note.content.toLowerCase().includes(needle))
      && (!searchLabel || note.labels.includes(searchLabel)));
  }
  const keyword = searching ? searchText : "";

  // Editor draft, palette and note-label chooser state.
  const editorOpen = data["editor.open"] === true;
  const editorColor = text(data["editor.color"]) || "Default";
  const editorPinned = data["editor.pinned"] === true;
  const chooserOpen = data["noteLabels.open"] === true;
  const chooserSelection = list<string>(data["noteLabels.selection"]);
  const managerOpen = data["labelManager.open"] === true;
  const settingsMenu = data["settings.menu"] === true;
  const settingsOpen = data["settings.open"] === true;
  const settingsDraft = (data["settings.draft"] ?? {}) as Record<string, boolean>;

  const userLabels = labels.filter(label => !label.isDefault);
  const description = layout === "list" ? "List view" : "Grid view";

  return (
    <div data-testid={`UI-${view}-page`} className="min-h-screen bg-white font-sans text-slate-800">
      <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-slate-200 bg-white px-3">
        <button data-testid="UI-toggle-sidebar" type="button" aria-label="Toggle sidebar" aria-expanded={expanded} className={`${iconButton} h-12 w-12`}><Icon d={ICONS.menu} /></button>
        <div className="flex items-center gap-2 pr-6">
          <span aria-hidden="true" className="flex h-10 w-8 items-center justify-center rounded bg-amber-400 text-white"><Icon d={ICONS.notes} /></span>
          <span className="text-xl text-slate-600">Keep</span>
        </div>
        <div className="relative max-w-3xl flex-1">
          <div className="flex h-12 items-center gap-3 rounded-lg bg-slate-100 px-4 focus-within:bg-white focus-within:shadow">
            <Icon d={ICONS.search} />
            <input data-testid="UI-search" type="search" aria-label="Search" placeholder="Search" className="h-full flex-1 bg-transparent text-base outline-none" />
          </div>
          {data["search.focused"] === true && (
            <div data-testid="UI-suggested-filters" role="region" aria-label="Suggested filters" className="absolute left-0 right-0 top-full z-40 mt-1 rounded-lg bg-white p-4 shadow-lg ring-1 ring-black/10">
              <h2 className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-500">Types and labels</h2>
              <div className="flex flex-wrap gap-2">
                {labels.map(label => (
                  <button key={label.id} data-testid="UI-suggested-filter" data-value={label.name} type="button" aria-label={label.name}
                    className="flex items-center gap-2 rounded-full border border-slate-300 px-3 py-1 text-sm hover:bg-slate-100">
                    <Icon d={label.isDefault ? ICONS.bell : ICONS.label} /><span>{label.name}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
        <div className="ml-auto flex items-center gap-1">
          <button data-testid="UI-layout-toggle" type="button" aria-label={layout === "list" ? "Grid view" : "List view"} className={`${iconButton} h-12 w-12`}>
            <Icon d={layout === "list" ? ICONS.grid : ICONS.list} />
          </button>
          <div className="relative">
            <button data-testid="UI-settings-menu" type="button" aria-label="Settings menu" aria-haspopup="menu" aria-expanded={settingsMenu} className={`${iconButton} h-12 w-12`}><Icon d={ICONS.settings} /></button>
            {settingsMenu && (
              <div role="menu" aria-label="Settings menu" className="absolute right-0 top-full z-40 mt-1 w-48 rounded-md bg-white py-1 shadow-lg ring-1 ring-black/10">
                <button data-testid="UI-settings-item" type="button" role="menuitem" className="block w-full px-4 py-2 text-left text-sm hover:bg-slate-100">Settings</button>
              </div>
            )}
          </div>
        </div>
      </header>

      <div className="flex">
        <nav data-testid="UI-sidebar" aria-label="Sidebar" className={`flex shrink-0 flex-col py-2 ${expanded ? "w-72" : "w-20"}`}>
          <NavButton testid="UI-nav-notes" name="Notes" icon={ICONS.notes} current={view === "notes" && !searching} expanded={expanded} />
          {labels.map(label => (
            <NavButton key={label.id} testid="UI-nav-label" value={label.name} name={label.name} icon={label.isDefault ? ICONS.bell : ICONS.label}
              current={view === "label" && routeLabel === label.name} expanded={expanded} />
          ))}
          <NavButton testid="UI-nav-edit-labels" name="Edit Labels" icon={ICONS.edit} current={false} expanded={expanded} />
          <NavButton testid="UI-nav-archived" name="Archived" icon={ICONS.archive} current={view === "archive"} expanded={expanded} />
          <NavButton testid="UI-nav-trash" name="Trash" icon={ICONS.trash} current={view === "trash"} expanded={expanded} />
        </nav>

        <main className="min-w-0 flex-1 px-6 pb-16 pt-6">
          {(view === "notes" || view === "label") && (
            <button data-testid="UI-take-note" type="button" className="mx-auto block w-full max-w-xl rounded-lg border border-slate-200 px-4 py-3 text-left text-base font-medium text-slate-500 shadow hover:shadow-md">
              Take a note
            </button>
          )}

          {noticeText !== "" && (
            <div data-testid="UI-notice" role="status" aria-label={noticeText} className="mx-auto mt-4 flex w-full max-w-xl items-center gap-4 rounded bg-slate-800 px-4 py-3 text-sm text-white">
              <span className="flex-1">{noticeText}</span>
              {noticeUndo && <button data-testid="UI-notice-undo" type="button" className="rounded px-2 py-1 font-semibold text-amber-300 hover:bg-white/10">Undo</button>}
              <button data-testid="UI-notice-dismiss" type="button" aria-label="Dismiss notification" className="rounded-full p-1 hover:bg-white/10"><Icon d={ICONS.close} /></button>
            </div>
          )}

          {(view === "notes" || view === "label") && (
            <section data-testid="UI-notes-region" role="region" aria-label="Notes" aria-describedby="UI-notes-layout" className="mt-2">
              <span id="UI-notes-layout" className="sr-only">{description}</span>
              <Section name="Pinned notes" heading="Pinned">
                <NoteGrid notes={shown.filter(note => note.pinned)} layout={layout} view={view} keyword={keyword} data={data} />
              </Section>
              <Section name="Other notes" heading="Others">
                <NoteGrid notes={shown.filter(note => !note.pinned)} layout={layout} view={view} keyword={keyword} data={data} />
              </Section>
            </section>
          )}
          {view === "archive" && (
            <Section name="Archived notes" heading="Archive">
              <NoteGrid notes={shown} layout={layout} view={view} keyword="" data={data} />
            </Section>
          )}
          {view === "trash" && (
            <>
              <div className="mt-2 flex items-center justify-center gap-4 text-sm italic text-slate-600">
                <span>Notes in Trash are deleted after 7 days.</span>
                <button data-testid="UI-empty-trash" type="button" className="rounded px-3 py-2 font-medium not-italic text-blue-700 hover:bg-blue-50">Empty Trash</button>
              </div>
              <Section name="Deleted notes" heading="Trash">
                <NoteGrid notes={shown} layout={layout} view={view} keyword="" data={data} />
              </Section>
            </>
          )}
        </main>
      </div>

      {editorOpen && (
        <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 pt-24">
          <div data-testid="UI-editor" role="dialog" aria-modal="true" aria-label="Note editor"
            className="relative w-full max-w-xl rounded-lg shadow-xl" style={{ backgroundColor: COLORS[editorColor] ?? COLORS.Default }}>
            <div className="flex items-start gap-2 px-4 pt-4">
              <input data-testid="UI-editor-title" aria-label="Title" placeholder="Title" defaultValue={text(data["editor.title"])}
                className="flex-1 bg-transparent text-lg font-medium outline-none" />
              <button data-testid="UI-editor-pin" type="button" aria-label="Pin note" aria-pressed={editorPinned} className={iconButton}><Icon d={ICONS.pin} /></button>
            </div>
            <textarea data-testid="UI-editor-content" aria-label="Content" placeholder="Take a note..." rows={5} defaultValue={text(data["editor.content"])}
              className="mt-2 block w-full resize-none bg-transparent px-4 text-sm outline-none" />
            {list<string>(data["editor.labels"]).length > 0 && (
              <div className="flex flex-wrap gap-1 px-4 pt-2">
                {list<string>(data["editor.labels"]).map(label => <span key={label} className="rounded-full bg-black/10 px-2 py-0.5 text-xs">{label}</span>)}
              </div>
            )}
            <div className="flex items-center gap-1 px-2 py-2">
              <div className="relative">
                <button data-testid="UI-editor-color" type="button" aria-label="Background color" aria-expanded={data["editor.palette"] === true} className={iconButton}><Icon d={ICONS.palette} /></button>
                {data["editor.palette"] === true && <Palette />}
              </div>
              <button data-testid="UI-editor-labels" type="button" aria-label="Change labels" className={iconButton}><Icon d={ICONS.label} /></button>
              <button data-testid="UI-editor-close" type="button" className="ml-auto rounded px-6 py-2 text-sm font-medium hover:bg-black/5">Close</button>
            </div>
          </div>
        </div>
      )}

      {chooserOpen && (
        <div className="fixed inset-0 z-[60] flex items-start justify-center bg-black/20 pt-32">
          <div data-testid="UI-note-labels" role="dialog" aria-modal="true" aria-label="Note labels" className="w-72 rounded-lg bg-white p-4 shadow-xl">
            <h2 className="mb-2 text-sm font-medium">Label note</h2>
            <div className="flex max-h-72 flex-col gap-1 overflow-y-auto">
              {labels.map(label => (
                <label key={label.id} className="flex items-center gap-3 rounded px-1 py-1 text-sm hover:bg-slate-100">
                  <input data-testid="UI-note-labels-option" type="checkbox" value={label.name} defaultChecked={chooserSelection.includes(label.name)} className="h-4 w-4" />
                  <span>{label.name}</span>
                </label>
              ))}
            </div>
            <div className="mt-3 flex justify-end">
              <button data-testid="UI-note-labels-done" type="button" className="rounded px-4 py-2 text-sm font-medium hover:bg-slate-100">Done</button>
            </div>
          </div>
        </div>
      )}

      {managerOpen && (
        <div className="fixed inset-0 z-[60] flex items-start justify-center bg-black/40 pt-24">
          <div data-testid="UI-label-manager" role="dialog" aria-modal="true" aria-label="Edit Labels" className="w-80 rounded-lg bg-white shadow-xl">
            <div className="p-4">
              <h2 className="mb-3 text-base font-medium">Edit labels</h2>
              <div className="flex items-center gap-2">
                <Icon d={ICONS.plus} />
                <input data-testid="UI-labels-new" aria-label="New label" placeholder="Create new label" className="flex-1 border-b border-slate-300 py-1 text-sm outline-none focus:border-slate-600" />
                <button data-testid="UI-labels-create" type="button" aria-label="Create label" className={iconButton}><Icon d={ICONS.check} /></button>
              </div>
              <ul className="mt-3 flex flex-col gap-2">
                {userLabels.map(label => (
                  <li key={`${label.id}:${label.name}`} className="flex items-center gap-2">
                    <button data-testid="UI-labels-delete" data-value={String(label.id)} type="button" aria-label={`Delete label ${label.name}`} className={iconButton}><Icon d={ICONS.trash} /></button>
                    <input data-testid="UI-labels-name" aria-label={`Label name ${label.name}`} defaultValue={label.name} className="flex-1 border-b border-transparent py-1 text-sm outline-none focus:border-slate-600" />
                    <button data-testid="UI-labels-save" data-value={String(label.id)} type="button" aria-label={`Save label ${label.name}`} className={iconButton}><Icon d={ICONS.edit} /></button>
                  </li>
                ))}
              </ul>
            </div>
            <div className="flex justify-end border-t border-slate-200 px-4 py-2">
              <button data-testid="UI-labels-done" type="button" className="rounded px-4 py-2 text-sm font-medium hover:bg-slate-100">Done</button>
            </div>
          </div>
        </div>
      )}

      {settingsOpen && (
        <div className="fixed inset-0 z-[60] flex items-start justify-center bg-black/40 pt-24">
          <div key={text(data["settings.session"])} data-testid="UI-settings" role="dialog" aria-modal="true" aria-label="Settings" className="w-[28rem] rounded-lg bg-white p-6 shadow-xl">
            <h2 className="mb-4 text-lg font-medium">Settings</h2>
            <p className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-500">Notes and lists</p>
            <label className="flex items-center justify-between py-2 text-sm">
              <span>Add new items to the bottom</span>
              <input data-testid="UI-settings-option" type="checkbox" value="addNewItemsToBottom" aria-label="Add new items to the bottom" defaultChecked={settingsDraft.addNewItemsToBottom === true} className="h-4 w-4" />
            </label>
            <label className="flex items-center justify-between py-2 text-sm">
              <span>Move checked items to bottom</span>
              <input data-testid="UI-settings-option" type="checkbox" value="moveCheckedItemsToBottom" aria-label="Move checked items to bottom" defaultChecked={settingsDraft.moveCheckedItemsToBottom === true} className="h-4 w-4" />
            </label>
            <div className="mt-6 flex justify-end gap-2">
              <button data-testid="UI-settings-cancel" type="button" className="rounded px-4 py-2 text-sm font-medium hover:bg-slate-100">Cancel</button>
              <button data-testid="UI-settings-save" type="button" className="rounded bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700">Save</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
