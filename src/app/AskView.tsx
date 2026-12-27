import { ArrowUp, Eye, RotateCcw } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react'
import { shortPath } from '@/lib/format'
import type { AppState } from '@/lib/types'
import { Answer } from './Answer'
import type { Chat, Item } from './chat'
import { Button, Notice } from './controls'
import { PlanView } from './StepCard'

const SUGGESTIONS: Record<AppState['platform']['system'], string[]> = {
  windows: [
    'How much space is left on my drives?',
    'What is using the most memory right now?',
    'Find files over 500 MB in my Downloads folder',
    'Update all my apps with winget',
    'Show which programs start with Windows',
  ],
  linux: [
    'How much disk space is left?',
    'What is using the most memory right now?',
    'Find files over 500 MB in my home folder',
    'Update my system and clean the package cache',
    'Did any services fail to start?',
  ],
  macos: [
    'How much disk space is left?',
    'What is using the most memory right now?',
    'Find files over 500 MB in my home folder',
    'Update everything I installed with Homebrew',
    'Which program is using port 3000?',
  ],
}

export function AskView({ chat, state, openSettings }: { chat: Chat; state: AppState; openSettings: () => void }) {
  const { items, thinking, cwd } = useSyncExternalStore(chat.subscribe, chat.get)
  const scroller = useRef<HTMLDivElement>(null)
  const following = useRef(true)
  const count = items.length

  // New content brings the view along, until the reader scrolls away themselves.
  useLayoutEffect(() => {
    following.current = true
  }, [count, thinking])
  useLayoutEffect(() => {
    if (following.current && scroller.current) reveal(scroller.current)
  }, [items, thinking])

  const running = items.some((item) => item.kind === 'plan' && item.steps.some((s) => s.status === 'running'))
  const folder = shortPath(cwd || state.platform.home, state.platform.home, state.platform.separator)

  return (
    <div className="flex h-full flex-col">
      <div
        ref={scroller}
        className="min-h-0 flex-1 overflow-y-auto"
        onWheel={() => (following.current = false)}
        onTouchMove={() => (following.current = false)}
      >
        <div className="mx-auto w-full max-w-4xl px-4 py-6 sm:px-8 sm:py-10">
          {items.length === 0 ? (
            <Welcome state={state} onPick={(text) => void chat.send(text)} openSettings={openSettings} />
          ) : (
            <div className="space-y-6" data-transcript>
              {items.map((item) => (
                <div key={item.id} data-request={item.kind === 'request' || undefined}>
                  <Entry item={item} chat={chat} busy={running || thinking !== null} openSettings={openSettings} />
                </div>
              ))}
              {thinking && (
                <p role="status" className="flex items-center gap-4 text-soft">
                  <span className="travel relative size-6 rounded-full bg-marigold" aria-hidden />
                  {thinking}
                </p>
              )}
            </div>
          )}
        </div>
      </div>
      <Composer
        folder={folder}
        disabled={thinking !== null}
        onSend={(text) => void chat.send(text)}
        history={items.flatMap((item) => (item.kind === 'request' ? [item.text] : []))}
        onStartOver={items.length && !running ? () => chat.startOver() : undefined}
      />
    </div>
  )
}

/**
 * Scroll just far enough to show what matters now: the running step, or else the newest
 * entry. Something taller than the view is shown from its top, together with the request
 * it belongs to.
 */
function reveal(view: HTMLElement) {
  const last = view.querySelector('[data-transcript]')?.lastElementChild
  const target = view.querySelector('[data-running]') ?? last
  if (!target) return
  const before = target === last ? target.previousElementSibling : null
  const top = (before?.hasAttribute('data-request') ? before : target).getBoundingClientRect().top
  const box = view.getBoundingClientRect()
  const missing = target.getBoundingClientRect().bottom + 24 - box.bottom
  const room = top - 8 - box.top
  view.scrollTop += room < 0 ? room : Math.min(Math.max(missing, 0), room)
}

function Entry({ item, chat, busy, openSettings }: { item: Item; chat: Chat; busy: boolean; openSettings: () => void }) {
  switch (item.kind) {
    case 'request':
      return <h2 className="whitespace-pre-wrap pt-4 text-xl font-semibold leading-snug [overflow-wrap:anywhere]">{item.text}</h2>
    case 'look':
      return (
        <details className="group text-soft">
          <summary className="flex cursor-pointer list-none items-center gap-4">
            <Eye size={18} className="mx-[3px] shrink-0" aria-hidden />
            <span className="min-w-0 truncate">
              Looked at <code className="font-mono text-code">{item.command}</code>
            </span>
          </summary>
          <pre className="mt-2 max-h-72 overflow-auto rounded-md bg-console px-4 py-3 font-mono text-xs leading-relaxed text-console-ink sm:ml-10">
            {item.output || 'No output'}
          </pre>
        </details>
      )
    case 'answer':
      return <Answer text={item.text} />
    case 'error':
      return <Notice>{item.text}</Notice>
    case 'setup':
      return (
        <Notice tone="warn">
          OmniShell needs an AI provider before it can answer.{' '}
          <button type="button" className="font-semibold underline underline-offset-2" onClick={openSettings}>
            Set one up
          </button>
        </Notice>
      )
    case 'plan':
      return <PlanView plan={item} chat={chat} busy={busy} />
  }
}

function Welcome({ state, onPick, openSettings }: { state: AppState; onPick: (text: string) => void; openSettings: () => void }) {
  return (
    <div className="pt-2 sm:pt-10">
      <h1 className="max-w-[18ch] text-4xl font-semibold leading-[1.05] tracking-tight sm:text-5xl">
        What do you need done on this computer?
      </h1>
      <p className="mt-4 max-w-[60ch] text-lg text-soft">
        Say it in your own words. You see every command before it runs, and if one fails, OmniShell works out why.
      </p>
      {state.problem ? (
        <div className="mt-8 flex flex-wrap items-center gap-4 border-l-4 border-marigold bg-surface px-4 py-4">
          <p className="mr-auto">First, choose the AI that OmniShell should use.</p>
          <Button kind="primary" onClick={openSettings}>Set up OmniShell</Button>
        </div>
      ) : (
        <ul className="mt-8 border-t border-rule">
          {SUGGESTIONS[state.platform.system].map((text) => (
            <li key={text} className="border-b border-rule">
              <button
                type="button"
                onClick={() => onPick(text)}
                className="w-full py-3 text-left transition-colors hover:bg-surface hover:px-3 focus-visible:px-3"
              >
                {text}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Composer({ folder, disabled, onSend, onStartOver, history }: {
  folder: string
  disabled: boolean
  onSend: (text: string) => void
  onStartOver?: () => void
  history: string[]
}) {
  const [text, setText] = useState('')
  const [recall, setRecall] = useState<number | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)

  useLayoutEffect(() => {
    const el = input.current!
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`
  }, [text])

  // Start typing anywhere, or press /, to write a request.
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement
      if (event.key !== '/' || event.ctrlKey || event.metaKey || target.closest('input, textarea, select')) return
      event.preventDefault()
      input.current?.focus()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  function submit() {
    if (!text.trim() || disabled) return
    onSend(text)
    setText('')
    setRecall(null)
  }

  function step(direction: -1 | 1) {
    const next = (recall ?? history.length) + direction
    if (next < 0 || next > history.length) return
    setRecall(next)
    setText(history[next] ?? '')
  }

  const direct = text.startsWith('!')
  return (
    <div className="border-t border-rule bg-ground px-4 pb-4 pt-3 sm:px-8">
      <form
        className="mx-auto max-w-4xl"
        onSubmit={(event) => {
          event.preventDefault()
          submit()
        }}
      >
        <div className="flex items-end gap-2 rounded-lg border-2 border-petrol bg-surface p-2 pl-4">
          <textarea
            ref={input}
            rows={1}
            autoFocus
            aria-label="Your request"
            placeholder="Ask for anything, or start with ! to run a command yourself"
            className={`max-h-[200px] min-h-9 flex-1 resize-none bg-transparent py-1.5 outline-none placeholder:text-soft ${direct ? 'font-mono text-code' : ''}`}
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                submit()
              } else if (event.key === 'ArrowUp' && (text === '' || recall !== null)) {
                event.preventDefault()
                step(-1)
              } else if (event.key === 'ArrowDown' && recall !== null) {
                event.preventDefault()
                step(1)
              }
            }}
          />
          <Button kind="primary" type="submit" disabled={disabled || !text.trim()} className="size-9 !px-0" aria-label={direct ? 'Run command' : 'Send'}>
            <ArrowUp size={18} aria-hidden />
          </Button>
        </div>
        <div className="mt-2 flex min-h-9 items-center justify-between gap-3 text-sm text-soft">
          <span className="min-w-0 truncate">
            Working in <span className="font-mono text-xs">{folder}</span>
          </span>
          {onStartOver && (
            <Button onClick={onStartOver} className="shrink-0">
              <RotateCcw size={14} aria-hidden /> Start over
            </Button>
          )}
        </div>
      </form>
    </div>
  )
}
