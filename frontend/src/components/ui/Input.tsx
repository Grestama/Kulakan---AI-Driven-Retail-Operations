"use client";

import * as React from "react";
import { Eye, EyeOff } from "lucide-react";
import { cn } from "@/lib/utils/cn";

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  helperText?: string;
  error?: string;
  leftAddon?: React.ReactNode;
  rightAddon?: React.ReactNode;
  containerClassName?: string;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  function Input(
    {
      id,
      label,
      helperText,
      error,
      leftAddon,
      rightAddon,
      required,
      className,
      containerClassName,
      disabled,
      ...props
    },
    ref,
  ) {
    const generatedId = React.useId();
    const inputId = id ?? generatedId;
    const errorId = `${inputId}-error`;
    const helperId = `${inputId}-helper`;
    const describedBy = [error ? errorId : null, helperText && !error ? helperId : null]
      .filter(Boolean)
      .join(" ");

    return (
      <div className={cn("flex flex-col gap-1.5", containerClassName)}>
        {label ? (
          <label htmlFor={inputId} className="text-sm font-medium text-text-primary">
            {label}
            {required ? (
              <span className="ml-1 text-danger" aria-hidden="true">
                *
              </span>
            ) : null}
          </label>
        ) : null}

        <div className="relative flex items-center">
          {leftAddon ? (
            <span
              className="pointer-events-none absolute left-3 flex items-center text-text-muted"
              aria-hidden="true"
            >
              {leftAddon}
            </span>
          ) : null}

          <input
            ref={ref}
            id={inputId}
            required={required}
            disabled={disabled}
            aria-invalid={Boolean(error) || undefined}
            aria-describedby={describedBy || undefined}
            className={cn(
              "min-h-11 w-full rounded-2xl border bg-surface-input px-3.5 py-2 text-sm text-text-primary",
              "placeholder:text-text-muted transition-[border-color,box-shadow,background-color] duration-150",
              "disabled:cursor-not-allowed disabled:bg-surface-subtle disabled:text-text-muted",
              error
                ? "border-danger focus:border-danger focus:shadow-[var(--focus-ring-danger)]"
                : "border-border-strong hover:border-primary-light focus:border-primary focus:shadow-[var(--focus-ring)]",
              Boolean(leftAddon) && "pl-10",
              Boolean(rightAddon) && "pr-11",
              className,
            )}
            {...props}
          />

          {rightAddon ? (
            <span className="absolute right-2 flex items-center">{rightAddon}</span>
          ) : null}
        </div>

        {error ? (
          <p id={errorId} role="alert" className="text-xs font-medium text-danger">
            {error}
          </p>
        ) : helperText ? (
          <p id={helperId} className="text-xs text-text-muted">
            {helperText}
          </p>
        ) : null}
      </div>
    );
  },
);

export type PasswordInputProps = Omit<InputProps, "type" | "rightAddon">;

export const PasswordInput = React.forwardRef<HTMLInputElement, PasswordInputProps>(
  function PasswordInput(props, ref) {
    const [visible, setVisible] = React.useState(false);

    return (
      <Input
        ref={ref}
        {...props}
        type={visible ? "text" : "password"}
        rightAddon={
          <button
            type="button"
            onClick={() => setVisible((prev) => !prev)}
            disabled={props.disabled}
            aria-label={visible ? "Sembunyikan kata sandi" : "Tampilkan kata sandi"}
            aria-pressed={visible}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md text-text-muted hover:bg-surface-subtle hover:text-text-primary cursor-pointer disabled:opacity-50"
          >
            {visible ? <EyeOff className="h-4 w-4" aria-hidden="true" /> : <Eye className="h-4 w-4" aria-hidden="true" />}
          </button>
        }
      />
    );
  },
);
