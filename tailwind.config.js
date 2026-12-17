import forms from '@tailwindcss/forms';
import containerQueries from '@tailwindcss/container-queries';

/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx,ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        'navy': {
          950: '#041024',
          900: '#0A1E3D',
          800: '#0F294E',
          700: '#163A6B',
          600: '#1E4E8C',
          100: '#E6EEF8',
          50: '#F2F6FC',
        },
        'success': '#0D7A5F',
        'on-success': '#FFFFFF',
        'success-container': '#D1FAE5',
        'on-success-container': '#064E3B',

        'warning': '#B45309',
        'on-warning': '#FFFFFF',
        'warning-container': '#FEF3C7',
        'on-warning-container': '#78350F',

        'accent': '#0F294E',
        'accent-bright': '#1E4E8C',
        'light-surface': '#F4F7FB',
      },
      borderRadius: {
        'sm': '6px',
        'DEFAULT': '8px',
        'md': '12px',
        'lg': '16px',
        'xl': '20px',
        'full': '9999px',
      },
      fontFamily: {
        'display': ['"Wix Madefor Display"', 'system-ui', 'sans-serif'],
        'headline': ['"Wix Madefor Display"', 'system-ui', 'sans-serif'],
        'title': ['"Instrument Sans"', 'system-ui', 'sans-serif'],
        'body': ['"Instrument Sans"', 'system-ui', 'sans-serif'],
        'label': ['"Instrument Sans"', 'system-ui', 'sans-serif'],
        'mono': ['"Spline Sans Mono"', 'monospace'],
      },
      boxShadow: {
        'card': '0 1px 3px rgba(10, 30, 61, 0.06), 0 8px 24px -6px rgba(10, 30, 61, 0.08)',
      },
    },
  },
  plugins: [forms, containerQueries],
};
