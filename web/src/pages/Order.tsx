import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { post, type Entry, type OrderDetail, type Payment } from "../api";
import { orderSeal } from "../components/rows";
import {
  Board, Button, ButtonLink, CancelWith, ErrorText, Field, Figure, Flash, Notice, PageTitle, Seal, SectionHead, Select,
  Skeleton, cx, type SealState,
} from "../components/ui";
import { daysBetween, dm, dmy, dueText, g, inr, istDate, pct, plural, rupeesInput, when } from "../format";
import { useData, useSave } from "../hooks";
import { BASIS, DELIVERY, KIND, LABOUR, METHOD, MODE, STATUS, WORK } from "../labels";

type Said = OrderDetail["said"][string];

/** What the karigar said about a line, and how its WhatsApp message travelled. */
function Talk({ said, delivery }: { said?: Said; delivery?: { status: string; error: string | null } }) {
  if (!said?.length && !delivery) return null;
  return (
    <div className="mt-1.5 space-y-1.5 text-sm">
      {said?.map((m) => (
        <div key={m.id} className="rounded-lg border border-line bg-shelf px-3 py-2">
          <span className="text-ink-mute">He said: </span>{m.text || (m.audio ? "a voice note" : "")}
          {m.audio && <audio controls preload="none" src={`/api/media/${m.id}`} className="mt-1.5 block h-9 w-full max-w-xs" />}
        </div>
      ))}
      {delivery && DELIVERY[delivery.status] && (
        <div className={delivery.status === "failed" ? "text-vermilion" : "text-ink-mute"}>
          WhatsApp: {DELIVERY[delivery.status]}{delivery.status === "failed" && delivery.error ? `. ${delivery.error}` : ""}
        </div>
      )}
    </div>
  );
}

function answerSeal(x: { void_at: string | null; ack: string | null }): SealState {
  return x.void_at ? "cancelled" : x.ack === "confirm" ? "confirmed" : x.ack === "dispute" ? "problem" : "waiting";
}

function Answer({ x, name }: { x: { void_at: string | null; void_reason: string | null; ack: string | null; ack_note: string | null; ack_via: string | null }; name: string }) {
  if (x.void_at) return <span className="text-ink-mute">Cancelled: {x.void_reason}</span>;
  if (x.ack === "confirm") return <span>Confirmed by {name}{x.ack_via === "sim" ? " on the demo phone" : " on WhatsApp"}</span>;
  if (x.ack === "dispute") return <span className="font-medium text-vermilion">{name} says this is wrong{x.ack_note ? `: ${x.ack_note}` : ""}</span>;
  return <span className="text-ink-mute">Waiting for {name}'s answer</span>;
}

function Line({ e, view, onVoid, busy }: { e: Entry; view: OrderDetail; onVoid: (reason: string) => void; busy: boolean }) {
  const key = `entry:${e.id}`;
  const voided = !!e.void_at;
  const low = e.kind === "receipt" && e.touch_bp < view.job.target_touch_bp && !voided;
  return (
    <li className="grid grid-cols-[18px_1fr_auto] gap-x-3.5 py-4">
      <div className="pt-1"><Seal state={answerSeal(e)} /></div>
      <div className="min-w-0">
        <div className="font-semibold">
          {KIND[e.kind]}{e.pieces ? `, ${plural(e.pieces, "piece")}` : ""}
          <span className="ml-2 text-sm font-normal text-ink-mute">{when(e.created_at)}</span>
        </div>
        <div className={cx("text-sm text-ink-mute", voided && "line-through")}>
          {g(e.gross_mg)} g{e.stone_mg ? ` less ${g(e.stone_mg)} g stones` : ""} at {pct(e.touch_bp)} touch · {METHOD[e.touch_method]}
        </div>
        {low && <div className="text-sm font-medium text-vermilion">Below the agreed {pct(view.job.target_touch_bp)} touch</div>}
        {e.note && <div className="text-sm">Note: {e.note}</div>}
        {e.photo > 0 && (
          <a href={`/api/entries/${e.id}/photo`} target="_blank" rel="noopener" className="mt-2 inline-block" title="Open the photo of the scale">
            <img src={`/api/entries/${e.id}/photo`} alt={`The scale for this lot, ${g(e.gross_mg)} g`} loading="lazy"
              className={cx("size-16 rounded-lg border border-line object-cover", voided && "opacity-50")} />
          </a>
        )}
        <div className="mt-1 text-[15px]"><Answer x={e} name={view.karigar.name} /></div>
        <Talk said={view.said[key]} delivery={view.delivery[key]} />
        <div className="mt-1.5 flex flex-wrap items-start gap-x-5 gap-y-1 text-sm">
          {e.challan && !voided && <Link to={`/challans/${e.id}`} className="text-wine">Challan {e.challan}</Link>}
          {view.status === "open" && !voided && <CancelWith label="Cancel this line" busy={busy} onCancel={onVoid} />}
        </div>
      </div>
      <div className={cx("text-right", voided && "text-ink-mute line-through")}>
        <div className="text-[17px] font-semibold">{e.kind === "issue" ? "" : "− "}{g(e.fine_mg)} g</div>
        <div className="text-[13px] text-ink-mute">fine {e.kind === "issue" ? "given" : "back"}</div>
      </div>
    </li>
  );
}

function Halves({ view }: { view: OrderDetail }) {
  const r = view.rec;
  const back = r.finished + r.scrap + r.allowance;
  const diff = r.issued - back; // shortfall - earned
  const open = view.status === "open";
  const row = (label: ReactNode, mg: number) => (
    <div className="flex justify-between gap-3 py-1.5"><span className="text-ink-mute">{label}</span><span className="font-medium whitespace-nowrap">{g(mg)} g</span></div>
  );
  return (
    <section aria-labelledby="rec-h">
      <SectionHead id="rec-h" title="The account in fine gold" />
      <div className="grid grid-cols-2 border-y border-line text-[15px]">
        <div className="border-r border-line py-3 pr-4">
          <div className="mb-1 font-semibold">Given</div>
          {row("Gold given", r.issued)}
        </div>
        <div className="py-3 pl-4">
          <div className="mb-1 font-semibold">Back</div>
          {row("Finished work", r.finished)}
          {row("Scrap, unused", r.scrap)}
          {row(`Wastage, ${pct(view.job.wastage_bp)}%`, r.allowance)}
        </div>
        <div className="figure border-t border-r border-line py-3 pr-4 text-right text-2xl text-heading">{g(r.issued)} g</div>
        <div className="figure border-t border-line py-3 pl-4 text-right text-2xl text-heading">{g(back)} g</div>
      </div>
      <div className={cx("mt-3 flex items-baseline justify-between gap-3 rounded-xl border px-4 py-3",
        diff === 0 ? "border-leaf/60 bg-confirm-wash" : diff > 0 && !open ? "border-vermilion-line bg-vermilion-wash" : "border-line bg-shelf")}>
        <span className="font-semibold">
          {diff === 0 ? "Balanced" : diff > 0 ? (open ? `Still with ${view.karigar.name}, after wastage` : `${view.karigar.name} owes`) : `${view.karigar.name} saved; you owe him`}
        </span>
        <span className="figure text-2xl text-heading">{g(Math.abs(diff))} g</span>
      </div>
      {open && <p className="mt-2 text-sm text-ink-mute">While work is still with him, this includes gold he has yet to send back. Wastage is counted on the {BASIS[view.job.basis]}.</p>}
      {r.out < 0 && <Notice tone="problem" className="mt-3">More fine gold has come back than was given. Check the weights and touch.</Notice>}
    </section>
  );
}

function Terms({ view }: { view: OrderDetail }) {
  const j = view.job;
  const item = (k: string, v: ReactNode) => <div className="flex justify-between gap-4 py-2"><dt className="text-ink-mute">{k}</dt><dd className="text-right">{v}</dd></div>;
  return (
    <section aria-labelledby="terms-h">
      <SectionHead id="terms-h" title="Agreed terms" />
      <dl className="rule-list border-y border-line text-[15px]">
        {item("Work", WORK[j.work_type])}
        {item("Finished touch", pct(j.target_touch_bp))}
        {item("Wastage", `${pct(j.wastage_bp)}% of the ${BASIS[j.basis]}`)}
        {item("Labour", `${inr(j.labour_paise)} ${LABOUR[j.labour_basis]}`)}
        {item("Due", dmy(j.due_date))}
        {j.occasion_date && item("Customer's occasion", dmy(j.occasion_date))}
        {item("Karigar", <Link to={`/karigars/${view.karigar.id}`} className="text-wine">{view.karigar.name}</Link>)}
      </dl>
      {view.due_changes.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm text-ink-mute">
          {view.due_changes.map((d) => <li key={d.created_at}>Due date moved to {dm(d.due_date)} on {when(d.created_at)}: {d.reason}</li>)}
        </ul>
      )}
    </section>
  );
}

function PaymentRow({ p, view, onVoid, busy }: { p: Payment; view: OrderDetail; onVoid: (r: string) => void; busy: boolean }) {
  return (
    <li className="grid grid-cols-[18px_1fr] gap-x-3.5 py-3">
      <div className="pt-1"><Seal state={answerSeal(p)} /></div>
      <div>
        <div className={cx("font-semibold", p.void_at && "line-through text-ink-mute")}>
          {p.mode === "gold" ? `${g(p.amount)} g fine gold` : `${inr(p.amount)} by ${MODE[p.mode]}`}{p.ref ? `, reference ${p.ref}` : ""}
          <span className="ml-2 text-sm font-normal text-ink-mute">{when(p.created_at)}</span>
        </div>
        <div className="text-[15px]"><Answer x={p} name={view.karigar.name} /></div>
        <Talk said={view.said[`payment:${p.id}`]} delivery={view.delivery[`payment:${p.id}`]} />
        {!p.void_at && p.ack !== "confirm" && <div className="mt-1"><CancelWith label="Cancel this payment" busy={busy} onCancel={onVoid} /></div>}
      </div>
    </li>
  );
}

function Settle({ view, id }: { view: OrderDetail; id: string }) {
  const s = view.settlement, left = view.left, name = view.karigar.name;
  const send = useSave((bhav: string) => post(`/api/jobs/${id}/settlement`, { bhav }));
  const cancel = useSave((reason: string) => post(`/api/settlements/${s!.id}/void`, { reason }));
  const pay = useSave((b: { mode: string; amount: string; ref: string }) => post(`/api/settlements/${s!.id}/payment`, b));
  const voidPay = useSave((a: { id: number; reason: string }) => post(`/api/payments/${a.id}/void`, { reason: a.reason }));
  const [picked, setMode] = useState("upi");
  const modes: Record<string, string> = { ...(left && left.cash > 0 ? { upi: "UPI", cash: "Cash" } : {}), ...(left && left.gold > 0 ? { gold: "Fine gold" } : {}) };
  const mode = picked in modes ? picked : Object.keys(modes)[0] ?? "upi"; // what is still owed decides the choices

  if (!s) {
    if (view.status !== "open") return null;
    const unconfirmed = view.entries.filter((e) => !e.void_at && e.ack !== "confirm").length;
    return (
      <section id="settle" aria-labelledby="settle-h">
        <SectionHead id="settle-h" title="Settle this order" />
        <form className="space-y-4 border-t border-line pt-4" onSubmit={(e) => { e.preventDefault(); send.mutate(String(new FormData(e.currentTarget).get("bhav") ?? "")); }}>
          <p className="text-[15px] text-ink-mute">Send this when all the work is back. {name} sees the account on WhatsApp and accepts it or says what is wrong.</p>
          {unconfirmed > 0 && <p className="flex items-center gap-2 text-[15px] font-medium text-wine"><Seal state="waiting" size={14} />{plural(unconfirmed, "line")} still {unconfirmed === 1 ? "needs" : "need"} {name}'s confirmation first.</p>}
          <Field label="Gold rate, to turn gold owed into cash" name="bhav" inputMode="decimal" unit="₹/g" placeholder="Leave empty to keep it owed in gold"
            hint="Rupees per gram of fine gold. Without a rate, gold owed either way stays owed in gold." />
          <ErrorText error={send.error} />
          <Button type="submit" busy={send.isPending}>Send the settlement to {name}</Button>
        </form>
      </section>
    );
  }

  const goldLine = s.shortfall_mg || s.earned_mg;
  return (
    <section id="settle" aria-labelledby="settle-h">
      <SectionHead id="settle-h" title="Settlement" />
      <div className="border-t border-line pt-1">
        <dl className="rule-list text-[15px]">
          <div className="flex justify-between gap-4 py-2"><dt>Labour</dt><dd>{inr(s.labour_paise)}</dd></div>
          {goldLine > 0 && (
            <div className="flex justify-between gap-4 py-2">
              <dt>{s.shortfall_mg ? `${name} owes` : `You owe ${name}`} {g(goldLine)} g fine gold, {s.bhav_paise_per_g ? `at ${inr(s.bhav_paise_per_g)} a gram` : "kept owed in gold"}</dt>
              <dd className="whitespace-nowrap">{s.bhav_paise_per_g ? `${s.shortfall_mg ? "−" : "+"}\u00a0${inr(Math.abs(s.net_paise - s.labour_paise))}` : ""}</dd>
            </div>
          )}
          <div className="flex items-baseline justify-between gap-4 py-3">
            <dt className="font-semibold">{s.net_paise > 0 ? `You pay ${name}` : s.net_paise < 0 ? `${name} pays you` : "No cash due"}</dt>
            <dd className="figure text-3xl text-heading">{inr(Math.abs(s.net_paise))}</dd>
          </div>
        </dl>
        <div className="mt-2 flex items-start gap-3 text-[15px]">
          <div className="pt-1"><Seal state={answerSeal({ void_at: null, ack: s.ack })} /></div>
          <div>
            {s.ack === "confirm" ? <>Accepted by {name}, {when(s.ack_at!)}.</> : s.ack === "dispute"
              ? <span className="text-vermilion">{name} does not accept this{s.ack_note ? `: ${s.ack_note}` : ""}. Cancel it, correct the lines, and send it again.</span>
              : <>Sent {when(s.created_at)}. Waiting for {name}'s answer.</>}
            <Talk said={view.said[`settlement:${s.id}`]} delivery={view.delivery[`settlement:${s.id}`]} />
            {s.ack !== "confirm" && <div className="mt-1"><CancelWith label="Cancel this settlement" busy={cancel.isPending} onCancel={(r) => cancel.mutate(r)} /></div>}
            <ErrorText error={cancel.error} />
          </div>
        </div>

        {left && (
          <div className="mt-5 border-t border-line pt-4">
            {view.payments.length > 0 && (
              <>
                <h3 className="font-semibold">Payments</h3>
                <ul className="rule-list">{view.payments.map((p) => <PaymentRow key={p.id} p={p} view={view} busy={voidPay.isPending} onVoid={(reason) => voidPay.mutate({ id: p.id, reason })} />)}</ul>
                <ErrorText error={voidPay.error} />
              </>
            )}
            {view.status === "done" && <p className="mt-3 flex items-center gap-2 font-semibold text-heading"><Seal state="confirmed" size={14} />Settled in full. Both of you have confirmed every line and payment.</p>}
            {view.status === "payment_sent" && <p className="mt-2 text-[15px] text-ink-mute">Waiting for {name} to confirm the last payment.</p>}
            {view.status === "to_pay" && (
              <>
                <p className="mt-2 text-lg">
                  Still owed: {left.cash > 0 && <b>{inr(left.cash)} {left.karigar_pays ? `from ${name}` : `to ${name}`}</b>}
                  {left.cash > 0 && left.gold > 0 && " and "}
                  {left.gold > 0 && <b>{g(left.gold)} g fine gold {left.karigar_gives_gold ? `from ${name}` : `to ${name}`}</b>}
                </p>
                {view.upi ? (
                  <div className="mt-3 flex flex-wrap items-center gap-5">
                    <img src={view.upi.qr} alt={`UPI QR code for ${inr(left.cash)}`} className="size-40 rounded-lg border border-line bg-white p-2" />
                    <div className="max-w-xs text-[15px]">
                      <p>{left.karigar_pays ? `${name} scans this to pay you` : "Scan with any UPI app to pay"} {inr(left.cash)}. The money goes straight from bank to bank.</p>
                      <a href={view.upi.link} className="mt-2 inline-block text-wine">Open in a UPI app on this phone</a>
                    </div>
                  </div>
                ) : left.cash > 0 && (
                  <p className="mt-2 text-sm text-ink-mute">No UPI ID is saved for {left.karigar_pays ? "your shop" : name}, so no payment QR can be shown.</p>
                )}
                <form className="mt-4 grid gap-4 sm:grid-cols-3" onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  pay.mutate({ mode, amount: String(f.get("amount") ?? ""), ref: String(f.get("ref") ?? "") });
                }}>
                  <Select label="Paid by" value={mode} onChange={(e) => setMode(e.target.value)}
                    options={modes} />
                  <Field label={mode === "gold" ? "Fine gold" : "Amount"} name="amount" inputMode="decimal" unit={mode === "gold" ? "g" : "₹"}
                    placeholder={mode === "gold" ? g(left.gold) : rupeesInput(left.cash)} hint="Empty means all still owed" />
                  {mode === "upi" && <Field label="UPI reference (UTR)" name="ref" />}
                  <div className="sm:col-span-3">
                    {mode === "cash" && left.cash > 1_000_000 && <p className="mb-3 text-[15px] text-wine">Income-tax rules generally do not allow a business expense paid in cash above ₹10,000 to one person in a day. Prefer UPI, or ask your CA.</p>}
                    <ErrorText error={pay.error} />
                    <Button type="submit" className="mt-2" busy={pay.isPending}>Record it and ask {name} to confirm</Button>
                  </div>
                </form>
              </>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

export function OrderPage() {
  const { id = "" } = useParams();
  const { data: view, error } = useData<OrderDetail>(`/api/orders/${id}`);
  const voidEntry = useSave((a: { id: number; reason: string }) => post(`/api/entries/${a.id}/void`, { reason: a.reason }));
  const due = useSave((b: { due_date: string; reason: string }) => post(`/api/jobs/${id}/due-date`, b));
  if (error) return <><PageTitle title="Order" back={{ to: "/orders", label: "Orders" }} /><ErrorText error={error} /></>;
  if (!view) return <Skeleton rows={6} />;

  const j = view.job, open = view.status === "open";
  const issues = view.entries.filter((e) => e.kind === "issue" && !e.void_at);
  const daysOut = issues.length ? daysBetween(istDate(issues[0].created_at), view.today) : 0;
  const daysToDue = daysBetween(view.today, j.due_date);
  const live = view.entries.filter((e) => !e.void_at);
  const seal = orderSeal({
    status: view.status, overdue: open && daysToDue < 0,
    disputed: live.filter((e) => e.ack === "dispute").length, unanswered: live.filter((e) => !e.ack).length,
  });

  return (
    <div className="space-y-6">
      <PageTitle title={<>#{j.id} {j.title}</>} back={{ to: "/orders", label: "Orders" }} />
      <Flash />
      <Board aside={
        <div className="flex items-center gap-3 md:border-l md:border-maroon-line md:pl-8">
          <Seal state={seal} size={20} />
          <div><div className="font-semibold text-white">{STATUS[view.status]}</div>
            <Link to={`/karigars/${view.karigar.id}`} className="text-sm text-on-maroon-mute hover:text-white">{view.karigar.name}</Link></div>
        </div>
      }>
        {view.left && view.status !== "done" ? (
          <Figure wide label={view.left.karigar_pays ? "To receive" : "Still to pay"} value={view.left.cash > 0 ? inr(view.left.cash, true) : `${g(view.left.gold)} g`}
            note={view.left.cash > 0 && view.left.gold > 0 ? `and ${g(view.left.gold)} g fine gold` : "after confirmed payments"} />
        ) : (
          <Figure wide label="Fine gold still out" value={g(view.rec.out)} unit="g" note={`of ${g(view.rec.issued)} g given`} />
        )}
        <Figure label="Due" value={dm(j.due_date)} bad={open && daysToDue < 0} note={open ? dueText(daysToDue) : `agreed ${dmy(j.due_date)}`} />
        <Figure label="Days out" value={daysOut} note={issues.length ? `since ${dm(istDate(issues[0].created_at))}` : "no gold given"} />
      </Board>

      {open && (
        <div className="flex flex-wrap gap-3">
          <ButtonLink to={`/take-back?order=${j.id}`} icon="take">Take work back</ButtonLink>
          <ButtonLink to={`/give?order=${j.id}`} icon="give" variant="secondary">Give more gold</ButtonLink>
          <ButtonLink to="#settle" variant="secondary" onClick={(e) => { e.preventDefault(); document.getElementById("settle")?.scrollIntoView({ behavior: "smooth" }); }}>Settle</ButtonLink>
          <details className="w-full sm:w-auto">
            <summary className="flex min-h-12 cursor-pointer list-none items-center px-2 text-wine underline underline-offset-4">Change the due date</summary>
            <form className="mt-3 grid gap-3 rounded-xl border border-line bg-card p-4 sm:grid-cols-[180px_1fr_auto] sm:items-end" onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              due.mutate({ due_date: String(f.get("due_date")), reason: String(f.get("reason")) });
            }}>
              <Field label="New due date" name="due_date" type="date" required min={view.today} />
              <Field label="Reason (he sees it)" name="reason" required maxLength={200} />
              <Button type="submit" variant="secondary" busy={due.isPending}>Change and tell him</Button>
              <div className="sm:col-span-3"><ErrorText error={due.error} /></div>
            </form>
          </details>
        </div>
      )}
      {view.karigar.opted_out_at && <Notice>{view.karigar.name} has stopped WhatsApp messages from SonaSetu. Lines are still recorded; he can send START to get them again.</Notice>}

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] lg:gap-10">
        <div className="space-y-8">
          <section aria-labelledby="lines-h">
            <SectionHead id="lines-h" title="Gold out and back" />
            <ul className="rule-list border-y border-line">
              {view.entries.map((e) => <Line key={e.id} e={e} view={view} busy={voidEntry.isPending} onVoid={(reason) => voidEntry.mutate({ id: e.id, reason })} />)}
            </ul>
            <ErrorText error={voidEntry.error} />
          </section>
          <Settle view={view} id={id} />
        </div>
        <div className="space-y-8">
          <Halves view={view} />
          <Terms view={view} />
        </div>
      </div>
    </div>
  );
}
