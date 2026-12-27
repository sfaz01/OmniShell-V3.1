import clsx from 'clsx'
import { Check, RotateCw, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button } from '@/app/controls'

const REQUEST = 'Turn my holiday video into a small MP4'

interface Stop {
  command: string
  note: string
  output: string
  result: 'done' | 'failed'
}

const STOPS: Stop[] = [
  {
    command: 'ffmpeg -i holiday.mov -crf 28 holiday.mp4',
    note: 'Converts the video and makes it smaller.',
    output: "The term 'ffmpeg' is not recognized",
    result: 'failed',
  },
  {
    command: 'winget install --id Gyan.FFmpeg --exact',
    note: 'The converter was missing. This installs it.',
    output: 'Successfully installed',
    result: 'done',
  },
  {
    command: 'ffmpeg -i holiday.mov -crf 28 holiday.mp4',
    note: 'Tries the conversion again.',
    output: 'holiday.mp4, 48 MB (was 412 MB)',
    result: 'done',
  },
]

/** Two moments per stop: it starts, then it finishes. */
const LAST = STOPS.length * 2

export function Demo() {
  const [moment, setMoment] = useState(() => (matchMedia('(prefers-reduced-motion: reduce)').matches ? LAST : 0))

  useEffect(() => {
    if (moment >= LAST) return
    const timer = setTimeout(() => setMoment(moment + 1), moment === 0 ? 900 : moment % 2 ? 1100 : 1500)
    return () => clearTimeout(timer)
  }, [moment])

  return (
    <figure aria-label="Example: a command fails, OmniShell finds the missing program, installs it and finishes the job">
      <p className="mb-5 text-xl font-semibold">{REQUEST}</p>
      <ol>
        {STOPS.map((stop, i) => {
          const started = moment > i * 2
          const finished = moment > i * 2 + 1
          const failed = finished && stop.result === 'failed'
          return (
            <li key={i} className={clsx('relative grid grid-cols-[1.5rem_minmax(0,1fr)] gap-x-4 pb-4 transition-opacity duration-500 last:pb-0', !started && 'opacity-0')}>
              {i < STOPS.length - 1 && (
                <span aria-hidden className={clsx('absolute bottom-[-0.9rem] left-[0.625rem] top-[1.1rem] w-1', finished ? (failed ? 'bg-stop' : 'bg-go') : 'bg-rule')} />
              )}
              <span className={clsx('relative z-10 mt-3 flex size-6 items-center justify-center rounded-full text-surface', !finished && 'travel bg-marigold', finished && (failed ? 'bg-stop' : 'bg-go'))}>
                {finished && (failed ? <X size={14} strokeWidth={4} aria-hidden /> : <Check size={14} strokeWidth={4} aria-hidden />)}
              </span>
              <div className="min-w-0 rounded-lg border border-rule bg-surface p-3">
                <code className="block font-mono text-code font-medium [overflow-wrap:anywhere]">{stop.command}</code>
                <p className="mt-1 text-soft">{stop.note}</p>
                <code className={clsx('mt-2 block rounded bg-console px-3 py-2 font-mono text-xs text-console-ink transition-opacity', !finished && 'opacity-0')}>{stop.output}</code>
              </div>
            </li>
          )
        })}
      </ol>
      <Button className={clsx('mt-3 text-soft', moment < LAST && 'invisible')} onClick={() => setMoment(0)}>
        <RotateCw size={14} aria-hidden /> Play again
      </Button>
    </figure>
  )
}
