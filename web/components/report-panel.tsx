"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Markdown } from "@/components/markdown";
import { Button } from "@/components/ui/button";
import { ApiError, report, type Report } from "@/lib/client";

type Props = { executive: string; reportId: number; onClose: () => void };

export function ReportPanel(props: Props) {
  // A new report is a new panel, so a late answer or a "Copied" for the old one cannot show.
  return <Panel key={`${props.executive}/${props.reportId}`} {...props} />;
}

function Panel({ executive, reportId, onClose }: Props) {
  const [data, setData] = useState<Report | null>(null);
  const [error, setError] = useState<{ text: string; gone: boolean } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [copied, setCopied] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const headingId = useId();

  useEffect(() => heading.current?.focus(), []);

  useEffect(() => {
    let current = true;
    report(executive, reportId).then(
      (loaded) => current && setData(loaded),
      (failure: unknown) => {
        if (!current) return;
        const gone = failure instanceof ApiError && failure.status === 404;
        const text = failure instanceof Error ? failure.message : "Something went wrong. Please try again.";
        setError({ text: gone ? "This report no longer exists." : text, gone });
      },
    );
    return () => {
      current = false;
    };
  }, [executive, reportId, attempt]);

  async function copy(shown: Report) {
    setCopied(""); // so that a second copy is announced again
    try {
      // Undefined outside a secure context, which throws here too.
      await navigator.clipboard.writeText(`# ${shown.title}\n\n${shown.text}`);
      setCopied("Copied");
    } catch {
      setCopied("Copying is not available here. Select the text and copy it yourself.");
    }
  }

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
        <div className="min-w-0 flex-1 space-y-1">
          <h2 id={headingId} ref={heading} tabIndex={-1} className="font-semibold leading-snug [overflow-wrap:anywhere]">
            {data?.title ?? "Report"}
          </h2>
          {data && (
            <p className="text-sm text-muted-foreground">
              <time dateTime={data.created_at}>
                {new Date(data.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
              </time>
              {data.incomplete && " · Incomplete"}
            </p>
          )}
        </div>
        {data && (
          <Button variant="outline" size="sm" onClick={() => copy(data)}>
            Copy
          </Button>
        )}
        <Button variant="ghost" size="sm" onClick={onClose}>
          Close
        </Button>
      </header>
      <p role="status" className="px-4 text-sm text-muted-foreground not-empty:pt-2">
        {copied}
      </p>
      {/* Focusable so that the keyboard can scroll it. */}
      <div tabIndex={0} className="min-h-0 flex-1 overflow-y-auto p-4 outline-none focus-visible:ring-3 focus-visible:ring-ring focus-visible:ring-inset">
        {data ? (
          <Markdown text={data.text} />
        ) : error ? (
          <div role="alert" className="space-y-3">
            <p>{error.text}</p>
            {!error.gone && (
              <Button variant="outline" size="sm" onClick={retry}>
                Try again
              </Button>
            )}
          </div>
        ) : (
          <p role="status" className="text-muted-foreground">
            Loading the report…
          </p>
        )}
      </div>
    </aside>
  );
}
