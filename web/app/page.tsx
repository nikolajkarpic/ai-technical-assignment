"use client";

import { useEffect, useRef, useState } from "react";
import { Chat } from "@/components/chat";
import { brandsOf, Picker } from "@/components/picker";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  clearSaved,
  loadExecutives,
  newChat,
  openChat,
  readSaved,
  status,
  writeSaved,
  type Executive,
  type Message,
  type RunRef,
  type Status,
} from "@/lib/client";

const SETUP_POLL_MS = 2000;

type OpenChat = { key: number; chatId: number; messages: Message[]; run: RunRef | null };

const reason = (error: unknown) =>
  error instanceof ApiError ? error.message : "Something went wrong. Please try again.";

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

  const notices = setup ? [...setup.problems, ...setup.warnings] : [];
  return (
    <div className="flex h-dvh flex-col">
      {/* T014: the executive menu replaces the name here. */}
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b px-4 py-3">
        <h1 className="mr-auto text-lg font-semibold">Retail data assistant</h1>
        <p className="text-sm">
          <span className="font-medium">{executive.name}</span>
          <span className="text-muted-foreground"> ({brandsOf(executive)})</span>
        </p>
        <Button variant="outline" onClick={() => open(executive, null)}>
          New chat
        </Button>
      </header>
      {notices.length > 0 && (
        <div role="status" className="border-b bg-muted px-4 py-2 text-sm">
          {notices.map((notice) => (
            <p key={notice}>{notice}</p>
          ))}
        </div>
      )}
      <div className="flex min-h-0 flex-1">
        {/* T018: the sidebar goes here. */}
        <main className="flex min-w-0 flex-1 flex-col">
          {chat ? (
            <Chat
              key={chat.key}
              executive={executive}
              chatId={chat.chatId}
              initialMessages={chat.messages}
              initialRun={chat.run}
              onChatId={(chatId) => {
                writeSaved(executive.id, chatId);
                setChat((current) => current && { ...current, chatId });
              }}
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
        {/* T018: the report panel goes here. */}
      </div>
    </div>
  );
}
