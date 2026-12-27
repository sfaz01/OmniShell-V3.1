/**
 * The conversation: requests, answers, and plans whose steps run on the server.
 *
 * Kept outside React so that commands continue while another view is open.
 */

import { ApiError, api, message, stream } from '@/lib/api'
import { TerminalBuffer } from '@/lib/terminal'
import type { AssistantEvent, ProposedStep, RunEvent, Settings } from '@/lib/types'

export type StepStatus = 'waiting' | 'running' | 'done' | 'failed' | 'stopped' | 'skipped'

export interface Step extends ProposedStep {
  id: string
  status: StepStatus
  /** Waiting for a second click because the command can destroy data. */
  confirming?: boolean
  error?: string
  runId?: string
  exitCode?: number
  durationMs?: number
  output: TerminalBuffer | null
  /** Changes whenever `output` does. */
  version: number
}

export type Item = { id: string } & (
  | { kind: 'request'; text: string }
  | { kind: 'look'; command: string; output: string; exitCode: number }
  | { kind: 'answer'; text: string }
  | { kind: 'error' | 'setup'; text: string }
  | { kind: 'plan'; query: string; steps: Step[]; tried: string[]; fixes: number; fixed?: boolean }
)
export type Plan = Extract<Item, { kind: 'plan' }>
/** `Omit` that keeps the members of a union apart. */
type NewItem = Item extends infer T ? (T extends Item ? Omit<T, 'id'> : never) : never

export interface ChatState {
  items: Item[]
  thinking: string | null
  cwd: string
}

let counter = 0
const newId = () => `${Date.now().toString(36)}-${counter++}`

export class Chat {
  private state: ChatState = { items: [], thinking: null, cwd: '' }
  private listeners = new Set<() => void>()
  private conversation = newId()
  private settings: Settings | null = null

  configure(settings: Settings | null) {
    this.settings = settings
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }
  get = () => this.state

  private set(patch: Partial<ChatState>) {
    this.state = { ...this.state, ...patch }
    this.listeners.forEach((listener) => listener())
  }

  private add(item: NewItem): string {
    const id = newId()
    this.set({ items: [...this.state.items, { ...item, id } as Item] })
    return id
  }

  private plan(id: string): Plan | undefined {
    return this.state.items.find((item): item is Plan => item.id === id && item.kind === 'plan')
  }

  private patchPlan(id: string, change: (plan: Plan) => Plan) {
    this.set({
      items: this.state.items.map((item) => (item.id === id && item.kind === 'plan' ? change(item) : item)),
    })
  }

  private patchStep(planId: string, stepId: string, patch: Partial<Step>) {
    this.patchPlan(planId, (plan) => ({
      ...plan,
      steps: plan.steps.map((step) => (step.id === stepId ? { ...step, ...patch } : step)),
    }))
  }

  get running(): boolean {
    return this.state.items.some((i) => i.kind === 'plan' && i.steps.some((s) => s.status === 'running'))
  }

  // -- asking -------------------------------------------------------------------------

  async send(text: string) {
    text = text.trim()
    if (!text || this.state.thinking) return
    if (text.startsWith('!')) {
      await this.direct(text.slice(1).trim())
      return
    }
    this.add({ kind: 'request', text })
    await this.listen('Thinking', stream('POST', '/ask', { conversation: this.conversation, text }), text)
  }

  /** Review and run a command the user wrote, or picked from history or snippets. */
  async direct(command: string, query = '', review = false) {
    if (!command) return
    try {
      const step = await api<ProposedStep>('POST', '/assess', { command, conversation: this.conversation })
      this.offer(step, query, review)
    } catch (error) {
      this.add({ kind: 'error', text: message(error) })
    }
  }

  offer(step: ProposedStep, query = '', review = true) {
    const id = this.addPlan([step], query || step.command)
    if (!review && step.decision !== 'block') void this.run(id, this.plan(id)!.steps[0].id)
  }

  private addPlan(steps: ProposedStep[], query: string, tried: string[] = [], fixes = 0): string {
    return this.add({ kind: 'plan', query, tried, fixes, steps: steps.map(newStep) })
  }

  private async listen(
    label: string,
    events: AsyncGenerator<AssistantEvent>,
    query: string,
    onPlan?: (steps: ProposedStep[]) => void,
  ) {
    this.set({ thinking: label })
    try {
      for await (const event of events) {
        if (event.type === 'inspect') {
          this.add({ kind: 'look', command: event.command, output: event.output, exitCode: event.exit_code })
        } else if (event.type === 'plan') {
          this.set({ thinking: null })
          if (onPlan) onPlan(event.steps)
          else this.autoRun(this.addPlan(event.steps, query))
        } else {
          this.add({ kind: event.type, text: event.text })
        }
      }
    } catch (error) {
      this.add({ kind: 'error', text: message(error) })
    } finally {
      this.set({ thinking: null })
    }
  }

  // -- running ------------------------------------------------------------------------

  /** In god mode the server says which steps may start without being asked. */
  private autoRun(planId: string) {
    const next = this.plan(planId)?.steps.find((step) => step.status === 'waiting')
    if (next?.decision === 'run') void this.run(planId, next.id)
  }

  async run(planId: string, stepId: string, options: { confirmed?: boolean; rest?: boolean } = {}) {
    const plan = this.plan(planId)
    const step = plan?.steps.find((s) => s.id === stepId)
    if (!plan || !step || step.status === 'running' || step.decision === 'block') return
    if (step.decision === 'confirm_danger' && !options.confirmed) {
      this.patchStep(planId, stepId, { confirming: true })
      return
    }
    const output = new TerminalBuffer()
    this.patchStep(planId, stepId, { status: 'running', confirming: false, error: undefined, output, version: 0 })
    try {
      const { id } = await api<{ id: string }>('POST', '/runs', {
        conversation: this.conversation,
        command: step.command,
        query: plan.query,
        confirmed: options.confirmed ?? false,
      })
      this.patchStep(planId, stepId, { runId: id })
      await this.follow(planId, stepId, id, output)
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        // An earlier step changed the folder, and there this command is dangerous.
        this.patchStep(planId, stepId, { status: 'waiting', decision: 'confirm_danger', confirming: true, output: null })
      } else {
        this.patchStep(planId, stepId, { status: 'failed', error: message(error) })
      }
      return
    }

    const after = this.plan(planId)
    const finished = after?.steps.find((s) => s.id === stepId)
    if (!after || !finished) return
    if (finished.status === 'done') {
      const next = after.steps.find((s) => s.status === 'waiting')
      if (next && options.rest && next.decision !== 'block') {
        void this.run(planId, next.id, { rest: true })
      } else {
        this.autoRun(planId)
      }
    } else if (finished.status === 'failed') {
      const { settings } = this
      if (settings?.mode === 'god' && after.fixes < settings.max_heal_attempts) void this.fix(planId, stepId)
    }
  }

  private async follow(planId: string, stepId: string, runId: string, output: TerminalBuffer) {
    let offset = 0
    let version = 0
    let scheduled = 0
    // Output can arrive far faster than it can be drawn.
    const draw = () => {
      scheduled ||= requestAnimationFrame(() => {
        scheduled = 0
        this.patchStep(planId, stepId, { version: ++version })
      })
    }
    for (let attempt = 0; ; attempt++) {
      try {
        for await (const event of stream<RunEvent>('GET', `/runs/${runId}/stream?offset=${offset}`)) {
          attempt = 0
          if (event.type === 'output') {
            offset = event.offset
            if (event.text) {
              output.write(event.text)
              draw()
            }
          } else if (event.type === 'exit') {
            cancelAnimationFrame(scheduled)
            this.patchStep(planId, stepId, {
              status: event.cancelled ? 'stopped' : event.exit_code === 0 ? 'done' : 'failed',
              exitCode: event.exit_code,
              durationMs: event.duration_ms,
              version: version + 1,
            })
            this.set({ cwd: event.cwd })
            return
          } else {
            throw new ApiError(event.text, 500)
          }
        }
        throw new ApiError('The connection to OmniShell was lost.', 0)
      } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 0 || attempt >= 4) throw error
        await new Promise((resolve) => setTimeout(resolve, 500 * 2 ** attempt))
      }
    }
  }

  async type(runId: string, text: string) {
    await api('POST', `/runs/${runId}/input`, { text }).catch(() => {})
  }

  async stop(runId: string) {
    await api('DELETE', `/runs/${runId}`).catch(() => {})
  }

  /** Ask why a step failed, and put the fix in its place in the plan. */
  async fix(planId: string, stepId: string) {
    const plan = this.plan(planId)
    const step = plan?.steps.find((s) => s.id === stepId)
    if (!plan || !step?.runId || this.state.thinking) return
    const tried = [...plan.tried, step.command]
    const rest = plan.steps.filter((s) => s.status === 'waiting')
    await this.listen(
      'Working out what went wrong',
      stream('POST', '/heal', { conversation: this.conversation, run: step.runId, tried }),
      plan.query,
      (steps) => {
        // The steps that were still to come move below the fix.
        this.patchPlan(planId, (p) => ({ ...p, fixed: true, steps: p.steps.filter((s) => s.status !== 'waiting') }))
        this.autoRun(this.addPlan([...steps, ...rest], plan.query, tried, plan.fixes + 1))
      },
    )
  }

  // -- editing ------------------------------------------------------------------------

  async edit(planId: string, stepId: string, command: string) {
    const step = this.plan(planId)?.steps.find((s) => s.id === stepId)
    if (!step || !command.trim() || command.trim() === step.command) return
    const checked = await api<ProposedStep>('POST', '/assess', {
      command: command.trim(),
      conversation: this.conversation,
    })
    this.patchStep(planId, stepId, { ...checked, explanation: '', confirming: false, error: undefined })
  }

  skip(planId: string, stepId: string) {
    this.patchStep(planId, stepId, { status: 'skipped', confirming: false })
  }

  cancelConfirm(planId: string, stepId: string) {
    this.patchStep(planId, stepId, { confirming: false })
  }

  startOver() {
    void api('DELETE', `/conversations/${this.conversation}`).catch(() => {})
    this.conversation = newId()
    this.set({ items: [], thinking: null, cwd: '' })
  }
}

function newStep(step: ProposedStep): Step {
  const { command, explanation, assessment, decision } = step
  return { id: newId(), command, explanation, assessment, decision, status: 'waiting', output: null, version: 0 }
}
