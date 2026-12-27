/** Talks to the local OmniShell server. */

const TOKEN_KEY = 'omnishell-token'

/** `omni web` opens the page with the token in the fragment. Keep it for reloads and hide it. */
function readToken(): string {
  const match = /[#&]token=([\w-]+)/.exec(location.hash)
  if (match) {
    sessionStorage.setItem(TOKEN_KEY, match[1])
    history.replaceState(null, '', location.pathname)
    return match[1]
  }
  return sessionStorage.getItem(TOKEN_KEY) ?? ''
}

const token = readToken()

export class ApiError extends Error {
  readonly status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function call(method: string, path: string, body?: unknown): Promise<Response> {
  let response: Response
  try {
    response = await fetch(`./api${path}`, {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('OmniShell is not running. Start it again with: omni web', 0)
  }
  if (!response.ok) {
    const data = (await response.json().catch(() => ({}))) as { error?: string }
    throw new ApiError(data.error ?? `The request failed (${response.status}).`, response.status)
  }
  return response
}

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  return (await call(method, path, body)).json() as Promise<T>
}

/** Read a response that sends one JSON object per line, as each line arrives. */
export async function* stream<T>(method: string, path: string, body?: unknown): AsyncGenerator<T> {
  const response = await call(method, path, body)
  const reader = response.body!.getReader()
  const decoder = new TextDecoder()
  let pending = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      pending += decoder.decode(value, { stream: !done })
      const lines = pending.split('\n')
      pending = lines.pop()!
      for (const line of lines) if (line) yield JSON.parse(line) as T
      if (done) return
    }
  } catch (error) {
    if (error instanceof TypeError) {
      throw new ApiError('The connection to OmniShell was lost. Is it still running?', 0)
    }
    throw error
  } finally {
    reader.cancel().catch(() => {})
  }
}

export const message = (error: unknown) => (error instanceof Error ? error.message : String(error))
