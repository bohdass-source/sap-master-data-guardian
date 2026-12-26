"use client";

import { useEffect, useState } from "react";
import { Field, Input } from "@/components/ui/field";

const DEBOUNCE_MS = 350;

interface SearchFieldProps {
  label: string;
  value: string;
  placeholder?: string;
  onSearch: (value: string) => void;
  className?: string;
}

/** Search input that reports its value after a short pause in typing. */
export function SearchField({ label, value, placeholder, onSearch, className }: SearchFieldProps) {
  const [text, setText] = useState(value);
  // The last value that this field and its page agreed on.
  const [reported, setReported] = useState(value);
  const [previous, setPrevious] = useState(value);
  if (value !== previous) {
    setPrevious(value);
    // The echo of a reported value must not overwrite newer typing; a reset or the browser history does.
    if (value !== reported) {
      setReported(value);
      setText(value);
    }
  }

  useEffect(() => {
    if (text.trim() === value) return;
    const timer = setTimeout(() => {
      setReported(text.trim());
      onSearch(text.trim());
    }, DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [text, value, onSearch]);

  return (
    <Field label={label} className={className}>
      {(control) => (
        <Input
          {...control}
          type="search"
          maxLength={100}
          value={text}
          placeholder={placeholder}
          onChange={(event) => setText(event.target.value)}
        />
      )}
    </Field>
  );
}
