/**
 * Turns raw terminal output into styled lines.
 *
 * Handles what command-line programs use in ordinary output: colours, carriage returns
 * and cursor movement for progress bars. Full-screen programs are not supported.
 */

export interface Style {
  color?: number | string
  background?: number | string
  bold?: boolean
  dim?: boolean
  italic?: boolean
  underline?: boolean
  inverse?: boolean
}

export interface Segment {
  text: string
  style: Style
}

/** Finished lines never change, so React can skip them by comparing references. */
export type Line = readonly Segment[]

const PLAIN: Style = {}
/** Programs that redraw several lines at once stay within this many. */
const LIVE_ROWS = 60
const MAX_LINES = 5000

interface Cell {
  char: string
  style: Style
}

function toLine(cells: Cell[]): Line {
  const segments: Segment[] = []
  for (const cell of cells) {
    const last = segments[segments.length - 1]
    if (last && last.style === cell.style) last.text += cell.char
    else segments.push({ text: cell.char, style: cell.style })
  }
  return segments
}

export class TerminalBuffer {
  /** Lines that scrolled out of reach of the cursor. */
  private done: Line[] = []
  private live: Cell[][] = [[]]
  private row = 0
  private column = 0
  private style: Style = PLAIN
  /** An escape sequence cut off at the end of a chunk. */
  private partial = ''
  private cache: Line[] | null = null
  dropped = 0

  write(input: string): void {
    const text = this.partial + input
    this.partial = ''
    this.cache = null
    let i = 0
    while (i < text.length) {
      const char = text[i]
      if (char === '\x1b') {
        const length = this.escape(text, i)
        if (length === 0) {
          // Give up on an unfinished sequence that is implausibly long.
          if (text.length - i < 4096) this.partial = text.slice(i)
          return
        }
        i += length
        continue
      }
      if (char === '\n') this.newline()
      else if (char === '\r') this.column = 0
      else if (char === '\b') this.column = Math.max(0, this.column - 1)
      else if (char === '\t') {
        do this.put(' ')
        while (this.column % 8)
      } else if (char >= ' ') {
        const symbol = String.fromCodePoint(text.codePointAt(i)!)
        this.put(symbol)
        i += symbol.length
        continue
      }
      i += 1
    }
  }

  get lines(): Line[] {
    this.cache ??= [...this.done, ...this.live.map(toLine)]
    return this.cache
  }

  get text(): string {
    return this.lines.map((line) => line.map((s) => s.text).join('').trimEnd()).join('\n').trimEnd()
  }

  private put(char: string) {
    const cells = this.live[this.row]
    while (cells.length < this.column) cells.push({ char: ' ', style: PLAIN })
    cells[this.column++] = { char, style: this.style }
  }

  private newline() {
    this.row += 1
    this.column = 0
    if (this.row === this.live.length) this.live.push([])
    if (this.live.length > LIVE_ROWS) {
      this.done.push(toLine(this.live.shift()!))
      this.row -= 1
      if (this.done.length > MAX_LINES * 1.2) {
        const extra = this.done.length - MAX_LINES
        this.done.splice(0, extra)
        this.dropped += extra
      }
    }
  }

  /** Handle the escape sequence at `start`; returns its length, or 0 if it is incomplete. */
  private escape(text: string, start: number): number {
    const kind = text[start + 1]
    if (kind === undefined) return 0
    if (kind === '[') {
      let end = start + 2
      while (end < text.length && !(text[end] >= '@' && text[end] <= '~')) end += 1
      if (end === text.length) return 0
      this.control(text[end], text.slice(start + 2, end))
      return end - start + 1
    }
    if (kind === ']' || kind === 'P' || kind === '_' || kind === '^') {
      // Window titles and links: skip to the terminator.
      const bell = text.indexOf('\x07', start)
      const st = text.indexOf('\x1b\\', start + 1)
      if (bell < 0 && st < 0) return 0
      return bell >= 0 && (st < 0 || bell < st) ? bell - start + 1 : st - start + 2
    }
    if (kind === '(' || kind === ')') return start + 2 < text.length ? 3 : 0
    return 2
  }

  private control(command: string, body: string) {
    if (/[?<=>]/.test(body)) return
    const values = body.split(/[;:]/).map((v) => (v === '' ? 0 : Number(v)))
    const amount = Math.max(1, values[0] || 0)
    const cells = this.live[this.row]
    switch (command) {
      case 'm':
        this.style = nextStyle(this.style, values)
        break
      case 'A':
      case 'F':
        this.row = Math.max(0, this.row - amount)
        if (command === 'F') this.column = 0
        break
      case 'B':
      case 'E':
        this.row = Math.min(this.live.length - 1, this.row + amount)
        if (command === 'E') this.column = 0
        break
      case 'C':
        this.column = Math.min(500, this.column + amount)
        break
      case 'D':
        this.column = Math.max(0, this.column - amount)
        break
      case 'G':
        this.column = Math.min(500, amount - 1)
        break
      case 'K':
        if (values[0] === 0) cells.length = Math.min(cells.length, this.column)
        else if (values[0] === 2) cells.length = 0
        else for (let i = 0; i < Math.min(this.column + 1, cells.length); i++) cells[i] = { char: ' ', style: PLAIN }
        break
      case 'J':
        if (values[0] === 0) {
          cells.length = Math.min(cells.length, this.column)
          this.live.length = this.row + 1
        }
        break
    }
  }
}

function nextStyle(current: Style, codes: number[]): Style {
  const style: Style = { ...current }
  for (let i = 0; i < codes.length; i++) {
    const code = codes[i]
    if (code === 0) for (const key of Object.keys(style)) delete style[key as keyof Style]
    else if (code === 1) style.bold = true
    else if (code === 2) style.dim = true
    else if (code === 3) style.italic = true
    else if (code === 4) style.underline = true
    else if (code === 7) style.inverse = true
    else if (code === 22) {
      delete style.bold
      delete style.dim
    } else if (code === 23) delete style.italic
    else if (code === 24) delete style.underline
    else if (code === 27) delete style.inverse
    else if (code >= 30 && code <= 37) style.color = code - 30
    else if (code >= 90 && code <= 97) style.color = code - 82
    else if (code >= 40 && code <= 47) style.background = code - 40
    else if (code >= 100 && code <= 107) style.background = code - 92
    else if (code === 39) delete style.color
    else if (code === 49) delete style.background
    else if (code === 38 || code === 48) {
      let value: number | string | undefined
      if (codes[i + 1] === 5) {
        value = paletteColor(codes[i + 2])
        i += 2
      } else if (codes[i + 1] === 2) {
        const [r, g, b] = codes.slice(i + 2, i + 5).map((v) => Math.min(255, v || 0))
        value = `rgb(${r} ${g} ${b})`
        i += 4
      }
      if (value !== undefined) style[code === 38 ? 'color' : 'background'] = value
    }
  }
  return Object.keys(style).length ? style : PLAIN
}

/** The 256-colour palette: 16 named colours, a 6×6×6 cube, then greys. */
function paletteColor(index: number): number | string | undefined {
  if (!(index >= 0 && index <= 255)) return undefined
  if (index < 16) return index
  if (index >= 232) {
    const grey = 8 + (index - 232) * 10
    return `rgb(${grey} ${grey} ${grey})`
  }
  const level = (n: number) => (n ? 55 + n * 40 : 0)
  const cube = index - 16
  return `rgb(${level(Math.floor(cube / 36))} ${level(Math.floor(cube / 6) % 6)} ${level(cube % 6)})`
}
