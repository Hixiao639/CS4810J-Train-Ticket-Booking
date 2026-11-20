import type { UiPageProps } from "./ui-runtime";
import { input, Layout, primary, text } from "./layout";

const errors = (value: unknown) => (value && typeof value === "object" ? value as Record<string, string> : {});

export function LoginPage({ data }: UiPageProps) {
  const error = errors(data["login.errors"]);
  const show = data["login.show"] === true;
  return (
    <Layout data={data} page="login">
      <section role="region" aria-label="Log in" className="mx-auto mt-6 w-80 rounded-lg bg-white p-6 shadow">
        <form data-testid="UI-login-form" className="space-y-4" noValidate>
          <div><label htmlFor="login-email" className="mb-1 block text-sm font-semibold">Email</label>
            <input id="login-email" data-testid="UI-login-email" type="email" className={input} />
            {error.email && <p className="mt-1 text-xs text-red-700">{error.email}</p>}</div>
          <div>
            <div className="mb-1 flex justify-between"><label htmlFor="login-password" className="text-sm font-semibold">Password</label>
              <button data-testid="UI-forgot" type="button" className="text-xs text-sky-700">Forgot password?</button></div>
            <div className="flex gap-1"><input id="login-password" data-testid="UI-login-password" type={show ? "text" : "password"} className={input} />
              <button data-testid="UI-login-show" type="button" className="rounded border border-slate-300 px-2 text-xs">{show ? "Hide password" : "Show password"}</button></div>
            {error.password && <p className="mt-1 text-xs text-red-700">{error.password}</p>}
          </div>
          {error.form && <p className="text-xs text-red-700">{error.form}</p>}
          <button data-testid="UI-login-submit" type="submit" className={`${primary} w-full justify-center`}>Log in</button>
        </form>
        <p className="mt-4 text-center text-sm">Don’t have an account? <a href="/signup" className="text-sky-700">Sign up</a></p>
      </section>
    </Layout>
  );
}

export function SignupPage({ data }: UiPageProps) {
  const error = errors(data["signup.errors"]);
  return (
    <Layout data={data} page="signup">
      <section role="region" aria-label="Sign up" className="mx-auto mt-6 w-96 rounded-lg bg-white p-6 shadow">
        <h1 className="mb-4 text-2xl">Join Stack Overflow</h1>
        <form data-testid="UI-signup-form" className="space-y-4" noValidate>
          <div><label htmlFor="signup-email" className="mb-1 block text-sm font-semibold">Email</label>
            <input id="signup-email" data-testid="UI-signup-email" type="email" className={input} />
            {error.email && <p className="mt-1 text-xs text-red-700">{error.email}</p>}</div>
          <div><label htmlFor="signup-password" className="mb-1 block text-sm font-semibold">Password</label>
            <input id="signup-password" data-testid="UI-signup-password" type="password" className={input} />
            {error.password && <p className="mt-1 text-xs text-red-700">{error.password}</p>}
            <p className="mt-1 text-xs text-slate-500">Passwords must contain a minimum of 8 characters.</p></div>
          <button data-testid="UI-signup-submit" type="submit" className={`${primary} w-full justify-center`}>Sign up</button>
          <p className="text-xs text-slate-500">By clicking “Sign up”, you agree to our terms of service and acknowledge you have read our privacy policy.</p>
        </form>
        <p className="mt-4 text-center text-sm">Already have an account? <a href="/login" className="text-sky-700">Log in</a></p>
      </section>
    </Layout>
  );
}

export function AskPage({ data }: UiPageProps) {
  const error = errors(data["ask.errors"]);
  const suggestions = Array.isArray(data["ask.suggestions"]) ? data["ask.suggestions"] as string[] : [];
  return (
    <Layout data={data} page="ask" current="questions">
      <h1 className="text-2xl">Ask a public question</h1>
      <QuestionForm data={data} prefix="ask" error={error} suggestions={suggestions} />
      <div className="mt-4 flex gap-2"><button data-testid="UI-ask-submit" type="button" className={primary}>Post Your Question</button></div>
    </Layout>
  );
}

export function QuestionForm({ data, prefix, error, suggestions }: { data: UiPageProps["data"]; prefix: string; error: Record<string, string>; suggestions?: string[] }) {
  const title = text(data[`${prefix}.title`]);
  return (
    <div className="mt-4 space-y-5">
      <div className="rounded border border-slate-200 p-4">
        <label htmlFor={`${prefix}-title`} className="block font-semibold">Title</label>
        <input id={`${prefix}-title`} data-testid={`UI-${prefix}-title`} className={`${input} mt-2`} />
        <div className="mt-1 text-xs text-slate-500"><span role="status" aria-label="Title character count">{title.length}</span> characters</div>
        {error.title && <p className="mt-1 text-sm text-red-700">{error.title}</p>}
      </div>
      <div className="rounded border border-slate-200 p-4">
        <label htmlFor={`${prefix}-body`} className="block font-semibold">Body</label>
        <div className="mt-2 flex gap-1">{["Bold", "Italic", "Code"].map(name => <button key={name} data-testid={`UI-${prefix}-format`} data-value={name} type="button" className="rounded border border-slate-300 px-2 py-0.5 text-xs">{name}</button>)}</div>
        <textarea id={`${prefix}-body`} data-testid={`UI-${prefix}-body`} rows={10} className={`${input} mt-1`} />
        {error.body && <p className="mt-1 text-sm text-red-700">{error.body}</p>}
        <section role="region" aria-label="Preview" className="mt-3 rounded bg-slate-50 p-3 text-sm"><PreviewBody source={text(data[`${prefix}.body`])} /></section>
      </div>
      <div className="rounded border border-slate-200 p-4">
        <label htmlFor={`${prefix}-tags`} className="block font-semibold">Tags</label>
        <input id={`${prefix}-tags`} data-testid={`UI-${prefix}-tags`} placeholder="e.g. node.js,http" className={`${input} mt-2`} />
        {suggestions && suggestions.length > 0 && (
          <section role="region" aria-label="Suggestions" className="mt-2 flex flex-wrap gap-2 text-sm">{suggestions.map(name => <span key={name} className="rounded bg-sky-100 px-2 py-0.5 text-sky-800">{name}</span>)}</section>
        )}
        {error.tags && <p className="mt-1 text-sm text-red-700">{error.tags}</p>}
      </div>
    </div>
  );
}

import { Markdown } from "./layout";
function PreviewBody({ source }: { source: string }) { return <Markdown source={source} />; }

export function QuestionEditPage({ data }: UiPageProps) {
  const error = errors(data["qedit.errors"]);
  const revisions = Array.isArray(data["qedit.revisions"]) ? data["qedit.revisions"] as { id: number; summary: string }[] : [];
  return (
    <Layout data={data} page="question-edit" current="questions">
      <div className="flex gap-6">
        <div className="flex-1">
          <h1 className="text-2xl">Edit question</h1>
          <label className="mt-3 flex items-center gap-2 text-sm">Rev
            <select aria-label="Rev" className="rounded border border-slate-300 px-2 py-1">{revisions.map((revision, index) => <option key={revision.id} value={revision.id}>{revisions.length - index}: {revision.summary}</option>)}</select>
          </label>
          <QuestionForm data={data} prefix="qedit" error={error} />
          <div className="mt-4 rounded border border-slate-200 p-4">
            <label htmlFor="qedit-summary" className="block font-semibold">Edit Summary</label>
            <input id="qedit-summary" data-testid="UI-qedit-summary" placeholder="briefly explain your changes" className={`${input} mt-2`} />
          </div>
          <div className="mt-4 flex gap-2"><button data-testid="UI-qedit-save" type="button" className={primary}>Save edits</button>
            <button data-testid="UI-qedit-cancel" type="button" className="rounded px-3 py-2 text-sm text-sky-700 hover:bg-sky-50">Cancel</button></div>
        </div>
        <section role="region" aria-label="How to Edit" className="h-fit w-64 rounded border border-amber-200 bg-amber-50 p-4 text-sm">
          <h2 className="mb-2 font-semibold">How to Edit</h2>
          <ul className="list-disc space-y-1 pl-4"><li>Correct minor typos or mistakes</li><li>Clarify meaning without changing it</li><li>Add related resources or links</li><li>Always respect the author’s intent</li></ul>
        </section>
      </div>
    </Layout>
  );
}
