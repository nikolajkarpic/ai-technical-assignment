"use client";

import { useEffect, useState, type ReactNode } from "react";
import { SquarePen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { chats, reason, reports } from "@/lib/client";

type List<T> = { items: T[] | null; error: string | null }; // items null: not loaded yet

function useList<T>(load: (executive: string) => Promise<T[]>, executive: string | undefined, version: number): List<T> {
  const [state, setState] = useState<List<T> & { owner?: string }>({ items: null, error: null });
  useEffect(() => {
    if (!executive) return;
    let current = true; // a late answer, for this or another executive, is dropped
    setState((state) => ({ ...state, error: null }));
    load(executive).then(
      (items) => current && setState({ owner: executive, items, error: null }),
      (failure: unknown) =>
        current &&
        setState((state) => ({
          owner: executive,
          items: state.owner === executive ? state.items : null,
          error: reason(failure),
        })),
    );
    return () => {
      current = false;
    };
  }, [executive, version]);
  // Never another executive's list, not even for one render.
  return state.owner === executive ? state : { items: null, error: null };
}

/** The executive's chats and reports, loaded again when `version` changes. */
export const useLists = (executive: string | undefined, version: number) => ({
  chats: useList(chats, executive, version),
  reports: useList(reports, executive, version),
});

const day = (date: string) => new Date(date).toLocaleDateString(undefined, { dateStyle: "medium" });

type EntryProps = { id?: string; current: boolean; title: string; details: ReactNode; onClick: () => void };

function Entry({ id, current, title, details, onClick }: EntryProps) {
  return (
    <li>
      <button
        type="button"
        id={id}
        aria-current={current || undefined}
        onClick={onClick}
        className="w-full rounded-md border-l-2 border-transparent px-2 py-1.5 text-left text-sm outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring focus-visible:ring-inset aria-[current]:border-foreground aria-[current]:bg-muted aria-[current]:font-medium"
      >
        <span className="block truncate" title={title}>
          {title}
        </span>
        <span className="block text-xs font-normal text-foreground/70">{details}</span>
      </button>
    </li>
  );
}

type SectionProps<T> = {
  title: string;
  empty: string;
  list: List<T>;
  onRetry: () => void;
  children: (item: T) => ReactNode;
};

function Section<T>({ title, empty, list: { items, error }, onRetry, children }: SectionProps<T>) {
  const note = "px-2 text-sm text-muted-foreground";
  return (
    <section className="space-y-1">
      <h2 className="px-2 text-sm font-semibold">{title}</h2>
      {error ? (
        <div role="alert" className="space-y-2 px-2 text-sm">
          <p>{error}</p>
          <Button variant="outline" size="sm" onClick={onRetry}>
            Try again
          </Button>
        </div>
      ) : (
        !items && <p className={note}>Loading...</p>
      )}
      {items?.length === 0 && <p className={note}>{empty}</p>}
      {items && items.length > 0 && (
        <ul aria-label={title} className="space-y-0.5">
          {items.map(children)}
        </ul>
      )}
    </section>
  );
}

type Props = ReturnType<typeof useLists> & {
  chatId: number | null;
  reportId: number | null;
  className: string;
  onNewChat: () => void;
  onOpenChat: (chatId: number) => void;
  onOpenReport: (reportId: number) => void;
  onRetry: () => void;
};

export function Sidebar({ chats, reports, chatId, reportId, className, ...on }: Props) {
  return (
    <nav
      id="sidebar"
      tabIndex={-1}
      aria-label="Chats and reports"
      className={`min-h-0 flex-col gap-4 overflow-y-auto bg-background p-2 outline-none md:flex md:w-64 md:shrink-0 md:border-r ${className}`}
    >
      <Button variant="outline" className="shrink-0 justify-start" onClick={on.onNewChat}>
        <SquarePen aria-hidden />
        New chat
      </Button>
      <Section title="Chats" empty="No chats yet." list={chats} onRetry={on.onRetry}>
        {(chat) => (
          <Entry
            key={chat.chat_id}
            current={chat.chat_id === chatId}
            title={chat.title}
            details={day(chat.updated_at)}
            onClick={() => on.onOpenChat(chat.chat_id)}
          />
        )}
      </Section>
      <Section title="Reports" empty="No saved reports yet." list={reports} onRetry={on.onRetry}>
        {(report) => (
          <Entry
            key={report.report_id}
            id={`report-${report.report_id}`}
            current={report.report_id === reportId}
            title={report.title}
            details={`${day(report.created_at)}${report.incomplete ? " · Incomplete" : ""}`}
            onClick={() => on.onOpenReport(report.report_id)}
          />
        )}
      </Section>
    </nav>
  );
}
