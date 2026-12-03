import { fetchEventSource } from "@microsoft/fetch-event-source";
import { parseAgentStreamEvent, type AgentStreamEvent } from "./types";

export class FatalSseError extends Error {
  readonly status?: number;

  constructor(message: string, status?: number) {
    super(message);
    this.name = "FatalSseError";
    this.status = status;
  }
}

async function extractErrorDetail(response: Response): Promise<string> {
  try {
    const text = await response.text();
    if (!text) {
      return `Stream request failed with HTTP ${response.status}`;
    }
    const parsed: unknown = JSON.parse(text);
    if (
      typeof parsed === "object" &&
      parsed !== null &&
      "detail" in parsed &&
      typeof (parsed as { detail: unknown }).detail === "string"
    ) {
      return (parsed as { detail: string }).detail;
    }
    return text;
  } catch {
    return `Stream request failed with HTTP ${response.status}`;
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
        const detail = await extractErrorDetail(response);
        throw new FatalSseError(detail, response.status);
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
