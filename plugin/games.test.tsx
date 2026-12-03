import { expect, mock, test } from 'claude-code/testing'

const PANE = {
  plugin: 'usage-home',
  component: 'Pane',
  requestId: 'usage-home',
  props: {
    title: 'Claude Coach',
    isFocused: true,
    bodyColumns: 70,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 40 },
    view: {},
  },
} as const

// The text a game draws, flattened (a Client's tree is read with drawn, not find).
async function textIn(ui: any, key: string): Promise<string> {
  const walk = (n: any): string =>
    typeof n === 'string' ? n : !n ? '' : Array.isArray(n) ? n.map(walk).join('') : walk(n.children) + (n.type === 'Text' ? ' | ' : '')
  return walk(await ui.drawn({ in: key }))
}

test('Desk Tennis and Quick Sums draw and play on the desktop', async ($, on) => {
  on('ui.open', () => ({ value: { isPlaced: true } }))
  mock.store(on)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })

  // coach -> games
  await ui.press({ key: 'to-games' })
  expect(await ui.find({ type: 'Text', text: /Play while Claude works/ })).toBeTruthy()

  await ui.press({ key: 'pick-tennis' })
  // Desk Tennis: serve, follow the ball with the mouse, a rally happens
  await ui.resize({ columns: 56, rows: 18, in: 'game-tennis' })
  await ui.pointer({ type: 'down', x: 2, y: 7, button: 'left', in: 'game-tennis' })
  await ui.pointer({ type: 'up', x: 2, y: 7, button: 'left', in: 'game-tennis' })
  for (let i = 0; i < 600; i++) {
    if (i % 20 === 0 && !/you 0  ·  0 cpu/.test(await textIn(ui, 'game-tennis'))) break
    const txt = await textIn(ui, 'game-tennis')
    const m = txt.match(/\u25cf/)
    await ui.advance(40)
    if (i % 3 === 0 && m) {
      // move the paddle to the ball's row (read from the drawing)
      const lines = txt.split(' | ')
      const row = lines.findIndex(l => l.includes('\u25cf'))
      if (row > 1) await ui.pointer({ type: 'move', x: 2, y: row - 1, in: 'game-tennis' })
    }
  }
  const tennis = await textIn(ui, 'game-tennis')
  expect(tennis).toMatch(/Desk Tennis/)
  expect(tennis).toMatch(/you \d+/)
  expect(tennis).not.toMatch(/you 0  \u00b7  0 cpu/)

  // Quick Sums: read each sum and type its answer
  await ui.press({ key: 'pick-sums' })
  for (let i = 0; i < 10; i++) {
    const q = await textIn(ui, 'game-sums')
    const m = q.match(/(\d+)\s*([+−×])\s*(\d+)/)
    expect(m).toBeTruthy()
    const a = Number(m![1])
    const b = Number(m![3])
    const ans = m![2] === '+' ? a + b : m![2] === '×' ? a * b : a - b
    for (const d of String(ans)) await ui.key({ key: d, in: 'game-sums' })
    await ui.advance(200)
  }
  expect(await textIn(ui, 'game-sums')).toMatch(/Done in/)

  // back to the coach
  await ui.press({ key: 'to-coach' })
  expect(await ui.find({ type: 'Text', text: /Play while Claude works/ })).toBeFalsy()
  await ui.unmount()
})
