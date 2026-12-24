"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Markdown } from "@/components/markdown";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  previewTone,
  reason,
  restoreTone,
  setCompanyTone,
  setPersonalTone,
  tones,
  toneVersions,
  type TonePreview,
  type ToneVersion,
  type ToneView,
} from "@/lib/client";

// The API has the same limit.
const MAX_TONE = 500;

type Props = { executive: string; onClose: () => void };

export function TonePanel(props: Props) {
  // Another executive is a new panel, so a late answer for the old one cannot show.
  return <Panel key={props.executive} {...props} />;
}

function Panel({ executive, onClose }: Props) {
  const [view, setView] = useState<ToneView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const headingId = useId();

  useEffect(() => heading.current?.focus(), []);

  useEffect(() => {
    let current = true;
    tones(executive).then(
      (loaded) => current && setView(loaded),
      (failure: unknown) => current && setError(reason(failure)),
    );
    return () => {
      current = false;
    };
  }, [executive, attempt]);

  function retry() {
    heading.current?.focus(); // the button that had focus goes away
    setError(null);
    setAttempt((n) => n + 1);
  }

  return (
    <aside
      aria-labelledby={headingId}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
      className="flex h-full min-h-0 w-full min-w-0 flex-col bg-background"
    >
      <header className="flex items-start gap-2 border-b p-4">
        <h2 id={headingId} ref={heading} tabIndex={-1} className="min-w-0 flex-1 font-semibold leading-snug">
          Tone
        </h2>
        <Button variant="ghost" size="sm" onClick={onClose}>
          Close
        </Button>
      </header>
      {/* Focusable so that the keyboard can scroll it. */}
      <div tabIndex={0} className="min-h-0 flex-1 space-y-6 overflow-y-auto p-4 outline-none focus-visible:ring-3 focus-visible:ring-ring focus-visible:ring-inset">
        {view ? (
          <>
            <Applies view={view} />
            <PersonalTone executive={executive} view={view} onChange={setView} />
            <CompanyTone executive={executive} view={view} onChange={setView} />
          </>
        ) : error ? (
          <div role="alert" className="space-y-3">
            <p>{error}</p>
            <Button variant="outline" size="sm" onClick={retry}>
              Try again
            </Button>
          </div>
        ) : (
          <p role="status" className="text-muted-foreground">
            Loading the tone…
          </p>
        )}
      </div>
    </aside>
  );
}

function Applies({ view }: { view: ToneView }) {
  const which = view.personal ? "your personal tone" : view.company ? "the company tone" : "the built-in tone";
  return <p className="text-sm">Your replies now use {which}.</p>;
}

type PartProps = { executive: string; view: ToneView; onChange: (view: ToneView) => void };

/** The field and its messages. Outside the form, because a restore writes to them too. */
function useDraft(initial: string, view: ToneView) {
  const [text, setText] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ message: string; view: ToneView } | null>(null);
  // What was done says which tone applies, so it goes away when either tone changes.
  return { text, setText, error, setError, done: done?.view === view ? done.message : "", setDone };
}

const ownToneNote = (view: ToneView) =>
  view.personal ? " You have a personal tone, so you will not see it in your own replies." : "";

function PersonalTone({ executive, view, onChange }: PartProps) {
  const headingId = useId();
  const draft = useDraft(view.personal?.text ?? "", view);
  return (
    <section aria-labelledby={headingId} className="space-y-2">
      <h3 id={headingId} className="text-sm font-semibold">
        My tone
      </h3>
      <ToneForm
        labelledBy={headingId}
        hint="Only your own replies use it."
        removeLabel="Remove"
        part="personal"
        executive={executive}
        draft={draft}
        view={view}
        post={(text) => setPersonalTone(executive, text)}
        onChange={onChange}
        message={(text, saved) =>
          text === null
            ? `Your personal tone is removed. The ${saved.company ? "company" : "built-in"} tone applies again from your next message.`
            : "Your tone applies from the next message in all of your chats."
        }
      />
    </section>
  );
}

function CompanyTone({ executive, view, onChange }: PartProps) {
  const headingId = useId();
  const draft = useDraft(view.company?.text ?? "", view);
  const [changes, setChanges] = useState(0); // the history is loaded again after each
  const typed = useRef(draft.text);
  typed.current = draft.text;

  function changed(saved: ToneView) {
    onChange(saved);
    setChanges((n) => n + 1);
  }

  /** Text that is not saved stays in the field. */
  async function restore(version: number) {
    const before = view.company?.text ?? "";
    draft.setDone(null);
    draft.setError(null);
    const saved = await restoreTone(executive, version);
    const unsaved = typed.current !== before;
    changed(saved);
    if (!unsaved) draft.setText(saved.company?.text ?? "");
    const kept = unsaved ? " The field still has your unsaved text." : "";
    const message = `Version ${version} is restored and is now live for everyone without a personal tone.${ownToneNote(saved)}${kept}`;
    draft.setDone({ message, view: saved });
  }

  return (
    <section aria-labelledby={headingId} className="space-y-2">
      <h3 id={headingId} className="text-sm font-semibold">
        Company tone
      </h3>
      {view.can_change_company ? (
        <>
          <ToneForm
            labelledBy={headingId}
            hint="Everyone can read this. Do not include results."
            removeLabel="Use built-in"
            part="company"
            executive={executive}
            draft={draft}
            view={view}
            post={(text) => setCompanyTone(executive, text)}
            onChange={changed}
            message={(text, saved) => {
              const what = text === null ? "The built-in tone" : "The new company tone";
              return `${what} is now live for everyone without a personal tone.${ownToneNote(saved)}`;
            }}
          />
          <History executive={executive} changes={changes} onRestore={restore} />
        </>
      ) : view.company ? (
        <p className="whitespace-pre-wrap text-sm [overflow-wrap:anywhere]">{view.company.text}</p>
      ) : (
        <p className="text-sm text-muted-foreground">No company tone is set, so the built-in tone is used.</p>
      )}
    </section>
  );
}

type HistoryProps = { executive: string; changes: number; onRestore: (version: number) => Promise<void> };

/** Loaded only when it is opened. */
function History({ executive, changes, onRestore }: HistoryProps) {
  const [open, setOpen] = useState(false);
  const [versions, setVersions] = useState<ToneVersion[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [restoring, setRestoring] = useState(false);

  useEffect(() => {
    if (!open) return;
    let current = true;
    setError(null);
    toneVersions(executive).then(
      (loaded) => current && setVersions(loaded),
      (failure: unknown) => current && setError(reason(failure)),
    );
    return () => {
      current = false;
    };
  }, [executive, open, changes]);

  async function restore(version: number) {
    if (restoring) return;
    setRestoring(true);
    setError(null);
    try {
      await onRestore(version);
    } catch (failure) {
      setError(reason(failure));
    } finally {
      setRestoring(false);
    }
  }

  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer rounded-sm text-sm font-semibold outline-none focus-visible:ring-3 focus-visible:ring-ring">
        History
      </summary>
      <div className="space-y-2 pt-2 text-sm">
        {error && (
          <p role="alert" className="font-medium text-destructive">
            {error}
          </p>
        )}
        {versions ? (
          versions.length ? (
            <ul aria-label="Company tone versions" className="divide-y">
              {versions.map((item) => (
                <li key={item.version} className="space-y-1 py-2">
                  <p className="text-muted-foreground">
                    Version {item.version} ·{" "}
                    <time dateTime={item.created_at}>
                      {new Date(item.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                    </time>
                    {item.restored_from !== null && ` · restored from ${item.restored_from}`}
                    {item.live && <strong className="text-foreground"> · Live</strong>}
                  </p>
                  <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{item.text ?? "Built-in tone"}</p>
                  {!item.live && (
                    <Button
                      variant="outline"
                      size="sm"
                      className="aria-disabled:opacity-50"
                      aria-label={`Restore version ${item.version}`}
                      aria-disabled={restoring}
                      onClick={() => restore(item.version)}
                    >
                      Restore
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-muted-foreground">The company tone has not been changed yet.</p>
          )
        ) : (
          !error && (
            <p role="status" className="text-muted-foreground">
              Loading the history…
            </p>
          )
        )}
      </div>
    </details>
  );
}

type FormProps = {
  executive: string;
  draft: ReturnType<typeof useDraft>;
  labelledBy: string;
  hint: string;
  removeLabel: string;
  part: "personal" | "company";
  view: ToneView;
  post: (text: string | null) => Promise<ToneView>;
  onChange: (view: ToneView) => void;
  message: (text: string | null, saved: ToneView) => string;
};

function ToneForm({ executive, draft, labelledBy, hint, removeLabel, part, view, post, onChange, message }: FormProps) {
  const current = view[part];
  const { text, setText, error, setError, done, setDone } = draft;
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState<{ result?: TonePreview; error?: string } | null>(null);
  const previewing = useRef<AbortController | null>(null);
  const loading = preview !== null && !preview.result && !preview.error;
  const field = useRef<HTMLTextAreaElement>(null);
  const hintId = useId();

  // A preview belongs to one text and to the tones of one moment. When either changes, or the panel closes, it goes
  // away, and its request is stopped, so that a late answer cannot show.
  useEffect(
    () => () => {
      previewing.current?.abort();
      previewing.current = null;
      setPreview(null);
    },
    [text, view],
  );

  async function showPreview() {
    if (previewing.current) return;
    const mine = (previewing.current = new AbortController());
    setPreview({});
    try {
      const result = await previewTone(executive, text, mine.signal);
      if (!mine.signal.aborted) setPreview({ result });
    } catch (failure) {
      if (!mine.signal.aborted) setPreview({ error: reason(failure) });
    } finally {
      if (previewing.current === mine) previewing.current = null;
    }
  }

  async function save(next: string | null) {
    if (saving) return;
    setSaving(true);
    setError(null);
    setDone(null); // so that a second save is announced again
    try {
      const saved = await post(next);
      if (next === null) field.current?.focus(); // the remove button goes away
      onChange(saved);
      setText(saved[part]?.text ?? ""); // as the server keeps it: trimmed, or empty after a removal
      setDone({ message: message(next, saved), view: saved });
    } catch (failure) {
      setError(reason(failure));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form
      className="space-y-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (text.trim()) save(text);
      }}
    >
      <Textarea
        ref={field}
        aria-labelledby={labelledBy}
        aria-describedby={hintId}
        maxLength={MAX_TONE}
        readOnly={saving}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <p id={hintId} className="flex flex-wrap justify-between gap-x-3 text-sm text-muted-foreground">
        <span>{hint}</span>
        <span>
          {text.length}/{MAX_TONE}
        </span>
      </p>
      {/* aria-disabled, not disabled: a disabled button loses the keyboard focus. */}
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" size="sm" className="aria-disabled:opacity-50" disabled={!text.trim()} aria-disabled={loading} onClick={showPreview}>
          Preview
        </Button>
        <Button type="submit" size="sm" className="aria-disabled:opacity-50" disabled={!text.trim()} aria-disabled={saving}>
          Save
        </Button>
        {current && (
          <Button type="button" variant="outline" size="sm" className="aria-disabled:opacity-50" aria-disabled={saving} onClick={() => save(null)}>
            {removeLabel}
          </Button>
        )}
      </div>
      {error && (
        <p role="alert" className="text-sm font-medium text-destructive">
          {error}
        </p>
      )}
      {/* Always there: a live region added together with its text is often not announced. */}
      <p role="status" className="text-sm text-muted-foreground empty:sr-only">
        {done}
      </p>
      {preview?.error && (
        <p role="alert" className="text-sm font-medium text-destructive">
          {preview.error}
        </p>
      )}
      <p role="status" className="text-sm text-muted-foreground empty:sr-only">
        {loading ? "Making the preview…" : preview?.result ? "Example with made-up figures" : ""}
      </p>
      {preview?.result && (
        <div className="space-y-3 rounded-lg border p-3 text-sm">
          <h4 className="font-semibold">Current tone</h4>
          <Markdown text={preview.result.current} />
          <h4 className="border-t pt-3 font-semibold">New tone</h4>
          <Markdown text={preview.result.new} />
        </div>
      )}
    </form>
  );
}
