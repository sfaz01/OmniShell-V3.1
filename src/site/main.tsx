import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../index.css'
import { Site } from './Site'

const dark = matchMedia('(prefers-color-scheme: dark)')
const apply = () => (document.documentElement.dataset.theme = dark.matches ? 'dark' : 'light')
apply()
dark.addEventListener('change', apply)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Site />
  </StrictMode>,
)
