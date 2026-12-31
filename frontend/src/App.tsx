import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { ChatPane } from "./components/ChatPane";
import { StudioCanvas } from "./components/StudioCanvas";
import { StudioHeader, type HealthCheckState } from "./components/StudioHeader";
import { useAgentStream } from "./hooks/useAgentStream";
import { useSplitPane } from "./hooks/useSplitPane";
import { useThemeMode } from "./hooks/useThemeMode";
import { useThreadSession } from "./hooks/useThreadSession";
import { fetchHealth, getFallbackSchemaCatalog } from "./lib/api";
import { createAgentTransport } from "./lib/transport";
import type { ChatMessage, SchemaTable, StudioTab, TransportMode } from "./lib/types";

const TRANSPORT_STORAGE_KEY = "qg-transport-mode";

function readStoredTransportMode(): TransportMode | null {
  try {
    const raw = localStorage.getItem(TRANSPORT_STORAGE_KEY);
    if (raw === "demo" || raw === "live") {
      return raw;
    }
  } catch {
    // Ignore storage read errors
  }
  return null;
}

export default function App() {
  const { themeMode, toggleTheme } = useThemeMode();
  const { threads, activeThread, selectThread, startNewThread, updateThread } = useThreadSession();
  const { containerRef, leftPct, isDragging, dividerProps } = useSplitPane();

  const initialStoredMode = useMemo(readStoredTransportMode, []);
  const userChoseTransportRef = useRef<boolean>(initialStoredMode !== null);
  const [transportMode, setTransportMode] = useState<TransportMode>(initialStoredMode ?? "demo");
  const [activeTab, setActiveTab] = useState<StudioTab>("data");
  const [health, setHealth] = useState<HealthCheckState>({ kind: "loading" });
  const [schemaTables, setSchemaTables] = useState<SchemaTable[]>(getFallbackSchemaCatalog);

  const transport = useMemo(() => createAgentTransport(transportMode), [transportMode]);

  const handleChangeTransport = useCallback((mode: TransportMode) => {
    userChoseTransportRef.current = true;
    try {
      localStorage.setItem(TRANSPORT_STORAGE_KEY, mode);
    } catch {
      // Ignore storage write errors
    }
    setTransportMode(mode);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetchHealth(controller.signal)
      .then((data) => {
        setHealth({ kind: "connected", data });
        if (data.llm_configured && !userChoseTransportRef.current) {
          setTransportMode("live");
        }
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        const message = error instanceof Error ? error.message : "Unable to reach backend";
        setHealth({ kind: "error", message });
      });

    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (transportMode !== "live") {
      setSchemaTables(getFallbackSchemaCatalog());
      return;
    }

    const controller = new AbortController();
    transport
      .getSchemaCatalog(controller.signal)
      .then((tables) => {
        if (tables.length > 0) {
          setSchemaTables(tables);
        }
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        setSchemaTables(getFallbackSchemaCatalog());
      });

    return () => controller.abort();
  }, [transport, transportMode]);

  useEffect(() => {
    if (transportMode !== "live" || !transport.getThreadSnapshot) {
      return;
    }

    const threadId = activeThread.threadId;
    const controller = new AbortController();

    transport
      .getThreadSnapshot(threadId, controller.signal)
      .then((snapshot) => {
        if (!snapshot) {
          return;
        }
        updateThread(threadId, (prev) => {
          if (!snapshot.exists) {
            if (prev.pendingInterrupt === null) {
              return prev;
            }
            return { ...prev, pendingInterrupt: null };
          }

          let nextMessages = prev.messages;
          if (snapshot.pendingInterrupt) {
            const hasInterruptMsg = prev.messages.some(
              (msg) => msg.interrupt?.interruptId === snapshot.pendingInterrupt?.interruptId,
            );
            if (!hasInterruptMsg) {
              nextMessages = [
                ...prev.messages,
                {
                  id: `ast_sync_${snapshot.pendingInterrupt.interruptId}`,
                  role: "assistant",
                  content: "",
                  createdAt: Date.now(),
                  interrupt: snapshot.pendingInterrupt,
                },
              ];
            }
          }

          return {
            ...prev,
            messages: nextMessages,
            pendingInterrupt: snapshot.pendingInterrupt,
            activeSql: snapshot.activeSql ?? prev.activeSql,
            activeResult: snapshot.activeResult ?? prev.activeResult,
          };
        });
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
      });

    return () => controller.abort();
  }, [activeThread.threadId, transport, transportMode, updateThread]);

  const { runState, sendPrompt, resolveInterrupt, cancelStream } = useAgentStream({
    activeThread,
    transport,
    updateThread,
    onResultReceived: () => setActiveTab("data"),
    onSqlGenerated: () => setActiveTab((prev) => (prev === "schema" ? "sql" : prev)),
  });

  const handleInspectResult = (message: ChatMessage) => {
    if (!message.result) {
      return;
    }
    updateThread(activeThread.threadId, (prev) => ({
      ...prev,
      activeResult: message.result ?? prev.activeResult,
      activeSql: message.sqlMeta ?? prev.activeSql,
      traceSteps: message.steps ?? prev.traceSteps,
    }));
    setActiveTab("data");
  };

  return (
    <div className="flex min-h-dvh flex-col bg-paper text-ink lg:h-dvh lg:overflow-hidden">
      <StudioHeader
        threads={threads}
        activeThreadId={activeThread.threadId}
        onSelectThread={selectThread}
        onNewThread={startNewThread}
        themeMode={themeMode}
        onToggleTheme={toggleTheme}
        transportMode={transportMode}
        onChangeTransport={handleChangeTransport}
        health={health}
      />

      <main
        ref={containerRef}
        style={{ "--split-left-pct": `${leftPct}%` } as CSSProperties}
        className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[minmax(320px,var(--split-left-pct))_6px_minmax(0,1fr)]"
      >
        <ChatPane
          messages={activeThread.messages}
          runState={runState}
          onSendPrompt={(prompt) => void sendPrompt(prompt)}
          onCancelStream={cancelStream}
          onHitlDecision={(interruptId, decision) => void resolveInterrupt(interruptId, decision)}
          onInspectResult={handleInspectResult}
        />

        <div
          {...dividerProps}
          className={`group hidden cursor-col-resize items-center justify-center bg-paper transition-colors focus-visible:bg-accent-soft lg:flex ${
            isDragging ? "bg-accent-soft" : "hover:bg-accent-soft"
          }`}
        >
          <span
            aria-hidden="true"
            className={`h-full w-px transition-colors ${
              isDragging ? "w-0.5 bg-accent" : "bg-rule group-hover:w-0.5 group-hover:bg-accent"
            }`}
          />
        </div>

        <StudioCanvas
          activeTab={activeTab}
          onTabChange={setActiveTab}
          activeResult={activeThread.activeResult}
          activeSql={activeThread.activeSql}
          traceSteps={activeThread.traceSteps}
          schemaTables={schemaTables}
        />
      </main>
    </div>
  );
}
