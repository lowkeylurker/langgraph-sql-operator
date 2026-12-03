import { SCHEMA_CATALOG } from "./schemaCatalog";
import {
  parseHealthStatus,
  parseThreadSnapshot,
  type HealthStatus,
  type SchemaTable,
  type ThreadSnapshot,
} from "./types";

export type { HealthStatus };

export async function fetchHealth(signal?: AbortSignal): Promise<HealthStatus> {
  const response = await fetch("/api/health", { signal });
  if (!response.ok) {
    throw new Error(`Health check failed with HTTP ${response.status}`);
  }
  const data: unknown = await response.json();
  return parseHealthStatus(data);
}

export async function fetchLiveSchemaCatalog(signal?: AbortSignal): Promise<SchemaTable[]> {
  const response = await fetch("/api/schema", { signal });
  if (!response.ok) {
    throw new Error(`Schema endpoint returned HTTP ${response.status}`);
  }
  const data: unknown = await response.json();
  if (!Array.isArray(data)) {
    throw new Error("Invalid schema catalog response");
  }
  return data as SchemaTable[];
}

export async function fetchThreadSnapshot(
  threadId: string,
  signal?: AbortSignal,
): Promise<ThreadSnapshot> {
  const response = await fetch(`/api/threads/${encodeURIComponent(threadId)}`, { signal });
  if (!response.ok) {
    throw new Error(`Thread snapshot failed with HTTP ${response.status}`);
  }
  const data: unknown = await response.json();
  return parseThreadSnapshot(data);
}

export function getFallbackSchemaCatalog(): SchemaTable[] {
  return SCHEMA_CATALOG;
}
