import Link from "next/link";
import type { ButtonHTMLAttributes, ComponentProps, ReactNode } from "react";
import { LoaderCircle, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/cn";

type Variant = "primary" | "secondary" | "ghost" | "danger";
type Size = "md" | "sm";

const BASE =
  "inline-flex items-center justify-center gap-2 rounded-md font-semibold whitespace-nowrap transition-colors duration-300 ease-settle " +
  "active:translate-y-px disabled:cursor-not-allowed disabled:opacity-50 disabled:active:translate-y-0";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent text-white enabled:hover:bg-accent-strong [a&]:hover:bg-accent-strong",
  secondary:
    "border border-line-strong bg-surface text-ink enabled:hover:bg-sunken [a&]:hover:bg-sunken",
  ghost: "text-accent-strong enabled:hover:bg-accent-soft [a&]:hover:bg-accent-soft",
  danger: "bg-critical text-white enabled:hover:bg-[#8f1d17]",
};

const SIZES: Record<Size, string> = {
  md: "min-h-10 px-4 py-2 text-sm",
  sm: "min-h-8 px-3 py-1 text-sm",
};

interface StyleProps {
  variant?: Variant;
  size?: Size;
  icon?: LucideIcon;
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, StyleProps {
  pending?: boolean;
}

export function Button({
  variant = "secondary",
  size = "md",
  icon: Icon,
  pending = false,
  disabled,
  className,
  children,
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || pending}
      aria-busy={pending || undefined}
      className={cn(BASE, VARIANTS[variant], SIZES[size], className)}
      {...props}
    >
      {pending ? (
        <LoaderCircle aria-hidden className="size-4 animate-spin" />
      ) : (
        Icon && <Icon aria-hidden className="size-4 shrink-0" />
      )}
      {children}
    </button>
  );
}

interface LinkButtonProps extends ComponentProps<typeof Link>, StyleProps {
  children: ReactNode;
}

export function LinkButton({
  variant = "secondary",
  size = "md",
  icon: Icon,
  className,
  children,
  ...props
}: LinkButtonProps) {
  return (
    <Link className={cn(BASE, VARIANTS[variant], SIZES[size], className)} {...props}>
      {Icon && <Icon aria-hidden className="size-4 shrink-0" />}
      {children}
    </Link>
  );
}

export const TEXT_LINK =
  "font-medium text-accent-strong underline decoration-accent/40 underline-offset-4 hover:decoration-accent-strong";
