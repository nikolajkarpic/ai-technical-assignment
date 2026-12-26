"use client";

import { useEffect, useRef, useState } from "react";
import { DeletionCard } from "@/components/deletion-card";
import { ResultMessage, Saved, StoredMessage, UserMessage } from "@/components/message";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  answerDeletion,
  ApiError,
  followRun,
  reason,
  send as sendMessage,
  status,
  stop,
  type ChatInfo,
  type Executive,
  type Message,
  type RunRef,
  type TurnResult,
} from "@/lib/client";

// The core has the same limit and decides. This only tells the user before sending.
const MAX_CHARS = 2000;
const COUNTER_FROM = MAX_CHARS - 200;
const STATUS_POLL_MS = 3000;
// The API cancels a waiting list when a message is sent. These are its words (CANCELLED_TEXT).
const CANCELLED: TurnResult = {
  status: "ok",
  reply: null,
  pending_deletion: null,
  message: "Cancelled. Nothing was deleted.",
  code: null,
  saved_report_id: null,
  answer_id: null,
  offer: null,
};

/** `tries`: how often the same list came back, so that its card starts afresh. */
type Item =
  | { message: Message }
  | { user: { text: string; hidden: boolean } }
  | { result: TurnResult; tries?: number };
/** The message being answered. Not masked yet: it is still the text as typed, shown as pending. */
type Mine = { text: string; hidden: boolean; masked: boolean };

function examples({ all_brands, brands }: Executive): string[] {
  // The same questions as `_examples` in assistant/cli.py.
  return [
    ...(all_brands
      ? ["How much did we sell last month?", "Which brands grew the most this year?"]
      : [`What were our ${brands[0]} sales last month?`, "What are my top 5 products this year?"]),
    "Create a report on returns in the last quarter",
  ];
}

function announcementOf({ status, reply, message, pending_deletion }: TurnResult): string {
  if (pending_deletion) {
    const count = pending_deletion.reports.length;
    return `Nothing is deleted yet. Confirm or cancel the deletion of ${count} ${count === 1 ? "report" : "reports"}.`;
  }
  if (status === "stopped") return "Stopped";
  const text = (reply?.text ?? message ?? "").replace(/[#*`|>]+|-{2,}/g, " ").replace(/\s+/g, " ");
  return text.length > 150 ? `${text.slice(0, 150)}...` : text;
}

type Props = {
  executive: Executive;
  chatId: number;
  initialMessages: Message[];
  initialRun: RunRef | null; // the executive's running question, of this chat or of another
  chats: ChatInfo[] | null; // for the title of a busy chat
  onChatId: (chatId: number) => void;
  onResult: () => void; // chats and reports may have changed
  onOpenChat: (chatId: number) => void;
};

/** Give it a new `key` for another chat or executive, so that nothing of the old one can show up. */
export function Chat({ executive, chatId, initialMessages, initialRun, chats, onChatId, onResult, onOpenChat }: Props) {
  const own = initialRun?.chat_id === chatId;
  const [log, setLog] = useState<{ items: Item[]; mine: Mine | null }>(() => ({
    items: initialMessages.map((message) => ({ message })),
    mine: null,
  }));
  const [runId, setRunId] = useState(own ? initialRun!.run_id : null);
  const [elsewhere, setElsewhere] = useState(own ? null : initialRun);
  const [sending, setSending] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [answering, setAnswering] = useState(false); // a deletion list
  const [steps, setSteps] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");

  const box = useRef<HTMLTextAreaElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const posting = useRef(false); // `sending` updates too late to stop a double press
  const typed = useRef(""); // to put back into the box if the message did not get through
  const masked = useRef(false);
  const alive = useRef(true); // an answer that arrives after another chat or executive was opened changes nothing

  const { items, mine } = log;
  const running = sending || runId !== null;
  const blocked = running || answering || elsewhere !== null;
  const busyTitle = chats?.find((chat) => chat.chat_id === elsewhere?.chat_id)?.title;
  const text = draft.trim();
  const length = [...text].length; // characters as Python counts them
  const tooLong = length > MAX_CHARS;

  const restore = () => setDraft((current) => current || typed.current);
  const finishRun = () => {
    setRunId(null);
    setStopping(false);
    setSteps([]);
  };

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    if (!runId) return;
    return followRun(executive.id, runId, {
      onStart: () => setSteps([]),
      onMessage: (data) => {
        masked.current = true;
        setLog((log) => ({ ...log, mine: { ...data, masked: true } }));
      },
      onProgress: (data) => setSteps((steps) => [...steps, data.text]),
      onResult: ({ chat_id, result }) => {
        onChatId(chat_id);
        // Blocked or too long: the message was never accepted.
        if (!masked.current) restore();
        setLog(({ items, mine }) => ({
          items: [...items, ...(mine?.masked ? [{ user: mine }] : []), { result }],
          mine: null,
        }));
        setAnnouncement(announcementOf(result));
        finishRun();
        onResult();
      },
      onLost: (message) => {
        setError(message);
        restore();
        setLog((log) => ({ ...log, mine: null }));
        finishRun();
      },
    });
    // Only a new run is followed anew: the handlers use nothing but setters, refs and the first callbacks.
  }, [runId]);

  // Asked, not followed: following would count as showing that chat, and keep its deletion list waiting.
  useEffect(() => {
    if (!elsewhere) return;
    let gone = false;
    const timer = setInterval(async () => {
      try {
        const { run } = await status(executive.id);
        if (gone || run?.run_id === elsewhere.run_id) return;
        setElsewhere(run);
        setStopping(false);
        onResult();
      } catch {
        // Asked again at the next tick.
      }
    }, STATUS_POLL_MS);
    return () => {
      gone = true;
      clearInterval(timer);
    };
  }, [executive.id, elsewhere]);

  useEffect(() => {
    const element = scroller.current;
    // A jump, not a smooth scroll: no motion, and no scroll events that look like the user's.
    if (element && atBottom.current) element.scrollTop = element.scrollHeight;
  }, [log, steps, error, elsewhere]);

  async function send(value: string) {
    box.current?.focus();
    if (posting.current || blocked || !value || [...value].length > MAX_CHARS) return;
    posting.current = true;
    typed.current = value;
    masked.current = false;
    atBottom.current = true;
    setSending(true);
    setError(null);
    setAnnouncement("");
    setDraft((current) => (current.trim() === value ? "" : current)); // a choice keeps what was typed
    setLog((log) => ({ ...log, mine: { text: value, hidden: false, masked: false } }));
    try {
      const run = await sendMessage(executive.id, chatId, value);
      if (!alive.current) return;
      onChatId(run.chat_id);
      setRunId(run.run_id);
      setLog((log) => ({
        ...log,
        items: log.items.map((item) =>
          "result" in item && item.result.pending_deletion
            ? { result: { ...CANCELLED, saved_report_id: item.result.saved_report_id, offer: item.result.offer } }
            : item,
        ),
      }));
    } catch (failure) {
      restore();
      setLog((log) => ({ ...log, mine: null }));
      const busy = failure instanceof ApiError && failure.status === 409 && failure.run_id ? failure : null;
      if (!busy) setError(reason(failure));
      else if (busy.chat_id === chatId) {
        setError("A question is still running in this chat. Your message was not sent.");
        setRunId(busy.run_id!);
      } else setElsewhere({ run_id: busy.run_id!, chat_id: busy.chat_id! });
    } finally {
      posting.current = false;
      setSending(false);
    }
  }

  /** Returns why the answer did not get through, or null. */
  async function decide(index: number, requestId: number, answer: string) {
    box.current?.focus(); // the buttons are disabled now and would lose the focus
    atBottom.current = true;
    setAnswering(true);
    setAnnouncement("");
    try {
      const result = await answerDeletion(executive.id, requestId, answer);
      setLog((log) => ({
        ...log,
        items: log.items.map((item, i) => {
          if (i !== index || !("result" in item)) return item;
          // The question can also have saved a report or a note (`offer`). The API's answer does not repeat that.
          const { saved_report_id: saved, pending_deletion: list } = item.result;
          const deleted =
            answer !== "no" && result.status === "ok" && list?.reports.some((report) => report.report_id === saved);
          return {
            result: { ...result, saved_report_id: deleted ? null : saved, offer: item.result.offer },
            tries: result.pending_deletion ? (item.tries ?? 0) + 1 : 0,
          };
        }),
      }));
      setAnnouncement(announcementOf(result));
      return null;
    } catch (failure) {
      return reason(failure);
    } finally {
      setAnswering(false);
      onResult(); // also after a failure: the answer may have arrived and only the reply got lost
    }
  }

  async function stopRun(id: string) {
    box.current?.focus(); // the button is disabled now and would lose the focus
    setStopping(true);
    try {
      await stop(executive.id, id);
    } catch (failure) {
      setError(reason(failure));
      setStopping(false);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <h2 className="sr-only">Conversation</h2>
      {/* relative: the hidden (absolute) labels in the messages would otherwise make the whole page scroll. */}
      <div
        ref={scroller}
        tabIndex={0}
        role="region"
        aria-label="Messages"
        className="relative min-h-0 flex-1 overflow-y-auto outline-none focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:ring-inset"
        onScroll={({ currentTarget: element }) => {
          atBottom.current = element.scrollHeight - element.scrollTop - element.clientHeight < 80;
        }}
      >
        <div className="mx-auto max-w-3xl space-y-6 px-4 py-6">
          {items.length === 0 && !mine && (
            <div className="space-y-3">
              <p className="text-muted-foreground">Ask about your sales in plain language, for example:</p>
              <div className="flex flex-col items-start gap-2">
                {examples(executive).map((example) => (
                  <Button
                    key={example}
                    variant="outline"
                    className="h-auto max-w-full py-2 text-left whitespace-normal"
                    disabled={blocked}
                    onClick={() => send(example)}
                  >
                    {example}
                  </Button>
                ))}
              </div>
            </div>
          )}

          {items.map((item, index) =>
            "message" in item ? (
              <StoredMessage key={index} executive={executive.id} message={item.message} />
            ) : "user" in item ? (
              <UserMessage key={index} {...item.user} />
            ) : item.result.pending_deletion ? (
              <div key={`${index}/${item.tries ?? 0}`} className="space-y-3">
                <DeletionCard
                  pending={item.result.pending_deletion}
                  again={!!item.tries}
                  disabled={blocked || index !== items.length - 1}
                  onAnswer={(answer) => decide(index, item.result.pending_deletion!.request_id, answer)}
                />
                <Saved result={item.result} />
              </div>
            ) : (
              <ResultMessage
                key={index}
                executive={executive.id}
                result={item.result}
                disabled={blocked || index !== items.length - 1}
                onChoose={send}
              />
            ),
          )}

          {mine && (
            <div className={mine.masked ? undefined : "opacity-60"}>
              <UserMessage text={mine.text} hidden={mine.hidden} />
              {!mine.masked && <p className="mt-1 text-right text-xs text-muted-foreground">Sending...</p>}
            </div>
          )}

          {/* Always there: a live region added together with its text is often not announced. */}
          <div aria-live="polite">
            {runId && (
              <ol aria-label="Progress" className="space-y-1 text-sm text-muted-foreground">
                {(steps.length ? steps : ["Working on it"]).map((step, index, all) => (
                  <li
                    key={index}
                    aria-current={index === all.length - 1 ? "step" : undefined}
                    className="flex items-center gap-2 aria-[current]:font-medium aria-[current]:text-foreground"
                  >
                    <span
                      aria-hidden
                      className={`size-1.5 shrink-0 rounded-full bg-current ${index === all.length - 1 ? "motion-safe:animate-pulse" : ""}`}
                    />
                    {step}
                  </li>
                ))}
              </ol>
            )}
          </div>
        </div>
      </div>

      <p aria-live="polite" className="sr-only">
        {announcement}
      </p>

      <div className="border-t">
        <div className="mx-auto max-w-3xl space-y-2 px-4 py-3">
          {error && (
            <p role="alert" className="text-sm font-medium text-destructive">
              {error}
            </p>
          )}
          {elsewhere && (
            <div role="status" className="flex flex-wrap items-center gap-2 text-sm">
              <p>
                A question is still running in {busyTitle ? `the chat "${busyTitle}"` : "another chat"}. You can ask
                when it is done.
              </p>
              <Button variant="outline" size="sm" onClick={() => onOpenChat(elsewhere.chat_id)}>
                Open that chat
              </Button>
              <Button variant="outline" size="sm" disabled={stopping} onClick={() => stopRun(elsewhere.run_id)}>
                Stop that question
              </Button>
            </div>
          )}
          <form
            className="flex items-end gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              send(text);
            }}
          >
            <Textarea
              ref={box}
              id="question"
              autoFocus
              rows={1}
              aria-label="Your question"
              aria-describedby="message-help"
              aria-invalid={tooLong}
              placeholder="Ask a question"
              className="max-h-40 min-h-10 resize-none"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                // 229: Safari reports the Enter that ends an input method composition this way.
                if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229)
                  return;
                event.preventDefault();
                send(text);
              }}
            />
            <Button type="submit" className="h-10 px-4" disabled={blocked || !text || tooLong}>
              Send
            </Button>
            {runId && (
              <Button variant="outline" className="h-10 px-4" disabled={stopping} onClick={() => stopRun(runId)}>
                Stop
              </Button>
            )}
          </form>
          <p id="message-help" className="flex justify-between gap-2 text-xs text-muted-foreground">
            <span>Enter sends, Shift+Enter makes a new line.</span>
            {length >= COUNTER_FROM && (
              <span className={tooLong ? "font-semibold text-destructive" : undefined}>
                {length} / {MAX_CHARS} characters{tooLong && ", too long"}
              </span>
            )}
          </p>
        </div>
      </div>
    </div>
  );
}
