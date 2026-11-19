import type { ReactNode } from "react";
import type { UiPageProps } from "./ui-runtime";
import { Alert, card, input, Layout, link, list, primary, secondary, text, type Data } from "./layout";

function Shell({ data, page, title, children }: { data: Data; page: string; title: string; children: ReactNode }) {
  const open = data["personal.common"] === true;
  return (
    <Layout data={data} page={page}>
      <div className="flex gap-6">
        <aside className={`${card} w-56 shrink-0 space-y-1 text-sm`}>
          <a href="/personal" className="block font-semibold">Personal center</a>
          <button data-testid="UI-common-toggle" type="button" aria-expanded={open} className="block w-full py-1 text-left">Common information</button>
          {open && <div className="space-y-1 pl-3">{[["travelers", "Travelers"], ["contacts", "Contacts"], ["invoices", "Invoice titles"], ["addresses", "Addresses"]].map(([kind, label]) => <a key={kind} href={`/personal/${kind}`} className={`block ${link}`}>{label}</a>)}</div>}
          <a href="/personal/profile" className={`block py-1 ${link}`}>My information</a>
          <a href="/personal/security" className={`block py-1 ${link}`}>Account security</a>
        </aside>
        <div className="min-w-0 flex-1"><h1 className="mb-4 text-2xl font-semibold">{title}</h1>{children}</div>
      </div>
    </Layout>
  );
}

export function PersonalPage({ data }: UiPageProps) {
  return <Shell data={data} page="personal" title="Personal center"><div className={`${card} text-sm`}>Manage your travelers, contacts, invoice titles, addresses and account settings.</div></Shell>;
}

type Item = { id: number; name: string } & Record<string, unknown>;
type KindView = { title: string; singular: string; plural: string; list: string; add: string; search?: [string, string]; fields: [string, string, string?][]; details: (item: Item) => string[] };
export const KINDS: Record<string, KindView> = {
  travelers: { title: "Travelers", singular: "traveler", plural: "travelers", list: "Traveler list", add: "Add traveler", search: ["Traveler name", "Search travelers"],
    fields: [["name", "Full name"], ["idNumber", "ID number"]], details: item => [String(item.maskedId)] },
  addresses: { title: "Addresses", singular: "address", plural: "addresses", list: "Address list", add: "Add address",
    fields: [["name", "Recipient"], ["city", "City"], ["district", "District"], ["street", "Street address"], ["mobile", "Mobile number"]], details: item => [String(item.city), String(item.district), String(item.street)] },
  contacts: { title: "Contacts", singular: "contact", plural: "contacts", list: "Contact list", add: "Add contact", search: ["Contact name", "Search contacts"],
    fields: [["name", "Contact name"], ["mobile", "Mobile number"], ["email", "Email"], ["isDefault", "Default contact", "checkbox"]],
    details: item => [String(item.mobile), String(item.email), ...(item.isDefault ? ["Default"] : [])] },
  invoices: { title: "Invoice titles", singular: "invoice title", plural: "invoice titles", list: "Invoice title list", add: "Add invoice title", search: ["Search invoice titles", "Search"],
    fields: [["type", "Type", "select"], ["name", "Invoice title"], ["taxpayerId", "Taxpayer ID"], ["vat", "Special VAT invoice", "checkbox"]], details: item => [String(item.type), String(item.taxpayerId)] },
};
const VAT_FIELDS: [string, string][] = [["vatAddress", "Registered address"], ["vatPhone", "Registered phone"], ["vatBank", "Bank name"], ["vatAccount", "Bank account"]];

function Form({ data, kind, view, title, save }: { data: Data; kind: string; view: KindView; title: string; save: string }) {
  return (
    <section role="region" aria-label={title} className={`${card} mb-4 space-y-3`}>
      <h2 className="font-semibold">{title}</h2>
      <div className="grid grid-cols-2 gap-3">
        {view.fields.map(([key, label, type]) => type === "checkbox" ? (
          <label key={key} className="flex items-center gap-2 text-sm"><input data-testid={`UI-form-${key}`} type="checkbox" defaultChecked={data[`form.${key}`] === true} />{label}</label>
        ) : type === "select" ? (
          <div key={key}><label htmlFor={`form-${key}`} className="block text-xs text-slate-500">{label}</label>
            <select id={`form-${key}`} data-testid={`UI-form-${key}`} defaultValue={text(data[`form.${key}`]) || "Personal"} className={input}><option>Personal</option><option>Company</option></select></div>
        ) : (
          <div key={key}><label htmlFor={`form-${key}`} className="block text-xs text-slate-500">{label}</label><input id={`form-${key}`} data-testid={`UI-form-${key}`} className={input} /></div>
        ))}
        {kind === "invoices" && data["form.vat"] === true && VAT_FIELDS.map(([key, label]) => (
          <div key={key}><label htmlFor={`form-${key}`} className="block text-xs text-slate-500">{label}</label><input id={`form-${key}`} data-testid={`UI-form-${key}`} className={input} /></div>))}
      </div>
      <Alert message={text(data["form.error"])} />
      <div className="flex gap-2"><button data-testid="UI-form-save" type="button" className={primary}>{save}</button><button data-testid="UI-form-cancel" type="button" className={secondary}>Cancel</button></div>
    </section>
  );
}

export function ListPage({ data }: UiPageProps) {
  const kind = text(data.kind) || "travelers";
  const view = KINDS[kind];
  const cache = (data.cache ?? {}) as Record<string, Item[]>;
  const items = text(data.itemsKind) === kind ? list<Item>(data.items) : list<Item>(cache[kind]);
  const selected = list<string>(data["list.selected"]);
  const form = text(data["form.mode"]);
  const confirm = (data.confirm ?? null) as { ids: number[]; batch: boolean } | null;
  const save = kind === "invoices" ? "Save" : `Save ${view.singular}`;
  return (
    <Shell data={data} page="list" title={view.title}>
      <div className="mb-4 flex flex-wrap gap-2">
        {view.search && <><label htmlFor="list-search" className="sr-only">{view.search[0]}</label><input id="list-search" data-testid="UI-list-search" aria-label={view.search[0]} placeholder={view.search[0]} className={`${input} w-64`} />
          <button data-testid="UI-list-search-go" type="button" className={secondary}>{view.search[1]}</button></>}
        <button data-testid="UI-form-open" type="button" className={primary}>{view.add}</button>
        <button data-testid="UI-delete-selected" type="button" className={secondary} disabled={!selected.length}>Delete selected</button>
      </div>
      {form === "add" && <Form data={data} kind={kind} view={view} title={view.add} save={save} />}
      {form === "edit" && <Form data={data} kind={kind} view={view} title={`Edit ${view.singular}`} save={save} />}
      <section role="region" aria-label={view.list} className={card}>
        {items.length === 0 ? <p className="text-sm text-slate-500">{`No ${view.plural} found`}</p> : (
          <ul className="divide-y divide-slate-100">{items.map(item => (
            <li key={`${item.id}:${selected.includes(String(item.id))}`} aria-label={`Record ${item.name}`} className="flex items-center gap-4 py-3 text-sm">
              <input data-testid="UI-list-select" type="checkbox" value={String(item.id)} aria-label={item.name} defaultChecked={selected.includes(String(item.id))} />
              <span className="w-72 font-medium">{item.name}</span>
              {view.details(item).map((detail, index) => <span key={index} className="text-slate-600">{detail}</span>)}
              <span className="ml-auto flex gap-2">
                {kind === "addresses" && <button data-testid="UI-item-view" data-value={String(item.id)} type="button" className={secondary}>View address</button>}
                {kind === "travelers" && <button data-testid="UI-item-edit" data-value={String(item.id)} type="button" className={secondary}>Edit</button>}
                <button data-testid="UI-item-delete" data-value={String(item.id)} type="button" className={secondary}>Delete</button>
              </span>
            </li>
          ))}</ul>
        )}
      </section>
      {confirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30"><div role="dialog" aria-label={confirm.batch ? `Delete ${view.plural}` : `Delete ${view.singular}`} className={`${card} w-96 space-y-3`}>
          <h2 className="font-semibold">{confirm.batch ? `Delete ${view.plural}` : `Delete ${view.singular}`}</h2>
          <p className="text-sm">{confirm.batch ? `Delete ${confirm.ids.length} selected ${view.plural}?` : `Delete this ${view.singular}?`}</p>
          <div className="flex justify-end gap-2"><button data-testid="UI-confirm-keep" type="button" className={secondary}>{`Keep ${view.singular}`}</button><button data-testid="UI-confirm-delete" type="button" className={primary}>Confirm deletion</button></div>
        </div></div>
      )}
    </Shell>
  );
}

export function AddressPage({ data }: UiPageProps) {
  const item = list<Item>(data.items).find(entry => String(entry.id) === text(data.addressId));
  return (
    <Shell data={data} page="address" title="Address details">
      {item && <section role="region" aria-label="Address details" className={`${card} space-y-1 text-sm`}>
        {[item.name, item.city, item.district, item.street, item.mobile].map((value, index) => <p key={index}>{String(value)}</p>)}</section>}
    </Shell>
  );
}

type Profile = { mobile: string; email: string; nickname: string; realName: string; gender: string; birthDate: string };

export function ProfilePage({ data }: UiPageProps) {
  const profile = (data.profile ?? null) as Profile | null;
  const editing = data["profile.editing"] === true;
  return (
    <Shell data={data} page="profile" title="My information">
      {profile && (editing ? (
        <div className={`${card} grid max-w-lg grid-cols-2 gap-3`}>
          <div><label htmlFor="pf-nickname" className="block text-xs text-slate-500">Nickname</label><input id="pf-nickname" data-testid="UI-pf-nickname" className={input} /></div>
          <div><label htmlFor="pf-real" className="block text-xs text-slate-500">Real name</label><input id="pf-real" data-testid="UI-pf-real" className={input} /></div>
          <div><label htmlFor="pf-gender" className="block text-xs text-slate-500">Gender</label><select id="pf-gender" data-testid="UI-pf-gender" defaultValue={text(data["pf.gender"]) || "Male"} className={input}><option>Male</option><option>Female</option></select></div>
          <div><label htmlFor="pf-birth" className="block text-xs text-slate-500">Date of birth</label><input id="pf-birth" data-testid="UI-pf-birth" placeholder="YYYY-MM-DD" className={input} /></div>
          <div className="col-span-2"><Alert message={text(data["profile.error"])} /></div>
          <div className="col-span-2 flex gap-2"><button data-testid="UI-pf-save" type="button" className={primary}>Save</button><button data-testid="UI-pf-cancel" type="button" className={secondary}>Cancel</button></div>
        </div>
      ) : (
        <div className={`${card} space-y-2 text-sm`}>
          <dl className="grid grid-cols-[8rem_1fr] gap-y-2">
            <dt className="text-slate-500">Mobile</dt><dd>{profile.mobile}</dd><dt className="text-slate-500">Email</dt><dd>{profile.email}</dd>
            <dt className="text-slate-500">Nickname</dt><dd>{profile.nickname}</dd><dt className="text-slate-500">Real name</dt><dd>{profile.realName}</dd>
            <dt className="text-slate-500">Gender</dt><dd>{profile.gender}</dd><dt className="text-slate-500">Date of birth</dt><dd>{profile.birthDate}</dd>
          </dl>
          <button data-testid="UI-pf-edit" type="button" className={secondary}>Edit</button>
        </div>
      ))}
    </Shell>
  );
}

export function SecurityPage({ data }: UiPageProps) {
  const profile = (data.profile ?? null) as Profile | null;
  return (
    <Shell data={data} page="security" title="Account security">
      <p className="mb-3 rounded bg-amber-50 px-3 py-2 text-sm text-amber-800">Change your password regularly</p>
      <div className="space-y-3">
        {[["Login password", "password", "Set a strong password to protect your account."], ["Bound phone", "phone", profile?.mobile ?? ""], ["Bound email", "email", profile?.email ?? ""]].map(([name, kind, detail]) => (
          <section key={kind} role="region" aria-label={name} className={`${card} flex items-center justify-between text-sm`}>
            <div><h2 className="font-semibold">{name}</h2><p className="text-slate-500">{detail}</p></div>
            <a href={`/personal/security/${kind}`} role="button" className={secondary}>Change</a>
          </section>
        ))}
      </div>
    </Shell>
  );
}

const strength = (value: string) => value.length >= 10 && /[A-Za-z]/.test(value) && /\d/.test(value) && /[^A-Za-z0-9]/.test(value) ? "Strong" : value.length >= 8 && /[A-Za-z]/.test(value) && /\d/.test(value) ? "Medium" : "Weak";

export function SecurityChangePage({ data }: UiPageProps) {
  const kind = text(data.securityKind) || "password";
  const profile = (data.profile ?? null) as Profile | null;
  const stage = text(data["sec.stage"]);
  const label = (id: string, name: string, type = "text") => <div><label htmlFor={id} className="block text-xs text-slate-500">{name}</label><input id={id} data-testid={`UI-${id}`} type={type} className={input} /></div>;
  return (
    <Shell data={data} page="security-change" title={kind === "password" ? "Change password" : kind === "phone" ? (stage === "verify" ? "Verify new phone" : "Verify identity") : "Change email"}>
      <div className={`${card} max-w-md space-y-3`}>
        {kind === "password" && (stage === "done" ? <div className="space-y-1 text-sm"><p>Password changed.</p><p>Sign in again</p><a href="/login" className={link}>Go to log in</a></div> : (
          <>
            {label("sec-current", "Current password", "password")}{label("sec-new", "New password", "password")}{label("sec-confirm", "Confirm new password", "password")}
            <div role="region" aria-label="Password strength" className="text-sm">Strength: <span>{strength(text(data["sec.new"]))}</span></div>
            <Alert message={text(data["sec.error"])} />
            <button data-testid="UI-sec-submit" data-value="password" type="button" className={primary}>Complete</button>
          </>
        ))}
        {kind === "phone" && (stage === "verify" ? (
          <>{label("sec-code", "Verification code")}<p className="text-sm">{`Code sent to ${text(data["sec.phone"])}`}</p></>
        ) : (
          <>{label("sec-login-password", "Login password", "password")}{label("sec-phone", "New phone")}<Alert message={text(data["sec.error"])} />
            <button data-testid="UI-sec-submit" data-value="phone" type="button" className={primary}>Next, verify new phone</button></>
        ))}
        {kind === "email" && (stage === "verify" ? (
          <>{label("sec-new-email", "New email")}</>
        ) : (
          <>
            <p className="text-sm">Current email: <span>{profile?.email ?? ""}</span></p>
            <button data-testid="UI-sec-email-code" type="button" className={secondary}>Send verification code</button>
            {label("sec-code", "Verification code")}<Alert message={text(data["sec.error"])} />
            <button data-testid="UI-sec-submit" data-value="email" type="button" className={primary}>Next, verify new email</button>
          </>
        ))}
      </div>
    </Shell>
  );
}
