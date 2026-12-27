import clsx from 'clsx'
import { useEffect, useState, type ReactNode } from 'react'
import { api, message } from '@/lib/api'
import { bytes, uptime } from '@/lib/format'
import type { AppState, MetricsData } from '@/lib/types'
import { Button, Notice, Page } from './controls'
import { Sparkline } from './Sparkline'

const INTERVAL = 2
const CAPACITY = 90

export function SystemView({ state, ask }: { state: AppState; ask: (text: string) => void }) {
  const [data, setData] = useState<MetricsData | null>(null)
  const [cpu, setCpu] = useState<number[]>([])
  const [memory, setMemory] = useState<number[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    let timer = 0
    let stopped = false
    async function poll() {
      if (!document.hidden) {
        try {
          const next = await api<MetricsData>('GET', '/metrics')
          if (stopped) return
          setData(next)
          setError('')
          setCpu((values) => [...values, next.cpu].slice(-CAPACITY))
          setMemory((values) => [...values, next.memory.percent].slice(-CAPACITY))
        } catch (failure) {
          if (!stopped) setError(message(failure))
        }
      }
      if (!stopped) timer = window.setTimeout(poll, INTERVAL * 1000)
    }
    void poll()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [])

  return (
    <Page title="This computer">
      <p className="-mt-4 mb-6 text-soft">
        {state.platform.name}
        {data && `, running for ${uptime(data.uptime)}`}
      </p>
      {error && <Notice>{error}</Notice>}
      {data && (
        <div className="space-y-10">
          <div className="grid gap-4 md:grid-cols-2">
            <Reading title="Processor" value={`${Math.round(data.cpu)}%`} detail={`${data.cores} cores`}>
              <Sparkline label="Processor use" values={cpu} seconds={INTERVAL} capacity={CAPACITY} />
            </Reading>
            <Reading
              title="Memory"
              value={`${Math.round(data.memory.percent)}%`}
              detail={`${bytes(data.memory.used)} of ${bytes(data.memory.total)}`}
            >
              <Sparkline label="Memory use" values={memory} seconds={INTERVAL} capacity={CAPACITY} />
            </Reading>
          </div>

          <section>
            <h2 className="mb-3 text-lg font-semibold">Storage</h2>
            <ul className="space-y-4">
              {data.disks.map((disk) => (
                <li key={disk.mount}>
                  <div className="mb-1.5 flex flex-wrap items-center justify-between gap-x-4">
                    <span className="font-mono text-code">{disk.mount}</span>
                    <span className="flex items-center gap-2 tabular-nums">
                      {disk.percent >= 90 && <strong className="text-stop">Almost full:</strong>}
                      {bytes(disk.free)} free of {bytes(disk.total)}
                      <Button onClick={() => ask(`What is taking up the most space on ${disk.mount}?`)}>Find what uses it</Button>
                    </span>
                  </div>
                  <div className="h-3 overflow-hidden rounded-sm bg-sunken" role="meter" aria-label={`${disk.mount} used`} aria-valuenow={Math.round(disk.percent)} aria-valuemin={0} aria-valuemax={100}>
                    <div className={clsx('h-full rounded-r-[4px]', disk.percent >= 90 ? 'bg-stop' : 'bg-chart')} style={{ width: `${disk.percent}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          </section>

          <dl className="flex flex-wrap gap-x-12 gap-y-4">
            <Fact name="Downloading" value={`${bytes(data.network.down)}/s`} />
            <Fact name="Uploading" value={`${bytes(data.network.up)}/s`} />
            {data.battery && <Fact name={data.battery.charging ? 'Battery, charging' : 'Battery'} value={`${data.battery.percent}%`} />}
          </dl>

          <section>
            <h2 className="mb-3 text-lg font-semibold">Busiest programs</h2>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[32rem] text-left">
                <thead className="text-sm text-soft">
                  <tr className="border-b border-rule">
                    <th className="py-2 font-medium">Program</th>
                    <th className="py-2 text-right font-medium">Processor</th>
                    <th className="py-2 text-right font-medium">Memory</th>
                    <th className="w-32"><span className="sr-only">Ask about it</span></th>
                  </tr>
                </thead>
                <tbody>
                  {data.processes.map((process) => (
                    <tr key={process.pid} className="border-b border-rule/60">
                      <td className="py-1.5">
                        {process.name} <span className="text-sm text-soft">{process.pid}</span>
                      </td>
                      <td className="py-1.5 text-right tabular-nums">{process.cpu.toFixed(1)}%</td>
                      <td className="py-1.5 text-right tabular-nums">{bytes(process.memory)}</td>
                      <td className="py-1 text-right">
                        <Button onClick={() => ask(`What is the program "${process.name}" (process ${process.pid}), and is it safe to close?`)}>
                          What is this?
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}
    </Page>
  )
}

function Reading({ title, value, detail, children }: { title: string; value: string; detail: string; children: ReactNode }) {
  return (
    <section className="rounded-lg bg-surface p-5">
      <h2 className="font-semibold">{title}</h2>
      <p className="mb-5 mt-1 flex items-baseline gap-3">
        <span className="text-4xl font-semibold tracking-tight">{value}</span>
        <span className="text-soft">{detail}</span>
      </p>
      {children}
    </section>
  )
}

function Fact({ name, value }: { name: string; value: string }) {
  return (
    <div>
      <dt className="text-sm text-soft">{name}</dt>
      <dd className="text-xl font-semibold tabular-nums">{value}</dd>
    </div>
  )
}
