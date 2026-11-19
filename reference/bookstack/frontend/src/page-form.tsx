import type { UiPageProps } from "./ui-runtime";
import { Layout, MetadataForm, text } from "./layout";

// One metadata form component per route; the route decides which entity it edits.
const FORMS: Record<string, { title: string; save: string; saveLabel: string; cancel: string; tags?: boolean }> = {
  "shelf-new": { title: "Create New Shelf", save: "UI-shelf-create-save", saveLabel: "Save Shelf", cancel: "UI-shelf-create-cancel" },
  "shelf-edit": { title: "Edit Shelf", save: "UI-shelf-edit-save", saveLabel: "Save Shelf", cancel: "UI-shelf-edit-cancel" },
  "book-new": { title: "Create New Book", save: "UI-book-create-save", saveLabel: "Save Book", cancel: "UI-book-create-cancel" },
  "book-edit": { title: "Edit Book", save: "UI-book-edit-save", saveLabel: "Save Book", cancel: "UI-book-edit-cancel" },
  "chapter-new": { title: "Create New Chapter", save: "UI-chapter-create-save", saveLabel: "Save Chapter", cancel: "UI-chapter-create-cancel", tags: false },
};

export function form(kind: string) {
  return function Page({ data }: UiPageProps) {
    const config = FORMS[kind];
    return <Layout data={data} page={kind}><MetadataForm {...config} error={text(data["form.error"])} /></Layout>;
  };
}
