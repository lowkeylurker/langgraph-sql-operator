import { useEffect, useId, useState } from "react";
import type { ReactNode } from "react";
import { ChevronRight } from "lucide-react";

interface DisclosureProps {
  defaultOpen?: boolean;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  summary: ReactNode;
  trailing?: ReactNode;
  className?: string;
  buttonClassName?: string;
  contentClassName?: string;
  children: ReactNode;
}

export function Disclosure({
  defaultOpen = false,
  open: controlledOpen,
  onOpenChange,
  summary,
  trailing,
  className = "",
  buttonClassName = "",
  contentClassName = "",
  children,
}: DisclosureProps) {
  const [internalOpen, setInternalOpen] = useState(defaultOpen);
  const panelId = useId();
  const isControlled = controlledOpen !== undefined;
  const isOpen = isControlled ? controlledOpen : internalOpen;

  useEffect(() => {
    if (!isControlled) {
      setInternalOpen(defaultOpen);
    }
  }, [defaultOpen, isControlled]);

  const handleToggle = () => {
    const next = !isOpen;
    if (!isControlled) {
      setInternalOpen(next);
    }
    onOpenChange?.(next);
  };

  return (
    <div className={className}>
      <button
        type="button"
        aria-expanded={isOpen}
        aria-controls={panelId}
        onClick={handleToggle}
        className={`flex w-full cursor-pointer items-center justify-between gap-2 text-left select-none transition-colors ${buttonClassName}`}
      >
        <span className="inline-flex min-w-0 items-center gap-1.5">
          <ChevronRight
            className={`h-3.5 w-3.5 shrink-0 text-muted transition-transform duration-200 ${
              isOpen ? "rotate-90" : ""
            }`}
            aria-hidden="true"
          />
          <span className="min-w-0 truncate">{summary}</span>
        </span>
        {trailing}
      </button>

      <div
        id={panelId}
        aria-hidden={!isOpen}
        className={`grid transition-[grid-template-rows,opacity] duration-200 ease-out ${
          isOpen ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"
        }`}
      >
        <div className={`overflow-hidden ${contentClassName}`}>{children}</div>
      </div>
    </div>
  );
}
