/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        studio: {
          950: "#0b0e14",
          900: "#11151f",
          850: "#161b28",
          800: "#1d2333",
          700: "#2a3247",
          600: "#3b4664",
          400: "#7c8bb0",
          300: "#a7b4d6",
          100: "#e8ecf6",
        },
        ember: {
          500: "#ff5d1f",
          400: "#ff7a3d",
          600: "#e04a12",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "Consolas", "monospace"],
      },
      boxShadow: {
        glow: "0 0 24px rgba(255, 93, 31, 0.25)",
      },
    },
  },
  plugins: [],
};
