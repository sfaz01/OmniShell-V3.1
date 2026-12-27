import { useRef, useState } from 'react'

const WIDTH = 480
const HEIGHT = 110
const TOP = 6

/** One percentage over the last few minutes. Hover, or focus and use the arrow keys, for exact values. */
export function Sparkline({ label, values, seconds, capacity }: {
  label: string
  values: number[]
  /** Time between two values. */
  seconds: number
  capacity: number
}) {
  const [active, setActive] = useState<number | null>(null)
  const svg = useRef<SVGSVGElement>(null)
  const x = (i: number) => WIDTH - (values.length - 1 - i) * (WIDTH / (capacity - 1))
  const y = (value: number) => TOP + (1 - value / 100) * (HEIGHT - TOP)
  const path = values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('')
  const shown = active !== null && active < values.length ? active : null
  const ago = shown === null ? 0 : (values.length - 1 - shown) * seconds

  return (
    <div className="relative pl-9">
      {[100, 50, 0].map((tick) => (
        <span
          key={tick}
          aria-hidden
          className="absolute left-0 w-7 -translate-y-1/2 text-right text-xs tabular-nums text-soft"
          style={{ top: `${(y(tick) / HEIGHT) * 100}%` }}
        >
          {tick}
        </span>
      ))}
      <svg
        ref={svg}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        preserveAspectRatio="none"
        className="block h-28 w-full overflow-visible"
        role="img"
        tabIndex={0}
        aria-label={`${label}, percent. Now ${Math.round(values[values.length - 1] ?? 0)}, highest ${Math.round(Math.max(0, ...values))} in the last ${Math.round((values.length * seconds) / 60) || 1} minutes.`}
        onPointerMove={(event) => {
          const box = svg.current!.getBoundingClientRect()
          const fromEnd = Math.round(((box.right - event.clientX) / box.width) * (capacity - 1))
          setActive(Math.max(0, Math.min(values.length - 1, values.length - 1 - fromEnd)))
        }}
        onPointerLeave={() => setActive(null)}
        onBlur={() => setActive(null)}
        onKeyDown={(event) => {
          const move = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0
          if (move) setActive((i) => Math.max(0, Math.min(values.length - 1, (i ?? values.length - 1) + move)))
        }}
      >
        {[100, 50, 0].map((tick) => (
          <line key={tick} x1={0} x2={WIDTH} y1={y(tick)} y2={y(tick)} className="stroke-rule" strokeWidth={1} vectorEffect="non-scaling-stroke" />
        ))}
        {values.length > 1 && (
          <>
            <path d={`${path}L${WIDTH} ${HEIGHT}L${x(0)} ${HEIGHT}Z`} className="fill-chart/10" />
            <path d={path} fill="none" className="stroke-chart" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
          </>
        )}
        {shown !== null && (
          <line x1={x(shown)} x2={x(shown)} y1={0} y2={HEIGHT} className="stroke-soft" strokeWidth={1} vectorEffect="non-scaling-stroke" />
        )}
      </svg>
      {shown !== null && (
        <div className="pointer-events-none absolute inset-y-0 left-9 right-0">
          <span
            className="absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-chart ring-2 ring-surface"
            style={{ left: `${(x(shown) / WIDTH) * 100}%`, top: `${(y(values[shown]) / HEIGHT) * 100}%` }}
          />
          <span
            className="absolute -top-3 whitespace-nowrap rounded bg-ink px-2 py-1 text-xs tabular-nums text-ground"
            style={x(shown) > WIDTH * 0.7 ? { right: `${100 - (x(shown) / WIDTH) * 100}%`, marginRight: 8 } : { left: `${(x(shown) / WIDTH) * 100}%`, marginLeft: 8 }}
          >
            {Math.round(values[shown])}% {ago ? `${ago} s ago` : 'now'}
          </span>
        </div>
      )}
    </div>
  )
}
