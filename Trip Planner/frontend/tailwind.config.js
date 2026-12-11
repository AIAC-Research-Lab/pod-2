/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ivory: "#f7f5ef",
        forest: "#163b31",
        moss: "#78936b",
        sand: "#e9e3d5",
      },
      fontFamily: {
        display: ["Georgia", "serif"],
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
      },
      boxShadow: {
        soft: "0 14px 40px rgba(27, 47, 39, 0.08)",
      },
    },
  },
  plugins: [],
};
