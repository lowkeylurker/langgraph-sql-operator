import { BarChart3, Code2, Database, GitBranch, Table2 } from "lucide-react";
import type {
  QueryResultData,
  SchemaTable,
  SqlStatementMeta,
  StudioTab,
  ThinkingStep,
} from "../lib/types";
import { GraphTraceView } from "./GraphTraceView";
import { SchemaExplorer } from "./SchemaExplorer";
import { SqlChartView } from "./SqlChartView";
import { SqlCodeView } from "./SqlCodeView";
import { SqlResultTable } from "./SqlResultTable";

interface StudioCanvasProps {
  activeTab: StudioTab;
  onTabChange: (tab: StudioTab) => void;
  activeResult: QueryResultData | null;
  activeSql: SqlStatementMeta | null;
  traceSteps: ThinkingStep[];
  schemaTables: SchemaTable[];
}

export function StudioCanvas({
  activeTab,
  onTabChange,
  activeResult,
  activeSql,
  traceSteps,
  schemaTables,
}: StudioCanvasProps) {
  const tabs: Array<{
    id: StudioTab;
    label: string;
    icon: typeof Table2;
    badge?: string;
  }> = [
    {
      id: "data",
      label: "Data Grid",
      icon: Table2,
      badge: activeResult ? String(activeResult.rowCount) : undefined,
    },
    { id: "chart", label: "Chart", icon: BarChart3 },
    { id: "sql", label: "SQL Query", icon: Code2 },
    {
      id: "trace",
      label: "Graph Trace",
      icon: GitBranch,
      badge: traceSteps.length > 0 ? String(traceSteps.length) : undefined,
    },
    {
      id: "schema",
      label: `Schema (${schemaTables.length})`,
      icon: Database,
    },
  ];

  return (
    <section
      aria-label="SQL studio inspection canvas"
      className="flex min-h-0 flex-col bg-paper-2"
    >
      <div
        role="tablist"
        aria-label="Studio workspace tabs"
        className="flex flex-wrap items-center gap-1 border-b border-rule bg-paper px-4 py-2"
      >
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const isSelected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={isSelected}
              onClick={() => onTabChange(tab.id)}
              className={`inline-flex min-h-9 items-center gap-1.5 rounded-control px-3 text-sm font-medium transition-colors ${
                isSelected
                  ? "bg-accent-soft text-accent"
                  : "text-muted hover:bg-paper-2 hover:text-ink"
              }`}
            >
              <Icon className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{tab.label}</span>
              {tab.badge !== undefined && (
                <span className="rounded-pill bg-paper px-1.5 py-0.5 font-outlier text-[11px] text-ink-2">
                  {tab.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {activeTab === "data" && <SqlResultTable result={activeResult} />}
        {activeTab === "chart" && <SqlChartView result={activeResult} />}
        {activeTab === "sql" && <SqlCodeView sqlMeta={activeSql} />}
        {activeTab === "trace" && <GraphTraceView steps={traceSteps} />}
        {activeTab === "schema" && <SchemaExplorer tables={schemaTables} />}
      </div>
    </section>
  );
}
