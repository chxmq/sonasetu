import { Link } from "react-router";
import { post, type Home as HomeData, type OrderRow } from "../api";
import { KarigarLine, OrderLine, daysScale } from "../components/rows";
import { Board, Button, ButtonLink, Empty, ErrorText, Figure, Flash, Notice, SectionHead, Skeleton, sentence } from "../components/ui";
import { dm, dmy, g, inr, plural, weekdayOf } from "../format";
import { useData, useSave } from "../hooks";

interface Checked { reminders: number; resent: number; escalations: number; whatsapp_on: boolean }

/** What the reminder check did, without claiming anything went out that could not. */
function checked(r: Checked): React.ReactNode {
  const found = sentence([
    r.reminders > 0 && plural(r.reminders, "reminder"),
    r.resent > 0 && `${plural(r.resent, "unanswered message")} to send again`,
    r.escalations > 0 && `${plural(r.escalations, "gone-quiet alert")} for you`,
  ], "");
  if (!found) return "Nothing new. Each reminder goes out at most once a day.";
  return r.whatsapp_on
    ? <>Queued for WhatsApp: {found} Demo karigars are never messaged; theirs are on the Karigar's phone screen.</>
    : <>Ready: {found} WhatsApp is not connected, so none went out. The demo karigars' ones are on the Karigar's phone screen.</>;
}

function alerts(orders: OrderRow[]): { id: number; text: React.ReactNode }[] {
  const out: { id: number; text: React.ReactNode }[] = [];
  for (const o of orders) {
    const link = <Link to={`/orders/${o.id}`} className="font-semibold text-[#7d1a12]">{o.title}</Link>;
    if (o.silent) out.push({ id: o.id, text: <><b>{o.karigar} has gone quiet.</b> Nothing heard since {link} fell due on {dm(o.due_date)}.</> });
    else if (o.disputed > 0) out.push({ id: o.id, text: <><b>{o.karigar} says a line is wrong</b> on {link}. Check it and cancel or correct it.</> });
    else if (o.status === "settlement_disputed") out.push({ id: o.id, text: <><b>{o.karigar} does not accept the settlement</b> for {link}.</> });
    else if (o.status === "payment_disputed") out.push({ id: o.id, text: <><b>{o.karigar} says a payment is wrong</b> on {link}.</> });
    else if (o.due_after_occasion && o.status === "open") out.push({ id: o.id, text: <>{link} is due after the customer's occasion on {dm(o.occasion_date!)}.</> });
    else if (o.near_job_work_limit) out.push({ id: o.id, text: <>Gold for {link} has been out {plural(o.days_out, "day")}. GST job work needs it back within a year.</> });
  }
  return out;
}

export function Home() {
  const { data, error } = useData<HomeData>("/api/home");
  const reminders = useSave(() => post<Checked>("/api/reminders"));
  if (error) return <ErrorText error={error} />;
  if (!data) return <Skeleton rows={5} />;

  const live = data.orders;
  const toPay = live.filter((o) => o.left && !o.left.karigar_pays && o.left.cash > 0).length;
  const list = alerts(live);
  const heldScale = Math.max(1, ...data.karigars.map((k) => k.held));
  const r = reminders.data;

  return (
    <div className="space-y-6">
      <Flash />
      <Board aside={
        <div className="hidden text-right xl:block">
          <div className="text-[14px] text-on-maroon-mute">{weekdayOf(data.today)}</div>
          <div className="figure mt-1 text-[22px] text-on-maroon">{dmy(data.today)}</div>
        </div>
      }>
        <Figure wide label="Fine gold with karigars" value={g(data.gold_out_mg)} unit="g"
          note={`across ${plural(data.karigars.filter((k) => k.held > 0).length, "karigar")}, ${plural(live.filter((o) => o.status === "open").length, "open order")}`} />
        <Figure label="Past the due date" value={data.late} bad={data.late > 0}
          note={data.late ? `${g(data.late_mg)} g still out` : "nothing late"} />
        <Figure label="You owe karigars" value={inr(data.you_owe_paise, true)}
          note={data.owed_to_you_paise ? `${inr(data.owed_to_you_paise, true)} owed to you` : toPay ? plural(toPay, "settlement") + " to pay" : "nothing to pay"} />
      </Board>

      <div className="flex flex-col gap-3 lg:flex-row lg:items-start">
        <div className="flex gap-3">
          <ButtonLink to="/give" icon="give" className="flex-1 lg:flex-none">Give gold</ButtonLink>
          <ButtonLink to="/take-back" icon="take" variant="secondary" className="flex-1 lg:flex-none">Take work back</ButtonLink>
        </div>
        {list.length > 0 && (
          <div className="space-y-2 lg:ml-auto lg:max-w-[62%]">
            {list.slice(0, 3).map((a) => <Notice key={a.id} tone="problem">{a.text}</Notice>)}
            {list.length > 3 && <Link to="/orders" className="text-[15px] text-wine">{plural(list.length - 3, "more order")} need attention</Link>}
          </div>
        )}
      </div>

      {data.karigars.length === 0 ? (
        <Empty title="Start with your first karigar" action={<ButtonLink to="/karigars/new" icon="plus">Add a karigar</ButtonLink>}>
          Add the karigars you give gold to. Each one confirms every lot on WhatsApp, so you both keep the same account.
        </Empty>
      ) : (
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] lg:gap-10">
          <section aria-labelledby="orders-h">
            <SectionHead id="orders-h" title="Orders by due date"><Link to="/orders" className="text-wine">All orders</Link></SectionHead>
            {live.length === 0 ? (
              <Empty title="No gold is out" action={<ButtonLink to="/give" icon="give">Give gold</ButtonLink>}>
                When you give a karigar gold for an order, it shows here with its due date and how long it has been out.
              </Empty>
            ) : (
              <div className="rule-list border-t border-line">{live.map((o) => <OrderLine key={o.id} o={o} scale={daysScale(live)} />)}</div>
            )}
          </section>
          <section aria-labelledby="karigars-h">
            <SectionHead id="karigars-h" title="Karigars"><Link to="/karigars/new" className="text-wine">Add karigar</Link></SectionHead>
            <div className="rule-list border-t border-line">
              {data.karigars.map((k) => <KarigarLine key={k.id} k={k} scale={heldScale} today={data.today} />)}
            </div>
            <div className="mt-6 rounded-xl border border-line bg-shelf px-4 py-4 text-[15px]">
              <p className="text-ink-mute">Reminders go to karigars before and after due dates, and you are told when one goes quiet. Each goes out at most once a day.</p>
              <Button variant="secondary" size="sm" icon="bell" className="mt-3" busy={reminders.isPending} onClick={() => reminders.mutate(undefined)}>
                Check now
              </Button>
              {r && <p className="mt-2 text-ink" role="status">{checked(r)}</p>}
              <ErrorText error={reminders.error} />
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
