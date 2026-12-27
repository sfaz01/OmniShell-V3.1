import { useState } from 'react'
import { MODES } from '@/app/modes'
import { CopyButton } from '@/app/controls'
import type { Mode } from '@/lib/types'
import icon from '../icon.svg'
import { Demo } from './Demo'

const REPO = 'https://github.com/sfaz01/OmniShell-V3.1'
const INSTALL = `pipx install "omnishell[anthropic] @ git+${REPO}"`

const EXAMPLES = [
  ['Everyday', ['What is filling up my drive?', 'Rename these photos by date', 'Why is my laptop so slow?', 'Merge these PDFs']],
  ['Software', ['Update all my apps', 'Set up a Python project here', 'What is using port 3000?', 'Undo my last commit but keep the files']],
  ['Trouble', ['cat error.log | omni what broke', 'Why did this service not start?', 'My Wi-Fi keeps dropping', 'omni explain "tar -xzf a.tgz"']],
] as const

const PROMISES = [
  ['You see it first', 'Every command is shown with a plain explanation. Edit it, skip it, or ask what each part does.'],
  ['Some things never run', 'Wiping a disk, deleting system folders or piping a download into a shell are refused in every mode.'],
  ['Secrets are filtered', 'Passwords, keys and tokens that OmniShell recognises are hidden before anything is sent to an AI or saved.'],
  ['Your choice of AI', 'Groq, Gemini, OpenAI, Claude or OpenRouter. With Ollama, nothing leaves your computer.'],
] as const

export function Site() {
  const windows = navigator.userAgent.includes('Windows')
  const [tab, setTab] = useState<'windows' | 'unix'>(windows ? 'windows' : 'unix')
  return (
    <div className="mx-auto max-w-6xl px-5 sm:px-10">
      <header className="flex items-center justify-between py-6">
        <p className="flex items-center gap-2.5 text-lg font-semibold tracking-tight">
          <img src={icon} alt="" className="size-8" /> OmniShell
        </p>
        <nav className="flex gap-6">
          <a className="underline-offset-4 hover:underline" href="#install">Install</a>
          <a className="underline-offset-4 hover:underline" href={REPO}>GitHub</a>
        </nav>
      </header>

      <main>
        <section className="grid gap-12 pb-24 pt-10 lg:grid-cols-2 lg:gap-16 lg:pt-20">
          <div>
            <h1 className="text-5xl font-semibold leading-[1.02] tracking-tight sm:text-7xl">
              Say what you need. Your computer does it.
            </h1>
            <p className="mt-6 max-w-[48ch] text-xl leading-relaxed text-soft">
              OmniShell writes the command, you approve it, and when something fails it works out why and fixes it. For
              Windows, Linux and macOS.
            </p>
            <a href="#install" className="mt-8 inline-flex min-h-12 items-center rounded-md bg-petrol px-6 text-lg font-semibold text-on-petrol hover:bg-petrol/85">
              Install OmniShell
            </a>
          </div>
          <Demo />
        </section>

        <section className="border-t border-rule py-16">
          <h2 className="text-3xl font-semibold tracking-tight">Things to ask</h2>
          <div className="mt-8 grid gap-10 md:grid-cols-3">
            {EXAMPLES.map(([title, items]) => (
              <div key={title}>
                <h3 className="font-semibold">{title}</h3>
                <ul className="mt-3 space-y-2 text-soft">
                  {items.map((item) => (
                    <li key={item} className={item.includes('omni ') ? 'font-mono text-code' : undefined}>{item}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </section>

        <section className="border-t border-rule py-16">
          <h2 className="text-3xl font-semibold tracking-tight">You stay in charge</h2>
          <dl className="mt-8 grid gap-x-16 gap-y-8 md:grid-cols-2">
            {PROMISES.map(([title, text]) => (
              <div key={title}>
                <dt className="text-lg font-semibold">{title}</dt>
                <dd className="mt-1 max-w-[52ch] text-soft">{text}</dd>
              </div>
            ))}
          </dl>
          <h3 className="mt-14 text-xl font-semibold">Three modes</h3>
          <dl className="mt-4 border-t border-rule">
            {(Object.keys(MODES) as Mode[]).map((mode) => (
              <div key={mode} className="grid gap-x-8 border-b border-rule py-3 sm:grid-cols-[8rem_1fr]">
                <dt className="font-semibold">{MODES[mode].label}</dt>
                <dd className="text-soft">{MODES[mode].detail}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section id="install" className="border-t border-rule py-16">
          <h2 className="text-3xl font-semibold tracking-tight">Install</h2>
          <div role="tablist" aria-label="System" className="mt-6 flex gap-1">
            {([['windows', 'Windows'], ['unix', 'Linux and macOS']] as const).map(([id, label]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={tab === id}
                onClick={() => setTab(id)}
                className={`min-h-10 rounded-md px-4 ${tab === id ? 'bg-surface font-semibold' : 'text-soft hover:text-ink'}`}
              >
                {label}
              </button>
            ))}
          </div>
          <ol className="mt-6 max-w-3xl list-decimal space-y-6 pl-5 marker:font-semibold">
            {tab === 'windows' ? (
              <li className="pl-2">
                Download and run <strong>OmniShell-Setup.exe</strong> from the{' '}
                <a className="underline decoration-marigold decoration-2 underline-offset-2" href={`${REPO}/releases/latest`}>latest release</a>. It needs no
                administrator rights and nothing else installed.
              </li>
            ) : (
              <li className="pl-2">
                With Python 3.10 or newer and pipx:
                <Command text={INSTALL} />
              </li>
            )}
            <li className="pl-2">
              Choose your AI provider. Groq and Gemini have free tiers.
              <Command text="omni setup" />
            </li>
            <li className="pl-2">
              Ask in the terminal, or open the dashboard with <code className="font-mono text-code">omni web</code>.
              <Command text="omni how much disk space do I have" />
            </li>
          </ol>
        </section>
      </main>
      <footer className="flex flex-wrap justify-between gap-4 border-t border-rule py-8 text-soft">
        <p>OmniShell is open source under the MIT License.</p>
        <a className="underline-offset-4 hover:underline" href={`${REPO}/issues`}>Report a problem</a>
      </footer>
    </div>
  )
}

function Command({ text }: { text: string }) {
  return (
    <div className="mt-2 flex items-center gap-2 rounded-md bg-surface py-1 pl-4 pr-1">
      <code className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap font-mono text-code">{text}</code>
      <CopyButton text={text} />
    </div>
  )
}
