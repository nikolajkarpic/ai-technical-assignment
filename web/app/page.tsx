"use client";

import { useEffect, useRef, useState } from "react";
import { Chat } from "@/components/chat";
import { Picker } from "@/components/picker";
import { ReportPanel } from "@/components/report-panel";
import { Sidebar, useLists } from "@/components/sidebar";
import { TonePanel } from "@/components/tone-panel";
import { TopBar } from "@/components/top-bar";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  clearSaved,
  loadExecutives,
  newChat,
  openChat,
  readSaved,
  reason,
  status,
  writeSaved,
  type Executive,
  type Message,
  type RunRef,
  type Status,
} from "@/lib/client";

const SETUP_POLL_MS = 2000;

type OpenChat = { key: number; chatId: number; messages: Message[]; run: RunRef | null };

async function findChat(executive: string, chatId: number) {
  try {
    return await openChat(executive, chatId);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

async function loadChat(executive: string, chatId: number | null): Promise<Omit<OpenChat, "key">> {
  // Asked before and after opening: messages are stored when a run ends. A run that ended in between may be
  // missing from the chat, and one that still runs is certainly not in it, so nothing shows twice.
  const before = (await status(executive)).run;
  let chat = chatId === null ? null : await findChat(executive, chatId);
  const run = (await status(executive)).run;
  if (chat && before && !run) chat = await findChat(executive, chat.chat_id);
  if (chat) return { chatId: chat.chat_id, messages: chat.messages, run };
  return { chatId: (await newChat(executive)).chat_id, messages: [], run };
}

export default function Page() {
  const [executives, setExecutives] = useState<Executive[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [executive, setExecutive] = useState<Executive | null>(null);
  const [chat, setChat] = useState<OpenChat | null>(null);
  const [openError, setOpenError] = useState<string | null>(null);
  const [setup, setSetup] = useState<Status | null>(null);
  const latest = useRef(0); // only the answer of the last thing opened counts
  const started = useRef(false);
  const [version, setVersion] = useState(0); // of the lists
  const [reportId, setReportId] = useState<number | null>(null);
  const [toneOpen, setToneOpen] = useState(false); // never together with a report
  const [sidebarOpen, setSidebarOpen] = useState(false); // small screens only
  const lists = useLists(executive?.id, version);
  const toggle = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const toneButton = useRef<HTMLButtonElement>(null);
  const returnTo = useRef<number | null>(null); // the report whose entry gets the focus back
  const reload = () => setVersion((version) => version + 1);

  async function open(next: Executive, chatId: number | null) {
    const mine = ++latest.current;
    setExecutive(next);
    setChat(null);
    setOpenError(null);
    writeSaved(next.id, chatId);
    try {
      const loaded = await loadChat(next.id, chatId);
      if (mine !== latest.current) return;
      writeSaved(next.id, loaded.chatId);
      setChat({ ...loaded, key: mine });
    } catch (error) {
      if (mine === latest.current) setOpenError(reason(error));
    }
  }

  async function start() {
    setListError(null);
    try {
      const list = await loadExecutives();
      setExecutives(list);
      const saved = readSaved();
      const known = list.find((entry) => entry.id === saved?.executive);
      if (known) await open(known, saved!.chatId);
      else clearSaved();
    } catch (error) {
      setListError(reason(error));
    }
  }

  useEffect(() => {
    // Once, also in strict mode: opening a chat can create one.
    if (started.current) return;
    started.current = true;
    start();
  }, []);

  function closeReport(moveFocus = true) {
    returnTo.current = moveFocus ? reportId : null;
    setReportId(null);
  }

  useEffect(() => {
    const id = returnTo.current;
    if (reportId !== null || id === null) return;
    returnTo.current = null;
    const entry = document.getElementById(`report-${id}`);
    entry?.focus();
    // Deleted, or hidden on a small screen.
    if (!entry || document.activeElement !== entry) document.getElementById("question")?.focus();
  }, [reportId]);

  function closeTone(moveFocus = true) {
    setToneOpen(false);
    if (moveFocus) toneButton.current?.focus();
  }

  // Deleted reports close.
  const gone = reportId !== null && lists.reports.items?.every((report) => report.report_id !== reportId);
  useEffect(() => {
    if (gone) closeReport(!!panel.current?.contains(document.activeElement));
  }, [gone]);

  useEffect(() => {
    if (!sidebarOpen) return;
    document.getElementById("sidebar")?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      setSidebarOpen(false);
      toggle.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [sidebarOpen]);

  useEffect(() => {
    setSetup(null);
    if (!executive) return;
    let gone = false;
    let timer: ReturnType<typeof setTimeout>;
    const ask = async () => {
      try {
        const answer = await status(executive.id);
        if (gone) return;
        setSetup(answer);
        if (answer.checked) return;
      } catch {
        if (gone) return;
      }
      timer = setTimeout(ask, SETUP_POLL_MS);
    };
    ask();
    return () => {
      gone = true;
      clearTimeout(timer);
    };
  }, [executive]);

  if (!executive) {
    return <Picker executives={executives} error={listError} onRetry={start} onPick={(picked) => open(picked, null)} />;
  }

  function showChat() {
    setSidebarOpen(false);
    // Where a panel covers the chat, it has to make way.
    if (!window.matchMedia("(max-width: 1023px)").matches) return;
    closeReport(false);
    closeTone(false);
  }

  function goToChat(next: Executive, chatId: number | null) {
    showChat();
    open(next, chatId);
  }

  const notices = setup ? [...setup.problems, ...setup.warnings] : [];
  return (
    <div className="flex h-dvh flex-col">
      <TopBar
        executives={executives!}
        executive={executive}
        onSwitch={(next) => {
          closeReport(false);
          closeTone(false);
          goToChat(next, null);
        }}
        onNewChat={() => goToChat(executive, null)}
        sidebarOpen={sidebarOpen}
        onToggleSidebar={() => setSidebarOpen((open) => !open)}
        toggleRef={toggle}
        toneOpen={toneOpen}
        onToggleTone={() => {
          if (toneOpen) return closeTone();
          setSidebarOpen(false);
          closeReport(false);
          setToneOpen(true);
        }}
        toneRef={toneButton}
      />
      {notices.length > 0 && (
        <div role="status" className="border-b bg-muted px-4 py-2 text-sm">
          {notices.map((notice) => (
            <p key={notice}>{notice}</p>
          ))}
        </div>
      )}
      <div className="relative flex min-h-0 flex-1">
        <Sidebar
          {...lists}
          chatId={chat?.chatId ?? null}
          reportId={reportId}
          className={sidebarOpen ? "flex max-md:absolute max-md:inset-0 max-md:z-20" : "hidden"}
          onNewChat={() => goToChat(executive, null)}
          onOpenChat={(chatId) => {
            // Opening it again would cancel a deletion list that waits there.
            if (chatId !== chat?.chatId) return goToChat(executive, chatId);
            showChat();
            if (sidebarOpen) toggle.current?.focus();
          }}
          onOpenReport={(id) => {
            setSidebarOpen(false);
            setToneOpen(false);
            setReportId(id);
          }}
          onRetry={reload}
        />
        {/* Covered parts are invisible, not removed: the chat keeps its state and its place. */}
        <main
          className={`flex min-w-0 flex-1 flex-col ${sidebarOpen ? "max-md:invisible" : ""} ${reportId !== null || toneOpen ? "max-lg:invisible" : ""}`}
        >
          {chat ? (
            <Chat
              key={chat.key}
              executive={executive}
              chatId={chat.chatId}
              initialMessages={chat.messages}
              initialRun={chat.run}
              chats={lists.chats.items}
              onChatId={(chatId) => {
                writeSaved(executive.id, chatId);
                setChat((current) => current && { ...current, chatId });
              }}
              onResult={reload}
              onOpenChat={(chatId) => open(executive, chatId)}
            />
          ) : openError ? (
            <div role="alert" className="space-y-3 p-6">
              <p>{openError}</p>
              <Button onClick={() => open(executive, readSaved()?.chatId ?? null)}>Try again</Button>
            </div>
          ) : (
            <p role="status" className="p-6 text-muted-foreground">
              Opening your chat...
            </p>
          )}
        </main>
        {(reportId !== null || toneOpen) && (
          <div
            ref={panel}
            className={`min-h-0 max-lg:absolute max-lg:inset-0 max-lg:z-10 lg:w-md lg:shrink-0 lg:border-l xl:w-lg ${sidebarOpen ? "max-md:invisible" : ""}`}
          >
            {reportId !== null ? (
              <ReportPanel executive={executive.id} reportId={reportId} onClose={() => closeReport()} />
            ) : (
              <TonePanel executive={executive.id} onClose={() => closeTone()} />
            )}
          </div>
        )}
      </div>
    </div>
  );
}
