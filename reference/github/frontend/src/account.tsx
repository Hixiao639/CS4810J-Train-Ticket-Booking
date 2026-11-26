import { useState, type FormEvent } from "react";
import { post, put } from "./http";
import { Link, navigate } from "./router";
import { signIn, useSession } from "./session";
import { Field, input, linkClass, Message, primary } from "./ui";

const shell = "mx-auto mt-10 w-full max-w-sm space-y-4 rounded-md border border-gray-200 bg-white p-6";

export function Login() {
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const notice = new URLSearchParams(window.location.search).get("notice") ?? "";
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await signIn(login, password);
    if (!result.ok) { setError(result.error || "Invalid credentials"); setPassword(""); return; }
    navigate("/");
  };
  return (
    <main>
      <form onSubmit={submit} className={shell}>
        <h1 className="text-xl font-semibold">Sign in to Codehub</h1>
        <Message text={notice} tone="ok" />
        <Message text={error} />
        <Field label="Username or email"><input className={input} value={login} onChange={e => setLogin(e.target.value)} autoComplete="username" /></Field>
        <Field label="Password"><input type="password" className={input} value={password} onChange={e => setPassword(e.target.value)} autoComplete="current-password" /></Field>
        <button type="submit" className={`${primary} w-full`}>Sign in</button>
        <div className="flex justify-between text-sm">
          <Link href="/signup" className={linkClass}>Create an account</Link>
          <Link href="/password_reset" className={linkClass}>Forgot password</Link>
        </div>
      </form>
    </main>
  );
}

export function Signup() {
  const [form, setForm] = useState({ username: "", email: "", password: "", confirm: "", agree: false });
  const [errors, setErrors] = useState<string[]>([]);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post<{ errors?: string[] }>("/api/users", form);
    if (!result.ok) {
      setErrors(result.data?.errors ?? [result.error || "Registration failed"]);
      setForm(f => ({ ...f, password: "", confirm: "" }));
      return;
    }
    navigate(`/login?notice=${encodeURIComponent("Account created. Sign in to continue.")}`);
  };
  const set = (key: keyof typeof form) => (e: { target: HTMLInputElement }) => setForm(f => ({ ...f, [key]: key === "agree" ? e.target.checked : e.target.value }));
  return (
    <main>
      <form onSubmit={submit} className={shell} noValidate>
        <h1 className="text-xl font-semibold">Create your account</h1>
        {errors.length > 0 && <ul role="alert" className="space-y-1 rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">{errors.map(e => <li key={e}>{e}</li>)}</ul>}
        <Field label="Username"><input className={input} value={form.username} onChange={set("username")} /></Field>
        <Field label="Email"><input type="email" className={input} value={form.email} onChange={set("email")} /></Field>
        <Field label="Password"><input type="password" className={input} value={form.password} onChange={set("password")} /></Field>
        <Field label="Confirm password"><input type="password" className={input} value={form.confirm} onChange={set("confirm")} /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.agree} onChange={set("agree")} />Agree to the terms</label>
        <p className="text-xs text-gray-500">Use 12 or more characters with upper and lower case letters, a digit and a symbol.</p>
        <button type="submit" className={`${primary} w-full`}>Create account</button>
      </form>
    </main>
  );
}

export function PasswordReset() {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState<string | null>(null);
  const [form, setForm] = useState({ code: "", password: "", confirm: "" });
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const send = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post<{ code: string }>("/api/password-reset", { email });
    if (result.ok) { setCode(result.data.code); setError(""); }
  };
  const reset = async (event: FormEvent) => {
    event.preventDefault();
    const result = await post("/api/password-reset/confirm", { email, ...form });
    setForm(f => ({ ...f, password: "", confirm: "" }));
    if (!result.ok) { setError(result.error); return; }
    setError("");
    setDone(true);
  };
  return (
    <main>
      <div className={shell}>
        <h1 className="text-xl font-semibold">Reset your password</h1>
        {code === null ? (
          <form onSubmit={send} className="space-y-4">
            <Field label="Email"><input type="email" className={input} value={email} onChange={e => setEmail(e.target.value)} /></Field>
            <button type="submit" className={`${primary} w-full`}>Send reset link</button>
          </form>
        ) : done ? (
          <Message text="Password updated" tone="ok" />
        ) : (
          <form onSubmit={reset} className="space-y-4">
            <p className="text-sm">{`Your verification code is ${code}`}</p>
            <Message text={error} />
            <Field label="Verification code"><input className={input} value={form.code} onChange={e => setForm({ ...form, code: e.target.value })} /></Field>
            <Field label="New password"><input type="password" className={input} value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} /></Field>
            <Field label="Confirm password"><input type="password" className={input} value={form.confirm} onChange={e => setForm({ ...form, confirm: e.target.value })} /></Field>
            <button type="submit" className={`${primary} w-full`}>Reset password</button>
          </form>
        )}
      </div>
    </main>
  );
}

function SettingsShell({ children }: { children: React.ReactNode }) {
  const { user } = useSession();
  if (!user) return <main className="p-8"><p>Sign in to continue.</p></main>;
  return (
    <main className="mx-auto flex max-w-4xl gap-6 p-8">
      <nav aria-label="Settings sections" className="w-56 space-y-1 text-sm">
        <Link href="/settings" className="block rounded px-2 py-1 hover:bg-gray-100">Public profile</Link>
        <Link href="/settings/security" className="block rounded px-2 py-1 hover:bg-gray-100">Password and authentication</Link>
      </nav>
      <section className="flex-1">{children}</section>
    </main>
  );
}

export function AccountSettings() {
  const { user } = useSession();
  return (
    <SettingsShell>
      <h1 className="mb-4 text-xl font-semibold">Public profile</h1>
      <p className="text-sm">{user?.email}</p>
    </SettingsShell>
  );
}

export function PasswordSettings() {
  const [form, setForm] = useState({ current: "", password: "", confirm: "" });
  const [message, setMessage] = useState<{ text: string; ok: boolean }>({ text: "", ok: false });
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await put("/api/me/password", form);
    setForm({ current: "", password: "", confirm: "" });
    setMessage(result.ok ? { text: "Password updated", ok: true } : { text: result.error, ok: false });
  };
  return (
    <SettingsShell>
      <h1 className="mb-4 text-xl font-semibold">Change password</h1>
      <form onSubmit={submit} className="max-w-sm space-y-4">
        <Message text={message.text} tone={message.ok ? "ok" : "error"} />
        <Field label="Current password"><input type="password" className={input} value={form.current} onChange={e => setForm({ ...form, current: e.target.value })} /></Field>
        <Field label="New password"><input type="password" className={input} value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} /></Field>
        <Field label="Confirm password"><input type="password" className={input} value={form.confirm} onChange={e => setForm({ ...form, confirm: e.target.value })} /></Field>
        <button type="submit" className={primary}>Update password</button>
      </form>
    </SettingsShell>
  );
}
