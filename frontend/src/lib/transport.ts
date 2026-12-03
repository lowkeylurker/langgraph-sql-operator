import { fetchLiveSchemaCatalog, fetchThreadSnapshot } from "./api";
import { createMockAgentTransport } from "./mockAgentTransport";
import { postSseStream } from "./sseClient";
import type {
  AgentStreamEvent,
  HitlDecision,
  SchemaTable,
  ThreadSnapshot,
  TransportMode,
} from "./types";

export interface AgentTransport {
  readonly mode: TransportMode;
  streamTurn(params: {
    threadId: string;
    prompt: string;
    signal: AbortSignal;
    onEvent: (event: AgentStreamEvent) => void;
  }): Promise<void>;
  resumeInterrupt(params: {
    threadId: string;
    interruptId: string;
    decision: HitlDecision;
    signal: AbortSignal;
    onEvent: (event: AgentStreamEvent) => void;
  }): Promise<void>;
  getSchemaCatalog(signal?: AbortSignal): Promise<SchemaTable[]>;
  getThreadSnapshot?(threadId: string, signal?: AbortSignal): Promise<ThreadSnapshot | null>;
}

function createLiveAgentTransport(): AgentTransport {
  return {
    mode: "live",
    async streamTurn({ threadId, prompt, signal, onEvent }) {
      await postSseStream({
        url: "/api/chat/stream",
        body: { thread_id: threadId, message: prompt },
        signal,
        onEvent,
      });
    },
    async resumeInterrupt({ threadId, interruptId, decision, signal, onEvent }) {
      await postSseStream({
        url: "/api/chat/resume",
        body: {
          thread_id: threadId,
          interrupt_id: interruptId,
          ...decision,
        },
        signal,
        onEvent,
      });
    },
    async getSchemaCatalog(signal) {
      return fetchLiveSchemaCatalog(signal);
    },
    async getThreadSnapshot(threadId, signal) {
      return fetchThreadSnapshot(threadId, signal);
    },
  };
}

export function createAgentTransport(mode: TransportMode): AgentTransport {
  return mode === "live" ? createLiveAgentTransport() : createMockAgentTransport();
}
