import type { ThreadSession, ThreadStore } from "./types";

const THREAD_STORE_KEY = "qg-threads-v1";

function generateThreadId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `thr_${crypto.randomUUID().slice(0, 8)}`;
  }
  return `thr_${Math.random().toString(36).slice(2, 10)}`;
}

export function createNewThread(title = "New SQL Session"): ThreadSession {
  const now = Date.now();
  return {
    threadId: generateThreadId(),
    title,
    createdAt: now,
    updatedAt: now,
    messages: [],
    activeSql: null,
    activeResult: null,
    traceSteps: [],
    pendingInterrupt: null,
  };
}

export function loadThreadStore(): ThreadStore {
  try {
    const raw = localStorage.getItem(THREAD_STORE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<ThreadStore>;
      if (
        Array.isArray(parsed.threads) &&
        parsed.threads.length > 0 &&
        typeof parsed.activeThreadId === "string"
      ) {
        const hasActive = parsed.threads.some((t) => t.threadId === parsed.activeThreadId);
        return {
          activeThreadId: hasActive ? parsed.activeThreadId : parsed.threads[0].threadId,
          threads: parsed.threads,
        };
      }
    }
  } catch {
    // Corrupted localStorage falls back to a clean default session
  }

  const initialThread = createNewThread();
  const fallbackStore: ThreadStore = {
    activeThreadId: initialThread.threadId,
    threads: [initialThread],
  };
  saveThreadStore(fallbackStore);
  return fallbackStore;
}

export function saveThreadStore(store: ThreadStore): void {
  try {
    localStorage.setItem(THREAD_STORE_KEY, JSON.stringify(store));
  } catch {
    // Ignore storage quota errors in constrained environments
  }
}
