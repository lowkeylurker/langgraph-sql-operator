import { describe, expect, it, vi } from "vitest";
import { FatalSseError, postSseStream } from "./sseClient";

vi.mock("@microsoft/fetch-event-source", () => ({
  fetchEventSource: vi.fn(),
}));

import { fetchEventSource } from "@microsoft/fetch-event-source";

describe("postSseStream", () => {
  it("invokes fetchEventSource with openWhenHidden=true and dispatches parsed events", async () => {
    const mockedFetchEventSource = vi.mocked(fetchEventSource);
    mockedFetchEventSource.mockImplementation(async (_url, options) => {
      await options.onopen?.(new Response(null, { status: 200 }));
      options.onmessage?.({
        id: "1",
        event: "message",
        data: JSON.stringify({ type: "answer_delta", delta: "Hello" }),
      });
      options.onclose?.();
    });

    const received: string[] = [];
    const controller = new AbortController();

    await postSseStream({
      url: "/api/chat/stream",
      body: { thread_id: "thr_1", message: "hi" },
      signal: controller.signal,
      onEvent: (evt) => {
        if (evt.type === "answer_delta") received.push(evt.delta);
      },
    });

    expect(mockedFetchEventSource).toHaveBeenCalledWith(
      "/api/chat/stream",
      expect.objectContaining({
        method: "POST",
        openWhenHidden: true,
        signal: controller.signal,
      }),
    );
    expect(received).toEqual(["Hello"]);
  });

  it("throws FatalSseError when onopen receives non-OK HTTP status", async () => {
    const mockedFetchEventSource = vi.mocked(fetchEventSource);
    mockedFetchEventSource.mockImplementation(async (_url, options) => {
      await options.onopen?.(new Response(null, { status: 404 }));
    });

    await expect(
      postSseStream({
        url: "/api/chat/stream",
        body: {},
        signal: new AbortController().signal,
        onEvent: () => undefined,
      }),
    ).rejects.toBeInstanceOf(FatalSseError);
  });
});
