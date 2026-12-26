"use client";

import React, { useId } from "react";

interface BaseFieldProps {
  label?: string;
  error?: string | null;
  helperText?: string;
  charCount?: { current: number; max: number };
}

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement>, BaseFieldProps {}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ label, error, helperText, charCount, id, className = "", ...props }, ref) => {
    const autoId = useId();
    const fieldId = id || autoId;
    return (
      <div className="flex flex-col gap-1.5 w-full">
        {label && (
          <label htmlFor={fieldId} className="text-sm font-medium text-[var(--text-primary)]">
            {label}
          </label>
        )}
        <input
          ref={ref}
          id={fieldId}
          aria-invalid={Boolean(error)}
          className={`h-10 w-full rounded-lg border px-3 text-sm bg-[var(--bg-surface)] text-[var(--text-primary)] placeholder:text-[var(--text-secondary)] ${
            error ? "border-[var(--semantic-danger)]" : "border-[var(--border-input)]"
          } ${className}`}
          {...props}
        />
        <div className="flex items-center justify-between gap-2 min-h-[1rem]">
          {error ? (
            <p className="text-xs text-[var(--semantic-danger)]" role="alert">
              {error}
            </p>
          ) : helperText ? (
            <p className="text-xs text-[var(--text-secondary)]">{helperText}</p>
          ) : (
            <span />
          )}
          {charCount && (
            <span className="text-xs font-mono text-[var(--text-secondary)]">
              {charCount.current}/{charCount.max}
            </span>
          )}
        </div>
      </div>
    );
  }
);
Input.displayName = "Input";

export interface TextareaProps
  extends React.TextareaHTMLAttributes<HTMLTextAreaElement>,
    BaseFieldProps {}

export const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ label, error, helperText, charCount, id, className = "", ...props }, ref) => {
    const autoId = useId();
    const fieldId = id || autoId;
    return (
      <div className="flex flex-col gap-1.5 w-full">
        {label && (
          <label htmlFor={fieldId} className="text-sm font-medium text-[var(--text-primary)]">
            {label}
          </label>
        )}
        <textarea
          ref={ref}
          id={fieldId}
          aria-invalid={Boolean(error)}
          className={`w-full rounded-lg border px-3 py-2 text-sm bg-[var(--bg-surface)] text-[var(--text-primary)] placeholder:text-[var(--text-secondary)] resize-y ${
            error ? "border-[var(--semantic-danger)]" : "border-[var(--border-input)]"
          } ${className}`}
          {...props}
        />
        {(error || helperText || charCount) && (
          <div className="flex items-center justify-between gap-2">
            {error ? (
              <p className="text-xs text-[var(--semantic-danger)]" role="alert">
                {error}
              </p>
            ) : helperText ? (
              <p className="text-xs text-[var(--text-secondary)]">{helperText}</p>
            ) : (
              <span />
            )}
            {charCount && (
              <span className="text-xs font-mono text-[var(--text-secondary)]">
                {charCount.current}/{charCount.max}
              </span>
            )}
          </div>
        )}
      </div>
    );
  }
);
Textarea.displayName = "Textarea";

export interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement>, BaseFieldProps {}

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  ({ label, error, helperText, id, className = "", children, ...props }, ref) => {
    const autoId = useId();
    const fieldId = id || autoId;
    return (
      <div className="flex flex-col gap-1.5 w-full">
        {label && (
          <label htmlFor={fieldId} className="text-sm font-medium text-[var(--text-primary)]">
            {label}
          </label>
        )}
        <select
          ref={ref}
          id={fieldId}
          aria-invalid={Boolean(error)}
          className={`h-10 w-full rounded-lg border px-3 text-sm bg-[var(--bg-surface)] text-[var(--text-primary)] ${
            error ? "border-[var(--semantic-danger)]" : "border-[var(--border-input)]"
          } ${className}`}
          {...props}
        >
          {children}
        </select>
        {error ? (
          <p className="text-xs text-[var(--semantic-danger)]" role="alert">
            {error}
          </p>
        ) : helperText ? (
          <p className="text-xs text-[var(--text-secondary)]">{helperText}</p>
        ) : null}
      </div>
    );
  }
);
Select.displayName = "Select";
