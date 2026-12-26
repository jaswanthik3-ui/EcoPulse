/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        forest: {
          950: '#052b18',
          900: '#093f24',
          800: '#0c512f',
          700: '#10663b',
        },
        eco: {
          50: '#effbf3',
          100: '#d8f5e2',
          200: '#b3ebc8',
          300: '#7fdaa3',
          400: '#45c57a',
          500: '#1faa59',
          600: '#168d48',
          700: '#13703b',
          800: '#115830',
          900: '#0e4828',
          950: '#052915',
        },
      },
      fontFamily: {
        sans: ['Plus Jakarta Sans', 'Inter', 'system-ui', '-apple-system', 'sans-serif'],
      },
      boxShadow: {
        card: '0 8px 24px -8px rgba(12, 81, 47, 0.08), 0 2px 6px rgba(12, 81, 47, 0.04)',
        soft: '0 12px 32px -12px rgba(12, 81, 47, 0.14)',
        glow: '0 0 0 3px rgba(31, 170, 89, 0.18)',
      },
      borderRadius: {
        card: '20px',
      },
    },
  },
  plugins: [],
};
