const color = (name) => `rgb(var(--${name}) / <alpha-value>)`

/** Colours are defined once, for light and dark, in src/index.css. @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './site.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ground: color('ground'),
        surface: color('surface'),
        sunken: color('sunken'),
        rule: color('rule'),
        ink: color('ink'),
        soft: color('soft'),
        petrol: color('petrol'),
        'on-petrol': color('on-petrol'),
        marigold: color('marigold'),
        go: color('go'),
        warn: color('warn'),
        stop: color('stop'),
        chart: color('chart'),
        console: color('console'),
        'console-ink': color('console-ink'),
      },
      fontFamily: {
        sans: ['"Instrument Sans Variable"', 'system-ui', 'sans-serif'],
        mono: ['"Martian Mono Variable"', 'ui-monospace', 'Consolas', 'monospace'],
      },
      fontSize: { code: ['0.8125rem', { lineHeight: '1.6' }] },
    },
  },
  plugins: [],
}
