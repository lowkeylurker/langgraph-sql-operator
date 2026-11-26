import { beforeEach, describe, expect, it } from "vitest";
import { createNewThread, loadThreadStore, saveThreadStore } from "./storage";

describe("thread storage", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("creates default thread when storage is empty", () => {
    const store = loadThreadStore();
    expect(store.threads).toHaveLength(1);
    expect(store.activeThreadId).toBe(store.threads[0].threadId);
  });

  it("persists and restores threads and activeThreadId across loads", () => {
    const initial = loadThreadStore();
    const second = createNewThread("Revenue analysis");
    const updated = {
      activeThreadId: second.threadId,
      threads: [second, ...initial.threads],
    };
    saveThreadStore(updated);

    const reloaded = loadThreadStore();
    expect(reloaded.activeThreadId).toBe(second.threadId);
    expect(reloaded.threads.map((t) => t.title)).toContain("Revenue analysis");
  });
});
