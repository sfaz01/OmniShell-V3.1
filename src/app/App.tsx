import clsx from 'clsx'
import { Bookmark, History, MessageSquareText, MonitorCog, Settings2 } from 'lucide-react'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { ApiError, api, message } from '@/lib/api'
import type { AppState, Mode } from '@/lib/types'
import icon from '../icon.svg'
import { AskView } from './AskView'
import { Chat } from './chat'
import { HistoryView } from './HistoryView'
import { MODES } from './modes'
import { SettingsView } from './SettingsView'
import { SnippetsView } from './SnippetsView'
import { SystemView } from './SystemView'
import { useTheme } from './theme'

const VIEWS = {
  ask: { label: 'Ask', icon: MessageSquareText },
  computer: { label: 'This computer', icon: MonitorCog },
  history: { label: 'History', icon: History },
  snippets: { label: 'Snippets', icon: Bookmark },
  settings: { label: 'Settings', icon: Settings2 },
}
type View = keyof typeof VIEWS

const viewFromUrl = (): View => {
  const name = location.hash.slice(1)
  return name in VIEWS ? (name as View) : 'ask'
}

export function App() {
  const [state, setState] = useState<AppState | null>(null)
  const [problem, setProblem] = useState<Error | null>(null)
  const [view, setView] = useState<View>(viewFromUrl)
  const [theme, setTheme] = useTheme()
  const [chat] = useState(() => new Chat())
  useEffect(() => chat.configure(state?.settings ?? null), [chat, state])

  useEffect(() => {
    api<AppState>('GET', '/state').then(setState, setProblem)
    const onHash = () => setView(viewFromUrl())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const go = (next: View) => {
    location.hash = next
  }

  if (problem) return <Unavailable problem={problem} />
  if (!state) return null
  return (
    <div className="flex h-full flex-col-reverse md:flex-row">
      <Sidebar view={view} state={state} chat={chat} onMode={(mode) => api<AppState>('PUT', '/settings', { mode }).then(setState, setProblem)} />
      <main className={clsx('min-h-0 min-w-0 flex-1', view !== 'ask' && 'overflow-y-auto')}>
        {view === 'ask' && <AskView chat={chat} state={state} openSettings={() => go('settings')} />}
        {view === 'computer' && (
          <SystemView
            state={state}
            ask={(text) => {
              go('ask')
              void chat.send(text)
            }}
          />
        )}
        {view === 'history' && (
          <HistoryView
            review={(command, query) => {
              go('ask')
              void chat.direct(command, query, true)
            }}
          />
        )}
        {view === 'snippets' && (
          <SnippetsView
            state={state}
            offer={(step, query) => {
              go('ask')
              chat.offer(step, query)
            }}
          />
        )}
        {view === 'settings' && <SettingsView state={state} onChange={setState} theme={theme} setTheme={setTheme} />}
      </main>
    </div>
  )
}

function Sidebar({ view, state, chat, onMode }: { view: View; state: AppState; chat: Chat; onMode: (mode: Mode) => void }) {
  useSyncExternalStore(chat.subscribe, chat.get)
  const mode = state.settings.mode
  return (
    <div className="flex shrink-0 flex-col border-t border-rule bg-sunken md:w-56 md:border-r md:border-t-0 md:p-4">
      <p className="mb-6 hidden items-center gap-2.5 text-lg font-semibold tracking-tight md:flex">
        <img src={icon} alt="" className="size-7" />
        OmniShell
      </p>
      <nav aria-label="Main" className="flex md:flex-col md:gap-1">
        {(Object.keys(VIEWS) as View[]).map((name) => {
          const { label, icon: Icon } = VIEWS[name]
          return (
            <a
              key={name}
              href={`#${name}`}
              aria-current={view === name ? 'page' : undefined}
              className={clsx(
                'relative flex min-h-14 flex-1 flex-col items-center justify-center gap-1 text-center text-xs md:min-h-10 md:flex-none md:flex-row md:justify-start md:gap-3 md:rounded-md md:px-3 md:text-base',
                view === name ? 'bg-surface font-semibold' : 'text-soft hover:text-ink',
              )}
            >
              <Icon size={18} aria-hidden />
              {name === 'computer' ? <><span className="hidden md:inline">{label}</span><span className="md:hidden">Computer</span></> : label}
              {name === 'ask' && chat.running && view !== 'ask' && (
                <span role="img" aria-label="A command is running" className="absolute right-3 top-3 size-2.5 rounded-full bg-marigold md:top-auto" />
              )}
            </a>
          )
        })}
      </nav>
      <div className="mt-auto hidden md:block">
        <label className="block text-sm text-soft">
          Mode
          <select className={clsx('field mt-1 text-base', mode === 'god' && 'border-stop font-semibold text-stop')} value={mode} onChange={(event) => onMode(event.target.value as Mode)}>
            {(Object.keys(MODES) as Mode[]).map((name) => (
              <option key={name} value={name}>{MODES[name].label}</option>
            ))}
          </select>
        </label>
        <p className="mt-2 text-sm leading-snug text-soft">{MODES[mode].detail}</p>
      </div>
    </div>
  )
}

function Unavailable({ problem }: { problem: Error }) {
  const locked = problem instanceof ApiError && problem.status === 401
  return (
    <main className="mx-auto flex h-full max-w-lg flex-col justify-center px-6">
      <img src={icon} alt="" className="mb-6 size-12" />
      <h1 className="text-3xl font-semibold tracking-tight">{locked ? 'This link has expired' : 'OmniShell is not running'}</h1>
      <p className="mt-3 text-lg text-soft">
        {locked
          ? 'For your safety, the dashboard opens only from the link OmniShell prints. In a terminal, run:'
          : `${message(problem)}`}
      </p>
      {locked && <code className="mt-4 rounded-md bg-console px-4 py-3 font-mono text-console-ink">omni web</code>}
    </main>
  )
}
