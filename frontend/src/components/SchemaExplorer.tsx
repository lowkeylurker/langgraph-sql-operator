import { KeyRound, Table } from "lucide-react";
import type { SchemaTable } from "../lib/types";
import { Disclosure } from "./ui/Disclosure";

interface SchemaExplorerProps {
  tables: SchemaTable[];
}

export function SchemaExplorer({ tables }: SchemaExplorerProps) {
  return (
    <div className="space-y-4">
      {tables.map((table) => (
        <section
          key={table.tableName}
          className="rounded-card border border-rule bg-paper shadow-card"
        >
          <div className="flex items-center justify-between border-b border-rule bg-paper-2 px-3.5 py-2.5">
            <div className="flex items-center gap-2">
              <Table className="h-4 w-4 text-accent" aria-hidden="true" />
              <h3 className="font-outlier text-sm font-semibold text-ink">{table.tableName}</h3>
            </div>
            <span className="font-outlier text-xs text-muted">
              {table.columns.length} columns
            </span>
          </div>

          <div className="divide-y divide-rule">
            {table.columns.map((column) => (
              <div
                key={column.name}
                className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 text-xs"
              >
                <div className="flex items-center gap-2">
                  <span className="font-outlier font-medium text-ink">{column.name}</span>
                  {column.pk && (
                    <span className="inline-flex items-center gap-1 rounded-pill bg-accent-soft px-1.5 py-0.5 font-outlier text-[10px] font-medium text-accent">
                      <KeyRound className="h-2.5 w-2.5" aria-hidden="true" />
                      PK
                    </span>
                  )}
                  {column.fkTarget && (
                    <span className="rounded-pill border border-rule bg-paper-2 px-1.5 py-0.5 font-outlier text-[10px] text-muted">
                      FK → {column.fkTarget}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2 font-outlier text-muted">
                  <span>{column.type}</span>
                  {column.note && <span className="text-ink-2">· {column.note}</span>}
                </div>
              </div>
            ))}
          </div>

          {table.sampleRows.length > 0 && (
            <Disclosure
              className="border-t border-rule bg-paper-2 px-3.5 py-2 text-xs"
              buttonClassName="font-medium text-ink-2 hover:text-ink"
              summary={
                <span>
                  Sample rows ({table.sampleRows.length}) &amp; DDL
                </span>
              }
            >
              <pre className="mt-2 overflow-x-auto rounded-control bg-code p-2.5 font-outlier text-[11px] text-code-text">
                <code>{table.ddl}</code>
              </pre>
            </Disclosure>
          )}
        </section>
      ))}
    </div>
  );
}
