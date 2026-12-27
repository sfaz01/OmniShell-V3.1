import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, message } from '@/lib/api'
import type { AppState, ProposedStep, Snippet } from '@/lib/types'
import { Button, Notice, Page } from './controls'

type Draft = Pick<Snippet, 'name' | 'command' | 'description'>
const EMPTY: Draft = { name: '', command: '', description: '' }

const EXAMPLES: Record<AppState['platform']['family'], Draft[]> = {
  posix: [
    { name: 'largest', command: 'du -ah {{folder=.}} 2>/dev/null | sort -rh | head -n {{count=20}}', description: 'Largest files and folders' },
    { name: 'find-text', command: 'grep -rn --exclude-dir=.git {{text}} {{folder=.}}', description: 'Find text inside files' },
    { name: 'share-folder', command: 'python3 -m http.server {{port=8000}} --bind 127.0.0.1', description: 'Open this folder in a browser' },
  ],
  powershell: [
    { name: 'largest', command: 'Get-ChildItem {{folder=.}} -Recurse -File -ErrorAction SilentlyContinue | Sort-Object Length -Descending | Select-Object -First {{count=20}} Length, FullName', description: 'Largest files' },
    { name: 'find-text', command: 'Get-ChildItem {{folder=.}} -Recurse -File | Select-String -SimpleMatch {{text}}', description: 'Find text inside files' },
    { name: 'port-user', command: 'Get-NetTCPConnection -LocalPort {{port=3000}} | ForEach-Object { Get-Process -Id $_.OwningProcess }', description: 'Which program uses a port' },
  ],
}

export function SnippetsView({ state, offer }: { state: AppState; offer: (step: ProposedStep, query: string) => void }) {
  const [snippets, setSnippets] = useState<Snippet[] | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [error, setError] = useState('')

  const load = useCallback(
    () =>
      api<{ snippets: Snippet[] }>('GET', '/snippets')
        .then((data) => setSnippets(data.snippets))
        .catch((failure) => setError(message(failure))),
    [],
  )
  useEffect(() => void load(), [load])

  const save = async (values: Draft) => {
    await api('PUT', `/snippets/${encodeURIComponent(values.name.trim())}`, values)
    setDraft(null)
    await load()
  }

  return (
    <Page
      title="Snippets"
      actions={!draft && <Button kind="primary" onClick={() => setDraft(EMPTY)}><Plus size={16} aria-hidden /> New snippet</Button>}
    >
      <p className="-mt-4 mb-6 max-w-[65ch] text-soft">
        Commands worth keeping. Write <code className="font-mono text-code">{'{{name}}'}</code> where a value changes and
        OmniShell asks for it, or <code className="font-mono text-code">{'{{name=default}}'}</code> to fill one in. Works without an AI provider.
      </p>
      {error && <Notice>{error}</Notice>}
      {draft && <Editor draft={draft} onSave={save} onCancel={() => setDraft(null)} />}
      {snippets?.length === 0 && !draft && (
        <section className="mt-8">
          <h2 className="mb-2 text-lg font-semibold">Start with one of these</h2>
          <ul className="border-t border-rule">
            {EXAMPLES[state.platform.family].map((example) => (
              <li key={example.name} className="flex items-center gap-4 border-b border-rule py-3">
                <div className="min-w-0 flex-1">
                  <p>{example.description}</p>
                  <code className="block truncate font-mono text-xs text-soft">{example.command}</code>
                </div>
                <Button onClick={() => save(example).catch((failure) => setError(message(failure)))}>Add</Button>
              </li>
            ))}
          </ul>
        </section>
      )}
      <ul className="space-y-3">
        {snippets?.map((snippet) => (
          <Row key={snippet.name} snippet={snippet} offer={offer} onEdit={() => setDraft(snippet)} onDeleted={load} />
        ))}
      </ul>
    </Page>
  )
}

function Row({ snippet, offer, onEdit, onDeleted }: {
  snippet: Snippet
  offer: (step: ProposedStep, query: string) => void
  onEdit: () => void
  onDeleted: () => void
}) {
  const [values, setValues] = useState<Record<string, string>>({})
  const [error, setError] = useState('')

  async function use(event: FormEvent) {
    event.preventDefault()
    try {
      const step = await api<ProposedStep>('POST', `/snippets/${encodeURIComponent(snippet.name)}/fill`, { values })
      offer(step, `snippet: ${snippet.name}`)
    } catch (failure) {
      setError(message(failure))
    }
  }

  return (
    <li className="rounded-lg bg-surface px-5 py-4">
      <form onSubmit={use}>
        <div className="flex flex-wrap items-start gap-x-4 gap-y-1">
          <div className="min-w-0 flex-1">
            <h2 className="font-semibold">{snippet.name}</h2>
            {snippet.description && <p className="text-soft">{snippet.description}</p>}
          </div>
          <div className="-mr-2 flex">
            <Button onClick={onEdit}><Pencil size={14} aria-hidden /> Edit</Button>
            <Button onClick={() => api('DELETE', `/snippets/${encodeURIComponent(snippet.name)}`).then(onDeleted, () => {})}>
              <Trash2 size={15} aria-hidden /> Delete
            </Button>
          </div>
        </div>
        <code className="mt-2 block whitespace-pre-wrap font-mono text-code [overflow-wrap:anywhere]">{snippet.command}</code>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          {snippet.fields.map((field) => (
            <label key={field.name} className="min-w-32 flex-1 text-sm sm:max-w-56">
              {field.name}
              <input
                className="field mt-1 text-base"
                required={field.default === null}
                placeholder={field.default ?? ''}
                value={values[field.name] ?? ''}
                onChange={(event) => setValues({ ...values, [field.name]: event.target.value })}
              />
            </label>
          ))}
          <Button kind="primary" type="submit" className="min-h-[2.625rem] px-5">Use</Button>
        </div>
        {error && <p role="alert" className="mt-2 text-stop">{error}</p>}
      </form>
    </li>
  )
}

function Editor({ draft, onSave, onCancel }: { draft: Draft; onSave: (draft: Draft) => Promise<void>; onCancel: () => void }) {
  const [values, setValues] = useState(draft)
  const [error, setError] = useState('')
  const set = (patch: Partial<Draft>) => setValues({ ...values, ...patch })
  return (
    <form
      className="mb-6 space-y-4 rounded-lg border-2 border-petrol bg-surface p-5"
      onSubmit={(event) => {
        event.preventDefault()
        onSave({ name: values.name, command: values.command, description: values.description }).catch((failure) => setError(message(failure)))
      }}
    >
      <label className="block">
        Name
        <input autoFocus={!draft.name} required readOnly={!!draft.name} className="field mt-1 read-only:bg-sunken" value={values.name} onChange={(e) => set({ name: e.target.value })} />
      </label>
      <label className="block">
        Command
        <textarea required rows={3} spellCheck={false} className="field mt-1 font-mono text-code" value={values.command} onChange={(e) => set({ command: e.target.value })} />
      </label>
      <label className="block">
        Description
        <input className="field mt-1" value={values.description} onChange={(e) => set({ description: e.target.value })} />
      </label>
      {error && <p role="alert" className="text-stop">{error}</p>}
      <div className="flex gap-1">
        <Button kind="primary" type="submit">Save snippet</Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  )
}
