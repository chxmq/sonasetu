import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { post, type KarigarDetail, type KarigarRow, type Me } from "../api";
import { KarigarLine } from "../components/rows";
import {
  Button, ButtonLink, Choice, Empty, ErrorText, Field, Flash, Notice, PageTitle, SectionHead, Seal, Select, Skeleton, Summary,
  sentence,
} from "../components/ui";
import { daysBetween, dm, g, heardText, istDate, plural } from "../format";
import { useData, useMe, useSave } from "../hooks";
import { LANG, STATUS, stage } from "../labels";

export function Karigars() {
  const { data, error } = useData<{ karigars: KarigarRow[] }>("/api/karigars");
  const today = useMe().data?.today ?? "";
  if (error) return <ErrorText error={error} />;
  if (!data) return <Skeleton />;
  const ks = data.karigars;
  const scale = Math.max(1, ...ks.map((k) => k.held));
  const nearCap = ks.filter((k) => k.cap_fine_mg && k.held >= k.cap_fine_mg * 0.75).length;
  const quiet = ks.filter((k) => k.silent).length;
  return (
    <div className="space-y-6">
      <PageTitle title="Karigars"><ButtonLink to="/karigars/new" icon="plus" size="sm">Add a karigar</ButtonLink></PageTitle>
      <Flash />
      {ks.length > 0 && (
        <Summary>
          <b>{plural(ks.length, "karigar")}</b>, {ks.filter((k) => k.open_orders > 0).length} with open orders, holding{" "}
          <b>{g(ks.reduce((s, k) => s + Math.max(k.held, 0), 0))} g</b> fine gold.{" "}
          {sentence([
            nearCap > 0 && <b className="text-vermilion">{nearCap} at 75% or more of their limit</b>,
            quiet > 0 && <b className="text-vermilion">{quiet} late with no reply since</b>,
          ], "None near their limit or gone quiet.")}
        </Summary>
      )}
      {ks.length === 0 ? (
        <Empty title="No karigars yet" action={<ButtonLink to="/karigars/new" icon="plus">Add a karigar</ButtonLink>}>
          Add each karigar or workshop you give gold to, with the WhatsApp number they use.
        </Empty>
      ) : (
        <div className="rule-list max-w-3xl border-t border-line">{ks.map((k) => <KarigarLine key={k.id} k={k} scale={scale} today={today} />)}</div>
      )}
    </div>
  );
}

export function NewKarigar() {
  const navigate = useNavigate();
  const then = useSearchParams()[0].get("then");
  const [party, setParty] = useState<"karigar" | "workshop">("karigar");
  const save = useSave((b: Record<string, string>) => post<{ id: number }>("/api/karigars", b), (r, b) => {
    const flash = `${b.name} is added. Every lot you give is sent to this number on WhatsApp to confirm.`;
    navigate(then === "give" ? `/give?karigar=${r.id}` : `/karigars/${r.id}`, { state: { flash } });
  });
  return (
    <div className="max-w-2xl">
      <PageTitle title="Add a karigar" back={{ to: "/karigars", label: "Karigars" }} />
      <form className="space-y-5" onSubmit={(e) => {
        e.preventDefault();
        const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
        save.mutate({ ...f, party_type: party });
      }}>
        <Choice label="This is" value={party} onChange={setParty} options={[
          { value: "karigar", title: "A karigar", detail: "One craftsman working on your gold" },
          { value: "workshop", title: "A workshop", detail: "A unit with several workers" },
        ]} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" name="name" required maxLength={60} placeholder="Ravi" autoComplete="off" />
          <Field label="WhatsApp number" name="phone" type="tel" inputMode="tel" required placeholder="98765 43210" hint="10 digits. Lots are sent here to confirm." />
          <Select label="Messages in" name="lang" options={LANG} defaultValue="hi" />
          <Field label="Gold limit" name="cap" inputMode="decimal" unit="g" placeholder="No limit" hint="Most fine gold he may hold at once. Lots over it are refused." />
          <Field className="sm:col-span-2" label="His UPI ID" name="upi_vpa" placeholder="name@bank" hint="Optional. Lets you pay him by scanning a QR." />
        </div>
        <ErrorText error={save.error} />
        <div className="flex flex-wrap gap-3">
          <Button type="submit" icon="plus" busy={save.isPending}>Add {party === "karigar" ? "karigar" : "workshop"}</Button>
          <ButtonLink to="/karigars" variant="secondary">Cancel</ButtonLink>
        </div>
      </form>
    </div>
  );
}

function Details({ k, me }: { k: KarigarDetail["karigar"]; me: Me }) {
  const [saved, setSaved] = useState(false);
  const save = useSave((b: Record<string, string>) => post(`/api/karigars/${k.id}`, b), () => setSaved(true));
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); setSaved(false); save.mutate(Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>); }}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name" name="name" defaultValue={k.name} required maxLength={60} />
        <Select label="Messages in" name="lang" options={LANG} defaultValue={k.lang} />
        <Field label="His UPI ID" name="upi_vpa" defaultValue={k.upi_vpa ?? ""} placeholder="name@bank" />
        <Field label="Gold limit" name="cap" inputMode="decimal" unit="g" defaultValue={k.cap_fine_mg ? g(k.cap_fine_mg) : ""} placeholder="No limit" />
        <Field label="His GSTIN, if registered" name="gstin" defaultValue={k.gstin ?? ""} maxLength={15} autoCapitalize="characters" />
        <Select label="His state" name="state_code" options={me.states} blank="Not set" defaultValue={k.state_code ?? ""} hint="For the challan, when he has no GSTIN" />
        <Field className="sm:col-span-2" label="His address, for challans" name="address" defaultValue={k.address ?? ""} maxLength={300} />
      </div>
      <ErrorText error={save.error} />
      {saved && <Notice tone="done">Saved.</Notice>}
      <Button type="submit" variant="secondary" busy={save.isPending}>Save details</Button>
    </form>
  );
}

export function KarigarPage() {
  const { id = "" } = useParams();
  const { data, error } = useData<KarigarDetail>(`/api/karigars/${id}`);
  const me = useMe().data;
  if (error) return <><PageTitle title="Karigar" back={{ to: "/karigars", label: "Karigars" }} /><ErrorText error={error} /></>;
  if (!data || !me) return <Skeleton />;
  const { karigar: k, record: r } = data;
  const share = k.cap_fine_mg ? Math.round((Math.max(k.held, 0) / k.cap_fine_mg) * 100) : null;
  const heard = heardText(k.last_heard, data.today);
  const days = k.last_heard ? daysBetween(istDate(k.last_heard), data.today) : 0;
  return (
    <div className="space-y-6">
      <PageTitle title={k.name} back={{ to: "/karigars", label: "Karigars" }}>
        <div className="flex flex-wrap gap-2">
          <ButtonLink to={`/give?karigar=${k.id}`} icon="give" size="sm">Give gold</ButtonLink>
          {k.demo && <ButtonLink to={`/phone/${k.id}`} icon="phone" size="sm" variant="secondary">His phone (demo)</ButtonLink>}
        </div>
      </PageTitle>
      <Flash />
      <Summary>
        {k.held >= 0 ? <>He has <b>{g(k.held)} g</b> fine gold</> : <>You owe him <b>{g(-k.held)} g</b> fine gold</>}
        {share === null ? ", no limit set" : <>, {share >= 100
          ? <b className="text-vermilion">{share}% of his {g(k.cap_fine_mg!)} g limit</b> : `${share}% of his ${g(k.cap_fine_mg!)} g limit`}</>}.{" "}
        {plural(data.orders.filter((o) => stage(o.status) !== "done").length, "open order")}
        {r.late > 0 && <>, <b className="text-vermilion">{r.late} late</b></>}.{" "}
        {k.last_heard ? `${heard[0].toUpperCase()}${heard.slice(1)}${days > 1 ? `, ${days} days ago` : ""}.`
          : data.orders.length > 0 ? <b className="text-vermilion">He has not answered any message yet.</b> : "He has not answered any message yet."}
      </Summary>
      {k.opted_out_at && <Notice>{k.name} has stopped WhatsApp messages from SonaSetu. He can send START to get them again.</Notice>}

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] lg:gap-10">
        <section aria-labelledby="k-orders">
          <SectionHead id="k-orders" title="Orders" />
          {data.orders.length === 0 ? (
            <Empty title="No orders yet" action={<ButtonLink to={`/give?karigar=${k.id}`} icon="give">Give gold</ButtonLink>}>
              Give {k.name} gold for an order and it shows here.
            </Empty>
          ) : (
            <ul className="rule-list border-y border-line">
              {data.orders.map((o) => (
                <li key={o.id}>
                  <Link to={`/orders/${o.id}`} className="group grid grid-cols-[18px_1fr_auto] items-center gap-3.5 py-3.5 text-ink no-underline">
                    <Seal state={o.status.endsWith("_disputed") ? "problem" : o.status === "done" ? "confirmed" : "waiting"} label={STATUS[o.status]} />
                    <span className="min-w-0">
                      <span className="block truncate font-semibold group-hover:text-wine">#{o.id} {o.title}</span>
                      <span className={o.overdue ? "text-sm font-medium text-vermilion" : "text-sm text-ink-mute"}>{o.overdue ? "late · " : ""}{STATUS[o.status]} · due {dm(o.due_date)}</span>
                    </span>
                    <span className="text-right font-semibold">{o.status === "open" ? `${g(o.out_mg)} g` : ""}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
        <div className="space-y-8">
          <section aria-labelledby="k-record">
            <SectionHead id="k-record" title="His record with you" />
            <p className="text-[16px] leading-relaxed">
              {plural(r.orders, "order")}, {r.done} settled{r.late > 0 && <>, <b className="text-vermilion">{r.late} late now</b></>}.{" "}
              Of your lines he confirmed {r.confirmed}, said {r.disputed} {r.disputed === 1 ? "was" : "were"} wrong,
              and {r.waiting} {r.waiting === 1 ? "is" : "are"} waiting for his answer.
            </p>
            <p className="mt-2 text-sm text-ink-mute">Counted from the lines and orders in your SonaSetu account. Cancelled lines are left out.</p>
          </section>
          <section aria-labelledby="k-details">
            <SectionHead id="k-details" title="Details" />
            <p className="mb-4 text-[15px] text-ink-mute">WhatsApp {k.phone.replace(/^91/, "+91 ")}{k.demo ? " · demo number, never messaged" : ""}</p>
            <Details k={k} me={me} />
          </section>
        </div>
      </div>
    </div>
  );
}
