export interface HealthStatus {
  status: "ok";
  service: string;
  environment: string;
  llm_model: string;
  llm_configured: boolean;
  langsmith_enabled: boolean;
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthStatus> {
  const response = await fetch("/api/health", { signal });
  if (!response.ok) {
    throw new Error(`Health check failed with HTTP ${response.status}`);
  }
  return (await response.json()) as HealthStatus;
}
