"use client";

import * as React from "react";
import { cn } from "@/lib/utils/cn";

export interface TextareaProps extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
  helperText?: string;
  error?: string;
  containerClassName?: string;
}

export const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
  function Textarea(
    { id, label, helperText, error, required, className, containerClassName, rows = 3, ...props },
    ref,
  ) {
    const generatedId = React.useId();
    const fieldId = id ?? generatedId;
    const errorId = `${fieldId}-error`;
    const helperId = `${fieldId}-helper`;

    return (
      <div className={cn("flex flex-col gap-1.5", containerClassName)}>
        {label ? (
          <label htmlFor={fieldId} className="text-sm font-medium text-text-primary">
            {label}
            {required ? (
              <span className="ml-1 text-danger" aria-hidden="true">
                *
              </span>
            ) : null}
          </label>
        ) : null}

        <textarea
          ref={ref}
          id={fieldId}
          rows={rows}
          required={required}
          aria-invalid={Boolean(error) || undefined}
          aria-describedby={error ? errorId : helperText ? helperId : undefined}
          className={cn(
            "w-full rounded-2xl border bg-surface-input px-3.5 py-2.5 text-sm text-text-primary",
            "placeholder:text-text-muted transition-[border-color,box-shadow] duration-150",
            "disabled:cursor-not-allowed disabled:bg-surface-subtle disabled:text-text-muted",
            error
              ? "border-danger focus:border-danger focus:shadow-[var(--focus-ring-danger)]"
              : "border-border-strong hover:border-primary-light focus:border-primary focus:shadow-[var(--focus-ring)]",
            className,
          )}
          {...props}
        />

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

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  helperText?: string;
  error?: string;
  options: SelectOption[];
  placeholder?: string;
  containerClassName?: string;
}

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  function Select(
    {
      id,
      label,
      helperText,
      error,
      options,
      placeholder,
      required,
      className,
      containerClassName,
      ...props
    },
    ref,
  ) {
    const generatedId = React.useId();
    const fieldId = id ?? generatedId;
    const errorId = `${fieldId}-error`;
    const helperId = `${fieldId}-helper`;

    return (
      <div className={cn("flex flex-col gap-1.5", containerClassName)}>
        {label ? (
          <label htmlFor={fieldId} className="text-sm font-medium text-text-primary">
            {label}
            {required ? (
              <span className="ml-1 text-danger" aria-hidden="true">
                *
              </span>
            ) : null}
          </label>
        ) : null}

        <select
          ref={ref}
          id={fieldId}
          required={required}
          aria-invalid={Boolean(error) || undefined}
          aria-describedby={error ? errorId : helperText ? helperId : undefined}
          className={cn(
            "min-h-11 w-full rounded-2xl border bg-surface-input px-3.5 py-2 text-sm text-text-primary transition-[border-color,box-shadow] duration-150",
            "disabled:cursor-not-allowed disabled:bg-surface-subtle disabled:text-text-muted",
            error
              ? "border-danger focus:border-danger focus:shadow-[var(--focus-ring-danger)]"
              : "border-border-strong hover:border-primary-light focus:border-primary focus:shadow-[var(--focus-ring)]",
            className,
          )}
          {...props}
        >
          {placeholder ? (
            <option value="" disabled={required}>
              {placeholder}
            </option>
          ) : null}
          {options.map((opt) => (
            <option key={opt.value} value={opt.value} disabled={opt.disabled}>
              {opt.label}
            </option>
          ))}
        </select>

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

export interface CheckboxProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: string;
  description?: string;
}

export const Checkbox = React.forwardRef<HTMLInputElement, CheckboxProps>(
  function Checkbox({ id, label, description, className, disabled, ...props }, ref) {
    const generatedId = React.useId();
    const fieldId = id ?? generatedId;

    return (
      <div className={cn("flex items-start gap-2.5", className)}>
        <input
          ref={ref}
          id={fieldId}
          type="checkbox"
          disabled={disabled}
          className="mt-0.5 h-4 w-4 shrink-0 rounded border-border-strong accent-primary cursor-pointer disabled:cursor-not-allowed"
          {...props}
        />
        <div className="flex flex-col">
          <label
            htmlFor={fieldId}
            className={cn(
              "text-sm font-medium text-text-primary cursor-pointer",
              disabled && "cursor-not-allowed opacity-60",
            )}
          >
            {label}
          </label>
          {description ? <span className="text-xs text-text-muted">{description}</span> : null}
        </div>
      </div>
    );
  },
);

export interface RadioOption {
  value: string;
  label: string;
  description?: string;
  disabled?: boolean;
}

export interface RadioGroupProps {
  name: string;
  legend?: string;
  value: string;
  onChange: (value: string) => void;
  options: RadioOption[];
  orientation?: "vertical" | "horizontal";
  className?: string;
}

export function RadioGroup({
  name,
  legend,
  value,
  onChange,
  options,
  orientation = "vertical",
  className,
}: RadioGroupProps) {
  return (
    <fieldset className={cn("flex flex-col gap-2", className)}>
      {legend ? (
        <legend className="mb-1 text-sm font-medium text-text-primary">{legend}</legend>
      ) : null}
      <div
        className={cn(
          "flex gap-3",
          orientation === "vertical" ? "flex-col" : "flex-row flex-wrap",
        )}
      >
        {options.map((opt) => {
          const checked = value === opt.value;
          const radioId = `${name}-${opt.value}`;
          return (
            <label
              key={opt.value}
              htmlFor={radioId}
              className={cn(
                "flex items-start gap-2.5 rounded-2xl border px-3.5 py-2.5 transition-[background-color,border-color,box-shadow] duration-150 cursor-pointer",
                checked
                  ? "border-primary bg-primary-soft/65 shadow-xs"
                  : "border-border bg-surface hover:border-primary-border hover:bg-surface-subtle/75",
                opt.disabled && "cursor-not-allowed opacity-60",
              )}
            >
              <input
                id={radioId}
                type="radio"
                name={name}
                value={opt.value}
                checked={checked}
                disabled={opt.disabled}
                onChange={() => onChange(opt.value)}
                className="mt-0.5 h-4 w-4 shrink-0 accent-primary"
              />
              <span className="flex flex-col">
                <span className="text-sm font-medium text-text-primary">{opt.label}</span>
                {opt.description ? (
                  <span className="text-xs text-text-muted">{opt.description}</span>
                ) : null}
              </span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

export interface ToggleProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  description?: string;
  disabled?: boolean;
  className?: string;
}

/**
 * Material You pill switch with accessible `role="switch"` and smooth thumb micro-interaction.
 */
export function Toggle({
  checked,
  onChange,
  label,
  description,
  disabled = false,
  className,
}: ToggleProps) {
  const id = React.useId();
  return (
    <div className={cn("flex items-center justify-between gap-3", className)}>
      <div className="min-w-0">
        <label
          htmlFor={id}
          className={cn(
            "text-sm font-medium text-text-primary cursor-pointer",
            disabled && "cursor-not-allowed opacity-60",
          )}
        >
          {label}
        </label>
        {description ? <p className="text-xs text-text-muted">{description}</p> : null}
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cn(
          "relative inline-flex h-8 w-14 shrink-0 items-center rounded-full border transition-colors duration-200 cursor-pointer",
          "disabled:cursor-not-allowed disabled:opacity-55",
          checked
            ? "border-primary-outline bg-primary"
            : "border-border-strong bg-surface-subtle hover:border-primary hover:bg-surface-hover",
        )}
      >
        <span
          aria-hidden="true"
          className={cn(
            "inline-block h-5 w-5 rounded-full shadow-xs transition-transform duration-200 ease-[var(--ease-spring-soft)]",
            checked
              ? "translate-x-6 bg-secondary border-2 border-secondary-outline"
              : "translate-x-0.5 bg-surface border-2 border-border-strong",
          )}
        />
      </button>
    </div>
  );
}
