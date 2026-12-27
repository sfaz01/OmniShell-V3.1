export type Risk = 'safe' | 'normal' | 'caution' | 'danger' | 'blocked'
export type Decision = 'run' | 'confirm' | 'confirm_danger' | 'block'
export type Mode = 'newbie' | 'pro' | 'god'

export interface Assessment {
  risk: Risk
  reasons: string[]
  read_only: boolean
  elevated: boolean
}

/** A command as the server proposes it. */
export interface ProposedStep {
  command: string
  explanation: string
  assessment: Assessment
  decision: Decision
}

export interface Provider {
  id: string
  label: string
  note: string
  key_url: string
  needs_key: boolean
  accepts_key: boolean
  has_key: boolean
  model: string
}

export interface Settings {
  provider: string
  base_url: string
  mode: Mode
  shell: string
  auto_inspect: boolean
  max_heal_attempts: number
  history_output: boolean
}

export interface AppState {
  version: string
  platform: {
    system: 'windows' | 'linux' | 'macos'
    name: string
    shell: string
    family: 'posix' | 'powershell'
    package_managers: string[]
    is_admin: boolean
    home: string
    separator: string
  }
  settings: Settings
  problem: string | null
  providers: Provider[]
}

export type AssistantEvent =
  | { type: 'inspect'; command: string; output: string; exit_code: number }
  | { type: 'answer'; text: string }
  | { type: 'plan'; steps: ProposedStep[] }
  | { type: 'error' | 'setup'; text: string }

export type RunEvent =
  | { type: 'output'; offset: number; text: string }
  | { type: 'exit'; exit_code: number; duration_ms: number; cwd: string; cancelled: boolean }
  | { type: 'error'; text: string }

export interface HistoryEntry {
  id: number
  timestamp: string
  query: string
  command: string
  status: string
  exit_code: number | null
  duration_ms: number | null
  cwd: string
  output?: string
}

export interface Snippet {
  name: string
  command: string
  description: string
  uses: number
  fields: { name: string; default: string | null }[]
}

export interface MetricsData {
  cpu: number
  cores: number
  memory: { total: number; used: number; percent: number }
  disks: { mount: string; total: number; used: number; free: number; percent: number }[]
  network: { down: number; up: number }
  battery: { percent: number; charging: boolean } | null
  uptime: number
  processes: { pid: number; name: string; cpu: number; memory: number }[]
}
