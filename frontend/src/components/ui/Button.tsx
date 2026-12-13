"use client";

import * as React from "react";
import { cn } from "@/lib/utils/cn";
import { ButtonOrbitSpinner } from "@/components/feedback/KulakanLoader";

export type ButtonVariant = "primary" | "secondary" | "outline" | "ghost" | "danger" | "soft";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  isLoading?: boolean;
  loadingText?: string;
  leftIcon?: React.ReactNode;
  rightIcon?: React.ReactNode;
  fullWidth?: boolean;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-primary text-primary-foreground border-2 border-primary-outline shadow-xs hover:bg-primary-hover hover:border-primary-outline-hover hover:-translate-y-[1px] hover:shadow-sm active:bg-primary-active",
  secondary:
    "bg-secondary text-secondary-foreground border-2 border-secondary-outline shadow-xs hover:bg-secondary-hover hover:border-secondary-outline-hover hover:-translate-y-[1px] hover:shadow-[var(--shadow-coral-glow)] active:bg-secondary-active",
  outline:
    "bg-surface text-text-primary border-2 border-border-strong shadow-[var(--shadow-xs)] hover:bg-primary-soft hover:text-primary hover:border-primary active:bg-primary-soft/80",
  ghost:
    "bg-transparent text-text-secondary border-2 border-transparent hover:bg-primary-soft/75 hover:text-primary hover:border-primary-border/70 active:bg-primary-soft",
  danger:
    "bg-danger-fill text-text-inverse border-2 border-danger-outline shadow-xs hover:bg-danger-fill-hover hover:border-danger-outline-hover hover:-translate-y-[1px] active:bg-danger-hover",
  soft:
    "bg-secondary-soft text-on-secondary-container border-2 border-secondary-border shadow-[var(--shadow-xs)] hover:bg-secondary hover:text-secondary-foreground hover:border-secondary-outline active:bg-secondary-active",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "h-9 px-3.5 text-xs gap-1.5 rounded-full",
  md: "h-10 px-4 text-sm gap-2 rounded-full",
  lg: "h-11 px-5 text-sm gap-2 rounded-full",
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  function Button(
    {
      className,
      variant = "primary",
      size = "md",
      isLoading = false,
      loadingText,
      leftIcon,
      rightIcon,
      fullWidth = false,
      disabled,
      type = "button",
      children,
      ...props
    },
    ref,
  ) {
    const isDisabled = Boolean(disabled || isLoading);
    return (
      <button
        ref={ref}
        type={type}
        disabled={isDisabled}
        aria-busy={isLoading || undefined}
        className={cn(
          "group inline-flex shrink-0 items-center justify-center whitespace-nowrap leading-none font-semibold select-none cursor-pointer",
          "transition-[background-color,color,border-color,transform,box-shadow] duration-150 ease-out active:scale-[0.98]",
          "disabled:opacity-55 disabled:cursor-not-allowed disabled:active:scale-100 disabled:hover:translate-y-0",
          VARIANT_CLASSES[variant],
          SIZE_CLASSES[size],
          fullWidth && "w-full max-w-full",
          className,
        )}
        {...props}
      >
        {isLoading ? (
          <>
            <ButtonOrbitSpinner />
            <span className="min-w-0 truncate">{loadingText ?? children}</span>
          </>
        ) : (
          <>
            {leftIcon ? (
              <span className="shrink-0" aria-hidden="true">
                {leftIcon}
              </span>
            ) : null}
            {children !== undefined && children !== null && children !== false ? (
              <span className="min-w-0 truncate">{children}</span>
            ) : null}
            {rightIcon ? (
              <span className="shrink-0" aria-hidden="true">
                {rightIcon}
              </span>
            ) : null}
          </>
        )}
      </button>
    );
  },
);

export interface IconButtonProps extends Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  label: string;
  icon: React.ReactNode;
  variant?: ButtonVariant;
  size?: "sm" | "md" | "lg";
}

const ICON_BTN_SIZES = {
  sm: "h-9 w-9",
  md: "h-10 w-10",
  lg: "h-11 w-11",
};

/**
 * Accessible Material You circular icon-only button requiring an explicit `label` (`aria-label`).
 */
export const IconButton = React.forwardRef<HTMLButtonElement, IconButtonProps>(
  function IconButton(
    { label, icon, variant = "outline", size = "md", className, type = "button", ...props },
    ref,
  ) {
    return (
      <button
        ref={ref}
        type={type}
        aria-label={label}
        title={props.title ?? label}
        className={cn(
          "inline-flex shrink-0 items-center justify-center rounded-full cursor-pointer select-none",
          "transition-[background-color,color,border-color] duration-150 ease-out",
          "disabled:opacity-50 disabled:cursor-not-allowed",
          VARIANT_CLASSES[variant],
          ICON_BTN_SIZES[size],
          className,
        )}
        {...props}
      >
        <span aria-hidden="true" className="inline-flex items-center justify-center">
          {icon}
        </span>
      </button>
    );
  },
);
