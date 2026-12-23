// Grey code symbols floating in water. A slow current moves them without a fixed direction,
// and the pointer stirs the water: the letters are carried along and the wake dies down.
const SYMBOLS = [...'{}[]()<>;:=+-*/%&|^~!?#$@_\\01λ∑∏∀∃∈∉⊕¬∧∨→←≤≥≠∞√∂abcdefijknpqrstvxyzABEFNOT']
const TOKENS =
  '=> -> != == && || ++ << >> :: // /* */ </ /> 0x if do fn \\n \\0 &x *p [] {} () O(1) O(n) int for nil NaN 0xFF null void P=NP'.split(
    ' '
  )
const SIZES = [12, 14, 17]
const FONT = 'ui-monospace, Menlo, Consolas, "DejaVu Sans Mono", monospace'

const CELL = 32
const PRESSURE_ROUNDS = 18
const MAX_STIR_SPEED = 700
// Part of the pointer's speed that the water takes over
const STIR_SHARE = 0.62
// How fast the water calms down, and how fast the letters return to their place, per second
const WATER_DECAY = 0.75
const RETURN_RATE = 0.42
// Letters this far from their place are pulled back clearly harder
const FAR_OFF = 85

const pick = (list, random) => list[Math.floor(random() * list.length)]
const clamp = (value, min, max) => Math.min(max, Math.max(min, value))

// Letters always start in the same places, so resizing doesn't reshuffle them
function seededRandom() {
  let seed = 7
  return () => {
    seed = (seed * 16807) % 2147483647
    return (seed - 1) / 2147483646
  }
}

// The letters reach past every edge by a few gaps and wrap around there, out of sight
export function createLetters(width, height) {
  const random = seededRandom()
  const gap = width < 600 ? 34 : 42
  const columns = Math.ceil((width + 8 * gap) / gap)
  // An even number, because every other row is shifted
  const rows = Math.ceil((height + 8 * gap) / gap / 2) * 2
  const spanX = columns * gap
  const spanY = rows * gap
  const marginX = (spanX - width) / 2
  const marginY = (spanY - height) / 2
  const letters = []
  for (let row = 0; row < rows; row++) {
    for (let column = 0; column < columns; column++) {
      const text = pick(random() < 0.2 ? TOKENS : SYMBOLS, random)
      const homeX = column * gap + (row % 2 ? gap / 2 : 0) - marginX + (random() - 0.5) * gap * 0.34
      const homeY = row * gap - marginY + (random() - 0.5) * gap * 0.34
      letters.push({
        text,
        homeX,
        homeY,
        x: homeX,
        y: homeY,
        offsetX: 0,
        offsetY: 0,
        glow: 0,
        size: text.length > 2 ? SIZES[0] : pick(SIZES, random),
        opacity: 0.55 + random() * 0.45,
      })
    }
  }
  // Setting the font is slow, so letters of one size are drawn together
  letters.sort((a, b) => a.size - b.size)
  return { letters, spanX, spanY, marginX, marginY }
}

// An incompressible flow on a coarse grid. Cell (1, 1) sits at the top left corner.
export function createWater(width, height) {
  const columns = Math.ceil(width / CELL) + 3
  const rows = Math.ceil(height / CELL) + 3
  const grid = () => new Float32Array(columns * rows)
  let speedX = grid()
  let speedY = grid()
  let nextX = grid()
  let nextY = grid()
  let pressure = grid()
  let nextPressure = grid()
  const divergence = grid()

  function sample(field, x, y) {
    const column = clamp(x / CELL + 1, 0, columns - 1.001)
    const row = clamp(y / CELL + 1, 0, rows - 1.001)
    const left = Math.floor(column)
    const top = Math.floor(row)
    const fx = column - left
    const fy = row - top
    const i = top * columns + left
    return (
      (field[i] * (1 - fx) + field[i + 1] * fx) * (1 - fy) +
      (field[i + columns] * (1 - fx) + field[i + columns + 1] * fx) * fy
    )
  }

  function eachInnerCell(visit) {
    for (let row = 1; row < rows - 1; row++) {
      for (let column = 1; column < columns - 1; column++) visit(row * columns + column)
    }
  }

  return {
    speedAt: (x, y) => [sample(speedX, x, y), sample(speedY, x, y)],

    // Drag the water along the way the pointer went during this step
    stir(from, to, seconds) {
      const dx = to.x - from.x
      const dy = to.y - from.y
      const length = Math.hypot(dx, dy)
      if (!length) return
      const speed = Math.min(MAX_STIR_SPEED, length / seconds) * STIR_SHARE
      const radius = width < 600 ? 44 : 58
      const strength = 1 - Math.exp(-seconds * 14)
      for (let row = 0; row < rows; row++) {
        for (let column = 0; column < columns; column++) {
          const x = (column - 1) * CELL - from.x
          const y = (row - 1) * CELL - from.y
          const along = clamp((x * dx + y * dy) / (length * length), 0, 1)
          const distance = Math.hypot(x - dx * along, y - dy * along)
          const share = strength * Math.exp(-((distance / radius) ** 2))
          const i = row * columns + column
          speedX[i] += ((dx / length) * speed - speedX[i]) * share
          speedY[i] += ((dy / length) * speed - speedY[i]) * share
        }
      }
    },

    step(seconds) {
      const decay = Math.exp(-seconds * WATER_DECAY)
      for (let row = 0; row < rows; row++) {
        for (let column = 0; column < columns; column++) {
          const i = row * columns + column
          const x = (column - 1) * CELL - speedX[i] * seconds
          const y = (row - 1) * CELL - speedY[i] * seconds
          nextX[i] = sample(speedX, x, y) * decay
          nextY[i] = sample(speedY, x, y) * decay
        }
      }
      ;[speedX, nextX] = [nextX, speedX]
      ;[speedY, nextY] = [nextY, speedY]

      // Take out what would pile water up. This makes the eddies beside the wake, and keeps
      // the letters from being pushed into a heap.
      eachInnerCell((i) => {
        divergence[i] =
          (speedX[i + 1] - speedX[i - 1] + speedY[i + columns] - speedY[i - columns]) / 2
      })
      for (let round = 0; round < PRESSURE_ROUNDS; round++) {
        eachInnerCell((i) => {
          nextPressure[i] =
            (pressure[i - 1] +
              pressure[i + 1] +
              pressure[i - columns] +
              pressure[i + columns] -
              divergence[i]) /
            4
        })
        ;[pressure, nextPressure] = [nextPressure, pressure]
      }
      eachInnerCell((i) => {
        speedX[i] -= (pressure[i + 1] - pressure[i - 1]) / 2
        speedY[i] -= (pressure[i + columns] - pressure[i - columns]) / 2
      })
    },
  }
}

export function createLetterField(canvas, { dark }) {
  const context = canvas.getContext('2d')
  if (!context) return null

  const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  const pointer = { x: 0, y: 0, active: false }
  let previous = { x: 0, y: 0 }
  let field = null
  let water = null
  let width = 0
  let height = 0
  let ratio = 1
  let time = 0
  let frame = 0
  let lastFrame = 0

  function draw() {
    context.setTransform(ratio, 0, 0, ratio, 0, 0)
    context.clearRect(0, 0, width, height)
    context.textAlign = 'center'
    context.textBaseline = 'middle'
    context.fillStyle = dark ? '#c3c9d1' : '#495057'
    const base = dark ? 0.15 : 0.2
    let size = 0
    for (const letter of field.letters) {
      if (letter.size !== size) {
        size = letter.size
        context.font = `${size}px ${FONT}`
      }
      context.globalAlpha = Math.min(0.7, base * letter.opacity + letter.glow * 0.4)
      context.fillText(letter.text, letter.x, letter.y)
    }
  }

  function wrap(letter) {
    const { spanX, spanY, marginX, marginY } = field
    const shiftX = letter.homeX > width + marginX ? -spanX : letter.homeX < -marginX ? spanX : 0
    const shiftY = letter.homeY > height + marginY ? -spanY : letter.homeY < -marginY ? spanY : 0
    if (!shiftX && !shiftY) return
    letter.homeX += shiftX
    letter.homeY += shiftY
    letter.offsetX = 0
    letter.offsetY = 0
  }

  function move(seconds) {
    time += seconds
    if (pointer.active) water.stir(previous, pointer, seconds)
    previous = { x: pointer.x, y: pointer.y }
    water.step(seconds)

    // The current: a slow drift whose direction keeps turning, with wide eddies on top
    const angle = time * 0.11 + 0.6
    const driftX = Math.cos(angle) * 9 + Math.cos(time * 0.043) * 5
    const driftY = Math.sin(angle * 0.83) * 8 + 4
    const ease = 1 - Math.exp(-seconds * 5)
    for (const letter of field.letters) {
      letter.homeX += driftX * seconds
      letter.homeY += driftY * seconds
      wrap(letter)
      const { homeX, homeY } = letter
      const eddyX =
        26 * Math.sin(homeY * 0.0105 + time * 0.31) +
        14 * Math.sin(homeY * 0.019 - homeX * 0.006 - time * 0.23)
      const eddyY =
        24 * Math.sin(homeX * 0.0092 - time * 0.27) +
        13 * Math.sin(homeX * 0.017 + homeY * 0.005 + time * 0.21)
      letter.x = homeX + eddyX + letter.offsetX
      letter.y = homeY + eddyY + letter.offsetY

      const [speedX, speedY] = water.speedAt(letter.x, letter.y)
      const away = Math.hypot(letter.offsetX, letter.offsetY) / FAR_OFF
      const back = seconds * (RETURN_RATE + away * away * 1.1)
      letter.offsetX += speedX * seconds - letter.offsetX * back
      letter.offsetY += speedY * seconds - letter.offsetY * back
      letter.glow += (Math.min(1, Math.hypot(speedX, speedY) / 170) - letter.glow) * ease
    }
  }

  function tick(now) {
    frame = requestAnimationFrame(tick)
    const seconds = (now - lastFrame) / 1000
    // Screens faster than 60 Hz don't need more frames for this
    if (seconds < 0.015) return
    lastFrame = now
    move(Math.min(0.05, seconds))
    draw()
  }

  function resize() {
    const rect = canvas.getBoundingClientRect()
    // Phones change the height while their address bar hides, which needs no new letters
    const outgrown = !field || rect.width !== width || rect.height > height
    width = rect.width
    height = rect.height
    ratio = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = width * ratio
    canvas.height = height * ratio
    if (outgrown) {
      field = createLetters(width, height)
      water = createWater(width, height)
    }
    draw()
  }

  function follow({ clientX, clientY }) {
    const rect = canvas.getBoundingClientRect()
    pointer.x = clientX - rect.left
    pointer.y = clientY - rect.top
    // Coming back somewhere else is not a stroke through the water
    if (!pointer.active) previous = { x: pointer.x, y: pointer.y }
    pointer.active = true
  }

  function release() {
    pointer.active = false
  }

  // Touches have their own events: the browser cancels a finger's pointer events as soon
  // as it takes the drag for scrolling
  function followMouse(event) {
    if (event.pointerType !== 'touch') follow(event)
  }

  function followTouch(event) {
    follow(event.touches[0])
  }

  const listeners = new AbortController()
  const listen = (target, type, handler) =>
    target.addEventListener(type, handler, { passive: true, signal: listeners.signal })

  resize()
  listen(window, 'resize', resize)
  if (!still) {
    listen(window, 'pointermove', followMouse)
    listen(document.documentElement, 'pointerleave', release)
    listen(window, 'touchstart', followTouch)
    listen(window, 'touchmove', followTouch)
    listen(window, 'touchend', release)
    listen(window, 'touchcancel', release)
    frame = requestAnimationFrame(tick)
  }

  return {
    setDark(value) {
      dark = value
      draw()
    },
    destroy() {
      cancelAnimationFrame(frame)
      listeners.abort()
    },
  }
}
