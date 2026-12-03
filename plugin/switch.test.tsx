import { expect, mock, test } from 'claude-code/testing'

const PANE = {
  plugin: 'usage-home', component: 'Pane', requestId: 'usage-home',
  props: { title: 'Claude Coach', isFocused: true, bodyColumns: 70, placement: 'dock', scroll: { offset: 0, bodyRows: 40 }, view: {} },
} as const

test('a long reply switches to the games and back', async ($, on) => {
  const clock = mock.clock(on)
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('turn.start', (_: any, e: any) => ({ turnId: e.turnId }))
  on('turn.complete', (_: any, e: any) => ({ text: e.answer }))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const raise = ($ as any).turn
  expect(typeof raise.start).toBe('function')

  await raise.start({ text: 'build it', turnId: 't1' })
  await clock.advance(5000)
  expect(await ui.find({ type: 'Text', text: /Play while Claude works/ })).toBeFalsy()
  await clock.advance(6000)
  expect(await ui.find({ type: 'Text', text: /Play while Claude works/ })).toBeTruthy()

  await raise.complete({ answer: 'done', durationMs: 11000, isAborted: false, turnId: 't1', reason: 'answer' })
  expect(await ui.find({ type: 'Text', text: /Play while Claude works/ })).toBeFalsy()

  // a quick reply never switches
  await raise.start({ text: 'hi', turnId: 't2' })
  await clock.advance(2000)
  await raise.complete({ answer: 'hey', durationMs: 2000, isAborted: false, turnId: 't2', reason: 'answer' })
  await clock.advance(20000)
  expect(await ui.find({ type: 'Text', text: /Play while Claude works/ })).toBeFalsy()
  await ui.unmount()
})
