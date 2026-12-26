// The browser side of the web chat. The source of truth for these shapes is
// specs/005-agent-api-web-chat/contracts/api.md (Python models: assistant/models.py, storage/store.py).

export type TurnStatus = "ok" | "partial" | "failed" | "refused" | "stopped" | "awaiting_confirmation";

export type Reply = {
  kind: "answer" | "report" | "question" | "declined";
  text: string;
  title: string | null;
  choices: string[];
  missing: string | null;
  version_of: number | null;
};

export type ReportInfo = { report_id: number; title: string; created_at: string; incomplete: boolean };
export type Report = ReportInfo & { text: string; chat_id: number; version_of: number | null };
export type ChatInfo = { chat_id: number; title: string; created_at: string; updated_at: string };
export type Rating = "good" | "bad";
export type Message = {
  role: "user" | "assistant";
  text: string;
  status: string;
  created_at: string;
  answer_id: string | null; // set only if the answer can be rated
  rating: Rating | null;
};
export type OpenedChat = ChatInfo & { messages: Message[] };

export type PendingDeletion = { request_id: number; reports: ReportInfo[]; needs_number: boolean };

export type TurnResult = {
  status: TurnStatus;
  reply: Reply | null;
  pending_deletion: PendingDeletion | null;
  message: string | null;
  code: string | null;
  saved_report_id: number | null;
  answer_id: string | null; // set only if the answer can be rated
  offer: string | null; // to show below every kind of reply, also what was saved to the memory; a stored message has it in its text
};

export type Tone = { text: string; updated_at: string; version: number | null };
export type ToneView = { personal: Tone | null; company: Tone | null; can_change_company: boolean };
export type ToneVersion = {
  version: number;
  text: string | null; // null: the built-in tone
  user_id: string;
  restored_from: number | null;
  created_at: string;
  live: boolean;
};
export type TonePreview = { current: string; new: string };

export type Executive = { id: string; name: string; all_brands: boolean; brands: string[] };
export type RunRef = { run_id: string; chat_id: number };
export type Status = { checked: boolean; problems: string[]; warnings: string[]; run: RunRef | null };

export type RunMessage = { text: string; hidden: boolean };
export type RunProgress = { text: string };
export type RunResult = { chat_id: number; result: TurnResult };

const UNREACHABLE = "The assistant cannot be reached. Check that it is running, then try again.";
const WENT_WRONG = "Something went wrong. Please try again.";
const LOST = "The question was lost. You can ask it again.";
// The run does not need the page: it goes on, and its answer is stored.
const DISCONNECTED = "The connection was lost. Your question may still be running: reload the page before you ask again.";
const LOST_AFTER_MS = 10_000;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number, // 0: no answer at all
    readonly run_id?: string,
    readonly chat_id?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export const reason = (error: unknown) => (error instanceof ApiError ? error.message : WENT_WRONG);

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response | undefined;
  let data: any;
  try {
    response = await fetch(url, init);
    data = await response.json();
  } catch {
    throw new ApiError(UNREACHABLE, response?.status ?? 0);
  }
  if (!response.ok) {
    throw new ApiError(data?.message || WENT_WRONG, response.status, data?.run_id, data?.chat_id);
  }
  return data as T;
}

const agentUrl = (executive: string, path: string) => `/api/agent/${encodeURIComponent(executive)}/${path}`;

// Never retried: a repeated POST could ask or delete twice.
export function request<T>(executive: string, path: string, body?: object, signal?: AbortSignal): Promise<T> {
  return fetchJson<T>(
    agentUrl(executive, path),
    body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal },
  );
}

export const loadExecutives = () => fetchJson<Executive[]>("/api/executives");

export const status = (executive: string) => request<Status>(executive, "status");
export const chats = (executive: string) => request<ChatInfo[]>(executive, "chats");
// `{}` makes it a POST: the server accepts changes only as JSON.
export const newChat = (executive: string) => request<{ chat_id: number }>(executive, "chats", {});
export const openChat = (executive: string, chatId: number) =>
  request<OpenedChat>(executive, `chats/${chatId}/open`, {});
export const send = (executive: string, chatId: number, text: string) =>
  request<RunRef>(executive, `chats/${chatId}/messages`, { text });
export const stop = (executive: string, runId: string) =>
  request<{ stopped: boolean }>(executive, `runs/${encodeURIComponent(runId)}/stop`, {});
export const answerDeletion = (executive: string, requestId: number, answer: string) =>
  request<TurnResult>(executive, `deletions/${requestId}`, { answer });
/** `null` removes the rating. */
export const rate = (executive: string, answerId: string, rating: Rating | null, comment?: string) =>
  request<{ rating: Rating | null }>(executive, `answers/${encodeURIComponent(answerId)}/rating`, { rating, comment });
export const reports = (executive: string) => request<ReportInfo[]>(executive, "reports");
export const report = (executive: string, reportId: number) => request<Report>(executive, `reports/${reportId}`);
export const tones = (executive: string) => request<ToneView>(executive, "tone");
/** `null` removes it. */
export const setPersonalTone = (executive: string, text: string | null) =>
  request<ToneView>(executive, "tone/personal", { text });
/** `null` goes back to the built-in tone. */
export const setCompanyTone = (executive: string, text: string | null) =>
  request<ToneView>(executive, "tone/company", { text });
export const toneVersions = (executive: string) => request<ToneVersion[]>(executive, "tone/company/versions");
export const restoreTone = (executive: string, version: number) =>
  request<ToneView>(executive, "tone/company/restore", { version });
/** Saves nothing. Aborting it stops the model calls. */
export const previewTone = (executive: string, text: string, signal: AbortSignal) =>
  request<TonePreview>(executive, "tone/preview", { text }, signal);

export type RunHandlers = {
  onStart: () => void; // on every connection: the stream repeats from the first event, so clear the steps
  onMessage: (data: RunMessage) => void;
  onProgress: (data: RunProgress) => void;
  onResult: (data: RunResult) => void;
  onLost: (message: string) => void;
};

/** Returns a function that stops following. The run itself goes on. */
export function followRun(executive: string, runId: string, handlers: RunHandlers): () => void {
  const source = new EventSource(agentUrl(executive, `runs/${encodeURIComponent(runId)}/events`));
  let closed = false;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const close = () => {
    closed = true;
    clearTimeout(timer);
    source.close();
  };
  const lose = (message: string) => {
    if (closed) return;
    close();
    handlers.onLost(message);
  };
  const waitForConnection = () => {
    timer ??= setTimeout(() => lose(DISCONNECTED), LOST_AFTER_MS);
  };
  const on = <T>(event: string, handle: (data: T) => void) =>
    source.addEventListener(event, (e) => {
      if (!closed) handle(JSON.parse((e as MessageEvent<string>).data));
    });

  waitForConnection();
  source.onopen = () => {
    clearTimeout(timer);
    timer = undefined;
    if (!closed) handlers.onStart();
  };
  // CLOSED means an HTTP error, after which EventSource gives up. Otherwise it reconnects by itself.
  source.onerror = () => (source.readyState === EventSource.CLOSED ? lose(LOST) : waitForConnection());
  on("message", handlers.onMessage);
  on("progress", handlers.onProgress);
  on<RunResult>("result", (data) => {
    close(); // first, or EventSource reconnects when the server ends the stream
    handlers.onResult(data);
  });
  return close;
}

// Only who and which chat are kept in the tab, never a token or a text.
export type Saved = { executive: string; chatId: number | null };

const KEY = "retail-chat";

// Undefined during server rendering, and storage can also be blocked, which throws.
function withStorage<T>(use: (storage: Storage) => T): T | undefined {
  try {
    return typeof window === "undefined" ? undefined : use(window.sessionStorage);
  } catch {
    return undefined;
  }
}

export function readSaved(): Saved | null {
  return (
    withStorage((storage) => {
      const value = JSON.parse(storage.getItem(KEY) ?? "null");
      if (typeof value?.executive !== "string" || !value.executive) return null;
      const chatId = Number.isInteger(value.chatId) ? (value.chatId as number) : null;
      return { executive: value.executive as string, chatId };
    }) ?? null
  );
}

export function writeSaved(executive: string, chatId: number | null): void {
  withStorage((storage) => storage.setItem(KEY, JSON.stringify({ executive, chatId })));
}

export function clearSaved(): void {
  withStorage((storage) => storage.removeItem(KEY));
}
