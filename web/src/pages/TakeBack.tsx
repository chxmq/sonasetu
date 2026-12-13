import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { post, type OrderRow } from "../api";
import { PhotoCheck, PickRow, Slip, StepNav, Steps, WeighFields, emptyWeigh, weighFine, type Weigh } from "../components/flow";
import { ButtonLink, Choice, Empty, ErrorText, Field, Notice, PageTitle, Skeleton } from "../components/ui";
import { dm, dueText, g, parseScaled, pct } from "../format";
import { useData, useSave } from "../hooks";
import { METHOD } from "../labels";

export function TakeBack() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const fromOrder = params.get("order");
  const { data, error } = useData<{ today: string; orders: OrderRow[] }>("/api/orders");
  const [orderId, setOrderId] = useState<number | null>(fromOrder ? Number(fromOrder) : null);
  const [kind, setKind] = useState<"receipt" | "scrap">("receipt");
  const [pieces, setPieces] = useState("");
  const [note, setNote] = useState("");
  const [weigh, setWeigh] = useState<Weigh>(emptyWeigh);
  const [step, setStep] = useState(fromOrder ? 1 : 0);

  const open = data?.orders.filter((o) => o.status === "open") ?? [];
  const o = open.find((x) => x.id === orderId);
  useEffect(() => { // finished pieces are usually weighed at the order's agreed touch
    if (o && !weigh.touch) setWeigh((w) => ({ ...w, touch: pct(o.target_touch_bp) }));
  }, [o, weigh.touch]);

  const save = useSave(
    () => post<{ job_id: number }>(`/api/jobs/${orderId}/entries`, { kind, pieces, note, ...weigh }),
    (r) => navigate(`/orders/${r.job_id}`, { state: { flash: `Recorded. ${o?.karigar} is asked to confirm it, the same way as the gold he took.` } }),
  );

  if (error) return <ErrorText error={error} />;
  if (!data) return <Skeleton />;
  if (open.length === 0) {
    return (
      <>
        <PageTitle title="Take work back" />
        <Empty title="No order has gold out" action={<ButtonLink to="/give" icon="give">Give gold</ButtonLink>}>
          Work comes back against an order you gave gold for. Once gold is out, its order shows here.
        </Empty>
      </>
    );
  }

  const fine = weighFine(weigh);
  const after = o && fine !== null ? o.out_mg - fine : null;
  const touch = parseScaled(weigh.touch, 2);
  const low = o && kind === "receipt" && touch !== null && touch < o.target_touch_bp;
  const piecesOk = kind === "scrap" || pieces === "" || /^\d+$/.test(pieces.trim());

  const steps = [
    { key: "order", label: "Order", value: o ? `#${o.id} ${o.title}` : undefined },
    { key: "what", label: "What came back", value: kind === "receipt" ? `Finished work${pieces ? `, ${pieces} pcs` : ""}` : "Scrap" },
    { key: "weigh", label: "Weigh", value: fine !== null ? `${g(fine)} g fine` : undefined },
    { key: "send", label: "Check and send" },
  ];

  return (
    <div>
      <PageTitle title="Take work back" back={fromOrder ? { to: `/orders/${fromOrder}`, label: `Order #${fromOrder}` } : undefined} />
      <Steps steps={steps} at={step} onPick={setStep} />
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0">
          {step === 0 && (
            <section aria-label="Choose the order">
              <h2 className="figure mb-3 text-2xl text-heading">Which order is it for?</h2>
              <div className="rule-list border-y border-line">
              {open.map((x) => (
                <PickRow key={x.id} selected={x.id === orderId} onPick={() => { setOrderId(x.id); setWeigh(emptyWeigh); setStep(1); }}
                  title={`#${x.id} ${x.title}`} detail={`${x.karigar} · ${dueText(x.days_to_due)}`}
                  right={<span><span className="block font-semibold">{g(x.out_mg)} g</span><span className="block text-[13px] text-ink-mute">fine out</span></span>} />
              ))}
              </div>
            </section>
          )}

          {step === 1 && o && (
            <form aria-label="What came back" onSubmit={(e) => { e.preventDefault(); setStep(2); }} className="space-y-5">
              <h2 className="figure text-2xl text-heading">What did {o.karigar} bring back?</h2>
              <Choice label="It is" value={kind} onChange={setKind} options={[
                { value: "receipt", title: "Finished work", detail: "Pieces made for this order" },
                { value: "scrap", title: "Scrap or unused gold", detail: "Filings, cut pieces, gold not used" },
              ]} />
              {kind === "receipt" && (
                <Field label="Pieces" inputMode="numeric" placeholder="4" value={pieces} onChange={(e) => setPieces(e.target.value)} className="max-w-48"
                  hint={o.labour_basis === "per_piece" ? "Labour on this order is paid per piece" : "Optional"} aria-invalid={!piecesOk} />
              )}
              <Field label="Note for the karigar" placeholder="Optional" value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} />
              <StepNav back={fromOrder ? undefined : () => setStep(0)} submit nextLabel="Next: weigh it" disabled={!piecesOk} />
            </form>
          )}

          {step === 2 && o && (
            <form aria-label="Weigh it" onSubmit={(e) => { e.preventDefault(); setStep(3); }}>
              <h2 className="figure mb-1 text-2xl text-heading">Weigh it</h2>
              <p className="mb-5 text-[15px] text-ink-mute">Weigh {kind === "receipt" ? "the pieces" : "the scrap"} and note the touch you found. Fine gold is worked out as you type.</p>
              <WeighFields value={weigh} onChange={setWeigh} touchHint={kind === "receipt" ? `Agreed: ${pct(o.target_touch_bp)}` : undefined} />
              {low && <Notice tone="problem" className="mt-4">This is below the agreed {pct(o.target_touch_bp)} touch. It will be recorded as weighed, and flagged on the order.</Notice>}
              <StepNav back={() => setStep(1)} submit nextLabel="Next: check" disabled={fine === null} />
            </form>
          )}

          {step === 3 && o && (
            <section aria-label="Check and send">
              <h2 className="figure mb-1 text-2xl text-heading">Check, then send to {o.karigar}</h2>
              <p className="mb-5 text-[15px] text-ink-mute">{o.karigar} confirms this on WhatsApp, the same way he confirmed the gold he took.</p>
              <dl className="rule-list border-y border-line text-[15px]">
                {[
                  ["Order", `#${o.id} ${o.title}, due ${dm(o.due_date)}`],
                  ["Came back", kind === "receipt" ? `Finished work${pieces ? `, ${pieces} pieces` : ""}` : "Scrap or unused gold"],
                  ["Weighed", `${weigh.gross} g${weigh.stone ? ` less ${weigh.stone} g stones` : ""} at ${weigh.touch} touch, ${METHOD[weigh.touch_method].toLowerCase()}`],
                  ...(note ? [["Note", note]] : []),
                ].map(([a, b]) => <div key={a} className="flex justify-between gap-4 py-2.5"><dt className="text-ink-mute">{a}</dt><dd className="text-right">{b}</dd></div>)}
              </dl>
              <PhotoCheck photo={weigh.photo} />
              <div className="mt-4"><ErrorText error={save.error} /></div>
              <StepNav back={() => setStep(2)} next={() => save.mutate(undefined)} busy={save.isPending} final nextLabel={`Record and send to ${o.karigar}`} />
            </section>
          )}
        </div>

        <Slip fineLabel="Fine gold coming back" fine={fine} title={o ? `#${o.id} ${o.title}` : "Choose an order"}
          lines={[
            ["Karigar", o?.karigar ?? "Not picked yet"],
            ["Out before this", o ? `${g(o.out_mg)} g` : ""],
            ["Out after this", after !== null ? `${g(after)} g` : ""],
          ]}
          warning={after !== null && after < 0 ? "More fine gold back than is out. Check the weight and touch." : low ? "Below the agreed touch" : undefined} />
      </div>
    </div>
  );
}
