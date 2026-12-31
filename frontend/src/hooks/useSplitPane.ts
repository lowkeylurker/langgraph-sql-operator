import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent, PointerEvent as ReactPointerEvent } from "react";

const SPLIT_STORAGE_KEY = "qg-split-pct";
export const DEFAULT_SPLIT_PCT = 40;
export const MIN_SPLIT_PCT = 25;
export const MAX_SPLIT_PCT = 65;

function clampPct(value: number): number {
  return Math.min(MAX_SPLIT_PCT, Math.max(MIN_SPLIT_PCT, Math.round(value * 10) / 10));
}

function readStoredSplitPct(): number {
  try {
    const raw = localStorage.getItem(SPLIT_STORAGE_KEY);
    if (raw !== null) {
      const parsed = Number.parseFloat(raw);
      if (Number.isFinite(parsed)) {
        return clampPct(parsed);
      }
    }
  } catch {
    // Ignore storage read errors
  }
  return DEFAULT_SPLIT_PCT;
}

export function useSplitPane() {
  const [leftPct, setLeftPct] = useState<number>(readStoredSplitPct);
  const [isDragging, setIsDragging] = useState(false);
  const containerRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem(SPLIT_STORAGE_KEY, String(leftPct));
    } catch {
      // Ignore storage write errors
    }
  }, [leftPct]);

  useEffect(() => {
    if (!isDragging) {
      return;
    }

    const previousCursor = document.body.style.cursor;
    const previousSelect = document.body.style.userSelect;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";

    const handlePointerMove = (event: PointerEvent) => {
      const container = containerRef.current;
      if (!container) {
        return;
      }
      const rect = container.getBoundingClientRect();
      if (rect.width <= 0) {
        return;
      }
      const pct = ((event.clientX - rect.left) / rect.width) * 100;
      setLeftPct(clampPct(pct));
    };

    const handlePointerUp = () => {
      setIsDragging(false);
    };

    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", handlePointerUp);
    window.addEventListener("pointercancel", handlePointerUp);

    return () => {
      document.body.style.cursor = previousCursor;
      document.body.style.userSelect = previousSelect;
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", handlePointerUp);
      window.removeEventListener("pointercancel", handlePointerUp);
    };
  }, [isDragging]);

  const onPointerDown = useCallback((event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(true);
  }, []);

  const onDoubleClick = useCallback(() => {
    setLeftPct(DEFAULT_SPLIT_PCT);
  }, []);

  const onKeyDown = useCallback((event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      setLeftPct((prev) => clampPct(prev - 2));
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      setLeftPct((prev) => clampPct(prev + 2));
    } else if (event.key === "Home") {
      event.preventDefault();
      setLeftPct(MIN_SPLIT_PCT);
    } else if (event.key === "End") {
      event.preventDefault();
      setLeftPct(MAX_SPLIT_PCT);
    } else if (event.key === "Enter") {
      event.preventDefault();
      setLeftPct(DEFAULT_SPLIT_PCT);
    }
  }, []);

  return {
    containerRef,
    leftPct,
    isDragging,
    dividerProps: {
      role: "separator" as const,
      tabIndex: 0,
      "aria-label": "Resize chat and studio panels",
      "aria-orientation": "vertical" as const,
      "aria-valuemin": MIN_SPLIT_PCT,
      "aria-valuemax": MAX_SPLIT_PCT,
      "aria-valuenow": Math.round(leftPct),
      title: "Drag to resize · Double-click to reset",
      onPointerDown,
      onDoubleClick,
      onKeyDown,
    },
  };
}
