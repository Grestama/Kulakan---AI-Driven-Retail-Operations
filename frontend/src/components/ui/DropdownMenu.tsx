"use client";

import * as React from "react";
import { cn } from "@/lib/utils/cn";

export interface DropdownMenuItem {
  id: string;
  label: string;
  icon?: React.ReactNode;
  danger?: boolean;
  disabled?: boolean;
  onSelect: () => void;
}

export interface DropdownMenuProps {
  trigger: React.ReactNode;
  triggerLabel: string;
  header?: React.ReactNode;
  section?: React.ReactNode;
  items: DropdownMenuItem[];
  align?: "left" | "right";
  className?: string;
}

export function DropdownMenu({
  trigger,
  triggerLabel,
  header,
  section,
  items,
  align = "right",
  className,
}: DropdownMenuProps) {
  const [open, setOpen] = React.useState(false);
  const containerRef = React.useRef<HTMLDivElement>(null);
  const menuId = React.useId();

  React.useEffect(() => {
    if (!open) {
      return;
    }
    const handlePointerDown = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  return (
    <div ref={containerRef} className={cn("relative inline-flex", className)}>
      <button
        type="button"
        aria-label={triggerLabel}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={menuId}
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex items-center gap-2 rounded-lg transition-colors cursor-pointer"
      >
        {trigger}
      </button>

      {open ? (
        <div
          id={menuId}
          role="menu"
          className={cn(
            "animate-dropdown-in absolute top-full z-50 mt-2 w-64 rounded-2xl border border-border bg-surface-overlay py-1.5 shadow-lg",
            align === "right" ? "right-0" : "left-0",
          )}
        >
          {header ? <div className="border-b border-border px-3.5 py-2.5">{header}</div> : null}
          {section ? <div className="border-b border-border px-3.5 py-2.5">{section}</div> : null}
          <div className="py-1">
            {items.map((item) => (
              <button
                key={item.id}
                type="button"
                role="menuitem"
                disabled={item.disabled}
                onClick={() => {
                  setOpen(false);
                  item.onSelect();
                }}
                className={cn(
                  "flex w-full items-center gap-2.5 px-3.5 py-2.5 text-left text-sm font-medium transition-colors cursor-pointer",
                  "disabled:cursor-not-allowed disabled:opacity-50",
                  item.danger
                    ? "text-danger hover:bg-danger-soft"
                    : "text-text-primary hover:bg-surface-subtle",
                )}
              >
                {item.icon ? <span className="shrink-0" aria-hidden="true">{item.icon}</span> : null}
                <span>{item.label}</span>
              </button>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
