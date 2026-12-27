import type { Mode } from '@/lib/types'

export const MODES: Record<Mode, { label: string; detail: string }> = {
  newbie: { label: 'Newbie', detail: 'Explains every command in detail and always asks before running.' },
  pro: { label: 'Pro', detail: 'Short explanations, and always asks before running.' },
  god: { label: 'God', detail: 'Runs commands and fixes without asking. Still asks before anything that can destroy data.' },
}
