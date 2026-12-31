import { useMemo, useState } from "react";
import { BarChart3, LineChart } from "lucide-react";
import type { QueryResultData } from "../lib/types";
import { Select } from "./ui/Select";

type ChartKind = "bar" | "line";

interface SqlChartViewProps {
  result: QueryResultData | null;
}

const MAX_CHART_POINTS = 24;
const SVG_WIDTH = 640;
const SVG_HEIGHT = 280;
const PAD_TOP = 20;
const PAD_RIGHT = 20;
const PAD_BOTTOM = 54;
const PAD_LEFT = 64;

function formatCompactNumber(value: number): string {
  const abs = Math.abs(value);
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${(value / 1_000).toFixed(1)}k`;
  if (Number.isInteger(value)) return value.toLocaleString("en-US");
  return value.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

function truncateLabel(label: string, maxLen = 14): string {
  return label.length > maxLen ? `${label.slice(0, maxLen - 1)}…` : label;
}

function findNumericColumns(result: QueryResultData): string[] {
  return result.columns.filter((col) => {
    const nonNull = result.rows
      .map((row) => row[col])
      .filter((value) => value !== null && value !== undefined);
    return (
      nonNull.length > 0 &&
      nonNull.every((value) => typeof value === "number" && Number.isFinite(value))
    );
  });
}

export function SqlChartView({ result }: SqlChartViewProps) {
  const [chartKind, setChartKind] = useState<ChartKind>("bar");
  const [selectedX, setSelectedX] = useState<string>("");
  const [selectedY, setSelectedY] = useState<string>("");
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const numericColumns = useMemo(() => (result ? findNumericColumns(result) : []), [result]);

  if (!result || result.rows.length === 0) {
    return (
      <div className="flex h-full min-h-60 flex-col items-center justify-center rounded-card border border-dashed border-rule bg-paper-2 p-6 text-center">
        <BarChart3 className="h-6 w-6 text-muted" aria-hidden="true" />
        <p className="mt-2 font-medium text-ink-2">No data to chart yet</p>
        <p className="mt-1 max-w-sm text-sm text-muted">
          Run a query returning numeric metrics to visualize results as a bar or line chart.
        </p>
      </div>
    );
  }

  if (numericColumns.length === 0) {
    return (
      <div className="flex h-full min-h-60 flex-col items-center justify-center rounded-card border border-dashed border-rule bg-paper-2 p-6 text-center">
        <BarChart3 className="h-6 w-6 text-muted" aria-hidden="true" />
        <p className="mt-2 font-medium text-ink-2">No numeric column found</p>
        <p className="mt-1 max-w-sm text-sm text-muted">
          Charts require at least one numeric column (such as counts, totals, or averages).
        </p>
      </div>
    );
  }

  const labelFallback =
    result.columns.find((col) => !numericColumns.includes(col)) ?? result.columns[0];
  const activeX = selectedX && result.columns.includes(selectedX) ? selectedX : labelFallback;
  const activeY = selectedY && numericColumns.includes(selectedY) ? selectedY : numericColumns[0];

  const plottedRows = result.rows.slice(0, MAX_CHART_POINTS);
  const points = plottedRows.map((row, idx) => {
    const rawLabel = row[activeX];
    const rawValue = row[activeY];
    return {
      idx,
      label: rawLabel === null || rawLabel === undefined ? `#${idx + 1}` : String(rawLabel),
      value: typeof rawValue === "number" && Number.isFinite(rawValue) ? rawValue : 0,
    };
  });

  const values = points.map((p) => p.value);
  const maxValue = Math.max(...values, 0);
  const minValue = Math.min(...values, 0);
  const range = maxValue - minValue || 1;
  const totalValue = values.reduce((sum, val) => sum + val, 0);

  const plotW = SVG_WIDTH - PAD_LEFT - PAD_RIGHT;
  const plotH = SVG_HEIGHT - PAD_TOP - PAD_BOTTOM;

  const yForValue = (val: number) => PAD_TOP + plotH - ((val - minValue) / range) * plotH;
  const baselineY = yForValue(0);

  const stepX = points.length > 0 ? plotW / points.length : plotW;
  const barWidth = Math.max(8, Math.min(48, stepX * 0.62));
  const xCenterForIndex = (idx: number) =>
    points.length === 1 ? PAD_LEFT + plotW / 2 : PAD_LEFT + idx * stepX + stepX / 2;

  const ticks = [0, 0.25, 0.5, 0.75, 1].map((ratio) => {
    const val = minValue + ratio * range;
    return { val, y: yForValue(val) };
  });

  const polylinePoints = points
    .map((p) => `${xCenterForIndex(p.idx)},${yForValue(p.value)}`)
    .join(" ");

  const activePoint = hoveredIdx !== null ? points[hoveredIdx] ?? null : null;

  return (
    <div className="flex h-full min-h-0 flex-col rounded-card border border-rule bg-paper shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule bg-paper-2 px-3.5 py-2">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="inline-flex rounded-control border border-rule bg-paper p-0.5">
            <button
              type="button"
              onClick={() => setChartKind("bar")}
              aria-pressed={chartKind === "bar"}
              className={`inline-flex min-h-7 items-center gap-1 rounded-control px-2 font-medium transition-colors ${
                chartKind === "bar" ? "bg-accent-soft text-accent" : "text-muted hover:text-ink"
              }`}
            >
              <BarChart3 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Bar</span>
            </button>
            <button
              type="button"
              onClick={() => setChartKind("line")}
              aria-pressed={chartKind === "line"}
              className={`inline-flex min-h-7 items-center gap-1 rounded-control px-2 font-medium transition-colors ${
                chartKind === "line" ? "bg-accent-soft text-accent" : "text-muted hover:text-ink"
              }`}
            >
              <LineChart className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Line</span>
            </button>
          </div>

          <div className="inline-flex items-center gap-1.5 text-muted">
            <span aria-hidden="true">X</span>
            <Select
              ariaLabel="X-axis column"
              size="sm"
              value={activeX}
              onChange={setSelectedX}
              menuMinWidthClass="min-w-36"
              options={result.columns.map((col) => ({ value: col, label: col }))}
            />
          </div>

          <div className="inline-flex items-center gap-1.5 text-muted">
            <span aria-hidden="true">Y</span>
            <Select
              ariaLabel="Y-axis metric column"
              size="sm"
              value={activeY}
              onChange={setSelectedY}
              menuMinWidthClass="min-w-36"
              options={numericColumns.map((col) => ({ value: col, label: col }))}
            />
          </div>
        </div>

        <span className="font-outlier text-xs text-muted">
          Total:{" "}
          <strong className="num font-medium text-ink">
            {totalValue.toLocaleString("en-US", { maximumFractionDigits: 2 })}
          </strong>
        </span>
      </div>

      <div className="flex items-center justify-between px-4 pt-3 text-xs">
        <span className="font-outlier text-muted">
          {activeY} by {activeX}
          {result.rows.length > MAX_CHART_POINTS
            ? ` (first ${MAX_CHART_POINTS} of ${result.rows.length} rows)`
            : ""}
        </span>
        {activePoint ? (
          <span className="rounded-control bg-accent-soft px-2 py-0.5 font-outlier text-accent">
            {activePoint.label}:{" "}
            {activePoint.value.toLocaleString("en-US", { maximumFractionDigits: 2 })}
          </span>
        ) : (
          <span className="text-muted">Hover a point to inspect value</span>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-x-auto p-4 pt-2">
        <svg
          role="img"
          aria-label={`${chartKind === "bar" ? "Bar" : "Line"} chart of ${activeY} by ${activeX}`}
          viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
          className="h-auto w-full min-w-[420px]"
        >
          {ticks.map((tick) => (
            <g key={tick.val}>
              <line
                x1={PAD_LEFT}
                y1={tick.y}
                x2={SVG_WIDTH - PAD_RIGHT}
                y2={tick.y}
                stroke="var(--color-rule)"
                strokeDasharray={tick.val === 0 ? undefined : "3 3"}
              />
              <text
                x={PAD_LEFT - 8}
                y={tick.y + 4}
                textAnchor="end"
                fill="var(--color-muted)"
                fontSize="11"
                fontFamily="var(--font-outlier)"
              >
                {formatCompactNumber(tick.val)}
              </text>
            </g>
          ))}

          {chartKind === "bar" ? (
            <g key={`bars-${activeX}-${activeY}-${points.length}`}>
              {points.map((p) => {
                const cx = xCenterForIndex(p.idx);
                const valY = yForValue(p.value);
                const barY = Math.min(valY, baselineY);
                const barH = Math.max(2, Math.abs(baselineY - valY));
                const isHovered = hoveredIdx === p.idx;
                return (
                  <g
                    key={p.idx}
                    onMouseEnter={() => setHoveredIdx(p.idx)}
                    onMouseLeave={() => setHoveredIdx(null)}
                    className="cursor-pointer"
                  >
                    <g
                      className="chart-bar-enter"
                      style={{ animationDelay: `${Math.min(p.idx * 45, 360)}ms` }}
                    >
                      <rect
                        x={cx - barWidth / 2}
                        y={barY}
                        width={barWidth}
                        height={barH}
                        rx={4}
                        fill="var(--color-accent)"
                        opacity={hoveredIdx === null || isHovered ? 0.92 : 0.45}
                      />
                    </g>
                    <title>{`${p.label}: ${p.value}`}</title>
                  </g>
                );
              })}
            </g>
          ) : (
            <g key={`line-${activeX}-${activeY}-${points.length}`}>
              <polyline
                fill="none"
                stroke="var(--color-accent)"
                strokeWidth="2.5"
                strokeLinejoin="round"
                strokeLinecap="round"
                pathLength={1}
                className="chart-line-enter"
                points={polylinePoints}
              />
              {points.map((p) => {
                const cx = xCenterForIndex(p.idx);
                const cy = yForValue(p.value);
                const isHovered = hoveredIdx === p.idx;
                return (
                  <g
                    key={p.idx}
                    onMouseEnter={() => setHoveredIdx(p.idx)}
                    onMouseLeave={() => setHoveredIdx(null)}
                    className="cursor-pointer"
                  >
                    <circle
                      cx={cx}
                      cy={cy}
                      r={isHovered ? 6 : 4}
                      fill={isHovered ? "var(--color-accent)" : "var(--color-paper)"}
                      stroke="var(--color-accent)"
                      strokeWidth="2"
                      className="chart-point-enter"
                      style={{ animationDelay: `${Math.min(p.idx * 40 + 160, 480)}ms` }}
                    />
                    <title>{`${p.label}: ${p.value}`}</title>
                  </g>
                );
              })}
            </g>
          )}

          {points.map((p) => {
            const cx = xCenterForIndex(p.idx);
            const showLabel =
              points.length <= 10 || p.idx % Math.ceil(points.length / 8) === 0;
            if (!showLabel) return null;
            return (
              <text
                key={`lbl_${p.idx}`}
                x={cx}
                y={SVG_HEIGHT - PAD_BOTTOM + 18}
                textAnchor="middle"
                fill="var(--color-muted)"
                fontSize="11"
                fontFamily="var(--font-outlier)"
              >
                {truncateLabel(p.label, points.length > 8 ? 10 : 14)}
              </text>
            );
          })}
        </svg>
      </div>
    </div>
  );
}
