import type { UiPageProps } from "./ui-runtime";
import { card, input, Layout, link, Message, primary, text } from "./layout";

export const AGREEMENT = "I have read and agree to abide by Terms of Service and Privacy Policy of 12306.cn.";

export function LoginPage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="login">
      <div className={`${card} mx-auto max-w-md space-y-3`}>
        <h1 className="text-2xl font-semibold">Account login</h1>
        <form data-testid="UI-login-form" className="space-y-3">
          <input data-testid="UI-login-account" placeholder="Email/Username/Mobile number" className={input} />
          <input data-testid="UI-login-password" type="password" placeholder="Password" className={input} />
          <Message value={data["login.error"]} />
          <button data-testid="UI-login-submit" type="button" className={`${primary} w-full`}>LOGIN</button>
        </form>
        <div className="flex justify-between text-sm"><a href="/recovery" className={link}>Forgot password?</a><a href="/register" className={link}>No account yet? Register now.</a></div>
      </div>
    </Layout>
  );
}

const field = (id: string, label: string, type = "text") => (
  <div key={id}><label htmlFor={id} className="mb-1 block text-xs text-slate-500">{label}</label><input id={id} data-testid={`UI-${id}`} type={type} autoComplete="off" className={input} /></div>
);

export function RegisterPage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="register">
      <div className={`${card} mx-auto max-w-2xl space-y-3`}>
        <h1 className="text-2xl font-semibold">Registration</h1>
        <div className="grid grid-cols-2 gap-3">
          <div><label htmlFor="reg-nationality" className="mb-1 block text-xs text-slate-500">Nationality</label>
            <select id="reg-nationality" data-testid="UI-reg-nationality" defaultValue="Please select" className={input}><option>Please select</option><option>China</option><option>United States</option><option>Japan</option></select></div>
          {field("reg-name", "Name")}{field("reg-passport", "Passport number")}{field("reg-expiration", "Passport expiration date")}{field("reg-birth", "Date of birth")}
          <fieldset role="group" aria-label="Gender" className="flex items-center gap-3 text-sm"><legend className="sr-only">Gender</legend>
            {["Male", "Female"].map(gender => <label key={gender} className="flex items-center gap-1"><input data-testid="UI-reg-gender" type="radio" name="reg-gender" value={gender} />{gender}</label>)}</fieldset>
          {field("reg-username", "Username")}{field("reg-password", "Password", "password")}{field("reg-confirm", "Confirm Password", "password")}{field("reg-email", "Email address")}
        </div>
        <div className="flex items-center gap-2 text-sm"><input id="reg-agree" data-testid="UI-reg-agree" type="checkbox" aria-label={AGREEMENT} />
          <span>I have read and agree to abide by <a href="/terms" className={link}>Terms of Service</a> and <a href="/privacy" className={link}>Privacy Policy</a> of 12306.cn.</span></div>
        <Message value={data["reg.error"]} />
        <button data-testid="UI-reg-submit" type="button" className={primary}>Register</button>
      </div>
    </Layout>
  );
}

export function RecoveryPage({ data }: UiPageProps) {
  const verified = data["recover.verified"] === true;
  return (
    <Layout data={data} page="recovery">
      <div className={`${card} mx-auto max-w-md space-y-3`}>
        <h1 className="text-2xl font-semibold">Forgot password</h1>
        {verified ? <>{field("rec-password", "New password:", "password")}{field("rec-confirm", "Confirm new password:", "password")}</>
          : <>{field("rec-email", "Email:")}{field("rec-passport", "ID number:")}</>}
        <Message value={data["recover.error"]} />
        <button data-testid="UI-rec-submit" type="button" className={primary}>submit</button>
      </div>
    </Layout>
  );
}

export { text };
