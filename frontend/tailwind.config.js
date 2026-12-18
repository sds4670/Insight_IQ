/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        accent: {
          DEFAULT: "#047857",
          hover: "#065f46",
        },
        // UI-3a design tokens (CSS variables defined in index.css, so a future
        // [data-theme="dark"] set can override them without touching this config).
        surface: {
          page: "var(--surface-page)",
          card: "var(--surface-card)",
        },
        ink: {
          primary: "var(--ink-primary)",
          secondary: "var(--ink-secondary)",
        },
        hairline: "var(--border-hairline)",
        gridline: "var(--gridline)",
        axis: "var(--axis)",
        delta: {
          up: "var(--delta-up)",
          down: "var(--delta-down)",
        },
        data: {
          1: "var(--data-1)",
          2: "var(--data-2)",
          3: "var(--data-3)",
          4: "var(--data-4)",
          5: "var(--data-5)",
          6: "var(--data-6)",
          7: "var(--data-7)",
          8: "var(--data-8)",
          other: "var(--data-other)",
        },
      },
      borderRadius: {
        card: "12px",
        control: "8px",
      },
      boxShadow: {
        subtle: "0 1px 2px rgba(0,0,0,0.04)",
      },
      fontFamily: {
        sans: ["InterVariable", "system-ui", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
      fontSize: {
        caption: ["12px", { lineHeight: "16px" }],
        body: ["14px", { lineHeight: "20px" }],
        "card-title": ["16px", { lineHeight: "22px" }],
        "section-title": ["20px", { lineHeight: "26px" }],
        "kpi-value": ["28px", { lineHeight: "34px" }],
        "page-title": ["32px", { lineHeight: "38px" }],
      },
    },
  },
  plugins: [],
};
