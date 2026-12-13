import { Link } from "react-router";
import type { KarigarRow, OrderRow } from "../api";
import { dm, dueText, g, heardText, inr, plural } from "../format";
import { STATUS } from "../labels";
import { cx, DaysBar, LimitBar, Seal, type SealState } from "./ui";

export function orderSeal(o: Pick<OrderRow, "status" | "disputed" | "unanswered" | "overdue">): SealState {
  if (o.disputed > 0 || o.status.endsWith("_disputed")) return "problem"; // late shows on the bar, not the seal
  if (o.unanswered > 0 || o.status === "settlement_sent" || o.status === "payment_sent") return "waiting";
  return "confirmed";
}

/** The bar scale shared by a list of orders: long enough for the furthest due date or the longest time out. */
export function daysScale(orders: OrderRow[]): number {
  return Math.max(14, ...orders.map((o) => Math.max(o.days_out, o.days_out + o.days_to_due))) + 1;
}

function detail(o: OrderRow): string {
  if (o.disputed > 0) return "he says a line is wrong";
  if (o.unanswered > 0) return `${plural(o.unanswered, "line")} waiting for his answer`;
  if (o.status !== "open") return "lines closed for settlement"; // enforced by the server; the middle column names the state
  if (o.occasion_date) return `customer's occasion ${dm(o.occasion_date)}`;
  return "all lines confirmed";
}

export function OrderLine({ o, scale }: { o: OrderRow; scale: number }) {
  const open = o.status === "open";
  const left = o.left;
  return (
    <Link to={`/orders/${o.id}`} className="group grid grid-cols-[18px_1fr_auto] items-center gap-x-3.5 gap-y-2 py-3.5 text-ink no-underline sm:grid-cols-[18px_1fr_170px_120px]">
      <Seal state={orderSeal(o)} />
      <div className="min-w-0">
        <div className="truncate text-[17px] font-semibold group-hover:text-wine">{o.title}</div>
        <div className={cx("line-clamp-2 text-sm sm:line-clamp-none sm:truncate", o.disputed > 0 || o.status.endsWith("_disputed") ? "font-medium text-vermilion" : "text-ink-mute")}>
          #{o.id} · {o.karigar} · {detail(o)}
        </div>
      </div>
      <div className="col-span-2 col-start-2 row-start-2 sm:col-span-1 sm:col-start-3 sm:row-start-1">
        {open ? (
          <>
            <DaysBar daysOut={o.days_out} daysToDue={o.days_to_due} scale={scale} />
            <div className={cx("mt-1.5 text-[13px]", o.overdue ? "font-semibold text-vermilion" : "text-ink-mute")}>
              {dueText(o.days_to_due)} · out {plural(o.days_out, "day")}
            </div>
          </>
        ) : (
          <div className="text-[13px] text-ink-mute">{STATUS[o.status]}{left && left.cash > 0 && ` · ${inr(left.cash, true)} ${left.karigar_pays ? "to receive" : "to pay"}`}</div>
        )}
      </div>
      <div className="text-right">
        {open || !left ? (
          <><div className="text-[17px] font-semibold">{g(o.out_mg)} g</div><div className="text-[13px] text-ink-mute">{o.out_mg >= 0 ? "fine gold out" : "more back than given"}</div></>
        ) : (
          <><div className="text-[17px] font-semibold">{left.cash > 0 ? inr(left.cash, true) : `${g(left.gold)} g`}</div>
            <div className="text-[13px] text-ink-mute">{left.cash > 0 ? (left.karigar_pays ? "he pays you" : "you pay him") : "gold owed"}</div></>
        )}
      </div>
    </Link>
  );
}

export function KarigarLine({ k, scale, today }: { k: KarigarRow; scale: number; today: string }) {
  const share = k.cap_fine_mg ? Math.round((Math.max(k.held, 0) / k.cap_fine_mg) * 100) : null;
  const heard = heardText(k.last_heard, today);
  return (
    <Link to={`/karigars/${k.id}`} className="group grid grid-cols-[1fr_auto] gap-x-3 gap-y-1.5 py-3.5 text-ink no-underline">
      <span className="truncate text-[17px] font-semibold group-hover:text-wine">{k.name}</span>
      <span className="text-right font-semibold">{g(k.held)} g</span>
      <div className="col-span-2"><LimitBar held={k.held} cap={k.cap_fine_mg} scale={scale} /></div>
      <span className={cx("col-span-2 text-[13px]", k.silent ? "font-semibold text-vermilion" : "text-ink-mute")}>
        {share !== null ? `${share}% of the ${g(k.cap_fine_mg!)} g limit` : "no limit set"} · {heard}
        {k.open_orders > 0 && ` · ${plural(k.open_orders, "open order")}`}
      </span>
    </Link>
  );
}
