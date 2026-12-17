/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        vigil: {
          orange: "#C66A32",
          orangeHover: "#B25B26",
          brown: "#75452F",
          amber: "#E9A36B",
          ivory: "#F8F3ED",
          espresso: "#29221E",
          muted: "#8B7B70",
          border: "#EAE0D6",
          healthy: "#27865B",
          warning: "#E6A23C",
          critical: "#D94B43",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      boxShadow: {
        soft: "0 4px 20px -2px rgba(117, 69, 47, 0.06), 0 1px 4px rgba(41, 34, 30, 0.04)",
        card: "0 10px 30px -10px rgba(117, 69, 47, 0.08)",
      },
    },
  },
  plugins: [],
};
