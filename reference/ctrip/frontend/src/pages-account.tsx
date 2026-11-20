import type { UiPageProps } from "./ui-runtime";
import { Alert, card, input, Layout, link, primary, secondary, text } from "./layout";

export function LoginPage({ data }: UiPageProps) {
  const sms = data["login.mode"] === "sms";
  const sent = data["login.sent"] === true;
  return (
    <Layout data={data} page="login">
      <div className={`${card} mx-auto max-w-md space-y-3`}>
        {text(data.flash) && <p role="status" className="rounded bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{text(data.flash)}</p>}
        <h1 className="text-2xl font-semibold">Log in</h1>
        <div className="flex gap-3 text-sm">
          <button data-testid="UI-login-mode" data-value="password" type="button" className={sms ? link : "font-semibold"}>Password login</button>
          <button data-testid="UI-login-mode" data-value="sms" type="button" className={sms ? "font-semibold" : link}>Verification code login</button>
        </div>
        <form key={sms ? "sms" : "password"} data-testid="UI-login-form" className="space-y-3" noValidate>
          {sms ? (
            <>
              <div><label htmlFor="login-mobile" className="block text-xs text-slate-500">Mobile number</label>
                <div className="flex gap-2"><span className="rounded border border-slate-300 px-2 py-2 text-sm">+86</span><input id="login-mobile" data-testid="UI-login-mobile" className={input} />
                  <button data-testid="UI-login-send" type="button" className={secondary}>{sent ? "Resend code" : "Send code"}</button></div></div>
              <div><label htmlFor="login-code" className="block text-xs text-slate-500">Verification code</label><input id="login-code" data-testid="UI-login-code" className={input} /></div>
            </>
          ) : (
            <>
              <div><label htmlFor="login-account" className="block text-xs text-slate-500">Account</label><input id="login-account" data-testid="UI-login-account" placeholder="Email, username or mobile" className={input} /></div>
              <div><label htmlFor="login-password" className="block text-xs text-slate-500">Password</label><input id="login-password" data-testid="UI-login-password" type="password" className={input} /></div>
            </>
          )}
          <label className="flex items-center gap-2 text-sm"><input data-testid="UI-login-agree" type="checkbox" aria-label="Agree to terms" />I agree to the Service Agreement and Privacy Policy</label>
          <Alert message={text(data["login.error"])} />
          <button data-testid="UI-login-submit" type="submit" className={`${primary} w-full`}>Log in</button>
        </form>
        <a href="/register" className={`${link} text-sm`}>Free registration</a>
      </div>
    </Layout>
  );
}

export function RegisterPage({ data }: UiPageProps) {
  const stage = text(data["reg.stage"]) || "agreement";
  const sent = data["reg.sent"] === true;
  return (
    <Layout data={data} page="register">
      <div className={`${card} mx-auto max-w-md space-y-3`}>
        {stage === "agreement" && (
          <>
            <h1 className="text-2xl font-semibold">Register</h1>
            <div role="dialog" aria-label="Registration agreement and privacy policy" className="space-y-3 rounded border border-slate-200 p-4 text-sm">
              <h2 className="font-semibold">Registration agreement and privacy policy</h2>
              <p className="text-slate-600">Please read the Ctrip service agreement and privacy policy before creating an account.</p>
              <div className="flex justify-end gap-2"><button data-testid="UI-reg-decline" type="button" className={secondary}>Decline</button><button data-testid="UI-reg-agree" type="button" className={primary}>Agree and continue</button></div>
            </div>
          </>
        )}
        {stage === "verify" && (
          <>
            <h1 className="text-2xl font-semibold">Verify mobile number</h1>
            <div><label htmlFor="reg-mobile" className="block text-xs text-slate-500">Mobile number</label>
              <div className="flex gap-2"><span className="rounded border border-slate-300 px-2 py-2 text-sm">+86</span><input id="reg-mobile" data-testid="UI-reg-mobile" className={input} />
                <button data-testid="UI-reg-send" type="button" className={secondary}>{sent ? "Resend code" : "Send code"}</button></div></div>
            <div><label htmlFor="reg-code" className="block text-xs text-slate-500">Verification code</label><input id="reg-code" data-testid="UI-reg-code" className={input} /></div>
            <Alert message={text(data["reg.error"])} />
            <button data-testid="UI-reg-next" type="button" className={`${primary} w-full`}>Next, set password</button>
          </>
        )}
        {stage === "password" && (
          <>
            <h1 className="text-2xl font-semibold">Set password</h1>
            <div><label htmlFor="reg-password" className="block text-xs text-slate-500">Password</label><input id="reg-password" data-testid="UI-reg-password" type="password" className={input} /></div>
            <div><label htmlFor="reg-confirm" className="block text-xs text-slate-500">Confirm password</label><input id="reg-confirm" data-testid="UI-reg-confirm" type="password" className={input} /></div>
            <p className="text-xs text-slate-500">Use at least 8 characters with letters and numbers.</p>
            <Alert message={text(data["reg.error"])} />
            <button data-testid="UI-reg-complete" type="button" className={`${primary} w-full`}>Complete registration</button>
          </>
        )}
      </div>
    </Layout>
  );
}
