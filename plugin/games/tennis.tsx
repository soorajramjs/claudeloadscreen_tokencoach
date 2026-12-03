// Desk Tennis: you (left paddle) against the computer (right paddle). Move the mouse over
// the court, or use the up/down arrows (W/S), to move your paddle. First to 7 wins.
// Where the ball meets your paddle sets its angle; every return makes it a little faster.
import type { ClientModule } from 'claude-code'

type Props = { best?: number }
type S = {
  mode: 'ready' | 'play' | 'point' | 'over'
  you: number // paddle centre rows
  cpu: number
  bx: number
  by: number
  vx: number
  vy: number
  sYou: number
  sCpu: number
  rally: number
  bestRally: number // this session's longest rally
  best: number // longest rally ever (from props)
  wait: number // frames until the next serve
  serveTo: 1 | -1
  t: number
  msg: string
}

const H = 13 // rows inside the court
const PAD = 3 // paddle height in rows
const WIN = 7

function serve(s: S, dir: 1 | -1, W: number): S {
  return {
    ...s,
    mode: 'play',
    bx: W / 2,
    by: H / 2,
    vx: 0.55 * dir,
    vy: (Math.random() - 0.5) * 0.5,
    rally: 0,
    msg: '',
  }
}

function fresh(best: number, W: number): S {
  return {
    mode: 'ready', you: H / 2, cpu: H / 2, bx: W / 2, by: H / 2, vx: 0, vy: 0,
    sYou: 0, sCpu: 0, rally: 0, bestRally: 0, best, wait: 0, serveTo: -1, t: 0,
    msg: 'Click the court to serve, then move the mouse (or up/down) to play.',
  }
}

const TennisGame: ClientModule<Props, S> = (props, surface) => {
  const { Box, Text } = surface.elements
  const W = Math.max(36, Math.min(surface.columns || 56, 70))
  const get = () => surface.state as S
  const clamp = (v: number) => Math.max(PAD / 2, Math.min(H - PAD / 2, v))

  const start = (n: S): S => (n.mode === 'ready' ? serve(n, -1, W) : n.mode === 'over' ? serve({ ...fresh(n.best, W), best: n.best }, -1, W) : n)

  if (surface.state === undefined) {
    surface.onPointer(p => {
      const s = get()
      if (p.type === 'move' || p.type === 'down') {
        // row 1 is the top wall line, so court row = pointer row - 1
        const row = (p.fine?.y ?? p.y + 0.5) - 1
        let n: S = { ...s, you: clamp(row) }
        if (p.type === 'down') n = start(n)
        surface.setState(n)
      }
    })
    surface.onKey(k => {
      const s = get()
      if (k.key === 'up' || k.key === 'w') surface.setState(start({ ...s, you: clamp(s.you - 1.5) }))
      else if (k.key === 'down' || k.key === 's') surface.setState(start({ ...s, you: clamp(s.you + 1.5) }))
      else if (k.key === ' ' || k.key === 'return') surface.setState(start(s))
    })
    surface.every(40, () => {
      const s = get()
      if (s.mode === 'ready' || s.mode === 'over') return
      const n: S = { ...s, t: s.t + 1 }
      if (n.mode === 'point') {
        n.wait -= 1
        if (n.wait <= 0) surface.setState(serve(n, n.serveTo, W))
        else surface.setState(n)
        return
      }
      // computer: follows the ball with a capped speed and a small lag
      const target = n.vx > 0 ? n.by : H / 2
      const step = Math.min(0.32 + n.sYou * 0.02, Math.abs(target - n.cpu))
      n.cpu = clamp(n.cpu + Math.sign(target - n.cpu) * step)
      // ball
      n.bx += n.vx
      n.by += n.vy
      if (n.by < 0) { n.by = -n.by; n.vy = -n.vy }
      if (n.by > H - 0.01) { n.by = 2 * (H - 0.01) - n.by; n.vy = -n.vy }
      const hit = (pad: number) => Math.abs(n.by - pad) <= PAD / 2 + 0.4
      const bounce = (pad: number, dir: 1 | -1) => {
        const off = (n.by - pad) / (PAD / 2) // -1 .. 1
        const speed = Math.min(1.5, Math.hypot(n.vx, n.vy) * 1.06)
        const ang = off * 0.9
        n.vx = Math.cos(ang) * speed * dir
        n.vy = Math.sin(ang) * speed
        n.rally += 1
      }
      if (n.vx < 0 && n.bx <= 2 && n.bx >= 0.6 && hit(n.you)) {
        n.bx = 2
        bounce(n.you, 1)
      } else if (n.vx > 0 && n.bx >= W - 3 && n.bx <= W - 1.6 && hit(n.cpu)) {
        n.bx = W - 3
        bounce(n.cpu, -1)
      }
      const scored = n.bx < 0 ? 'cpu' : n.bx > W - 1 ? 'you' : null
      if (scored) {
        if (scored === 'you') n.sYou += 1
        else n.sCpu += 1
        if (n.rally > n.bestRally) n.bestRally = n.rally
        if (n.rally > n.best) {
          n.best = n.rally
          surface.post({ game: 'tennis', best: n.rally })
        }
        n.serveTo = scored === 'you' ? 1 : -1
        if (n.sYou >= WIN || n.sCpu >= WIN) {
          n.mode = 'over'
          n.msg = n.sYou > n.sCpu ? `You win ${n.sYou}-${n.sCpu}! Click or press space to play again.` : `Computer wins ${n.sCpu}-${n.sYou}. Click or press space for a rematch.`
        } else {
          n.mode = 'point'
          n.wait = 22
          n.msg = scored === 'you' ? 'Your point.' : 'Computer’s point.'
        }
      }
      surface.setState(n)
    })
    surface.setState(fresh(props.best ?? 0, W))
  }

  const s = surface.state ?? fresh(props.best ?? 0, W)
  const best = Math.max(s.best, props.best ?? 0)

  // ---- draw ----------------------------------------------------------------
  type Cell = [string, string]
  const rows: Cell[][] = Array.from({ length: H + 2 }, () => Array.from({ length: W }, () => [' ', 'court'] as Cell))
  const put = (x: number, y: number, ch: string, st: string) => {
    if (y >= 0 && y < H + 2 && x >= 0 && x < W) rows[y][x] = [ch, st]
  }
  for (let x = 0; x < W; x++) {
    put(x, 0, '─', 'wall')
    put(x, H + 1, '─', 'wall')
  }
  const mid = Math.floor(W / 2)
  for (let y = 1; y <= H; y++) if (y % 2) put(mid, y, '┆', 'net')
  const paddle = (x: number, c: number, st: string) => {
    const top = Math.round(c - PAD / 2)
    for (let i = 0; i < PAD; i++) put(x, 1 + top + i, '█', st)
  }
  paddle(1, s.you, 'you')
  paddle(W - 2, s.cpu, 'cpu')
  if (s.mode === 'play' || s.mode === 'point') put(Math.round(s.bx), 1 + Math.min(H - 1, Math.floor(s.by)), '●', 'ball')

  const COLOR: Record<string, string | undefined> = {
    court: undefined, wall: 'text-muted', net: 'text-muted', you: 'text-accent', cpu: 'text-danger', ball: 'text-warning',
  }
  const lines = rows.map((row, y) => {
    const spans: { t: string; st: string }[] = []
    for (const [ch, st] of row) {
      const last = spans[spans.length - 1]
      if (last && last.st === st) last.t += ch
      else spans.push({ t: ch, st })
    }
    return (
      <Box key={`r${y}`} flexDirection="row">
        {spans.map((sp, i) => (
          <Text key={`s${y}-${i}`} mono wrap="clip" color={COLOR[sp.st]} dimColor={sp.st === 'net'}>
            {sp.t.replace(/ /g, ' ')}
          </Text>
        ))}
      </Box>
    )
  })

  return (
    <Box flexDirection="column">
      <Box flexDirection="row" justifyContent="space-between">
        <Text weight="semibold">Desk Tennis</Text>
        <Text mono>
          you {s.sYou}  {'·'}  {s.sCpu} cpu   rally {s.rally}  best {best}
        </Text>
      </Box>
      {lines}
      <Text size="footnote" color="subtle">
        {s.msg || 'Move the mouse over the court (or up/down) to move your paddle. First to 7.'}
      </Text>
    </Box>
  )
}

export default TennisGame
