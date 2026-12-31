import { useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent } from "react";
import { Check, ChevronDown } from "lucide-react";

export interface SelectOption {
  value: string;
  label: string;
  hint?: string;
}

interface SelectProps {
  id?: string;
  ariaLabel: string;
  value: string;
  options: SelectOption[];
  onChange: (value: string) => void;
  size?: "sm" | "md";
  triggerClassName?: string;
  menuAlign?: "left" | "right";
  menuMinWidthClass?: string;
}

export function Select({
  id,
  ariaLabel,
  value,
  options,
  onChange,
  size = "md",
  triggerClassName = "",
  menuAlign = "left",
  menuMinWidthClass = "min-w-full",
}: SelectProps) {
  const [open, setOpen] = useState(false);
  const [highlightedIdx, setHighlightedIdx] = useState(0);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const listboxId = useId();

  const selectedIdx = Math.max(
    0,
    options.findIndex((option) => option.value === value),
  );
  const selectedOption = options[selectedIdx] ?? options[0];

  useEffect(() => {
    if (!open) {
      return;
    }
    const handlePointerDown = (event: PointerEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener("pointerdown", handlePointerDown);
    return () => {
      window.removeEventListener("pointerdown", handlePointerDown);
    };
  }, [open]);

  const openMenu = () => {
    setHighlightedIdx(selectedIdx);
    setOpen(true);
  };

  const commitSelection = (nextValue: string) => {
    onChange(nextValue);
    setOpen(false);
    triggerRef.current?.focus();
  };

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (!open) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp" || event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openMenu();
      }
      return;
    }

    if (event.key === "Escape") {
      event.preventDefault();
      setOpen(false);
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setHighlightedIdx((prev) => (prev + 1) % options.length);
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setHighlightedIdx((prev) => (prev - 1 + options.length) % options.length);
      return;
    }
    if (event.key === "Home") {
      event.preventDefault();
      setHighlightedIdx(0);
      return;
    }
    if (event.key === "End") {
      event.preventDefault();
      setHighlightedIdx(Math.max(0, options.length - 1));
      return;
    }
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      const target = options[highlightedIdx];
      if (target) {
        commitSelection(target.value);
      }
    }
  };

  const sizeClasses =
    size === "sm"
      ? "min-h-7 px-2 py-0.5 text-xs font-outlier"
      : "min-h-9 px-2.5 py-1.5 text-sm";

  return (
    <div ref={containerRef} className="relative inline-block">
      <button
        ref={triggerRef}
        id={id}
        type="button"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listboxId : undefined}
        onClick={() => (open ? setOpen(false) : openMenu())}
        onKeyDown={handleKeyDown}
        className={`inline-flex items-center justify-between gap-2 rounded-control border border-rule bg-paper text-ink transition-colors hover:border-rule-2 ${sizeClasses} ${triggerClassName}`}
      >
        <span className="truncate">{selectedOption ? selectedOption.label : ""}</span>
        <ChevronDown
          className={`h-3.5 w-3.5 shrink-0 text-muted transition-transform duration-150 ${
            open ? "rotate-180" : ""
          }`}
          aria-hidden="true"
        />
      </button>

      {open && (
        <ul
          id={listboxId}
          role="listbox"
          aria-label={ariaLabel}
          className={`popover-enter absolute z-40 mt-1.5 max-h-60 overflow-y-auto rounded-card border border-rule bg-paper p-1 shadow-card ${menuMinWidthClass} ${
            menuAlign === "right" ? "right-0" : "left-0"
          }`}
        >
          {options.map((option, idx) => {
            const isSelected = option.value === value;
            const isHighlighted = idx === highlightedIdx;
            return (
              <li
                key={option.value}
                role="option"
                aria-selected={isSelected}
                onMouseEnter={() => setHighlightedIdx(idx)}
                onClick={() => commitSelection(option.value)}
                className={`flex cursor-pointer items-center justify-between gap-2 rounded-control px-2.5 py-1.5 transition-colors ${
                  size === "sm" ? "font-outlier text-xs" : "text-sm"
                } ${
                  isSelected
                    ? "bg-accent-soft text-accent"
                    : isHighlighted
                      ? "bg-paper-2 text-ink"
                      : "text-ink-2"
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{option.label}</div>
                  {option.hint && (
                    <div className="truncate font-outlier text-[11px] text-muted">
                      {option.hint}
                    </div>
                  )}
                </div>
                {isSelected && <Check className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
