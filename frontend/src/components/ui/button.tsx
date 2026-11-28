import * as React from "react";
import { cn } from "@/lib/utils";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "danger-ghost";
type Size = "md" | "sm" | "icon" | "icon-sm";

const variants: Record<Variant, string> = {
  primary: "bg-ink text-white hover:bg-[#25272b] border border-ink",
  secondary: "bg-surface text-ink border border-line-strong hover:bg-fill",
  ghost: "text-ink hover:bg-fill border border-transparent",
  danger: "bg-danger text-white border border-danger hover:bg-[#b42318]",
  "danger-ghost": "text-danger hover:bg-fill border border-transparent",
};

const sizes: Record<Size, string> = {
  md: "h-8 px-3 text-sm gap-1.5",
  sm: "h-7 px-2.5 text-small gap-1.5",
  icon: "h-8 w-8 justify-center",
  "icon-sm": "h-7 w-7 justify-center",
};

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
}

export function buttonClass(variant: Variant = "secondary", size: Size = "md", className?: string) {
  return cn(
    "inline-flex shrink-0 items-center rounded-md font-medium whitespace-nowrap transition-colors select-none disabled:pointer-events-none disabled:opacity-45 [&_svg]:h-4 [&_svg]:w-4 [&_svg]:shrink-0",
    variants[variant],
    sizes[size],
    className,
  );
}

export function Button({ className, variant = "secondary", size = "md", type = "button", ...props }: ButtonProps) {
  return <button type={type} className={buttonClass(variant, size, className)} {...props} />;
}

/** Compact segmented toolbar: buttons share hairlines. */
export function Segmented({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "inline-flex items-stretch overflow-hidden rounded-md border border-line-strong bg-surface [&>*+*]:border-l [&>*+*]:border-line",
        className,
      )}
      {...props}
    />
  );
}

export function SegmentedButton({
  active,
  className,
  type = "button",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { active?: boolean }) {
  return (
    <button
      type={type}
      aria-pressed={active}
      className={cn(
        "relative inline-flex h-[30px] items-center gap-1.5 px-2.5 text-small font-medium whitespace-nowrap text-muted transition-colors hover:bg-fill hover:text-ink disabled:pointer-events-none disabled:opacity-45 [&_svg]:h-3.5 [&_svg]:w-3.5",
        active && "bg-fill text-ink after:absolute after:inset-x-0 after:bottom-0 after:h-0.5 after:bg-signal",
        className,
      )}
      {...props}
    />
  );
}
