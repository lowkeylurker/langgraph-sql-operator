import { fetchEventSource } from "@microsoft/fetch-event-source";
import { parseAgentStreamEvent, type AgentStreamEvent } from "./types";

export class FatalSseError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "FatalSseError";
  }
}

export async function postSseStream(params: {
  url: string;
  body: unknown;
  signal: AbortSignal;
  onEvent: (event: AgentStreamEvent) => void;
}): Promise<void> {
  await fetchEventSource(params.url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(params.body),
    signal: params.signal,
    openWhenHidden: true,
    async onopen(response) {
      if (!response.ok) {
        throw new FatalSseError(`Stream request failed with HTTP ${response.status}`);
      }
    },
    onmessage(message) {
      if (!message.data) {
        return;
      }
      const parsedJson: unknown = JSON.parse(message.data);
      const event = parseAgentStreamEvent(parsedJson);
      params.onEvent(event);
    },
    onerror(error) {
      if (error instanceof FatalSseError) {
        throw error;
      }
      const msg = error instanceof Error ? error.message : "SSE connection failed";
      throw new FatalSseError(msg);
    },
  });
}
