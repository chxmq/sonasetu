import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import type { Challan, ChallanRow } from "../api";
import { Icon } from "../components/icons";
import { Button, Empty, ErrorText, Field, Notice, PageTitle, SectionHead, Skeleton, Summary, cx } from "../components/ui";
import { dmy, g, inr, istDate, pct, plural, when } from "../format";
import { useData, useMe } from "../hooks";

function fyStart(today: string): string {
  const [y, m] = today.split("-").map(Number);
  return `${m >= 4 ? y : y - 1}-04-01`;
}

export function Challans() {
  const { data, error } = useData<{ challans: ChallanRow[]; today: string }>("/api/challans");
  const [range, setRange] = useState<{ start: string; end: string; rate: string } | null>(null);
  if (error) return <ErrorText error={error} />;
  if (!data) return <Skeleton />;
  const r = range ?? { start: fyStart(data.today), end: data.today, rate: "" };
  const live = data.challans.filter((c) => !c.void_at);
  const thisYear = live.filter((c) => istDate(c.created_at) >= fyStart(data.today));
  const csv = `/api/exports/job-work.csv?${new URLSearchParams({ start: r.start, end: r.end, ...(r.rate.trim() ? { rate: r.rate.trim() } : {}) })}`;

  return (
    <div className="space-y-6">
      <PageTitle title="Challans and CA" />
      <Summary>
        <b>{plural(thisYear.length, "challan")}</b> this financial year, since {dmy(fyStart(data.today))}, for{" "}
        <b>{g(thisYear.reduce((s, c) => s + c.fine_mg, 0))} g</b> fine gold sent.
      </Summary>
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] lg:gap-10">
        <section aria-labelledby="ch-h">
          <SectionHead id="ch-h" title="Delivery challans" />
          <p className="mb-3 text-[15px] text-ink-mute">One for every lot of gold given, numbered for your shop and the financial year. Open one to print it.</p>
          {data.challans.length === 0 ? (
            <Empty title="No challans yet">A challan is made each time you give a karigar gold.</Empty>
          ) : (
            <ul className="rule-list border-y border-line">
              {data.challans.map((c) => (
                <li key={c.id}>
                  <Link to={`/challans/${c.id}`} className="group grid grid-cols-[1fr_auto] gap-x-4 py-3 text-ink no-underline">
                    <span className="min-w-0">
                      <span className={cx("block font-semibold group-hover:text-wine", c.void_at && "text-ink-mute line-through")}>{c.number}</span>
                      <span className="block truncate text-sm text-ink-mute">{when(c.created_at)} · #{c.job_id} {c.title} · {c.karigar}{c.void_at ? " · cancelled" : ""}</span>
                    </span>
                    <span className="text-right"><span className="block font-semibold">{g(c.fine_mg)} g</span><span className="text-[13px] text-ink-mute">fine</span></span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section aria-labelledby="ca-h">
          <SectionHead id="ca-h" title="File for your CA" />
          <form className="space-y-4 rounded-2xl border border-line bg-card p-5" onSubmit={(e) => e.preventDefault()}>
            <p className="text-[15px] text-ink-mute">Gold sent to karigars and received back between two dates, with challan numbers, as a spreadsheet file. Your CA uses it for the job-work return.</p>
            <div className="grid grid-cols-2 gap-3">
              <Field label="From" type="date" value={r.start} onChange={(e) => setRange({ ...r, start: e.target.value })} />
              <Field label="To" type="date" value={r.end} onChange={(e) => setRange({ ...r, end: e.target.value })} />
            </div>
            <Field label="Gold rate for the value column" unit="₹/g" inputMode="decimal" placeholder="Optional" value={r.rate} onChange={(e) => setRange({ ...r, rate: e.target.value })} />
            <a href={csv} download className="inline-flex min-h-12 items-center gap-2 rounded-[10px] bg-maroon px-5 font-semibold text-white no-underline hover:bg-maroon-lift">
              <Icon name="download" />Download the file
            </a>
            <p className="text-sm text-ink-mute">Prepared from your SonaSetu records for your CA to check. SonaSetu does not file anything with GST.</p>
          </form>
        </section>
      </div>
    </div>
  );
}

const COPIES = ["Original for the job worker", "Duplicate for the transporter", "Triplicate for the jeweller"];

function Copy({ c, copy }: { c: Challan; copy: string }) {
  const e = c.entry;
  return (
    <article className="break-after-page rounded-xl border border-ink/70 bg-white p-6 text-[14px] text-ink print:rounded-none print:border-ink">
      {e.void_at && <p className="mb-3 border-2 border-vermilion px-3 py-1 text-center font-bold tracking-wide text-vermilion uppercase">Cancelled: {e.void_reason}</p>}
      <header className="flex flex-wrap items-baseline justify-between gap-2 border-b border-ink/40 pb-3">
        <h2 className="text-lg font-bold">Delivery challan for job work</h2>
        <span className="text-sm text-ink-mute">{copy}</span>
        <p className="w-full text-[13px] text-ink-mute">Goods sent for job work under section 143 of the CGST Act, 2017, without payment of tax. To be returned by {dmy(c.return_by)}.</p>
      </header>
      <dl className="grid gap-x-6 gap-y-3 py-4 sm:grid-cols-2">
        <div><dt className="text-[13px] text-ink-mute">Challan no.</dt><dd className="font-semibold">{c.number}</dd></div>
        <div><dt className="text-[13px] text-ink-mute">Date</dt><dd>{when(e.created_at)}</dd></div>
        <div><dt className="text-[13px] text-ink-mute">From</dt>
          <dd>{c.shop.name}<br />{c.shop.address || "(address not set)"}<br />GSTIN {c.shop.gstin || "(not set)"}</dd></div>
        <div><dt className="text-[13px] text-ink-mute">To (job worker)</dt>
          <dd>{c.rel.name}<br />{c.rel.address || "(address not set)"}<br />{c.rel.gstin ? `GSTIN ${c.rel.gstin}` : `Unregistered${c.state ? `, ${c.state}` : ""}`}</dd></div>
        {c.inter_state && <div className="sm:col-span-2"><dt className="text-[13px] text-ink-mute">Place of supply</dt><dd>{c.state} (inter-state)</dd></div>}
      </dl>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] border-collapse text-left">
          <thead><tr className="border-y border-ink/40 text-[13px] text-ink-mute">
            <th className="py-2 pr-2 font-medium">HSN</th><th className="py-2 pr-2 font-medium">Description</th><th className="py-2 pr-2 text-right font-medium">Gross (g)</th>
            <th className="py-2 pr-2 text-right font-medium">Touch</th><th className="py-2 pr-2 text-right font-medium">Fine gold (g)</th><th className="py-2 text-right font-medium">Value (₹)</th>
          </tr></thead>
          <tbody><tr className="border-b border-ink/40 align-top">
            <td className="py-2 pr-2">{c.hsn[0]}</td>
            <td className="py-2 pr-2">{c.hsn[1]}. Order #{e.job_id}, {e.title}{e.stone_mg ? `, with ${g(e.stone_mg)} g stones` : ""}</td>
            <td className="py-2 pr-2 text-right">{g(e.gross_mg)}</td><td className="py-2 pr-2 text-right">{pct(e.touch_bp)}</td>
            <td className="py-2 pr-2 text-right font-semibold">{g(e.fine_mg)}</td><td className="py-2 text-right">{c.value !== null ? inr(c.value).slice(1) : "enter rate"}</td>
          </tr></tbody>
        </table>
      </div>
      <div className="mt-14 flex justify-between gap-6 text-[13px]">
        <span className="border-t border-ink/60 pt-1">For {c.shop.name}</span><span className="border-t border-ink/60 pt-1">Received by {c.rel.name}</span>
      </div>
    </article>
  );
}

export function ChallanPage() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const rate = params.get("rate") ?? "";
  const { data: c, error } = useData<Challan>(`/api/entries/${id}/challan${rate ? `?rate=${encodeURIComponent(rate)}` : ""}`);
  const me = useMe().data;
  return (
    <div>
      <div className="no-print space-y-4">
        <PageTitle title={c ? `Challan ${c.number}` : "Challan"} back={{ to: c ? `/orders/${c.entry.job_id}` : "/challans", label: c ? `Order #${c.entry.job_id}` : "Challans" }} />
        <ErrorText error={error} />
        {me && (!me.gstin || !me.address) && <Notice tone="problem">Add your GSTIN and address on <Link to="/shop" className="font-semibold text-[#7d1a12]">your shop page</Link> first. A job-work challan needs them.</Notice>}
        {c?.entry.void_at && <Notice tone="problem">This line was cancelled: {c.entry.void_reason}. Do not use this challan.</Notice>}
        <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); const v = String(new FormData(e.currentTarget).get("rate") ?? "").trim(); setParams(v ? { rate: v } : {}, { replace: true }); }}>
          <Field label="Gold rate for the value" name="rate" unit="₹/g" inputMode="decimal" defaultValue={rate} placeholder="7000" className="w-56" />
          <Button type="submit" variant="secondary">Show value</Button>
          <Button type="button" icon="print" onClick={() => window.print()} disabled={!c}>Print three copies</Button>
        </form>
        <p className="text-sm text-ink-mute">Prepared from your SonaSetu records for your CA to check. SonaSetu does not file anything with GST.</p>
      </div>
      {c ? (
        <div className="mt-6 space-y-6 print:mt-0">
          <Copy c={c} copy={COPIES[0]} />
          <div className="hidden print:block">{COPIES.slice(1).map((copy) => <Copy key={copy} c={c} copy={copy} />)}</div>
        </div>
      ) : !error && <div className="mt-6 h-96 animate-pulse rounded-xl bg-track" />}
    </div>
  );
}
