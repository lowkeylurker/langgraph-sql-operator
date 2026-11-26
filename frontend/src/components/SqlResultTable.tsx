import { useState } from "react";
import { Check, Copy, Table2 } from "lucide-react";
import type { CellValue, QueryResultData } from "../lib/types";

interface SqlResultTableProps {
  result: QueryResultData | null;
}

function escapeCsvCell(value: CellValue): string {
  if (value === null || value === undefined) {
    return "";
  }
  const text = String(value);
  if (text.includes(",") || text.includes('"') || text.includes("\n")) {
    return `"${text.replace(/"/g, '""')}"`;
  }
  return text;
}

function formatCsv(result: QueryResultData): string {
  const header = result.columns.map(escapeCsvCell).join(",");
  const rows = result.rows.map((row) =>
    result.columns.map((col) => escapeCsvCell(row[col] ?? null)).join(","),
  );
  return [header, ...rows].join("\n");
}

export function SqlResultTable({ result }: SqlResultTableProps) {
  const [copied, setCopied] = useState(false);

  if (!result) {
    return (
      <div className="flex h-full min-h-60 flex-col items-center justify-center rounded-card border border-dashed border-rule bg-paper-2 p-6 text-center">
        <Table2 className="h-6 w-6 text-muted" aria-hidden="true" />
        <p className="mt-2 font-medium text-ink-2">No query results yet</p>
        <p className="mt-1 max-w-sm text-sm text-muted">
          Run a database question on the left to inspect structured query rows here.
        </p>
      </div>
    );
  }

  const handleCopyCsv = async () => {
    try {
      await navigator.clipboard.writeText(formatCsv(result));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard API unavailable in restricted contexts
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col rounded-card border border-rule bg-paper shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule bg-paper-2 px-3.5 py-2">
        <div className="flex items-center gap-3 font-outlier text-xs text-muted">
          <span>
            {result.rowCount} {result.rowCount === 1 ? "row" : "rows"}
          </span>
          {result.executionMs !== undefined && <span>{result.executionMs.toFixed(1)} ms</span>}
        </div>
        <button
          type="button"
          onClick={() => void handleCopyCsv()}
          className="inline-flex min-h-8 items-center gap-1.5 rounded-control border border-rule bg-paper px-2.5 text-xs font-medium text-ink-2 transition-colors hover:bg-paper-3"
        >
          {copied ? (
            <Check className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
          ) : (
            <Copy className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          <span>{copied ? "Copied CSV" : "Copy CSV"}</span>
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-auto">
        <table className="w-full border-collapse text-left text-sm">
          <thead className="sticky top-0 z-10 border-b border-rule bg-paper-2">
            <tr>
              {result.columns.map((column) => (
                <th
                  key={column}
                  scope="col"
                  className="whitespace-nowrap px-3.5 py-2.5 font-outlier text-xs font-medium text-ink-2"
                >
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {result.rows.map((row, rowIndex) => (
              <tr key={rowIndex} className="transition-colors hover:bg-paper-2">
                {result.columns.map((column) => {
                  const value = row[column] ?? null;
                  const isNumeric = typeof value === "number";
                  return (
                    <td
                      key={column}
                      className={`px-3.5 py-2.5 align-top text-ink ${
                        isNumeric ? "num font-outlier text-xs" : ""
                      }`}
                    >
                      {value === null ? (
                        <span className="rounded-control bg-paper-3 px-1.5 py-0.5 font-outlier text-[11px] text-muted">
                          NULL
                        </span>
                      ) : (
                        String(value)
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
