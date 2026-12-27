import clsx from 'clsx'
import { Bookmark, Check, ChevronRight, Minus, Play, Trash2, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, message } from '@/lib/api'
import { duration, when } from '@/lib/format'
import type { HistoryEntry } from '@/lib/types'
import { Button, CopyButton, Notice, Page } from './controls'
import { SaveSnippet } from './StepCard'

const PAGE = 50
interface Stats {
  total: number
  success: number
  failed: number
  success_rate: number | null
}

export function HistoryView({ review }: { review: (command: string, query: string) => void }) {
  const [entries, setEntries] = useState<HistoryEntry[] | null>(null)
  const [stats, setStats] = useState<Stats | null>(null)
  const [search, setSearch] = useState('')
  const [failedOnly, setFailedOnly] = useState(false)
  const [more, setMore] = useState(false)
  const [error, setError] = useState('')
  const [clearing, setClearing] = useState(false)
  const latest = useRef(0)

  const load = useCallback(
    async (before?: number) => {
      const request = ++latest.current
      const query = new URLSearchParams({ search, limit: String(PAGE), status: failedOnly ? 'failed' : '' })
      if (before) query.set('before', String(before))
      try {
        const data = await api<{ entries: HistoryEntry[]; stats: Stats }>('GET', `/history?${query}`)
        if (request !== latest.current) return
        setEntries((old) => (before && old ? [...old, ...data.entries] : data.entries))
        setStats(data.stats)
        setMore(data.entries.length === PAGE)
        setError('')
      } catch (failure) {
        if (request === latest.current) setError(message(failure))
      }
    },
    [search, failedOnly],
  )

  useEffect(() => {
    const timer = setTimeout(() => void load(), search ? 200 : 0)
    return () => clearTimeout(timer)
  }, [load, search])

  return (
    <Page
      title="History"
      actions={
        stats?.total ? (
          clearing ? (
            <span className="flex items-center gap-2">
              Delete all {stats.total.toLocaleString()} entries?
              <Button onClick={() => setClearing(false)}>Cancel</Button>
              <Button
                kind="danger"
                onClick={async () => {
                  await api('DELETE', '/history').catch((failure) => setError(message(failure)))
                  setClearing(false)
                  void load()
                }}
              >
                Delete all
              </Button>
            </span>
          ) : (
            <Button onClick={() => setClearing(true)}>
              <Trash2 size={15} aria-hidden /> Delete all
            </Button>
          )
        ) : undefined
      }
    >
      <div className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-3">
        <input
          type="search"
          className="field max-w-sm flex-1"
          placeholder="Search commands and requests"
          aria-label="Search history"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <label className="flex min-h-9 items-center gap-2">
          <input type="checkbox" className="size-4 accent-petrol" checked={failedOnly} onChange={(event) => setFailedOnly(event.target.checked)} />
          Only failed
        </label>
        {stats && stats.success_rate !== null && (
          <span className="ml-auto text-soft">
            {stats.total.toLocaleString()} commands, {stats.success_rate}% succeeded
          </span>
        )}
      </div>
      {error && <Notice>{error}</Notice>}
      {entries?.length === 0 && (
        <p className="py-10 text-soft">
          {search || failedOnly ? 'Nothing matches.' : 'Commands you run here or in the terminal show up in this list.'}
        </p>
      )}
      <ul className="border-t border-rule">
        {entries?.map((entry) => (
          <Entry
            key={entry.id}
            entry={entry}
            review={review}
            onDeleted={() => setEntries((old) => old!.filter((e) => e.id !== entry.id))}
          />
        ))}
      </ul>
      {more && entries && (
        <div className="mt-4">
          <Button onClick={() => void load(entries[entries.length - 1].id)}>Show older commands</Button>
        </div>
      )}
    </Page>
  )
}

function Mark({ status }: { status: string }) {
  const [style, Icon, label] =
    status === 'success'
      ? (['text-go', Check, 'Succeeded'] as const)
      : status === 'failed'
        ? (['text-stop', X, 'Failed'] as const)
        : (['text-soft', Minus, 'Not run or stopped'] as const)
  return <Icon size={18} strokeWidth={3} className={clsx('shrink-0', style)} role="img" aria-label={label} />
}

function Entry({ entry, review, onDeleted }: {
  entry: HistoryEntry
  review: (command: string, query: string) => void
  onDeleted: () => void
}) {
  const [open, setOpen] = useState(false)
  const [output, setOutput] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (!open || output !== null) return
    api<HistoryEntry>('GET', `/history/${entry.id}`)
      .then((full) => setOutput(full.output ?? ''))
      .catch((failure) => setOutput(message(failure)))
  }, [open, output, entry.id])

  return (
    <li className="border-b border-rule">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center gap-3 py-2.5 text-left hover:bg-surface">
        <ChevronRight size={16} aria-hidden className={clsx('shrink-0 text-soft transition-transform', open && 'rotate-90')} />
        <Mark status={entry.status} />
        <span className="min-w-0 flex-1">
          <code className="block truncate font-mono text-code">{entry.command}</code>
          {entry.query && entry.query !== entry.command && <span className="block truncate text-sm text-soft">{entry.query}</span>}
        </span>
        <time className="shrink-0 text-sm tabular-nums text-soft" dateTime={entry.timestamp}>{when(entry.timestamp)}</time>
      </button>
      {open && (
        <div className="space-y-3 pb-4 sm:pl-7">
          <code className="block whitespace-pre-wrap font-mono text-code [overflow-wrap:anywhere]">{entry.command}</code>
          {output && (
            <pre className="max-h-80 overflow-auto rounded-md bg-console px-4 py-3 font-mono text-xs leading-relaxed text-console-ink">{output}</pre>
          )}
          <p className="text-sm text-soft">
            {entry.cwd && <>In <span className="font-mono text-xs">{entry.cwd}</span>. </>}
            {entry.duration_ms !== null && `Took ${duration(entry.duration_ms)}. `}
            {!!entry.exit_code && `Exit code ${entry.exit_code}.`}
          </p>
          <div className="-ml-3 flex flex-wrap gap-1">
            <Button onClick={() => review(entry.command, entry.query)}><Play size={15} aria-hidden /> Use again</Button>
            <CopyButton text={entry.command} />
            <Button onClick={() => setSaving(true)}><Bookmark size={15} aria-hidden /> Save</Button>
            <Button onClick={() => api('DELETE', `/history/${entry.id}`).then(onDeleted, () => {})}><Trash2 size={15} aria-hidden /> Delete</Button>
          </div>
          {saving && <SaveSnippet command={entry.command} description={entry.query} onDone={() => setSaving(false)} />}
        </div>
      )}
    </li>
  )
}
