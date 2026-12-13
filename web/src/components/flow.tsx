// Pieces shared by the give-gold and take-back flows: the step list, the live slip, the weighing fields.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { fineMg, g } from "../format";
import { METHOD } from "../labels";
import { Icon } from "./icons";
import { Button, Field, Select, cx } from "./ui";

export interface Weigh {
  gross: string;
  stone: string;
  touch: string;
  touch_method: string;
  photo: string; // the photo of the scale, as a data: URL, or ""
}

export const emptyWeigh: Weigh = { gross: "", stone: "", touch: "", touch_method: "touchstone", photo: "" };

/** Shrink a photo on the phone before it is sent: a 1600px JPEG is enough to read a scale, uploads fast on a weak
 *  signal, and drawing it again drops the location and other details a camera writes into the file. */
async function shrink(file: File): Promise<string> {
  const image = await createImageBitmap(file);
  const scale = Math.min(1, 1600 / Math.max(image.width, image.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(image.width * scale);
  canvas.height = Math.round(image.height * scale);
  canvas.getContext("2d")!.drawImage(image, 0, 0, canvas.width, canvas.height);
  image.close();
  return canvas.toDataURL("image/jpeg", 0.82);
}

export function PhotoField({ value, onChange }: { value: string; onChange: (photo: string) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  async function pick(file?: File) {
    if (!file) return;
    setBusy(true);
    setError(false);
    try {
      onChange(await shrink(file));
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="sm:col-span-2">
      <div className="mb-1.5 text-[15px] font-medium text-ink">Photo of the scale</div>
      <div className="flex flex-wrap items-center gap-4">
        {value && <img src={value} alt="The scale, as photographed for this lot" className="size-20 rounded-lg border border-line object-cover" />}
        <Button type="button" variant="secondary" size="sm" icon="camera" busy={busy} onClick={() => input.current?.click()}>
          {value ? "Take it again" : "Take a photo"}
        </Button>
        {value && <Button type="button" variant="quiet" onClick={() => onChange("")}>Remove</Button>}
        <input ref={input} type="file" accept="image/*" capture="environment" className="sr-only" tabIndex={-1} aria-hidden="true"
          onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
      </div>
      <p className={cx("mt-1.5 text-sm", error ? "font-medium text-vermilion" : "text-ink-mute")} role={error ? "alert" : undefined}>
        {error ? "That photo could not be read. Take it again, or pick a JPEG or PNG."
          : "Optional. The karigar gets it above the weights, and it stays with the lot as proof of what the scale showed."}
      </p>
    </div>
  );
}

/** The photo on the check step, or a plain line saying there is none. */
export function PhotoCheck({ photo }: { photo: string }) {
  return photo
    ? <div className="mt-4 flex items-center gap-3 text-[15px]"><img src={photo} alt="The scale, as photographed for this lot" className="size-16 rounded-lg border border-line object-cover" />Photo of the scale goes with it</div>
    : <p className="mt-4 text-[15px] text-ink-mute">No photo of the scale. The karigar gets the weights only.</p>;
}

export function Steps({ steps, at, onPick }: { steps: { key: string; label: string; value?: string }[]; at: number; onPick: (i: number) => void }) {
  useEffect(() => { window.scrollTo({ top: 0 }); }, [at]); // each step starts at its own top
  return (
    <>
    <div className="mb-5 sm:hidden">
      <div className="flex items-baseline justify-between text-[15px]">
        <span className="font-semibold">Step {at + 1} of {steps.length}: {steps[at].label}</span>
        {at > 0 && <button type="button" onClick={() => onPick(at - 1)} className="text-wine underline underline-offset-4">Back</button>}
      </div>
      <div className="mt-2 h-1.5 rounded-full bg-track"><div className="h-full rounded-full bg-maroon" style={{ width: `${((at + 1) / steps.length) * 100}%` }} /></div>
    </div>
    <ol className="mb-6 hidden flex-wrap gap-x-2 gap-y-2 text-[15px] sm:flex" aria-label="Steps">
      {steps.map((s, i) => (
        <li key={s.key} className="flex items-center gap-2">
          <button type="button" disabled={i >= at} onClick={() => onPick(i)} aria-current={i === at ? "step" : undefined}
            className={cx("flex items-center gap-2 rounded-full border px-3 py-1.5 transition-colors duration-150",
              i === at ? "border-maroon bg-maroon text-white" : i < at ? "border-line bg-card text-ink hover:border-maroon" : "border-line text-ink-mute")}>
            <span className={cx("flex size-5 items-center justify-center rounded-full text-[12px] font-semibold",
              i === at ? "bg-white text-maroon" : i < at ? "bg-maroon text-white" : "bg-track")}>{i + 1}</span>
            <span>{i < at && s.value ? s.value : s.label}</span>
          </button>
        </li>
      ))}
    </ol>
    </>
  );
}

/** The lot as it is being written: a small board with the fine gold in gold leaf. */
export function Slip({ title, lines, fine, fineLabel, warning }:
  { title: string; lines: [string, ReactNode][]; fine: number | null; fineLabel: string; warning?: ReactNode }) {
  return (
    <aside className="self-start rounded-2xl border border-maroon-line bg-maroon p-5 text-on-maroon shadow-board lg:sticky lg:top-8">
      <div className="text-[14px] font-medium text-on-maroon-mute">{fineLabel}</div>
      <div className="figure mt-1 text-[44px] text-leaf" aria-live="polite">
        {fine === null ? <span className="opacity-40">0.000</span> : g(fine)}<span className="ml-1.5 font-sans text-lg text-leaf-soft">g</span>
      </div>
      <div className="mt-1 font-semibold text-white">{title}</div>
      <dl className="mt-3 space-y-1.5 border-t border-maroon-line pt-3 text-[15px]">
        {lines.map(([k, v]) => (
          <div key={k} className="flex justify-between gap-3"><dt className="text-on-maroon-mute">{k}</dt><dd className="text-right">{v}</dd></div>
        ))}
      </dl>
      {warning && <p className="mt-3 border-t border-maroon-line pt-3 text-sm font-medium text-[#f6b4a9]" role="alert">{warning}</p>}
    </aside>
  );
}

export function WeighFields({ value, onChange, touchHint }: { value: Weigh; onChange: (w: Weigh) => void; touchHint?: string }) {
  const set = (k: keyof Weigh) => (e: { target: { value: string } }) => onChange({ ...value, [k]: e.target.value });
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label="Gross weight" unit="g" inputMode="decimal" placeholder="24.360" value={value.gross} onChange={set("gross")} required autoFocus
        hint="As the scale shows it, up to 3 decimals" />
      <Field label="Stones in it" unit="g" inputMode="decimal" placeholder="0" value={value.stone} onChange={set("stone")}
        hint="Leave empty if there are none" />
      <Field label="Touch" unit="%" inputMode="decimal" placeholder="91.60" value={value.touch} onChange={set("touch")} required hint={touchHint} />
      <Select label="Touch found by" options={METHOD} value={value.touch_method} onChange={set("touch_method")} />
      <PhotoField value={value.photo} onChange={(photo) => onChange({ ...value, photo })} />
    </div>
  );
}

export const weighFine = (w: Weigh) => fineMg(w.gross, w.stone, w.touch);

export function StepNav({ back, next, nextLabel = "Next", disabled, busy, submit, final }:
  { back?: () => void; next?: () => void; nextLabel?: string; disabled?: boolean; busy?: boolean; submit?: boolean; final?: boolean }) {
  return (
    <div className="mt-6 flex flex-wrap gap-3">
      <Button type={submit ? "submit" : "button"} onClick={submit ? undefined : next} disabled={disabled} busy={busy} icon={final ? "send" : undefined}>
        {nextLabel}
      </Button>
      {back && <Button type="button" variant="secondary" onClick={back}>Back</Button>}
    </div>
  );
}

/** A choosable row in a list: one tap picks it and moves on. */
export function PickRow({ onPick, title, detail, right, selected }:
  { onPick: () => void; title: ReactNode; detail?: ReactNode; right?: ReactNode; selected?: boolean }) {
  return (
    <button type="button" onClick={onPick} aria-current={selected || undefined}
      className="group flex w-full items-center justify-between gap-4 px-2 py-3.5 text-left transition-colors duration-150 hover:bg-shelf/80">
      <span className="min-w-0">
        <span className={cx("block truncate text-[17px] font-semibold group-hover:text-wine", selected && "text-maroon")}>{title}</span>
        {detail && <span className="line-clamp-2 block text-sm text-ink-mute sm:truncate">{detail}</span>}
      </span>
      <span className="flex shrink-0 items-center gap-3 text-right">{right}<Icon name="right" size={18} className="text-ink-mute" /></span>
    </button>
  );
}
