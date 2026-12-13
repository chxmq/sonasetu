import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { post, type KarigarDetail, type KarigarRow, type OrderDetail } from "../api";
import { PhotoCheck, PickRow, Slip, StepNav, Steps, WeighFields, emptyWeigh, weighFine, type Weigh } from "../components/flow";
import { Button, ButtonLink, Empty, ErrorText, Field, Notice, PageTitle, Select, Skeleton } from "../components/ui";
import { dm, g, inr, parseScaled, pct, plural, rupeesInput } from "../format";
import { useData, useSave } from "../hooks";
import { BASIS, LABOUR, METHOD, WORK } from "../labels";

interface Terms {
  title: string;
  work_type: string;
  target_touch: string;
  wastage: string;
  basis: string;
  labour: string;
  labour_basis: string;
  due_date: string;
  occasion_date: string;
}

const blankTerms: Terms = {
  title: "", work_type: "plain", target_touch: "91.60", wastage: "", basis: "issued", labour: "", labour_basis: "per_gram",
  due_date: "", occasion_date: "",
};

export function GiveGold() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const fromOrder = params.get("order");
  const [relId, setRelId] = useState<number | null>(params.get("karigar") ? Number(params.get("karigar")) : null);
  const [orderId, setOrderId] = useState<number | "new" | null>(fromOrder ? Number(fromOrder) : null);
  const [terms, setTerms] = useState<Terms>(blankTerms);
  const [weigh, setWeigh] = useState<Weigh>({ ...emptyWeigh, touch: "99.50" });
  const [step, setStep] = useState(0);

  const karigars = useData<{ karigars: KarigarRow[] }>("/api/karigars");
  const order = useData<OrderDetail>(fromOrder ? `/api/orders/${fromOrder}` : null);
  useEffect(() => { // arriving from an order: its karigar is known, go straight to the weighing
    if (fromOrder && order.data) { setRelId(order.data.karigar.id); setStep(3); }
  }, [fromOrder, order.data]);
  useEffect(() => { if (params.get("karigar") && !fromOrder) setStep(1); }, [params, fromOrder]);

  const k = useData<KarigarDetail>(relId ? `/api/karigars/${relId}` : null).data ?? null;
  const today = k?.today ?? "";
  const openOrders = k?.orders.filter((o) => o.status === "open") ?? [];
  const chosen = typeof orderId === "number" ? k?.orders.find((o) => o.id === orderId) : undefined;

  const save = useSave(
    () => orderId === "new"
      ? post<{ id: number }>(`/api/karigars/${relId}/jobs`, { ...terms, ...weigh })
      : post<{ id: number; job_id: number }>(`/api/jobs/${orderId}/entries`, { kind: "issue", ...weigh }).then((r) => ({ id: r.job_id })),
    (r) => navigate(`/orders/${r.id}`, { state: { flash: k?.karigar.demo
      ? `Recorded. ${k.karigar.name} is a demo karigar: answer for him on the Karigar's phone screen.`
      : `Recorded. ${k?.karigar.name} has been sent the lot on WhatsApp to confirm.` } }),
  );

  if (karigars.error) return <ErrorText error={karigars.error} />;
  if (!karigars.data) return <Skeleton />;
  if (karigars.data.karigars.length === 0) {
    return (
      <>
        <PageTitle title="Give gold" />
        <Empty title="Add a karigar first" action={<ButtonLink to="/karigars/new?then=give" icon="plus">Add a karigar</ButtonLink>}>
          Gold is always given to a karigar for an order. Add the karigar, then come back here.
        </Empty>
      </>
    );
  }

  function pickKarigar(id: number) {
    setRelId(id);
    setOrderId(null);
    setStep(1);
  }

  function pickOrder(id: number | "new") {
    setOrderId(id);
    if (id === "new" && k) { // start from the terms of his last order, as the jeweller usually repeats them
      const last = k.orders[0];
      setTerms(last ? {
        ...blankTerms, work_type: last.work_type, target_touch: pct(last.target_touch_bp), wastage: pct(last.wastage_bp),
        basis: last.basis, labour: rupeesInput(last.labour_paise), labour_basis: last.labour_basis,
      } : blankTerms);
    }
    setStep(id === "new" ? 2 : 3);
  }

  const set = (key: keyof Terms) => (e: { target: { value: string } }) => setTerms({ ...terms, [key]: e.target.value });
  const fine = weighFine(weigh);
  const termsReady = terms.title.trim() && terms.due_date && parseScaled(terms.target_touch, 2) !== null &&
    parseScaled(terms.wastage, 2) !== null && parseScaled(terms.labour, 2) !== null;
  const cap = k?.karigar.cap_fine_mg ?? null;
  const after = k && fine !== null ? k.karigar.held + fine : null;
  const overCap = cap !== null && after !== null && after > cap;

  const steps = [
    { key: "who", label: "Karigar", value: k?.karigar.name },
    { key: "order", label: "Order", value: orderId === "new" ? "New order" : chosen ? `#${chosen.id} ${chosen.title}` : undefined },
    { key: "terms", label: "Terms", value: orderId === "new" ? terms.title : "Existing terms" },
    { key: "weigh", label: "Weigh", value: fine !== null ? `${g(fine)} g fine` : undefined },
    { key: "send", label: "Check and send" },
  ];

  return (
    <div>
      <PageTitle title="Give gold" back={fromOrder ? { to: `/orders/${fromOrder}`, label: `Order #${fromOrder}` } : undefined} />
      <Steps steps={steps} at={step} onPick={(i) => setStep(i === 2 && orderId !== "new" ? 1 : i)} />
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0">
          {step === 0 && (
            <section aria-label="Choose the karigar">
              <h2 className="figure mb-3 text-2xl text-heading">Who is the gold for?</h2>
              <div className="rule-list border-y border-line">
              {karigars.data.karigars.map((x) => (
                <PickRow key={x.id} onPick={() => pickKarigar(x.id)} selected={x.id === relId} title={x.name}
                  detail={`${x.cap_fine_mg ? `limit ${g(x.cap_fine_mg)} g` : "no limit set"} · ${plural(x.open_orders, "open order")}`}
                  right={<span><span className="block font-semibold">{g(x.held)} g</span><span className="block text-[13px] text-ink-mute">with him now</span></span>} />
              ))}
              </div>
              <ButtonLink to="/karigars/new?then=give" variant="quiet" icon="plus" className="mt-2">Add a new karigar</ButtonLink>
            </section>
          )}

          {step === 1 && (
            <section aria-label="Choose the order">
              <h2 className="figure mb-3 text-2xl text-heading">For which order?</h2>
              {!k ? <Skeleton rows={2} /> : (
                <div className="rule-list border-y border-line">
                  <PickRow onPick={() => pickOrder("new")} selected={orderId === "new"} title="A new order"
                    detail="Set the work, wastage, labour and due date next" right={<span className="font-semibold text-wine">Start</span>} />
                  {openOrders.map((o) => (
                    <PickRow key={o.id} onPick={() => pickOrder(o.id)} selected={orderId === o.id} title={`#${o.id} ${o.title}`}
                      detail={`due ${dm(o.due_date)} · ${WORK[o.work_type]}`}
                      right={<span><span className="block font-semibold">{g(o.out_mg)} g</span><span className="block text-[13px] text-ink-mute">fine out</span></span>} />
                  ))}
                </div>
              )}
              <div className="mt-6"><Button type="button" variant="secondary" onClick={() => setStep(0)}>Back</Button></div>
            </section>
          )}

          {step === 2 && (
            <form aria-label="Order terms" onSubmit={(e) => { e.preventDefault(); setStep(3); }}>
              <h2 className="figure mb-1 text-2xl text-heading">The order and its terms</h2>
              <p className="mb-5 text-[15px] text-ink-mute">{k?.orders.length ? `Filled in from ${k.karigar.name}'s last order. Change what is different.` : "These are sent to the karigar with the gold."}</p>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field className="sm:col-span-2" label="Order name" placeholder="Bridal necklace set" value={terms.title} onChange={set("title")} required maxLength={60} autoFocus />
                <Select label="Kind of work" options={WORK} value={terms.work_type} onChange={set("work_type")} />
                <Field label="Finished pieces should test at" unit="%" inputMode="decimal" value={terms.target_touch} onChange={set("target_touch")} required />
                <Field label="Wastage allowed" unit="%" inputMode="decimal" placeholder="3.00" value={terms.wastage} onChange={set("wastage")} required />
                <Select label="Wastage is counted on the" options={BASIS} value={terms.basis} onChange={set("basis")} />
                <Field label="Labour" unit="₹" inputMode="decimal" placeholder="450" value={terms.labour} onChange={set("labour")} required />
                <Select label="Labour is paid" options={LABOUR} value={terms.labour_basis} onChange={set("labour_basis")} />
                <Field label="Karigar's due date" type="date" min={today} value={terms.due_date} onChange={set("due_date")} required />
                <Field label="Customer's occasion, if any" type="date" min={today} value={terms.occasion_date} onChange={set("occasion_date")}
                  hint="You are warned if the work is due after it" />
              </div>
              <StepNav back={() => setStep(1)} submit nextLabel="Next: weigh the gold" disabled={!termsReady} />
            </form>
          )}

          {step === 3 && (
            <form aria-label="Weigh the gold" onSubmit={(e) => { e.preventDefault(); setStep(4); }}>
              <h2 className="figure mb-1 text-2xl text-heading">Weigh the gold</h2>
              <p className="mb-5 text-[15px] text-ink-mute">Fine gold is the gross weight less stones, times the touch. It is worked out as you type.</p>
              <WeighFields value={weigh} onChange={setWeigh} touchHint="Fine gold is usually 99.50 or 99.90" />
              {overCap && <Notice tone="problem" className="mt-4">This would take {k?.karigar.name} to {g(after!)} g, over his {g(cap!)} g limit, so it will be refused. Give less, or raise his limit on his page.</Notice>}
              <StepNav back={() => setStep(orderId === "new" ? 2 : 1)} submit nextLabel="Next: check" disabled={fine === null} />
            </form>
          )}

          {step === 4 && k && (
            <section aria-label="Check and send">
              <h2 className="figure mb-1 text-2xl text-heading">Check, then send to {k.karigar.name}</h2>
              <p className="mb-5 text-[15px] text-ink-mute">
                {k.karigar.demo
                  ? `${k.karigar.name} is a demo karigar. Answer for him on the Karigar's phone screen.`
                  : `${k.karigar.name} gets this on WhatsApp with buttons to confirm it or say it is wrong. Until he answers, it shows as waiting.`}
              </p>
              <dl className="rule-list border-y border-line text-[15px]">
                {[
                  ["Karigar", k.karigar.name],
                  ["Order", orderId === "new" ? `New: ${terms.title}` : `#${chosen?.id} ${chosen?.title}`],
                  ...(orderId === "new" ? [
                    ["Terms", `${WORK[terms.work_type]}, finished at ${terms.target_touch}, wastage ${terms.wastage}% of the ${BASIS[terms.basis]}`],
                    ["Labour", `₹${terms.labour} ${LABOUR[terms.labour_basis]}`],
                    ["Due", terms.due_date ? dm(terms.due_date) : ""],
                  ] : []),
                  ["Weighed", `${weigh.gross} g${weigh.stone ? ` less ${weigh.stone} g stones` : ""} at ${weigh.touch} touch, ${METHOD[weigh.touch_method].toLowerCase()}`],
                ].map(([a, b]) => <div key={a} className="flex justify-between gap-4 py-2.5"><dt className="text-ink-mute">{a}</dt><dd className="text-right">{b}</dd></div>)}
              </dl>
              <PhotoCheck photo={weigh.photo} />
              <div className="mt-4"><ErrorText error={save.error} /></div>
              <StepNav back={() => setStep(3)} next={() => save.mutate(undefined)} busy={save.isPending} final
                nextLabel={`Record and send to ${k.karigar.name}`} />
            </section>
          )}
        </div>

        <Slip fineLabel="Fine gold in this lot" fine={fine} title={k ? `For ${k.karigar.name}` : "Choose a karigar"}
          lines={[
            ["With him now", k ? `${g(k.karigar.held)} g` : ""],
            ["After this lot", after !== null ? `${g(after)} g` : ""],
            ["His limit", cap !== null ? `${g(cap)} g` : "none set"],
            ...(orderId === "new" && terms.labour ? [["Labour", `${inr(parseScaled(terms.labour, 2) ?? 0)} ${LABOUR[terms.labour_basis]}`] as [string, string]] : []),
          ]}
          warning={overCap ? "Over his gold limit" : undefined} />
      </div>
    </div>
  );
}
