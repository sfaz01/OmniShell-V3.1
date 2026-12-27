import clsx from 'clsx'
import { Check } from 'lucide-react'
import { useEffect, useId, useState, type ReactNode } from 'react'
import { api, message } from '@/lib/api'
import type { AppState, Mode, Provider, Settings } from '@/lib/types'
import { Button, Notice, Page } from './controls'
import { MODES } from './modes'
import { THEMES, type Theme } from './theme'

export function SettingsView({ state, onChange, theme, setTheme }: {
  state: AppState
  onChange: (state: AppState) => void
  theme: Theme
  setTheme: (theme: Theme) => void
}) {
  const [error, setError] = useState('')
  const { settings } = state

  async function save(values: Partial<Settings> & { model?: string }) {
    try {
      onChange(await api<AppState>('PUT', '/settings', values))
      setError('')
    } catch (failure) {
      setError(message(failure))
    }
  }

  return (
    <Page title="Settings">
      {error && <Notice>{error}</Notice>}
      <div className="space-y-12">
        <Section title="AI provider" detail="Your key is stored on this computer and sent only to the provider you choose.">
          <fieldset>
            <legend className="sr-only">AI provider</legend>
            <div className="border-t border-rule">
              {state.providers.map((provider) => (
                <ProviderRow
                  key={provider.id}
                  provider={provider}
                  selected={settings.provider === provider.id}
                  state={state}
                  onSelect={() => save({ provider: provider.id })}
                  onChange={onChange}
                  save={save}
                />
              ))}
            </div>
          </fieldset>
        </Section>

        <Section title="Mode" detail="How much OmniShell asks before it runs something.">
          <fieldset className="space-y-3">
            <legend className="sr-only">Mode</legend>
            {(Object.keys(MODES) as Mode[]).map((mode) => (
              <Choice key={mode} name="mode" checked={settings.mode === mode} onSelect={() => save({ mode })} label={MODES[mode].label} detail={MODES[mode].detail} />
            ))}
          </fieldset>
        </Section>

        <Section title="Privacy" detail="Passwords, keys and tokens that OmniShell recognises are hidden before anything is sent or saved.">
          <Toggle
            checked={settings.auto_inspect}
            onChange={(value) => save({ auto_inspect: value })}
            label="Look things up on its own"
            detail="Lets the assistant run commands that only read, such as listing files, to answer you. Their output goes to your AI provider. You always see what it looked at."
          />
          <Toggle
            checked={settings.history_output}
            onChange={(value) => save({ history_output: value })}
            label="Keep command output in history"
            detail="Stored only on this computer."
          />
        </Section>

        <Section title="Appearance">
          <fieldset className="flex flex-wrap gap-x-8 gap-y-3">
            <legend className="sr-only">Theme</legend>
            {(Object.keys(THEMES) as Theme[]).map((name) => (
              <Choice key={name} name="theme" checked={theme === name} onSelect={() => setTheme(name)} label={THEMES[name]} />
            ))}
          </fieldset>
        </Section>

        <p className="text-soft">OmniShell {state.version}, using {state.platform.shell} on {state.platform.name}</p>
      </div>
    </Page>
  )
}

function Section({ title, detail, children }: { title: string; detail?: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="text-lg font-semibold">{title}</h2>
      {detail && <p className="mt-1 max-w-[65ch] text-soft">{detail}</p>}
      <div className="mt-4 space-y-4">{children}</div>
    </section>
  )
}

function Choice({ name, checked, onSelect, label, detail }: { name: string; checked: boolean; onSelect: () => void; label: string; detail?: string }) {
  return (
    <label className="flex cursor-pointer gap-3">
      <input type="radio" name={name} className="mt-1 size-4 shrink-0 accent-petrol" checked={checked} onChange={onSelect} />
      <span>
        <span className="font-medium">{label}</span>
        {detail && <span className="block max-w-[65ch] text-soft">{detail}</span>}
      </span>
    </label>
  )
}

function Toggle({ checked, onChange, label, detail }: { checked: boolean; onChange: (value: boolean) => void; label: string; detail: string }) {
  return (
    <label className="flex cursor-pointer gap-3">
      <input type="checkbox" className="mt-1 size-4 shrink-0 accent-petrol" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span>
        <span className="font-medium">{label}</span>
        <span className="block max-w-[65ch] text-soft">{detail}</span>
      </span>
    </label>
  )
}

function ProviderRow({ provider, selected, state, onSelect, onChange, save }: {
  provider: Provider
  selected: boolean
  state: AppState
  onSelect: () => void
  onChange: (state: AppState) => void
  save: (values: Partial<Settings> & { model?: string }) => Promise<void>
}) {
  return (
    <div className={clsx('border-b border-rule', selected && 'bg-surface')}>
      <label className="flex cursor-pointer items-center gap-3 px-3 py-3">
        <input type="radio" name="provider" className="size-4 accent-petrol" checked={selected} onChange={onSelect} />
        <span className="font-medium">{provider.label}</span>
        <span className="text-soft">{provider.note}</span>
        {provider.has_key && (
          <span className="ml-auto flex items-center gap-1 text-sm text-go"><Check size={15} strokeWidth={3} aria-hidden /> Key saved</span>
        )}
      </label>
      {selected && <ProviderDetails key={provider.id} provider={provider} state={state} onChange={onChange} save={save} />}
    </div>
  )
}

function ProviderDetails({ provider, state, onChange, save }: {
  provider: Provider
  state: AppState
  onChange: (state: AppState) => void
  save: (values: Partial<Settings> & { model?: string }) => Promise<void>
}) {
  const [key, setKey] = useState('')
  const [url, setUrl] = useState(state.settings.base_url)
  const [model, setModel] = useState(provider.model)
  const [saveError, setSaveError] = useState('')
  const [keyVersion, setKeyVersion] = useState(0)
  const [result, setResult] = useState<{ check: string; models?: string[]; problem?: string } | null>(null)
  const id = useId()
  const usable = (!provider.needs_key || provider.has_key) && (provider.id !== 'custom' || !!state.settings.base_url)

  // Contact the provider whenever something that affects the connection changes.
  const check = usable ? `${provider.id} ${state.settings.base_url} ${keyVersion}` : ''
  useEffect(() => {
    if (!check) return
    let current = true
    api<{ models: string[] }>('GET', `/providers/${provider.id}/models`).then(
      ({ models }) => current && setResult({ check, models }),
      (failure) => current && setResult({ check, problem: message(failure) }),
    )
    return () => {
      current = false
    }
  }, [check, provider.id])
  const settled = result?.check === check ? result : null
  const checking = !!check && !settled
  const models = settled?.models ?? null
  const problem = saveError || settled?.problem

  const offered = !models?.length || models.includes(provider.model) || models.includes(`${provider.model}:latest`)
  return (
    <div className="space-y-4 px-3 pb-5 sm:pl-10">
      {provider.id === 'custom' && (
        <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); void save({ base_url: url }) }}>
          <label className="min-w-64 flex-1">
            Server address
            <input type="url" required className="field mt-1" placeholder="http://localhost:1234/v1" value={url} onChange={(e) => setUrl(e.target.value)} />
          </label>
          <Button kind="primary" type="submit" className="min-h-[2.625rem]">Save address</Button>
        </form>
      )}
      {provider.accepts_key && (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={async (event) => {
            event.preventDefault()
            try {
              onChange(await api<AppState>('PUT', `/providers/${provider.id}/key`, { key }))
              setKey('')
              setSaveError('')
              setKeyVersion((version) => version + 1)
            } catch (failure) {
              setSaveError(message(failure))
            }
          }}
        >
          <label className="min-w-64 flex-1">
            API key{!provider.needs_key && ' (if your server needs one)'}
            <input type="password" required autoComplete="off" className="field mt-1" placeholder={provider.has_key ? 'Paste a new key to replace the saved one' : 'Paste your key'} value={key} onChange={(e) => setKey(e.target.value)} />
          </label>
          <Button kind="primary" type="submit" className="min-h-[2.625rem]">Save key</Button>
          {provider.key_url && (
            <a className="inline-flex min-h-[2.625rem] items-center px-2 underline underline-offset-2" href={provider.key_url} target="_blank" rel="noreferrer noopener">Get a key</a>
          )}
        </form>
      )}
      {usable && (
        <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); void save({ model }) }}>
          <label className="min-w-64 flex-1">
            Model
            <input className="field mt-1" list={`${id}-models`} value={model} onChange={(e) => setModel(e.target.value)} />
            <datalist id={`${id}-models`}>{models?.map((name) => <option key={name} value={name} />)}</datalist>
          </label>
          <Button kind="primary" type="submit" disabled={model.trim() === provider.model} className="min-h-[2.625rem]">Save model</Button>
        </form>
      )}
      <p role="status" className="min-h-6">
        {checking ? (
          <span className="text-soft">Checking the connection…</span>
        ) : problem ? (
          <span className="font-medium text-stop">{problem}</span>
        ) : models && !offered ? (
          <span className="font-medium text-warn">{provider.label} does not list {provider.model || 'a model'}. Choose one above.</span>
        ) : models?.length === 0 ? (
          <span className="font-medium text-warn">Connected, but it has no models yet.{provider.id === 'ollama' && ` Get one with: ollama pull ${provider.model}`}</span>
        ) : models ? (
          <span className="flex items-center gap-1.5 text-go"><Check size={16} strokeWidth={3} aria-hidden /> Connected</span>
        ) : null}
      </p>
    </div>
  )
}
