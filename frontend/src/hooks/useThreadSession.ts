import { useCallback, useMemo, useState } from "react";
import { createNewThread, loadThreadStore, saveThreadStore } from "../lib/storage";
import type { ThreadSession, ThreadStore } from "../lib/types";

export function useThreadSession() {
  const [store, setStore] = useState<ThreadStore>(loadThreadStore);

  const activeThread = useMemo<ThreadSession>(() => {
    return (
      store.threads.find((thread) => thread.threadId === store.activeThreadId) ?? store.threads[0]
    );
  }, [store]);

  const commitStore = useCallback((updater: (prev: ThreadStore) => ThreadStore) => {
    setStore((prev) => {
      const next = updater(prev);
      saveThreadStore(next);
      return next;
    });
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
