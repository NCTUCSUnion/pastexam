import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { createLetterField, createLetters, createWater } from '@/utils/letterField'

// Small, since the tests below run many frames
const WIDTH = 480
const HEIGHT = 320

function fakeCanvas() {
  const drawn = []
  const context = {
    setTransform: vi.fn(),
    clearRect: vi.fn(() => {
      drawn.length = 0
    }),
    fillText: vi.fn((text, x, y) => drawn.push({ text, x, y })),
  }
  const canvas = {
    getContext: () => context,
    getBoundingClientRect: () => ({ left: 0, top: 0, width: WIDTH, height: HEIGHT }),
  }
  return { canvas, context, drawn }
}

describe('letterField', () => {
  const originalMatchMedia = window.matchMedia
  let frames
  let now

  const runFrames = (count) => {
    for (let i = 0; i < count; i++) {
      now += 1000 / 60
      const [callback] = frames.splice(0)
      callback?.(now)
    }
  }

  const mouseMove = (clientX, clientY) =>
    window.dispatchEvent(new MouseEvent('pointermove', { clientX, clientY }))

  beforeEach(() => {
    frames = []
    now = 1000
    vi.stubGlobal('requestAnimationFrame', (callback) => frames.push(callback))
    vi.stubGlobal('cancelAnimationFrame', () => frames.splice(0))
  })

  afterEach(() => {
    window.matchMedia = originalMatchMedia
    vi.unstubAllGlobals()
  })

  it('places the same letters every time', () => {
    expect(createLetters(WIDTH, HEIGHT)).toEqual(createLetters(WIDTH, HEIGHT))
  })

  // Runs the background from the start, with the mouse drawn from left to right or not at all
  const simulate = (useMouse, restingFrames) => {
    const { canvas, drawn } = fakeCanvas()
    const field = createLetterField(canvas, { dark: true })
    for (let i = 0; i <= 40; i++) {
      if (useMouse) mouseMove(40 + i * 8, 160)
      runFrames(1)
    }
    runFrames(restingFrames)
    field.destroy()
    return [...drawn]
  }

  it('carries the letters near the mouse along, and lets them float back', () => {
    const shifts = (restingFrames) => {
      const calm = simulate(false, restingFrames)
      return simulate(true, restingFrames).map((letter, i) => ({
        ...letter,
        shift: letter.x - calm[i].x,
      }))
    }

    const near = shifts(0).filter((letter) => Math.hypot(letter.x - 260, letter.y - 160) < 50)
    expect(near.length).toBeGreaterThan(2)
    expect(Math.min(...near.map((letter) => letter.shift))).toBeGreaterThan(10)

    expect(Math.max(...shifts(900).map((letter) => Math.abs(letter.shift)))).toBeLessThan(3)
  })

  it('makes water flow back beside a stroke and calm down', () => {
    const water = createWater(WIDTH, HEIGHT)
    for (let i = 0; i < 20; i++) {
      water.stir({ x: 140 + i * 10, y: 160 }, { x: 150 + i * 10, y: 160 }, 1 / 60)
      water.step(1 / 60)
    }
    expect(water.speedAt(330, 160)[0]).toBeGreaterThan(100)
    expect(water.speedAt(240, 290)[0]).toBeLessThan(0)

    for (let i = 0; i < 480; i++) water.step(1 / 60)
    expect(Math.hypot(...water.speedAt(330, 160))).toBeLessThan(5)
  })

  it('stays still for people who prefer reduced motion', () => {
    window.matchMedia = vi.fn(() => ({ matches: true }))
    const { canvas, drawn } = fakeCanvas()
    const field = createLetterField(canvas, { dark: true })

    expect(drawn.length).toBeGreaterThan(0)
    expect(frames).toHaveLength(0)
    field.destroy()
  })

  it('redraws in the other colour when the theme changes', () => {
    const { canvas, context } = fakeCanvas()
    const field = createLetterField(canvas, { dark: true })
    const darkColour = context.fillStyle
    field.setDark(false)
    expect(context.fillStyle).not.toBe(darkColour)
    field.destroy()
  })

  it('stops drawing once destroyed', () => {
    const { canvas, context } = fakeCanvas()
    const field = createLetterField(canvas, { dark: true })
    field.destroy()
    context.fillText.mockClear()

    mouseMove(240, 160)
    window.dispatchEvent(new Event('resize'))
    runFrames(5)
    expect(context.fillText).not.toHaveBeenCalled()
  })
})
