import type { Config } from "tailwindcss";

// Every colour, radius and font is a token from src/styles/tokens.css. The Product Designer's spec replaces the values; names stay.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    // The frame's widths (docs/design/spec-shell-control.md section 8): `sm` is where the tablet starts and `desk` where the desktop starts, the queries src/shell/band.ts reads
    // (band.test.ts holds the two to one another). Tailwind writes a screen's max form, `max-desk:`, as `not all and (min-width: 1100px)`, the exact complement of `desk:`, so a CSS
    // width between two whole pixels (a 125% display) is in one band, never in neither. The rest are Tailwind's defaults, in order.
    screens: { sm: "640px", md: "768px", lg: "1024px", desk: "1100px", xl: "1280px", "2xl": "1536px" },
    extend: {
      colors: {
        bg: "hsl(var(--bg) / <alpha-value>)",
        surface: "hsl(var(--surface) / <alpha-value>)",
        ink: "hsl(var(--ink) / <alpha-value>)",
        mute: "hsl(var(--mute) / <alpha-value>)",
        line: "hsl(var(--line) / <alpha-value>)",
        accent: "hsl(var(--accent) / <alpha-value>)",
        neg: "hsl(var(--neg) / <alpha-value>)",
        pos: "hsl(var(--pos) / <alpha-value>)",
        "surface-2": "hsl(var(--surface-2) / <alpha-value>)",
        "accent-ink": "hsl(var(--accent-ink) / <alpha-value>)",
        mid: "hsl(var(--mid) / <alpha-value>)",
        sea: "hsl(var(--sea) / <alpha-value>)",
        "notice-bg": "hsl(var(--notice-bg) / <alpha-value>)",
        "notice-ink": "hsl(var(--notice-ink) / <alpha-value>)",
        "notice-dot": "hsl(var(--notice-dot) / <alpha-value>)",
        ok: "hsl(var(--ok) / <alpha-value>)",
        "rail-bg": "hsl(var(--rail-bg) / <alpha-value>)",
        "rail-ink": "hsl(var(--rail-ink) / <alpha-value>)",
        "rail-on": "hsl(var(--rail-on) / <alpha-value>)",
        "rail-on-ink": "hsl(var(--rail-on-ink) / <alpha-value>)",
        "var-pv": "hsl(var(--var-pv) / <alpha-value>)",
        "var-demand": "hsl(var(--var-demand) / <alpha-value>)",
        // The look of docs/design/spec-shell-control.md: defined inside the frame only (src/styles/control.css).
        "accent-text": "hsl(var(--accent-text) / <alpha-value>)",
        "no-value": "hsl(var(--no-value) / <alpha-value>)",
        chip: "hsl(var(--chip) / <alpha-value>)",
        "chip-ink": "hsl(var(--chip-ink) / <alpha-value>)",
        // The scrim under a modal sheet carries its own alpha, so it takes no opacity modifier: bg-scrim.
        scrim: "hsl(var(--scrim))",
        "seq-0": "hsl(var(--seq-0) / <alpha-value>)",
        "seq-1": "hsl(var(--seq-1) / <alpha-value>)",
        "seq-2": "hsl(var(--seq-2) / <alpha-value>)",
        "seq-3": "hsl(var(--seq-3) / <alpha-value>)",
        "seq-4": "hsl(var(--seq-4) / <alpha-value>)",
      },
      fontFamily: { sans: ["var(--font-sans)"] },
      borderRadius: { card: "var(--radius-card)", ctl: "var(--radius-ctl)" },
      boxShadow: { float: "var(--shadow-float)" },
    },
  },
} satisfies Config;
