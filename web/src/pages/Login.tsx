import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router";
import { post, type Me } from "../api";
import { Button, ErrorText, Field } from "../components/ui";

export function Login() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/";

  async function submit(form: HTMLFormElement) {
    const data = new FormData(form);
    setBusy(true);
    setError(null);
    try {
      const me = await post<Me>("/api/login", { phone: data.get("phone"), password: data.get("password") });
      qc.clear();
      qc.setQueryData(["me"], me);
      navigate(from, { replace: true });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[1.1fr_1fr]">
      <section className="flex flex-col justify-between bg-maroon px-6 py-8 text-on-maroon sm:px-10 lg:px-14 lg:py-14">
        <div>
          <p className="figure text-[44px] text-leaf sm:text-[64px]">SonaSetu</p>
          <p className="mt-2 text-[16px] text-on-maroon-mute">Gold job-work ledger</p>
        </div>
        <div className="mt-8 hidden max-w-md lg:block">
          <p className="text-xl leading-relaxed text-on-maroon">
            Every gram you give a karigar is written here and confirmed by him on WhatsApp, so both of you hold the same account.
          </p>
          <ul className="mt-6 space-y-2 text-[15px] text-on-maroon-mute">
            <li>Fine gold worked out from weight, stones and touch</li>
            <li>His confirmation, or his reason in a voice note</li>
            <li>Job-work challans and a file for your CA</li>
          </ul>
        </div>
      </section>
      <section className="flex items-start justify-center px-6 py-10 sm:px-10 lg:items-center">
        <form className="w-full max-w-sm space-y-5" onSubmit={(e) => { e.preventDefault(); submit(e.currentTarget); }}>
          <h1 className="figure text-[32px] text-heading">Log in to your shop</h1>
          <Field label="Phone number" name="phone" type="tel" inputMode="tel" autoComplete="username" required autoFocus />
          <Field label="Password" name="password" type="password" autoComplete="current-password" required />
          <ErrorText error={error} />
          <Button type="submit" className="w-full" busy={busy}>{busy ? "Logging in…" : "Log in"}</Button>
        </form>
      </section>
    </div>
  );
}
