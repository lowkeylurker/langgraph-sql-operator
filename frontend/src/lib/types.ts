export type ThemeMode = "light" | "dark";
export type TransportMode = "demo" | "live";
export type StudioTab = "data" | "chart" | "sql" | "trace" | "schema";

export interface HealthStatus {
  status: "ok";
  service: string;
  environment: string;
  llm_model: string;
  llm_configured: boolean;
  langsmith_enabled: boolean;
}

export type StepStatus = "running" | "done" | "warn" | "error";

export interface ThinkingStep {
  id: string;
  node: string;
  label: string;
  status: StepStatus;
  detail?: string;
  sql?: string;
  errorMessage?: string;
  timestamp: number;
}

export interface SqlStatementMeta {
  sql: string;
  kind: "read" | "write";
  attempt: number;
  maxAttempts: number;
  status: "pending" | "executed" | "error" | "aborted";
}

export type CellValue = string | number | boolean | null;

export interface QueryResultData {
  columns: string[];
  rows: Array<Record<string, CellValue>>;
  rowCount: number;
  executionMs?: number;
}

export interface HitlInterrupt {
  interruptId: string;
  toolName: "execute_write_sql";
  sql: string;
  summary: string;
}

export type HitlDecision =
  | { action: "approve" }
  | { action: "reject"; reason?: string }
  | { action: "edit_approve"; editedSql: string };

export type AgentRunState =
  | { kind: "idle" }
  | { kind: "streaming"; startedAt: number }
  | { kind: "awaiting_approval"; interrupt: HitlInterrupt }
  | { kind: "error"; message: string };

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: number;
  steps?: ThinkingStep[];
  sqlMeta?: SqlStatementMeta;
  result?: QueryResultData;
  interrupt?: HitlInterrupt;
  hitlOutcome?: "approved" | "rejected" | "edited";
  errorMessage?: string;
}

export interface ThreadSession {
  threadId: string;
  title: string;
  createdAt: number;
  updatedAt: number;
  messages: ChatMessage[];
  activeSql: SqlStatementMeta | null;
  activeResult: QueryResultData | null;
  traceSteps: ThinkingStep[];
  pendingInterrupt: HitlInterrupt | null;
}

export interface ThreadStore {
  activeThreadId: string;
  threads: ThreadSession[];
}

export interface ThreadSnapshot {
  threadId: string;
  exists: boolean;
  pendingInterrupt: HitlInterrupt | null;
  activeSql: SqlStatementMeta | null;
  activeResult: QueryResultData | null;
  messageCount: number;
}

export interface SchemaColumn {
  name: string;
  type: string;
  notnull: boolean;
  pk: boolean;
  fkTarget?: string;
  note?: string;
}

export interface SchemaTable {
  tableName: string;
  ddl: string;
  columns: SchemaColumn[];
  sampleRows: Array<Record<string, CellValue>>;
}

export type AgentStreamEvent =
  | { type: "thinking_step"; step: ThinkingStep }
  | { type: "sql_generated"; sqlMeta: SqlStatementMeta }
  | { type: "sql_result"; result: QueryResultData }
  | { type: "hitl_interrupt"; interrupt: HitlInterrupt }
  | { type: "answer_delta"; delta: string }
  | { type: "done"; summary?: string }
  | { type: "error"; message: string };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function parseHealthStatus(raw: unknown): HealthStatus {
  if (
    !isRecord(raw) ||
    raw.status !== "ok" ||
    typeof raw.service !== "string" ||
    typeof raw.environment !== "string" ||
    typeof raw.llm_model !== "string" ||
    typeof raw.llm_configured !== "boolean" ||
    typeof raw.langsmith_enabled !== "boolean"
  ) {
    throw new Error("Invalid health payload received from backend");
  }

  return {
    status: raw.status,
    service: raw.service,
    environment: raw.environment,
    llm_model: raw.llm_model,
    llm_configured: raw.llm_configured,
    langsmith_enabled: raw.langsmith_enabled,
  };
}

export function parseAgentStreamEvent(raw: unknown): AgentStreamEvent {
  if (!isRecord(raw) || typeof raw.type !== "string") {
    throw new Error("Malformed SSE event payload");
  }

  switch (raw.type) {
    case "thinking_step":
      if (
        !isRecord(raw.step) ||
        typeof raw.step.id !== "string" ||
        typeof raw.step.node !== "string" ||
        typeof raw.step.label !== "string" ||
        typeof raw.step.status !== "string"
      ) {
        throw new Error("Malformed thinking_step payload");
      }
      return raw as unknown as AgentStreamEvent;
    case "sql_generated":
      if (!isRecord(raw.sqlMeta) || typeof raw.sqlMeta.sql !== "string") {
        throw new Error("Malformed sql_generated payload");
      }
      return raw as unknown as AgentStreamEvent;
    case "sql_result":
      if (!isRecord(raw.result) || !Array.isArray(raw.result.columns)) {
        throw new Error("Malformed sql_result payload");
      }
      return raw as unknown as AgentStreamEvent;
    case "hitl_interrupt":
      if (
        !isRecord(raw.interrupt) ||
        typeof raw.interrupt.interruptId !== "string" ||
        typeof raw.interrupt.sql !== "string"
      ) {
        throw new Error("Malformed hitl_interrupt payload");
      }
      return raw as unknown as AgentStreamEvent;
    case "answer_delta":
      if (typeof raw.delta !== "string") {
        throw new Error("Malformed answer_delta payload");
      }
      return { type: "answer_delta", delta: raw.delta };
    case "done":
      return {
        type: "done",
        summary: typeof raw.summary === "string" ? raw.summary : undefined,
      };
    case "error":
      return {
        type: "error",
        message: typeof raw.message === "string" ? raw.message : "Unknown agent error",
      };
    default:
      throw new Error(`Unknown SSE event type: ${raw.type}`);
  }
}

function parseOptionalHitlInterrupt(raw: unknown): HitlInterrupt | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  if (
    !isRecord(raw) ||
    typeof raw.interruptId !== "string" ||
    raw.toolName !== "execute_write_sql" ||
    typeof raw.sql !== "string" ||
    typeof raw.summary !== "string"
  ) {
    throw new Error("Invalid thread snapshot: malformed pendingInterrupt");
  }
  return {
    interruptId: raw.interruptId,
    toolName: raw.toolName,
    sql: raw.sql,
    summary: raw.summary,
  };
}

function parseOptionalSqlMeta(raw: unknown): SqlStatementMeta | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  if (
    !isRecord(raw) ||
    typeof raw.sql !== "string" ||
    (raw.kind !== "read" && raw.kind !== "write") ||
    typeof raw.attempt !== "number" ||
    typeof raw.maxAttempts !== "number" ||
    (raw.status !== "pending" &&
      raw.status !== "executed" &&
      raw.status !== "error" &&
      raw.status !== "aborted")
  ) {
    throw new Error("Invalid thread snapshot: malformed activeSql");
  }
  return {
    sql: raw.sql,
    kind: raw.kind,
    attempt: raw.attempt,
    maxAttempts: raw.maxAttempts,
    status: raw.status,
  };
}

function parseOptionalQueryResult(raw: unknown): QueryResultData | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  if (
    !isRecord(raw) ||
    !Array.isArray(raw.columns) ||
    !Array.isArray(raw.rows) ||
    typeof raw.rowCount !== "number"
  ) {
    throw new Error("Invalid thread snapshot: malformed activeResult");
  }
  return {
    columns: raw.columns as string[],
    rows: raw.rows as Array<Record<string, CellValue>>,
    rowCount: raw.rowCount,
    executionMs: typeof raw.executionMs === "number" ? raw.executionMs : undefined,
  };
}

export function parseThreadSnapshot(raw: unknown): ThreadSnapshot {
  if (
    !isRecord(raw) ||
    typeof raw.threadId !== "string" ||
    typeof raw.exists !== "boolean" ||
    typeof raw.messageCount !== "number"
  ) {
    throw new Error("Invalid thread snapshot received from backend");
  }

  return {
    threadId: raw.threadId,
    exists: raw.exists,
    pendingInterrupt: parseOptionalHitlInterrupt(raw.pendingInterrupt),
    activeSql: parseOptionalSqlMeta(raw.activeSql),
    activeResult: parseOptionalQueryResult(raw.activeResult),
    messageCount: raw.messageCount,
  };
}
