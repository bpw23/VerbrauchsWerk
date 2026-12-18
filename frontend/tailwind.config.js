/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#152239",
        muted: "#77849a",
        brand: "#287d69",
        canvas: "#f5f7fb",
      },
      boxShadow: {
        card: "0 10px 35px rgba(27, 44, 71, .06)",
      },
    },
  },
  plugins: [],
};
