/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./index.html", "./src/**/*.{js,html}"],
  theme: {
    extend: {
      colors: {
        bg: "#100a0c",
        panel: "#191012",
        "panel-2": "#241619",
        accent: "#c31f2e",
        "accent-deep": "#7a1420",
        gold: "#cba24e",
        ink: "#f0eae7",
        "ink-dim": "#9d9092",
        line: "#3a2429",
      },
      fontFamily: {
        sans: ["Segoe UI", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
