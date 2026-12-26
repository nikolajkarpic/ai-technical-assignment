import type { ReactNode } from "react";
import { BookmarkCheck, CircleDashed, CircleStop, Info, TriangleAlert, type LucideIcon } from "lucide-react";
import { Markdown } from "@/components/markdown";
import { RatingButtons } from "@/components/rating";
import { Button } from "@/components/ui/button";
import type { Message, TurnResult } from "@/lib/client";

const PLAIN = "max-w-[70ch] whitespace-pre-wrap leading-relaxed [overflow-wrap:anywhere]";

function Assistant({ children }: { children: ReactNode }) {
  return (
    <article className="min-w-0 space-y-3">
      <span className="sr-only">Assistant:</span>
      {children}
    </article>
  );
}

// Icon and words, so that the kind does not depend on colour.
function Label({ icon: Icon, children }: { icon: LucideIcon; children: ReactNode }) {
  return (
    <p className="flex items-center gap-1.5 text-sm font-semibold">
      <Icon aria-hidden className="size-4 shrink-0" />
      {children}
    </p>
  );
}

function Notice({ icon, label, children }: { icon: LucideIcon; label: string; children?: ReactNode }) {
  return (
    <div className="max-w-[70ch] space-y-1 rounded-lg border border-foreground/20 bg-card px-4 py-3">
      <Label icon={icon}>{label}</Label>
      {children}
    </div>
  );
}

export function UserMessage({ text, hidden }: { text: string; hidden: boolean }) {
  return (
    <article className="flex min-w-0 flex-col items-end gap-1">
      <span className="sr-only">You:</span>
      <p className={`${PLAIN} rounded-2xl bg-secondary px-4 py-2 text-secondary-foreground`}>{text}</p>
      {hidden && <p className="text-xs text-muted-foreground">Private data was hidden.</p>}
    </article>
  );
}

const STORED_STATUS: Record<string, [LucideIcon, string]> = {
  failed: [TriangleAlert, "Failed"],
  stopped: [CircleStop, "Stopped"],
  partial: [CircleDashed, "Incomplete"],
};

// ponytail: a stored message has no `hidden` flag, so a placeholder of assistant/safety/masking.py stands for it.
// Someone who types one gets the note too. Have the API store the flag if that matters.
const PLACEHOLDER = /\[(NAME|EMAIL|PHONE|ADDRESS|LOCATION)(_\d+)?\]/;

export function StoredMessage({ executive, message }: { executive: string; message: Message }) {
  if (message.role === "user") return <UserMessage text={message.text} hidden={PLACEHOLDER.test(message.text)} />;
  const status = STORED_STATUS[message.status];
  return (
    <Assistant>
      {status && <Label icon={status[0]}>{status[1]}</Label>}
      <Markdown text={message.text} />
      {message.answer_id && (
        <RatingButtons executive={executive} answerId={message.answer_id} initial={message.rating} />
      )}
    </Assistant>
  );
}

/** For every kind of result: the assistant can also save a report or a note with its tools, and then answer, fail or
    be stopped. `offer` holds the exact text of a saved note, so it is never left out. */
export function Saved({ result }: { result: TurnResult }) {
  return (
    <>
      {result.saved_report_id !== null && <Label icon={BookmarkCheck}>Saved to your reports</Label>}
      {result.offer && <p className={PLAIN}>{result.offer}</p>}
    </>
  );
}

type ResultProps = {
  executive: string;
  result: TurnResult;
  onChoose: (choice: string) => void;
  disabled: boolean;
};

export function ResultMessage({ executive, result, onChoose, disabled }: ResultProps) {
  const { status, reply, message, code, answer_id } = result;
  const rating = answer_id && <RatingButtons executive={executive} answerId={answer_id} initial={null} />;
  // The deletion card shows these.
  if (result.pending_deletion) return null;

  if (status === "stopped") {
    return (
      <Assistant>
        <Notice icon={CircleStop} label="Stopped" />
        <Saved result={result} />
      </Assistant>
    );
  }
  if (status === "failed") {
    return (
      <Assistant>
        <Notice icon={TriangleAlert} label="Could not answer">
          {/* The core also ends the message with the code: show it once, on its own line. */}
          {message && <p className={PLAIN}>{message.replace(` (Code: ${code})`, "")}</p>}
          {code && <p className="font-mono text-sm">Code: {code}</p>}
        </Notice>
        <Saved result={result} />
      </Assistant>
    );
  }
  if (status === "refused" || reply?.kind === "declined") {
    return (
      <Assistant>
        <Notice icon={Info} label="Note">
          <p className={PLAIN}>{reply?.text ?? message}</p>
        </Notice>
        <Saved result={result} />
        {rating}
      </Assistant>
    );
  }

  const missing = reply?.missing ?? (status === "partial" ? "Part of the answer could not be completed." : null);
  return (
    <Assistant>
      {reply?.title && <h3 className="max-w-[70ch] text-lg font-semibold leading-snug">{reply.title}</h3>}
      {reply ? <Markdown text={reply.text} /> : message && <p className={PLAIN}>{message}</p>}
      {reply?.kind === "question" && (
        <div role="group" aria-label="Choices" className="flex flex-wrap gap-2">
          {reply.choices.map((choice) => (
            <Button
              key={choice}
              variant="outline"
              className="h-auto min-h-8 max-w-full py-1.5 text-left whitespace-normal"
              disabled={disabled}
              onClick={() => onChoose(choice)}
            >
              {choice}
            </Button>
          ))}
        </div>
      )}
      <Saved result={result} />
      {missing && (
        <Notice icon={CircleDashed} label="What is missing">
          <p className={PLAIN}>{missing}</p>
        </Notice>
      )}
      {rating}
    </Assistant>
  );
}
