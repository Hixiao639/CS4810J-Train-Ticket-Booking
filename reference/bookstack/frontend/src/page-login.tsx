import type { UiPageProps } from "./ui-runtime";
import { Card, Layout, primary, text } from "./layout";

export function Page({ data }: UiPageProps) {
  const error = text(data["login.error"]);
  return (
    <Layout data={data} page="login">
      <Card className="mx-auto max-w-md">
        <h1 className="mb-6 text-2xl font-light">Log In</h1>
        {error && <p role="alert" className="mb-4 rounded bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
        <form data-testid="UI-login-form" className="flex flex-col gap-4">
          <div>
            <label htmlFor="login-email" className="mb-1 block text-sm font-medium">Email</label>
            <input id="login-email" data-testid="UI-login-email" type="email" autoComplete="username" className="w-full rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-sky-600" />
          </div>
          <div>
            <label htmlFor="login-password" className="mb-1 block text-sm font-medium">Password</label>
            <input id="login-password" data-testid="UI-login-password" type="password" autoComplete="current-password" className="w-full rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-sky-600" />
          </div>
          <div className="flex items-center justify-between">
            <label className="flex items-center gap-2 text-sm">
              <input data-testid="UI-login-remember" type="checkbox" defaultChecked={false} className="h-4 w-4" />
              Remember Me
            </label>
            <button data-testid="UI-login-submit" type="submit" className={primary}>Login</button>
          </div>
        </form>
      </Card>
    </Layout>
  );
}
