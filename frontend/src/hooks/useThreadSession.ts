import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createNewThread, loadThreadStore, saveThreadStore } from "../lib/storage";
import type { ThreadSession, ThreadStore } from "../lib/types";

const PERSIST_DEBOUNCE_MS = 250;

export function useThreadSession() {
  const [store, setStore] = useState<ThreadStore>(loadThreadStore);
  const storeRef = useRef(store);
  storeRef.current = store;

  useEffect(() => {
    const timer = window.setTimeout(() => {
      saveThreadStore(storeRef.current);
    }, PERSIST_DEBOUNCE_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [store]);

  useEffect(() => {
    const flushStore = () => {
      saveThreadStore(storeRef.current);
    };
    window.addEventListener("beforeunload", flushStore);
    return () => {
      window.removeEventListener("beforeunload", flushStore);
      flushStore();
    };
  }, []);

  const activeThread = useMemo<ThreadSession>(() => {
    return (
      store.threads.find((thread) => thread.threadId === store.activeThreadId) ?? store.threads[0]
    );
  }, [store]);

  const commitStore = useCallback((updater: (prev: ThreadStore) => ThreadStore) => {
    setStore(updater);
  }, []);

  const selectThread = useCallback(
    (threadId: string) => {
      commitStore((prev) => {
        if (!prev.threads.some((t) => t.threadId === threadId)) {
          return prev;
        }
        return { ...prev, activeThreadId: threadId };
      });
    },
    [commitStore],
  );

  const startNewThread = useCallback(() => {
    const fresh = createNewThread();
    commitStore((prev) => ({
      activeThreadId: fresh.threadId,
      threads: [fresh, ...prev.threads],
    }));
    return fresh;
  }, [commitStore]);

  const updateThread = useCallback(
    (threadId: string, updater: (prev: ThreadSession) => ThreadSession) => {
      commitStore((prev) => ({
        ...prev,
        threads: prev.threads.map((thread) =>
          thread.threadId === threadId ? updater(thread) : thread,
        ),
      }));
    },
    [commitStore],
  );

  return {
    threads: store.threads,
    activeThread,
    selectThread,
    startNewThread,
    updateThread,
  };
}
