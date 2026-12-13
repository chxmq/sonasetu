import { Fragment, useId, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";
import { Link, useLocation, type LinkProps } from "react-router";
import { Icon, type IconName } from "./icons";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

// --- buttons -------------------------------------------------------------------------------------

type Variant = "primary" | "secondary" | "quiet" | "danger";
const variants: Record<Variant, string> = {
  primary: "bg-maroon text-white hover:bg-maroon-lift active:bg-maroon-deep border border-maroon disabled:bg-track disabled:border-line disabled:text-ink-mute disabled:opacity-100",
  secondary: "bg-card text-maroon border border-maroon/70 hover:bg-shelf active:bg-track",
  quiet: "text-wine underline underline-offset-4 decoration-1 hover:text-maroon px-1! min-h-0! h-auto!",
  danger: "bg-card text-vermilion border border-vermilion-line hover:bg-vermilion-wash",
};
const base = "inline-flex items-center justify-center gap-2 rounded-[10px] font-semibold transition-colors duration-150 " +
  "disabled:opacity-55 disabled:cursor-not-allowed whitespace-nowrap select-none";
const sizes = { md: "min-h-12 px-5 text-base", sm: "min-h-10 px-4 text-[15px]" };

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: keyof typeof sizes;
  icon?: IconName;
  busy?: boolean;
}

export function Button({ variant = "primary", size = "md", icon, busy, className, children, disabled, ...rest }: ButtonProps) {
  return (
    <button className={cx(base, sizes[size], variants[variant], className)} disabled={disabled || busy} aria-busy={busy || undefined} {...rest}>
      {icon && <Icon name={icon} size={size === "sm" ? 18 : 20} />}
      {children}
    </button>
  );
}

export function ButtonLink({ variant = "primary", size = "md", icon, className, children, ...rest }:
  LinkProps & { variant?: Variant; size?: keyof typeof sizes; icon?: IconName }) {
  return (
    <Link className={cx(base, sizes[size], variants[variant], "no-underline", className)} {...rest}>
      {icon && <Icon name={icon} size={size === "sm" ? 18 : 20} />}
      {children}
    </Link>
  );
}

// --- form fields ---------------------------------------------------------------------------------

interface FieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: ReactNode;
  hint?: ReactNode;
  unit?: string;
}

export function Field({ label, hint, unit, className, ...rest }: FieldProps) {
  const id = useId();
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1.5 block text-[15px] font-medium text-ink">{label}</label>
      <div className="relative">
        <input id={id} className={cx("field", unit && "pr-12")} aria-describedby={hint ? `${id}-hint` : undefined} {...rest} />
        {unit && <span className="pointer-events-none absolute inset-y-0 right-3.5 flex items-center text-ink-mute">{unit}</span>}
      </div>
      {hint && <p id={`${id}-hint`} className="mt-1.5 text-sm text-ink-mute">{hint}</p>}
    </div>
  );
}

interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: ReactNode;
  options: Record<string, string>;
  hint?: ReactNode;
  blank?: string;
}

export function Select({ label, options, hint, blank, className, ...rest }: SelectProps) {
  const id = useId();
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1.5 block text-[15px] font-medium text-ink">{label}</label>
      <select id={id} className="field" {...rest}>
        {blank !== undefined && <option value="">{blank}</option>}
        {Object.entries(options).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
      {hint && <p className="mt-1.5 text-sm text-ink-mute">{hint}</p>}
    </div>
  );
}

/** Two or more choices shown at once, as large tappable options. */
export function Choice<T extends string>({ label, value, onChange, options }:
  { label: string; value: T; onChange: (v: T) => void; options: { value: T; title: string; detail?: string }[] }) {
  return (
    <fieldset>
      <legend className="mb-2 text-[15px] font-medium text-ink">{label}</legend>
      <div className="grid gap-3 sm:grid-cols-2">
        {options.map((o) => (
          <label key={o.value} className={cx(
            "flex cursor-pointer gap-3 rounded-xl border p-4 transition-colors duration-150",
            value === o.value ? "border-maroon bg-card shadow-lift" : "border-line bg-card/60 hover:border-[#d6c8b6]")}>
            <input type="radio" className="mt-1 size-4" checked={value === o.value} onChange={() => onChange(o.value)} />
            <span>
              <span className="block font-semibold">{o.title}</span>
              {o.detail && <span className="block text-sm text-ink-mute">{o.detail}</span>}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

// --- notices -------------------------------------------------------------------------------------

const tones = {
  problem: "border-vermilion-line bg-vermilion-wash text-[#7d1a12]",
  info: "border-line bg-shelf text-ink",
  done: "border-leaf/60 bg-confirm-wash text-heading",
};

export function Notice({ tone = "info", children, className }: { tone?: keyof typeof tones; children: ReactNode; className?: string }) {
  return (
    <div role={tone === "problem" ? "alert" : "status"} className={cx("rounded-xl border px-4 py-3 text-[15px]", tones[tone], className)}>
      {children}
    </div>
  );
}

/** A message handed over by the screen that sent us here ("Sent to Ravi on WhatsApp."). */
export function Flash() {
  const flash = (useLocation().state as { flash?: string } | null)?.flash;
  return flash ? <Notice tone="done" className="mb-5">{flash}</Notice> : null;
}

export function ErrorText({ error }: { error: unknown }) {
  if (!error) return null;
  return <Notice tone="problem">{error instanceof Error ? error.message : String(error)}</Notice>;
}

// --- the board -----------------------------------------------------------------------------------

export function Board({ children, aside, className }: { children: ReactNode; aside?: ReactNode; className?: string }) {
  return (
    <section className={cx("relative rounded-2xl border border-maroon-line bg-maroon px-5 py-5 text-on-maroon shadow-board sm:px-7 sm:py-6", className)}>
      <div className="pointer-events-none absolute inset-1.5 rounded-[12px] border border-leaf/20" aria-hidden="true" />
      <div className="relative flex flex-col gap-5 md:flex-row md:items-center md:gap-8">
        <div className="grid grid-cols-2 gap-x-6 gap-y-5 md:flex md:flex-1 md:gap-0 md:divide-x md:divide-maroon-line">{children}</div>
        {aside}
      </div>
    </section>
  );
}

export function Figure({ label, value, unit, note, bad, wide }:
  { label: string; value: ReactNode; unit?: string; note?: ReactNode; bad?: boolean; wide?: boolean }) {
  return (
    <div className={cx("min-w-0 md:flex-1 md:px-7 md:first:pl-0 md:last:pr-0", wide && "col-span-2 md:col-span-1")}>
      <div className="text-[14px] font-medium text-on-maroon-mute">{label}</div>
      <div className="figure mt-1.5 text-[34px] text-leaf sm:text-[44px]">
        {value}{unit && <span className="ml-1.5 font-sans text-lg text-leaf-soft">{unit}</span>}
      </div>
      {note && <div className={cx("mt-0.5 text-sm", bad ? "font-medium text-[#f6b4a9]" : "text-on-maroon")}>{note}</div>}
    </div>
  );
}

/** A screen's few figures said in a sentence or two, for screens where no single number is the point. */
export function Summary({ children }: { children: ReactNode }) {
  return <p className="max-w-3xl text-[17px] leading-relaxed text-ink">{children}</p>;
}

/** "a, b and c." from the parts that apply, or `none` when none do. */
export function sentence(parts: (ReactNode | false)[], none: string): ReactNode {
  const shown = parts.filter(Boolean);
  if (!shown.length) return none;
  return <>{shown.map((p, i) => <Fragment key={i}>{i === 0 ? "" : i === shown.length - 1 ? " and " : ", "}{p}</Fragment>)}.</>;
}

// --- states of a line, an order, a karigar ---------------------------------------------------------

export type SealState = "waiting" | "confirmed" | "problem" | "cancelled";
const sealText: Record<SealState, string> = {
  waiting: "Waiting for the karigar",
  confirmed: "Confirmed by the karigar",
  problem: "Needs attention",
  cancelled: "Cancelled",
};
const sealLook: Record<SealState, string> = {
  waiting: "border-2 border-seal bg-card",
  confirmed: "border-2 border-[#b08a3a] bg-leaf",
  problem: "border-2 border-vermilion bg-vermilion-wash",
  cancelled: "border-2 border-[#b9ada3] bg-[linear-gradient(135deg,transparent_45%,#b9ada3_45%,#b9ada3_55%,transparent_55%)]",
};

export function Seal({ state, size = 16, stamp, label }: { state: SealState; size?: number; stamp?: boolean; label?: string }) {
  return (
    <span role="img" aria-label={label ?? sealText[state]} title={label ?? sealText[state]}
      className={cx("inline-block shrink-0 rounded-full", sealLook[state], stamp && "animate-stamp")}
      style={{ width: size, height: size }} />
  );
}

/** Days the gold has been out, drawn to a shared scale, with a tick on the due day. */
export function DaysBar({ daysOut, daysToDue, scale }: { daysOut: number; daysToDue: number; scale: number }) {
  const fill = Math.min(Math.max(daysOut, 0) / scale, 1);
  const due = (daysOut + daysToDue) / scale;
  const late = daysToDue < 0;
  return (
    <div className="relative h-2 rounded-full bg-track" aria-hidden="true">
      <div className={cx("absolute inset-y-0 left-0 rounded-full", late ? "bg-vermilion" : "bg-wine")} style={{ width: `${fill * 100}%` }} />
      {due >= 0 && due <= 1 && <div className="absolute -top-1 h-4 w-0.5 rounded bg-heading" style={{ left: `calc(${due * 100}% - 1px)` }} />}
    </div>
  );
}

/** Gold a karigar holds against his limit (or against the largest holding when he has none). */
export function LimitBar({ held, cap, scale }: { held: number; cap: number | null; scale: number }) {
  const of = cap ?? scale;
  const share = of > 0 ? Math.max(held, 0) / of : 0;
  return (
    <div className="h-2.5 overflow-hidden rounded-full bg-track" aria-hidden="true">
      <div className={cx("h-full rounded-full", !cap ? "bg-[#cbb9a3]" : share >= 1 ? "bg-vermilion" : share >= 0.75 ? "bg-wine" : "bg-[#a89279]")}
        style={{ width: `${Math.min(share, 1) * 100}%` }} />
    </div>
  );
}

// --- layout pieces -------------------------------------------------------------------------------

export function SectionHead({ title, children, id }: { title: ReactNode; children?: ReactNode; id?: string }) {
  return (
    <div className="mb-2 flex items-baseline justify-between gap-4">
      <h2 id={id} className="figure text-[24px] text-heading sm:text-[26px]">{title}</h2>
      {children && <div className="text-[15px]">{children}</div>}
    </div>
  );
}

export function PageTitle({ title, back, children }: { title: ReactNode; back?: { to: string; label: string }; children?: ReactNode }) {
  return (
    <div className="mb-5">
      {back && (
        <Link to={back.to} className="mb-2 inline-flex items-center gap-1 text-[15px] text-wine no-underline hover:underline">
          <Icon name="left" size={16} />{back.label}
        </Link>
      )}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="figure text-[30px] text-heading sm:text-[36px]">{title}</h1>
        {children}
      </div>
    </div>
  );
}

export function Skeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="animate-pulse space-y-4" aria-label="Loading" role="status">
      <div className="h-36 rounded-2xl bg-[#e9dccd]" />
      {Array.from({ length: rows }, (_, i) => <div key={i} className="h-14 rounded-xl bg-track" />)}
    </div>
  );
}

export function Empty({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="rounded-2xl border border-dashed border-[#d9cbb9] bg-card/60 px-6 py-8 text-center">
      <p className="figure text-xl text-heading">{title}</p>
      <p className="mx-auto mt-1 max-w-md text-[15px] text-ink-mute">{children}</p>
      {action && <div className="mt-4 flex justify-center">{action}</div>}
    </div>
  );
}

/** A small "cancel with a reason" control: the karigar is told the reason. */
export function CancelWith({ label, onCancel, busy }: { label: string; onCancel: (reason: string) => void; busy?: boolean }) {
  return (
    <details className="group">
      <summary className="cursor-pointer list-none text-sm text-ink-mute underline underline-offset-4 hover:text-vermilion">Cancel</summary>
      <form className="mt-2 flex flex-wrap gap-2" onSubmit={(e) => {
        e.preventDefault();
        onCancel(String(new FormData(e.currentTarget).get("reason") ?? ""));
      }}>
        <input name="reason" required maxLength={200} placeholder="Reason (the karigar sees it)" aria-label="Reason for cancelling"
          className="field min-h-10! max-w-xs flex-1 py-1.5!" />
        <Button type="submit" variant="danger" size="sm" busy={busy}>{label}</Button>
      </form>
    </details>
  );
}
