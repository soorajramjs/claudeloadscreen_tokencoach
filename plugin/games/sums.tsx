// Quick Sums: ten mental-maths sums against the clock. Type the answer; it moves on by itself
// when the answer is right. A wrong answer of full length adds 3 seconds.
import type { ClientModule } from 'claude-code'

type Props = { best?: number }
type Q = { text: string; answer: number }
type S = {
  mode: 'ready' | 'play' | 'over'
  qs: Q[]
  at: number
  typed: string
  tenths: number // time in tenths of a second, penalties included
  wrong: number
  flash: string
  best: number // tenths; 0 = none yet
}

const COUNT = 10

function make(): Q[] {
  const r = (a: number, b: number) => a + Math.floor(Math.random() * (b - a + 1))
  const out: Q[] = []
  for (let i = 0; i < COUNT; i++) {
    const kind = i < 3 ? 0 : i < 6 ? r(0, 1) : r(0, 2)
    if (kind === 0) {
      const a = r(12, 89)
      const b = r(11, 79)
      out.push({ text: `${a} + ${b}`, answer: a + b })
    } else if (kind === 1) {
      const a = r(30, 99)
      const b = r(11, a - 5)
      out.push({ text: `${a} − ${b}`, answer: a - b })
    } else {
      const a = r(3, 12)
      const b = r(4, 15)
      out.push({ text: `${a} × ${b}`, answer: a * b })
    }
  }
  return out
}

function fresh(best: number): S {
  return { mode: 'ready', qs: make(), at: 0, typed: '', tenths: 0, wrong: 0, flash: '', best }
}

const SumsGame: ClientModule<Props, S> = (props, surface) => {
  const { Box, Text, Button } = surface.elements
  const get = () => surface.state as S

  const type = (d: string) => {
    const s = get()
    if (s.mode === 'over') return
    const n: S = { ...s, mode: 'play', typed: (s.typed + d).slice(0, 4), flash: '' }
    const q = n.qs[n.at]
    if (Number(n.typed) === q.answer) {
      n.at += 1
      n.typed = ''
      if (n.at >= COUNT) {
        n.mode = 'over'
        if (!n.best || n.tenths < n.best) {
          n.best = n.tenths
          surface.post({ game: 'sums', best: n.tenths })
        }
      }
    } else if (n.typed.length >= String(q.answer).length) {
      n.wrong += 1
      n.tenths += 30
      n.flash = `${n.typed} is not it (+3 s)`
      n.typed = ''
    }
    surface.setState(n)
  }

  if (surface.state === undefined) {
    surface.onKey(k => {
      const s = get()
      if (/^[0-9]$/.test(k.key)) type(k.key)
      else if (k.key === 'backspace') surface.setState({ ...s, typed: s.typed.slice(0, -1) })
      else if ((k.key === 'return' || k.key === ' ') && s.mode === 'over') surface.setState(fresh(s.best))
    })
    surface.every(100, () => {
      const s = get()
      if (s.mode === 'play') surface.setState({ ...s, tenths: s.tenths + 1 })
    })
    surface.setState(fresh(props.best ?? 0))
  }

  const s = surface.state ?? fresh(props.best ?? 0)
  const best = s.best || props.best || 0
  const secs = (t: number) => (t / 10).toFixed(1) + ' s'
  const filled = Math.round((s.at / COUNT) * 20)
  const bar = '█'.repeat(filled) + '░'.repeat(20 - filled)

  return (
    <Box flexDirection="column" gap={1}>
      <Box flexDirection="row" justifyContent="space-between">
        <Text weight="semibold">Quick Sums</Text>
        <Text mono>
          {Math.min(s.at + 1, COUNT)} / {COUNT}  {secs(s.tenths)}  best {best ? secs(best) : '-'}
        </Text>
      </Box>
      {s.mode === 'over' ? (
        <Box flexDirection="column">
          <Text size="heading" weight="semibold" color="text-success">
            Done in {secs(s.tenths)}{s.wrong ? ` (${s.wrong} wrong)` : ''}
            {s.tenths <= best ? '. A new best!' : ''}
          </Text>
          <Text size="footnote" color="subtle">Press Enter or the button to go again.</Text>
        </Box>
      ) : (
        <Box flexDirection="column">
          <Text size="title" mono>
            {s.qs[s.at].text} = {s.typed || '_'}
          </Text>
          <Text size="footnote" color={s.flash ? 'text-danger' : 'subtle'}>
            {s.flash || (s.mode === 'ready' ? 'Click here, then type the answer. The clock starts with your first digit.' : 'Type the answer.')}
          </Text>
        </Box>
      )}
      <Text mono color="text-accent">{bar}</Text>
      <Box flexDirection="row" flexWrap="wrap" gap={1}>
        {s.mode !== 'over'
          ? ['1', '2', '3', '4', '5', '6', '7', '8', '9', '0'].map(d => (
              <Button key={`d${d}`} label={d} onPress={() => type(d)} />
            ))
          : null}
        <Button key="again" label="New round" onPress={() => surface.setState(fresh(get().best))} />
      </Box>
    </Box>
  )
}

export default SumsGame
