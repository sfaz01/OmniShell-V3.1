import clsx from 'clsx'
import { Check, Copy } from 'lucide-react'
import { useState, type ButtonHTMLAttributes, type ReactNode } from 'react'

type Kind = 'primary' | 'plain' | 'danger'

const KINDS: Record<Kind, string> = {
  primary: 'bg-petrol text-on-petrol hover:bg-petrol/85 font-semibold',
  plain: 'text-ink hover:bg-sunken',
  danger: 'bg-stop text-surface hover:bg-stop/85 font-semibold',
}

export function Button({
  kind = 'plain',
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: Kind }) {
  return (
    <button
      type="button"
      className={clsx(
        'inline-flex min-h-9 items-center justify-center gap-1.5 rounded-md px-3 text-sm transition-colors disabled:pointer-events-none disabled:opacity-50',
        KINDS[kind],
        className,
      )}
      {...props}
    />
  )
}

/** A button that shows its label, or only its icon where many of them repeat. */
export function Action({ icon, label, compact, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {
  kind?: Kind
  icon: ReactNode
  label: string
  compact?: boolean
}) {
  return (
    <Button {...props} title={compact ? label : undefined} className={compact ? 'w-9 !px-0 text-soft hover:text-ink' : undefined}>
      {icon}
      <span className={compact ? 'sr-only' : undefined}>{label}</span>
    </Button>
  )
}

export function CopyButton({ text, compact }: { text: string; compact?: boolean }) {
  const [copied, setCopied] = useState(false)
  return (
    <Action
      compact={compact}
      icon={copied ? <Check size={15} aria-hidden /> : <Copy size={15} aria-hidden />}
      label={copied ? 'Copied' : 'Copy'}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text)
          setCopied(true)
          setTimeout(() => setCopied(false), 1500)
        } catch {
          // The browser refused; the text can still be selected by hand.
        }
      }}
    />
  )
}

export function Page({ title, actions, children }: { title: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-4xl px-4 pb-16 pt-6 sm:px-8 sm:pt-10">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {actions}
      </header>
      {children}
    </div>
  )
}

export function Notice({ children, tone = 'stop' }: { children: ReactNode; tone?: 'stop' | 'warn' }) {
  return (
    <p
      role={tone === 'stop' ? 'alert' : undefined}
      className={clsx(
        'border-l-4 bg-surface px-4 py-3',
        tone === 'stop' ? 'border-stop' : 'border-marigold',
      )}
    >
      {children}
    </p>
  )
}
