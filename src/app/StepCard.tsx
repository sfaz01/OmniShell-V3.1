import clsx from 'clsx'
import { Bookmark, Check, CircleSlash, Info, Minus, Pencil, Play, RotateCw, ShieldAlert, SkipForward, Square, TriangleAlert, Wrench, X } from 'lucide-react'
import { useEffect, useId, useState, type FormEvent } from 'react'
import { api, message } from '@/lib/api'
import { duration } from '@/lib/format'
import type { Risk } from '@/lib/types'
import { Answer } from './Answer'
import type { Chat, Plan, Step } from './chat'
import { Action, Button, CopyButton } from './controls'
import { Terminal } from './Terminal'

const RISK: Partial<Record<Risk, { style: string; icon: typeof Info }>> = {
  caution: { style: 'text-warn', icon: TriangleAlert },
  danger: { style: 'text-stop', icon: ShieldAlert },
  blocked: { style: 'text-stop', icon: CircleSlash },
}

const STATUS_LABEL: Record<Step['status'], string> = {
  waiting: 'Not run yet',
  running: 'Running',
  done: 'Finished',
  failed: 'Failed',
  stopped: 'Stopped',
  skipped: 'Skipped',
}

/** The stop on the line: its shape and colour show the state. */
function Stop({ step, current }: { step: Step; current: boolean }) {
  const { status } = step
  return (
    <span
      role="img"
      aria-label={STATUS_LABEL[status]}
      className={clsx(
        'relative z-10 flex size-6 items-center justify-center rounded-full border-[3px]',
        status === 'done' && 'border-go bg-go text-surface',
        status === 'failed' && 'border-stop bg-stop text-surface',
        status === 'running' && 'travel border-marigold bg-marigold',
        (status === 'stopped' || status === 'skipped') && 'border-soft bg-soft text-surface',
        status === 'waiting' && (current ? 'border-marigold bg-surface' : 'border-rule bg-surface'),
      )}
    >
      {status === 'done' && <Check size={13} strokeWidth={4} aria-hidden />}
      {status === 'failed' && <X size={13} strokeWidth={4} aria-hidden />}
      {(status === 'stopped' || status === 'skipped') && <Minus size={13} strokeWidth={4} aria-hidden />}
    </span>
  )
}

export function PlanView({ plan, chat, busy }: { plan: Plan; chat: Chat; busy: boolean }) {
  const next = plan.steps.find((step) => step.status === 'waiting')
  const failed = plan.steps.some((step) => step.status === 'failed')
  const active = plan.steps.some((step) => step.status === 'running')
  if (!plan.steps.length) return null
  return (
    <ol className="relative">
      {plan.steps.map((step, index) => (
        <li key={step.id} className="relative grid grid-cols-[1.5rem_minmax(0,1fr)] gap-x-3 pb-5 last:pb-0 sm:gap-x-4">
          {index < plan.steps.length - 1 && (
            <span
              aria-hidden
              className={clsx(
                'absolute bottom-[-0.9rem] left-[0.625rem] top-[1.1rem] w-1',
                step.status === 'done' ? 'bg-go' : 'bg-rule',
              )}
            />
          )}
          <div className="pt-3">
            <Stop step={step} current={step === next && !active} />
          </div>
          <StepCard
            step={step}
            plan={plan}
            chat={chat}
            busy={busy}
            current={step === next && !active}
            more={step === next && plan.steps.filter((s) => s.status === 'waiting').length > 1 && !failed}
          />
        </li>
      ))}
    </ol>
  )
}

function StepCard({ step, plan, chat, current, more, busy }: {
  step: Step
  plan: Plan
  chat: Chat
  current: boolean
  more: boolean
  busy: boolean
}) {
  const [panel, setPanel] = useState<'edit' | 'save' | null>(null)
  const [explanation, setExplanation] = useState<string | null>(null)
  const [explaining, setExplaining] = useState(false)
  const risk = RISK[step.assessment.risk]
  const blocked = step.decision === 'block'
  const waiting = step.status === 'waiting'
  const finished = step.status === 'done' || step.status === 'failed' || step.status === 'stopped'
  const run = (options = {}) => void chat.run(plan.id, step.id, options)

  async function explain() {
    setExplaining(true)
    try {
      setExplanation((await api<{ text: string }>('POST', '/explain', { command: step.command })).text)
    } catch (error) {
      setExplanation(message(error))
    } finally {
      setExplaining(false)
    }
  }

  // Only the step that needs attention gets a full row of buttons.
  const compact = !(waiting && current && !blocked) && step.status !== 'running' && (step.status !== 'failed' || !!plan.fixed)
  const actions = (
    <>
      {waiting && current && !blocked && (
        <Action kind="primary" icon={<Play size={15} aria-hidden />} label="Run" onClick={() => run()} disabled={busy} />
      )}
      {more && !blocked && <Button onClick={() => run({ rest: true })} disabled={busy}>Run all</Button>}
      {step.status === 'running' && (
        <Action icon={<Square size={14} aria-hidden />} label="Stop" onClick={() => step.runId && chat.stop(step.runId)} />
      )}
      {step.status === 'failed' && step.runId && !plan.fixed && (
        <Action kind="primary" icon={<Wrench size={15} aria-hidden />} label="Find a fix" onClick={() => chat.fix(plan.id, step.id)} disabled={busy} />
      )}
      {finished && !blocked && (
        <Action compact={compact} icon={<RotateCw size={15} aria-hidden />} label="Run again" onClick={() => run()} disabled={busy} />
      )}
      {waiting && <Action compact={compact} icon={<Pencil size={14} aria-hidden />} label="Edit" onClick={() => setPanel('edit')} />}
      {waiting && more && (
        <Action icon={<SkipForward size={15} aria-hidden />} label="Skip" onClick={() => chat.skip(plan.id, step.id)} />
      )}
      {!explanation && step.status !== 'running' && (
        <Action compact={compact} icon={<Info size={15} aria-hidden />} label={explaining ? 'Explaining…' : 'Explain'} onClick={explain} disabled={explaining} />
      )}
      <CopyButton compact={compact} text={step.command} />
      {step.status !== 'running' && (
        <Action compact={compact} icon={<Bookmark size={15} aria-hidden />} label="Save" onClick={() => setPanel(panel === 'save' ? null : 'save')} />
      )}
    </>
  )

  return (
    <div
      data-running={step.status === 'running' || undefined}
      className={clsx(
        'min-w-0 rounded-lg border bg-surface transition-colors',
        current && !blocked ? 'border-marigold' : 'border-rule',
        step.status === 'skipped' && 'opacity-60',
      )}
    >
      <div className="space-y-2 px-4 py-3">
        {panel === 'edit' ? (
          <EditCommand step={step} onDone={() => setPanel(null)} onSave={(text) => chat.edit(plan.id, step.id, text)} />
        ) : (
          <div className="sm:flex sm:items-start sm:gap-3">
            <code className="block min-w-0 flex-1 whitespace-pre-wrap font-mono text-code font-medium [overflow-wrap:anywhere]">
              {step.command}
            </code>
            {compact && (
              <div className="-mb-1 -ml-2.5 mt-1 flex shrink-0 items-center sm:-mr-2 sm:-mt-1.5 sm:ml-0">
                {finished && step.durationMs !== undefined && (
                  <span className="order-last ml-auto px-2 text-sm tabular-nums text-soft sm:order-first">
                    {step.status === 'stopped' ? 'Stopped' : duration(step.durationMs)}
                  </span>
                )}
                {actions}
              </div>
            )}
          </div>
        )}
        {step.explanation && <p className="max-w-[70ch] text-soft"><InlineCode text={step.explanation} /></p>}
        {risk &&
          step.assessment.reasons.map((reason) => (
            <p key={reason} className={clsx('flex items-start gap-1.5 font-medium', risk.style)}>
              <risk.icon size={17} className="mt-0.5 shrink-0" aria-hidden />
              {reason}
            </p>
          ))}
        {blocked && <p className="font-medium">OmniShell will not run this command.</p>}
        {step.error && <p role="alert" className="font-medium text-stop">{step.error}</p>}
        {explanation && (
          <div className="border-t border-rule pt-3">
            <Answer text={explanation} />
          </div>
        )}
      </div>

      {step.output && (
        <div className="space-y-2 px-2 pb-2">
          <Terminal buffer={step.output} version={step.version} />
          {step.status === 'running' && step.runId && <Reply step={step} chat={chat} />}
        </div>
      )}

      {panel === 'save' && <SaveSnippet command={step.command} description={plan.query} onDone={() => setPanel(null)} />}

      {step.confirming ? (
        <div className="flex flex-wrap items-center gap-2 border-t border-rule px-3 py-2" role="alertdialog" aria-label="Confirm">
          <p className="mr-auto pl-1 font-medium">This cannot be undone. Run it?</p>
          <Button onClick={() => chat.cancelConfirm(plan.id, step.id)}>Cancel</Button>
          <Button kind="danger" autoFocus onClick={() => run({ confirmed: true })}>Yes, run it</Button>
        </div>
      ) : (
        !compact && panel !== 'edit' && (
          <div className="flex flex-wrap items-center gap-1 border-t border-rule px-2 py-1.5">
            {actions}
            {step.status === 'failed' && step.durationMs !== undefined && (
              <span className="ml-auto px-2 text-sm tabular-nums text-soft">
                Exit code {step.exitCode} after {duration(step.durationMs)}
              </span>
            )}
          </div>
        )
      )}
    </div>
  )
}

/** The model writes `code` in explanations. */
function InlineCode({ text }: { text: string }) {
  return text.split(/(`[^`]+`)/).map((part, i) =>
    i % 2 ? <code key={i} className="rounded bg-sunken px-1 font-mono text-[0.85em] text-ink">{part.slice(1, -1)}</code> : part,
  )
}

function EditCommand({ step, onSave, onDone }: { step: Step; onSave: (text: string) => Promise<void>; onDone: () => void }) {
  const [text, setText] = useState(step.command)
  const [error, setError] = useState('')
  async function save(event?: FormEvent) {
    event?.preventDefault()
    try {
      await onSave(text)
      onDone()
    } catch (failure) {
      setError(message(failure))
    }
  }
  return (
    <form onSubmit={save} className="space-y-2">
      <textarea
        autoFocus
        aria-label="Command"
        spellCheck={false}
        rows={Math.min(12, text.split('\n').length + 1)}
        className="field font-mono text-code"
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Escape') onDone()
          if (event.key === 'Enter' && !event.shiftKey) {
            event.preventDefault()
            void save()
          }
        }}
      />
      {error && <p role="alert" className="text-stop">{error}</p>}
      <div className="flex gap-1">
        <Button kind="primary" type="submit">Save changes</Button>
        <Button onClick={onDone}>Cancel</Button>
      </div>
    </form>
  )
}

/** Type into a running command that asks something. */
function Reply({ step, chat }: { step: Step; chat: Chat }) {
  const [text, setText] = useState('')
  const [waited, setWaited] = useState(false)
  const lines = step.output?.lines ?? []
  const last = (lines[lines.length - 1] ?? []).map((segment) => segment.text).join('')
  const secret = /pass(word|phrase|code)|\bPIN\b/i.test(last)

  // Offer the box only once the command has gone quiet, so it does not flash by.
  useEffect(() => {
    const timer = setTimeout(() => setWaited(true), 700)
    return () => clearTimeout(timer)
  }, [])
  if (!waited) return null
  return (
    <form
      className="flex gap-2 px-1 pb-1"
      onSubmit={(event) => {
        event.preventDefault()
        void chat.type(step.runId!, text + '\n')
        setText('')
      }}
    >
      <input
        className="field font-mono text-code"
        type={secret ? 'password' : 'text'}
        autoComplete="off"
        aria-label="Reply to the command"
        placeholder={secret ? 'Password' : 'If it asks something, reply here'}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <Button type="submit">Send</Button>
    </form>
  )
}

export function SaveSnippet({ command, description, onDone }: { command: string; description: string; onDone: () => void }) {
  const [name, setName] = useState('')
  const [note, setNote] = useState('')
  const [saved, setSaved] = useState(false)
  const id = useId()
  return (
    <form
      className="flex flex-wrap items-center gap-2 border-t border-rule px-4 py-3"
      onSubmit={async (event) => {
        event.preventDefault()
        try {
          await api('PUT', `/snippets/${encodeURIComponent(name.trim())}`, { command, description: description.slice(0, 200) })
          setSaved(true)
          setTimeout(onDone, 1200)
        } catch (error) {
          setNote(message(error))
        }
      }}
    >
      <label htmlFor={id}>Snippet name</label>
      <input id={id} autoFocus required className="field w-auto flex-1" placeholder="clean-build" value={name} onChange={(e) => setName(e.target.value)} />
      <Button kind="primary" type="submit" disabled={saved}>{saved ? 'Saved' : 'Save snippet'}</Button>
      <Button onClick={onDone}>Cancel</Button>
      {note && <p role="alert" className="w-full text-stop">{note}</p>}
    </form>
  )
}
