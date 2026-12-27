import { memo, useLayoutEffect, useRef, useState, type CSSProperties } from 'react'
import type { Line, Style, TerminalBuffer } from '@/lib/terminal'

// Tuned for contrast on the console background, which is dark in both themes.
const PALETTE = [
  '#5f7f86', '#ff8a7d', '#7fd99f', '#f3c65f', '#7fb8ff', '#dca0f0', '#6fd3dd', '#dfeae8',
  '#86a3a9', '#ffaaa0', '#a4ebbd', '#ffdc8c', '#a9d0ff', '#ebc2f8', '#a0e8ef', '#ffffff',
]
const color = (value: Style['color']) => (typeof value === 'number' ? PALETTE[value] : value)

function css(style: Style): CSSProperties | undefined {
  const fore = color(style.color)
  const back = color(style.background)
  return {
    color: style.inverse ? (back ?? 'rgb(var(--console))') : fore,
    background: style.inverse ? (fore ?? 'rgb(var(--console-ink))') : back,
    fontWeight: style.bold ? 700 : undefined,
    opacity: style.dim ? 0.7 : undefined,
    fontStyle: style.italic ? 'italic' : undefined,
    textDecoration: style.underline ? 'underline' : undefined,
  }
}

const Row = memo(({ line }: { line: Line }) => (
  <div className="min-h-[1.6em]">
    {line.map((segment, i) => (
      <span key={i} style={css(segment.style)}>
        {segment.text}
      </span>
    ))}
  </div>
))

const SHOWN = 500

export function Terminal({ buffer, version }: { buffer: TerminalBuffer; version: number }) {
  const box = useRef<HTMLDivElement>(null)
  const pinned = useRef(true)
  const [all, setAll] = useState(false)

  useLayoutEffect(() => {
    if (pinned.current && box.current) box.current.scrollTop = box.current.scrollHeight
  }, [version])

  const lines = buffer.lines
  const end = lines.length > 1 && lines[lines.length - 1].length === 0 ? lines.length - 1 : lines.length
  const start = all ? 0 : Math.max(0, end - SHOWN)
  if (end === 1 && lines[0].length === 0) return null
  return (
    <div
      ref={box}
      tabIndex={0}
      role="log"
      aria-label="Command output"
      onScroll={(event) => {
        const el = event.currentTarget
        pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 30
      }}
      className="max-h-96 overflow-auto rounded-md bg-console px-4 py-3 font-mono text-xs leading-relaxed text-console-ink"
    >
      {start > 0 && (
        <button type="button" className="mb-2 underline underline-offset-2" onClick={() => setAll(true)}>
          Show {start.toLocaleString()} earlier lines
        </button>
      )}
      <div className="w-max min-w-full whitespace-pre">
        {lines.slice(start, end).map((line, i) => (
          <Row key={buffer.dropped + start + i} line={line} />
        ))}
      </div>
    </div>
  )
}
