import { useEffect, useState } from 'react'

export const THEMES = { system: 'Same as the system', light: 'Light', dark: 'Dark' }
export type Theme = keyof typeof THEMES

const KEY = 'omnishell-theme'
const system = matchMedia('(prefers-color-scheme: dark)')

export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(() => {
    const saved = localStorage.getItem(KEY)
    return saved && saved in THEMES ? (saved as Theme) : 'system'
  })
  useEffect(() => {
    localStorage.setItem(KEY, theme)
    const apply = () => {
      const dark = theme === 'dark' || (theme === 'system' && system.matches)
      document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    }
    apply()
    system.addEventListener('change', apply)
    return () => system.removeEventListener('change', apply)
  }, [theme])
  return [theme, setTheme]
}
