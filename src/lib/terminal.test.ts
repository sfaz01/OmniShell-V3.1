import { describe, expect, it } from 'vitest'
import { TerminalBuffer } from './terminal'

function show(...chunks: string[]) {
  const buffer = new TerminalBuffer()
  chunks.forEach((chunk) => buffer.write(chunk))
  return buffer
}

describe('TerminalBuffer', () => {
  it('splits lines', () => expect(show('a\r\nb\n').text).toBe('a\nb'))
  it('overwrites progress bars', () => expect(show('10%\r50%\r100%').text).toBe('100%'))
  it('keeps what a shorter line does not cover', () => expect(show('abcdef\rXY').text).toBe('XYcdef'))
  it('clears to the end of the line', () => expect(show('abcdef\rXY\x1b[K').text).toBe('XY'))
  it('redraws earlier lines', () => expect(show('one\ntwo\n\x1b[2A\x1b[2KONE\n').text).toBe('ONE\ntwo'))
  it('handles backspace', () => expect(show('ab\bc').text).toBe('ac'))
  it('skips titles and links', () =>
    expect(show('\x1b]0;title\x07a\x1b]8;;http://x\x1b\\link\x1b]8;;\x1b\\').text).toBe('alink'))
  it('joins sequences split across chunks', () => {
    const buffer = show('\x1b[3', '1mred\x1b', '[0m plain')
    expect(buffer.text).toBe('red plain')
    expect(buffer.lines[0].map((s) => s.style.color)).toEqual([1, undefined])
  })
  it('reads 256 and true colours', () => {
    const [a, b, c] = show('\x1b[38;5;196mA\x1b[38;2;1;2;3mB\x1b[0;92mC').lines[0]
    expect([a.style.color, b.style.color, c.style.color]).toEqual(['rgb(255 0 0)', 'rgb(1 2 3)', 10])
  })
  it('keeps emoji whole', () => expect(show('🙂\bx').text).toBe('x'))
  it('does not hang on huge or broken input', () => {
    const buffer = show('\x1b[' + '1;'.repeat(5000), 'x\n'.repeat(20000))
    expect(buffer.lines.length).toBeLessThan(6200)
    expect(buffer.dropped).toBeGreaterThan(0)
  })
  it('keeps finished lines identical between updates', () => {
    const buffer = show('line\n'.repeat(100))
    const before = buffer.lines[0]
    buffer.write('more\n')
    expect(buffer.lines[0]).toBe(before)
  })
})
