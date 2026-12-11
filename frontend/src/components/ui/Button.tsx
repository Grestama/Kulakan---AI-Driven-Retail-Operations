"use client";

import * as React from "react";
import { cn } from "@/lib/utils/cn";
import { ButtonOrbitSpinner } from "@/components/feedback/KulakanLoader";

export type ButtonVariant = "primary" | "secondary" | "outline" | "ghost" | "danger";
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
    "bg-primary text-primary-foreground border border-primary-outline shadow-xs hover:bg-primary-hover hover:border-primary-outline-hover active:bg-primary-active",
  secondary:
    "bg-secondary text-secondary-foreground border border-secondary-outline shadow-xs hover:bg-secondary-hover hover:border-secondary-outline-hover active:bg-secondary-active",
  outline:
    "bg-surface text-text-primary border border-border-strong shadow-[var(--shadow-xs)] hover:bg-primary hover:text-primary-foreground hover:border-primary-outline active:bg-primary-active",
  ghost:
    "bg-transparent text-text-secondary border border-transparent hover:bg-surface hover:text-primary hover:border-primary active:bg-surface-hover",
  danger:
    "bg-danger-fill text-text-inverse border border-danger-outline shadow-xs hover:bg-danger-fill-hover hover:border-danger-outline-hover active:bg-danger-hover",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "min-h-9 px-3.5 text-sm gap-1.5 rounded-full",
  md: "min-h-11 px-5 text-sm gap-2 rounded-full",
  lg: "min-h-12 px-6 text-base gap-2 rounded-full",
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
          "group inline-flex items-center justify-center font-semibold select-none cursor-pointer",
          "transition-[background-color,color,border-color,transform,box-shadow] duration-150 ease-out active:scale-[0.98]",
          "disabled:opacity-55 disabled:cursor-not-allowed disabled:active:scale-100",
          VARIANT_CLASSES[variant],
          SIZE_CLASSES[size],
          fullWidth && "w-full",
          className,
        )}
        {...props}
      >
        {isLoading ? (
          <>
            <ButtonOrbitSpinner />
            <span>{loadingText ?? children}</span>
          </>
        ) : (
          <>
            {leftIcon ? (
              <span className="shrink-0" aria-hidden="true">
                {leftIcon}
              </span>
            ) : null}
            <span>{children}</span>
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
  variant?: "outline" | "ghost" | "primary" | "secondary" | "danger";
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
