import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { post, type KarigarRow, type PhoneView } from "../api";
import { Icon } from "../components/icons";
import { ButtonLink, Empty, ErrorText, PageTitle, Skeleton, Summary, cx } from "../components/ui";
import { g, plural, when } from "../format";
import { useData, useSave } from "../hooks";
import { LANG } from "../labels";

/** What a karigar might ask, in his language, about his own latest order. */
function tryAsking(lang: string, order: number | null): string[] {
  const n = order ?? 1;
  return ({
    hi: ["मेरा हिसाब बताओ", `order ${n} kab tak?`, "kuch naya hai?"],
    kn: ["ನನ್ನ ಲೆಕ್ಕ ಹೇಳಿ", `ಆರ್ಡರ್ ${n} ಯಾವಾಗ?`, "ಹೊಸದು ಏನಾದರೂ ಇದೆಯಾ?"],
    en: ["How much gold do I have?", `Where is order ${n}?`, "Anything new for me?"],
  } as Record<string, string[]>)[lang] ?? [];
}

/** Plays a message's voice note: the same message read aloud, as WhatsApp sends it after the text. */
function useSpeaker(relId: number) {
  const audio = useRef<HTMLAudioElement | null>(null);
  const wanted = useRef<string | null>(null); // the message last asked for; Stop clears it, even while it still loads
  const [playing, setPlaying] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => () => { wanted.current = null; audio.current?.pause(); }, []);
  function done(key: string) {
    if (wanted.current === key) { wanted.current = null; setPlaying(null); }
  }
  async function play(subject: string, id: number) {
    const key = `${subject}:${id}`;
    audio.current?.pause();
    if (wanted.current === key) { done(key); return; }
    wanted.current = key;
    setPlaying(key);
    setError(null);
    try {
      const r = await fetch(`/api/sim/${relId}/speech?subject=${subject}&id=${id}`, { credentials: "same-origin" });
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.error ?? "The voice note could not be played.");
      const blob = await r.blob();
      if (wanted.current !== key) return; // stopped, or another message picked, while it loaded
      const url = URL.createObjectURL(blob);
      const a = new Audio(url);
      audio.current = a;
      a.onended = a.onpause = () => { done(key); URL.revokeObjectURL(url); };
      await a.play();
    } catch (e) {
      if (wanted.current !== key) return;
      done(key);
      setError(e instanceof Error ? e.message : "The voice note could not be played.");
    }
  }
  return { play, playing, error };
}

/** Record from the microphone; falls back to picking an audio file where recording is not available. */
function useRecorder(onDone: (file: Blob) => void) {
  const rec = useRef<MediaRecorder | null>(null);
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function toggle() {
    if (rec.current) { rec.current.stop(); return; }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks: Blob[] = [];
      const r = new MediaRecorder(stream);
      r.ondataavailable = (e) => chunks.push(e.data);
      r.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        rec.current = null;
        setRecording(false);
        onDone(new Blob(chunks, { type: r.mimeType || "audio/webm" }));
      };
      r.start();
      rec.current = r;
      setRecording(true);
      setError(null);
    } catch {
      setError("The microphone is not available here. Pick a voice note file instead.");
    }
  }
  return { recording, toggle, error, supported: typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices };
}

function Chat({ view }: { view: PhoneView }) {
  const id = view.karigar.id;
  const [text, setText] = useState("");
  const [tapped, setTapped] = useState<Record<string, string>>({});
  const scroller = useRef<HTMLDivElement>(null);
  const ack = useSave((b: { subject: string; subject_id: number; action: string }) => post(`/api/sim/${id}/ack`, b),
    (_, b) => setTapped((t) => ({ ...t, [`${b.subject}:${b.subject_id}`]: b.action })));
  const send = useSave((f: FormData) => post(`/api/sim/${id}/send`, f), () => setText(""));
  const speaker = useSpeaker(id);
  const recorder = useRecorder((blob) => {
    const f = new FormData();
    f.append("audio", blob, `voice.${blob.type.includes("mp4") ? "m4a" : "webm"}`);
    send.mutate(f);
  });
  useEffect(() => { // only the chat scrolls to its newest message, never the page around it
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [view.feed.length, tapped]);

  function sendText() {
    if (!text.trim()) return;
    const f = new FormData();
    f.append("text", text.trim());
    send.mutate(f);
  }

  return (
    <div className="mx-auto w-full max-w-[400px] rounded-[44px] border-[10px] border-[#1c1716] bg-[#1c1716] shadow-board">
      <div className="flex h-[720px] max-h-[78dvh] flex-col overflow-hidden rounded-[34px] bg-[#efe7dd]">
        <div className="flex items-center gap-3 bg-[#0f5a4e] px-4 pt-5 pb-3 text-white">
          <span className="flex size-9 items-center justify-center rounded-full bg-maroon font-display text-sm text-leaf">S</span>
          <div className="min-w-0">
            <div className="truncate font-semibold">SonaSetu</div>
            <div className="truncate text-[12px] text-white/75">{view.karigar.name}'s WhatsApp · {LANG[view.karigar.lang]}</div>
          </div>
        </div>
        <div ref={scroller} className="flex-1 space-y-2 overflow-y-auto overscroll-contain px-3 py-3" aria-live="polite">
          {view.feed.length === 0 && <p className="mx-auto mt-6 max-w-[16rem] rounded-lg bg-[#fff6d9] px-3 py-2 text-center text-[13px] text-[#5b4a2e]">No messages yet. Give him gold and the lot arrives here to confirm.</p>}
          {view.feed.map((m, i) => {
            const mine = m.who === "karigar";
            const key = m.subject && m.id ? `${m.subject}:${m.id}` : "";
            return (
              <div key={i} className={cx("flex flex-col", mine ? "items-end" : "items-start")}>
                <div className={cx("max-w-[86%] rounded-xl px-3 py-2 text-[14.5px] leading-snug shadow-[0_1px_1px_rgb(0_0_0/0.12)]",
                  mine ? "rounded-tr-sm bg-[#d9fdd3]" : "rounded-tl-sm bg-white", m.voided && "opacity-70")}>
                  {m.photo && <img src={`/api/entries/${m.id}/photo`} alt="Photo of the scale for this lot" className="mb-1.5 max-h-56 w-full rounded-lg object-cover" />}
                  {m.text && <p className={cx("whitespace-pre-line", m.voided && "line-through")}>{m.text}</p>}
                  {m.voided && <p className="mt-1 text-[13px] font-medium text-vermilion">{m.voided}</p>}
                  {m.audio && <audio controls preload="none" src={`/api/media/${m.audio}`} className="mt-1 h-9 w-56" aria-label="Voice note" />}
                  <div className="mt-0.5 flex items-center justify-between gap-3 text-[11px] text-[#667781]">
                    {view.voice_on && !mine && m.subject && m.id && !m.voided ? (
                      <button type="button" onClick={() => speaker.play(m.subject!, m.id!)} aria-pressed={speaker.playing === key}
                        className="-ml-1 inline-flex min-h-8 items-center gap-1 rounded-full px-1.5 text-[13px] font-semibold text-[#0f7a68] hover:bg-[#f0f2f5]">
                        <Icon name={speaker.playing === key ? "close" : "speaker"} size={16} />{speaker.playing === key ? "Stop" : "Listen"}
                      </button>
                    ) : <span />}
                    <span>{when(m.at)}</span>
                  </div>
                </div>
                {m.who === "jeweller" && m.open && !tapped[key] && (
                  <div className="mt-1 grid w-[86%] grid-cols-2 gap-1">
                    {(["confirm", "dispute"] as const).map((action) => (
                      <button key={action} type="button" disabled={ack.isPending} onClick={() => ack.mutate({ subject: m.subject!, subject_id: m.id!, action })}
                        className="rounded-lg bg-white py-2 text-[14px] font-semibold text-[#0f7a68] shadow-[0_1px_1px_rgb(0_0_0/0.12)] hover:bg-[#f5f5f5] disabled:opacity-60">
                        {view.buttons[action]}
                      </button>
                    ))}
                  </div>
                )}
                {tapped[key] === "confirm" && (
                  <span className="mt-1 inline-flex animate-stamp items-center gap-1.5 rounded-full border border-[#b08a3a] bg-leaf px-3 py-1 text-[13px] font-semibold text-maroon-deep">
                    <Icon name="check" size={15} />Confirmed
                  </span>
                )}
              </div>
            );
          })}
        </div>
        {(ack.error || send.error || recorder.error || speaker.error) && (
          <div className="bg-vermilion-wash px-3 py-2 text-[13px] text-[#7d1a12]">{(ack.error ?? send.error)?.message ?? recorder.error ?? speaker.error}</div>
        )}
        <form className="flex items-center gap-2 bg-[#f0f2f5] px-2 py-2" onSubmit={(e) => { e.preventDefault(); sendText(); }}>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder={recorder.recording ? "Recording… tap the mic to send" : "Message"} maxLength={500}
            aria-label={`Message as ${view.karigar.name}`} disabled={recorder.recording}
            className="min-h-11 flex-1 rounded-full border-0 bg-white px-4 text-[15px] outline-none focus:ring-2 focus:ring-[#0f7a68]/40" />
          {text.trim() ? (
            <button type="submit" disabled={send.isPending} aria-label="Send" className="flex size-11 items-center justify-center rounded-full bg-[#0f7a68] text-white disabled:opacity-60">
              <Icon name="send" size={19} />
            </button>
          ) : recorder.supported ? (
            <button type="button" onClick={recorder.toggle} disabled={send.isPending} aria-pressed={recorder.recording}
              aria-label={recorder.recording ? "Stop and send the voice note" : "Record a voice note"}
              className={cx("flex size-11 items-center justify-center rounded-full text-white", recorder.recording ? "animate-pulse bg-vermilion" : "bg-[#0f7a68]")}>
              <Icon name="mic" size={20} />
            </button>
          ) : (
            <label className="flex size-11 cursor-pointer items-center justify-center rounded-full bg-[#0f7a68] text-white" aria-label="Send a voice note file">
              <Icon name="mic" size={20} />
              <input type="file" accept="audio/*" capture className="sr-only" onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) { const f = new FormData(); f.append("audio", file); send.mutate(f); }
                e.target.value = "";
              }} />
            </label>
          )}
        </form>
      </div>
    </div>
  );
}

export function Phone() {
  const { id } = useParams();
  const navigate = useNavigate();
  const list = useData<{ karigars: KarigarRow[] }>("/api/karigars");
  const demos = list.data?.karigars.filter((k) => k.demo) ?? [];
  const chosen = id ? Number(id) : demos[0]?.id;
  const k = demos.find((x) => x.id === chosen);
  const view = useData<PhoneView>(chosen ? `/api/sim/${chosen}` : null);
  const ask = useSave((text: string) => {
    const f = new FormData();
    f.append("text", text);
    return post(`/api/sim/${chosen}/send`, f);
  });

  if (list.error) return <ErrorText error={list.error} />;
  if (!list.data) return <Skeleton />;
  if (demos.length === 0) {
    return (
      <>
        <PageTitle title="Karigar's phone" />
        <Empty title="No demo karigars" action={<ButtonLink to="/karigars/new" icon="plus">Add a karigar</ButtonLink>}>
          Real karigars answer on their own WhatsApp. This screen is for demo karigars, whose numbers start with 555 and are never messaged.
        </Empty>
      </>
    );
  }
  const waiting = view.data?.feed.filter((m) => m.who === "jeweller" && m.open).length ?? 0;

  return (
    <div className="space-y-6">
      <PageTitle title="Karigar's phone" />
      <div role="tablist" aria-label="Whose phone" className="flex flex-wrap gap-2">
        {demos.map((x) => (
          <button key={x.id} role="tab" aria-selected={x.id === chosen} onClick={() => navigate(`/phone/${x.id}`, { replace: true })}
            className={cx("rounded-full border px-4 py-2 text-[15px] transition-colors duration-150",
              x.id === chosen ? "border-maroon bg-maroon font-semibold text-white" : "border-line bg-card hover:border-maroon/60")}>
            {x.name}
          </button>
        ))}
      </div>
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_400px] lg:items-start">
        <div className="space-y-5 max-lg:order-last">
          {k && (
            <Summary>
              {k.held >= 0 ? <>He has <b>{g(k.held)} g</b> fine gold</> : <>You owe him <b>{g(-k.held)} g</b> fine gold</>}
              {k.cap_fine_mg ? `, of his ${g(k.cap_fine_mg)} g limit` : ", no limit set"}.{" "}
              {waiting ? <><b>{plural(waiting, "message")}</b> waiting for his answer.</> : "Nothing is waiting for his answer."}
            </Summary>
          )}
          <p className="text-[15px] text-ink-mute">
            Karigars use SonaSetu only on WhatsApp. For demo karigars this phone stands in for theirs: tap their buttons, type a question or
            record a voice note, and it goes through the same steps as a real WhatsApp message.
          </p>
          {view.data && (
            <>
              <section aria-labelledby="try-h" className="border-t border-line pt-4">
                <h2 id="try-h" className="font-semibold">Ask as him</h2>
                <div className="mt-2 flex flex-wrap gap-2">
                  {tryAsking(view.data.karigar.lang, view.data.karigar.latest_order).map((t) => (
                    <button key={t} type="button" disabled={ask.isPending} onClick={() => ask.mutate(t)}
                      className="rounded-full border border-line bg-card px-3.5 py-1.5 text-[15px] text-ink transition-colors duration-150 hover:border-maroon hover:text-maroon disabled:opacity-60">
                      {t}
                    </button>
                  ))}
                </div>
                <ErrorText error={ask.error} />
              </section>
              <section aria-labelledby="bal-h" className="border-t border-line pt-4 text-[15px]">
                <h2 id="bal-h" className="font-semibold">His account, as he sees it</h2>
                {view.data.balance.map((b) => <p key={b} className="mt-1">{b}</p>)}
              </section>
              <dl className="space-y-1 border-t border-line pt-4 text-sm text-ink-mute">
                <div>WhatsApp: {view.data.whatsapp_on ? "connected for real karigars" : "not connected on this server"}</div>
                <div>Questions understood by: {view.data.assistant}. Figures always come from the ledger, never from the model.</div>
                <div>Voice notes: {view.data.voice_on ? "every message is also read aloud by Sarvam, in his language" : "not set up on this server"}</div>
              </dl>
              <Link to={`/karigars/${view.data.karigar.id}`} className="inline-block text-[15px] text-wine">Open {view.data.karigar.name}'s page</Link>
            </>
          )}
        </div>
        {view.error ? <ErrorText error={view.error} /> : view.data ? <Chat key={view.data.karigar.id} view={view.data} /> : <div className="mx-auto h-[720px] w-full max-w-[400px] animate-pulse rounded-[44px] bg-track" />}
      </div>
    </div>
  );
}
