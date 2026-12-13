import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { post, type Me } from "../api";
import { Icon, type IconName } from "../components/icons";
import { Button, ButtonLink, Empty, ErrorText, Field, Notice, PageTitle } from "../components/ui";
import { useMe, useSave } from "../hooks";

export function Shop() {
  const me = useMe().data!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [saved, setSaved] = useState(false);
  const save = useSave((b: Record<string, string>) => post<Me>("/api/profile", b), (m) => { qc.setQueryData(["me"], m); setSaved(true); });
  const logout = useSave(() => post("/api/logout"), () => { qc.clear(); navigate("/login", { replace: true }); });
  return (
    <div className="max-w-2xl space-y-8">
      <PageTitle title={me.name} />
      <section className="space-y-4">
        <p className="text-[15px] text-ink-mute">Logged in with {me.phone}. These details go on your challans and payment QR codes.</p>
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); setSaved(false); save.mutate(Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>); }}>
          <Field label="Shop UPI ID" name="upi_vpa" defaultValue={me.upi_vpa ?? ""} placeholder="shop@bank" hint="Karigars who owe you pay to this by scanning a QR." />
          <Field label="GSTIN" name="gstin" defaultValue={me.gstin ?? ""} maxLength={15} autoCapitalize="characters" hint="Checked as you save. Needed on job-work challans." />
          <Field label="Shop address" name="address" defaultValue={me.address ?? ""} maxLength={300} />
          <ErrorText error={save.error} />
          {saved && <Notice tone="done">Saved.</Notice>}
          <Button type="submit" busy={save.isPending}>Save</Button>
        </form>
      </section>
      <section className="border-t border-line pt-6">
        <h2 className="figure text-2xl text-heading">Log out</h2>
        <p className="mt-1 mb-3 text-[15px] text-ink-mute">Logs this shop out on every phone and computer it is open on.</p>
        <Button variant="secondary" icon="logout" busy={logout.isPending} onClick={() => logout.mutate(undefined)}>Log out everywhere</Button>
        <ErrorText error={logout.error} />
      </section>
    </div>
  );
}

export function More() {
  const items: [string, string, IconName, string][] = [
    ["/take-back", "Take work back", "take", "Record finished pieces or scrap coming back"],
    ["/phone", "Karigar's phone", "phone", "Answer as a demo karigar, on a simulated WhatsApp"],
    ["/challans", "Challans and CA", "challan", "Print job-work challans, download the file for your CA"],
    ["/shop", "Shop details", "shop", "UPI ID, GSTIN, address, log out"],
  ];
  return (
    <div className="space-y-4">
      <PageTitle title="More" />
      <ul className="rule-list border-y border-line">
        {items.map(([to, label, icon, detail]) => (
          <li key={to}>
            <Link to={to} className="flex items-center gap-4 py-4 text-ink no-underline">
              <span className="flex size-10 items-center justify-center rounded-full bg-shelf text-maroon"><Icon name={icon} /></span>
              <span className="min-w-0 flex-1"><span className="block font-semibold">{label}</span><span className="block text-sm text-ink-mute">{detail}</span></span>
              <Icon name="right" size={18} className="text-ink-mute" />
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function NotFound() {
  return (
    <Empty title="This page does not exist" action={<ButtonLink to="/">Go to the home screen</ButtonLink>}>
      The link may be old, or the order or karigar belongs to another shop.
    </Empty>
  );
}
