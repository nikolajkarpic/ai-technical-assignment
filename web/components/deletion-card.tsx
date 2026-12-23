"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { PendingDeletion } from "@/lib/client";

type Props = {
  pending: PendingDeletion;
  again: boolean; // the same list came back
  disabled: boolean;
  onAnswer: (answer: string) => Promise<string | null>; // an error text, or null
};

// The API decides whether an answer is valid. This only keeps a wrong one from being sent.
export function DeletionCard({ pending, again, disabled, onAnswer }: Props) {
  const { reports, needs_number } = pending;
  const [number, setNumber] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const card = useRef<HTMLElement>(null);
  const sent = useRef(false); // `busy` updates too late to stop a double press
  const id = useId();
  const count = reports.length;
  const what = count === 1 ? "1 report" : `${count} reports`;
  const off = disabled || busy;
  const confirmable = !off && (!needs_number || number.trim() === String(count));

  // The card, not Confirm: a stray Enter must not delete.
  useEffect(() => card.current?.focus(), []);

  async function answer(value: string) {
    if (sent.current) return;
    sent.current = true;
    setBusy(true);
    setError(null);
    const failure = await onAnswer(value);
    if (failure === null) return; // the card is replaced
    sent.current = false;
    setBusy(false);
    setError(failure);
    card.current?.focus();
  }

  return (
    <section
      ref={card}
      tabIndex={-1}
      aria-labelledby={`${id}-title`}
      className="max-w-[70ch] space-y-3 rounded-lg border border-destructive/60 bg-card p-4 outline-none focus-visible:ring-3 focus-visible:ring-ring"
    >
      <h3 id={`${id}-title`} className="flex items-center gap-2 font-semibold">
        <Trash2 aria-hidden className="size-4 shrink-0 text-destructive" />
        Delete {what}?
      </h3>
      {again && <p className="text-sm font-medium">Nothing was deleted yet. Check the list and answer again.</p>}
      {/* Focusable so that the keyboard can scroll a long list. */}
      <ul
        tabIndex={0}
        aria-label="Reports to delete"
        className="max-h-52 divide-y overflow-y-auto rounded-md border text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring"
      >
        {reports.map((report) => (
          <li key={report.report_id} className="px-3 py-1.5 [overflow-wrap:anywhere]">
            {report.title}
            {/* Versions of a report share its title. */}
            <span className="block text-xs text-muted-foreground">
              {new Date(report.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
              {report.incomplete && " · Incomplete"}
            </span>
          </li>
        ))}
      </ul>
      <p className="text-sm font-semibold">This is permanent.</p>
      <form
        className="flex flex-wrap items-end justify-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (confirmable) answer(needs_number ? number.trim() : "yes");
        }}
      >
        {needs_number && (
          <label className="mr-auto space-y-1 text-sm">
            <span className="block">Type {count} to confirm</span>
            <Input
              inputMode="numeric"
              autoComplete="off"
              className="w-32"
              value={number}
              disabled={off}
              onChange={(event) => setNumber(event.target.value)}
            />
          </label>
        )}
        <Button type="button" variant="outline" disabled={off} onClick={() => answer("no")}>
          Cancel
        </Button>
        <Button type="submit" variant="destructive" disabled={!confirmable}>
          Confirm
        </Button>
      </form>
      {error && (
        <p role="alert" className="text-sm font-medium text-destructive">
          {error}
        </p>
      )}
    </section>
  );
}
