import { useState } from "react";
import { useSearchParams } from "react-router";
import type { OrderRow } from "../api";
import { OrderLine, daysScale } from "../components/rows";
import { ButtonLink, Empty, ErrorText, PageTitle, Skeleton, Summary, cx, sentence } from "../components/ui";
import { g, plural } from "../format";
import { useData } from "../hooks";
import { stage } from "../labels";

const TABS = [
  { key: "open", label: "With karigars" },
  { key: "settling", label: "Settling" },
  { key: "done", label: "Settled" },
  { key: "all", label: "All" },
] as const;

export function Orders() {
  const { data, error } = useData<{ today: string; orders: OrderRow[] }>("/api/orders");
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const tab = (params.get("show") ?? "open") as (typeof TABS)[number]["key"];
  if (error) return <ErrorText error={error} />;
  if (!data) return <Skeleton rows={6} />;

  const open = data.orders.filter((o) => stage(o.status) === "open");
  const late = open.filter((o) => o.overdue).length;
  const lines = data.orders.reduce((s, o) => s + o.unanswered, 0);
  const count = (key: string) => (key === "all" ? data.orders.length : data.orders.filter((o) => stage(o.status) === key).length);
  const q = query.trim().toLowerCase();
  const shown = data.orders
    .filter((o) => tab === "all" || stage(o.status) === tab)
    .filter((o) => !q || o.title.toLowerCase().includes(q) || o.karigar.toLowerCase().includes(q) || String(o.id) === q.replace("#", ""));

  return (
    <div className="space-y-6">
      <PageTitle title="Orders"><ButtonLink to="/give" icon="give" size="sm">Give gold</ButtonLink></PageTitle>
      <Summary>
        <b>{plural(open.length, "order")}</b> with karigars, <b>{g(open.reduce((s, o) => s + o.out_mg, 0))} g</b> fine gold out.{" "}
        {sentence([
          late > 0 && <b className="text-vermilion">{late} past the due date</b>,
          lines > 0 && `${plural(lines, "line")} waiting for the karigar's answer`,
          count("settling") > 0 && `${count("settling")} being settled`,
        ], "Nothing late or waiting.")}
      </Summary>

      <div className="flex flex-wrap items-center gap-3">
        <div role="tablist" aria-label="Which orders" className="flex flex-wrap gap-1 rounded-xl border border-line bg-shelf p-1">
          {TABS.map((t) => (
            <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => setParams(t.key === "open" ? {} : { show: t.key }, { replace: true })}
              className={cx("rounded-lg px-3.5 py-2 text-[15px] transition-colors duration-150",
                tab === t.key ? "bg-card font-semibold text-maroon shadow-lift" : "text-ink-mute hover:text-ink")}>
              {t.label} <span className="text-ink-mute">{count(t.key)}</span>
            </button>
          ))}
        </div>
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find by order, karigar or number"
          aria-label="Find an order" className="field min-h-11! max-w-xs flex-1" />
      </div>

      {shown.length === 0 ? (
        <Empty title={q ? "No order matches" : "Nothing here"}>
          {q ? "Try the karigar's name or the order number." : tab === "done" ? "Orders move here once the karigar accepts the settlement and it is paid." : "Orders show here as soon as you give gold for them."}
        </Empty>
      ) : (
        <div className="rule-list border-t border-line">{shown.map((o) => <OrderLine key={o.id} o={o} scale={daysScale(shown)} />)}</div>
      )}
      <p className="text-sm text-ink-mute">{plural(shown.length, "order")} shown. Bars show days the gold has been out; the dark tick is the due date.</p>
    </div>
  );
}
