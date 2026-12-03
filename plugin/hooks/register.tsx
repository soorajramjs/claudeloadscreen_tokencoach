import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Bests, GameId, Summary, View } from '../types'

const PANE = 'usage-home'
const TITLE = 'Claude Coach'
const PYTHON = 'python' // from PATH
const SCRIPT = 'D:\\Musings\\claude-coach\\scanner\\usage_scan.py'

const summary = atom({ plugin: 'usage-home', key: 'summary' } as const, null, {
  shape: 'summary-2',
})
const status = atom({ plugin: 'usage-home', key: 'status' } as const, '')

// ---- games while Claude works --------------------------------------------------
// A reply that runs past WAIT_MS switches the pane to the games; the reply's end
// switches it back to the coach. Best scores are kept across chats in $.store.
const WAIT_MS = 10000
const view = atom({ plugin: 'usage-home', key: 'view' } as const, 'coach' as View)
const game = atom({ plugin: 'usage-home', key: 'game' } as const, 'sums' as GameId)
const bests = atom({ plugin: 'usage-home', key: 'bests' } as const, { tennis: 0, sums: 0 } as Bests)
const busy = atom({ plugin: 'usage-home', key: 'busy' } as const, false)
// The last game that failed to load or draw, shown on the coach page ('' = none).
const fault = atom({ plugin: 'usage-home', key: 'fault' } as const, '')
const GAMES: { id: GameId; name: string; blurb: string }[] = [
  { id: 'sums', name: 'Quick Sums', blurb: '10 sums, against the clock' },
  { id: 'tennis', name: 'Desk Tennis', blurb: 'You against the computer, first to 7' },
]
const GAME_IDS: GameId[] = GAMES.map(g => g.id)

// ---- formatting ------------------------------------------------------------
function fmt(n: number | undefined | null): string {
  const v = n ?? 0
  if (v >= 1e9) return (v / 1e9).toFixed(2) + 'B'
  if (v >= 1e6) return (v / 1e6).toFixed(1) + 'M'
  if (v >= 1e3) return (v / 1e3).toFixed(0) + 'k'
  return String(Math.round(v))
}
// The pane turns an SVG into image data, which can fail on characters outside
// plain ASCII (an en dash blanked the hour grid): write those as &#...; codes.
function ascii(svg: string): string {
  return svg.replace(/[^\x00-\x7f]/gu, c => `&#${c.codePointAt(0)};`)
}
function esc(s: string): string {
  return String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c] as string)
}

// ---- header: pine forest at night, moon phase = weekly limit left -----------
function forest(w: number, base: number, seed: number, opacity: number, scale: number): string {
  let out = ''
  let x = -8
  let s = seed
  while (x < w + 8) {
    s = (s * 9301 + 49297) % 233280
    const r = s / 233280
    const h = (34 + r * 46) * scale
    const half = h * 0.2
    out += `<polygon points="${x - half},${base} ${x},${base - h} ${x + half},${base}" fill="#c9d3dc" opacity="${opacity}"/>`
    x += 7 + r * 9
  }
  return out
}

function moonPath(cx: number, cy: number, r: number, lit: number): string {
  const f = Math.max(0, Math.min(1, lit))
  const rx = r * Math.abs(2 * f - 1)
  const sweep = f > 0.5 ? 1 : 0
  return `M${cx},${cy - r} A${r},${r} 0 0 1 ${cx},${cy + r} A${rx},${r} 0 0 ${sweep} ${cx},${cy - r} Z`
}

function header(total: number, since: string, replies: number, written: number, weekLeft: number | null): string {
  const W = 640
  const H = 150
  const lit = weekLeft == null ? 1 : weekLeft / 100
  const caption = weekLeft == null ? 'weekly limit: no reading yet' : `${Math.round(weekLeft)}% of weekly limit left`
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" font-family="Segoe UI, system-ui, sans-serif">
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0e1522"/><stop offset="1" stop-color="#1d2838"/></linearGradient>
    <radialGradient id="glow"><stop offset="0" stop-color="#f4f1e6" stop-opacity="0.35"/><stop offset="1" stop-color="#f4f1e6" stop-opacity="0"/></radialGradient>
  </defs>
  <rect width="${W}" height="${H}" rx="8" fill="url(#sky)"/>
  ${forest(W, H, 11, 0.07, 1.2)}
  ${forest(W, H, 37, 0.11, 0.9)}
  ${forest(W, H, 73, 0.16, 0.6)}
  <circle cx="568" cy="52" r="${28 + 26 * lit}" fill="url(#glow)"/>
  <circle cx="568" cy="52" r="28" fill="#2a3446" stroke="#5d6b80" stroke-width="1"/>
  <path d="${moonPath(568, 52, 28, lit)}" fill="#f1ede0"/>
  <text x="568" y="100" text-anchor="middle" font-size="11" fill="#c8d1dc">${esc(caption)}</text>
  <text x="24" y="38" font-size="12" fill="#a9b6c6" letter-spacing="1">ALL TIME · SINCE ${esc(since).toUpperCase()}</text>
  <text x="24" y="82" font-size="40" font-weight="600" fill="#ffffff">${fmt(total)} tokens</text>
  <text x="24" y="106" font-size="13" fill="#c8d1dc">${replies.toLocaleString('en-IN')} replies · ${fmt(written)} written by Claude</text>
</svg>`
}

function trend(days: { label: string; dow: string; total: number }[]): string {
  const W = 640
  const H = 150
  const max = Math.max(1, ...days.map(d => d.total))
  const bw = (W - 40) / Math.max(1, days.length)
  const bars = days
    .map((d, i) => {
      const h = (d.total / max) * 86
      const x = 20 + i * bw
      const isMax = d.total === max
      return `<g><title>${esc(d.label)}: ${fmt(d.total)} tokens</title>
        <rect x="${x + 5}" y="${112 - h}" width="${bw - 10}" height="${Math.max(h, 1)}" rx="2" fill="${isMax ? '#d97757' : '#7f8a99'}"/>
        <text x="${x + bw / 2}" y="${106 - h}" text-anchor="middle" font-size="10" fill="#8a8f98">${d.total ? fmt(d.total) : ''}</text>
        <text x="${x + bw / 2}" y="128" text-anchor="middle" font-size="10" fill="#8a8f98">${esc(d.dow)}</text>
        <text x="${x + bw / 2}" y="142" text-anchor="middle" font-size="10" fill="#8a8f98">${esc(d.label.split(' ')[0])}</text></g>`
    })
    .join('')
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" font-family="Segoe UI, system-ui, sans-serif">
  <line x1="20" y1="112" x2="${W - 20}" y2="112" stroke="#8a8f98" stroke-opacity="0.4"/>
  ${bars}
</svg>`
}

// ---- heatmaps (GitHub-style, in Claude's orange) ---------------------------
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const DOW = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

function levels(values: number[]): (v: number) => number {
  const nz = values.filter(v => v > 0).sort((a, b) => a - b)
  const q = (p: number) => nz[Math.min(nz.length - 1, Math.floor(nz.length * p))] ?? 0
  const t = [q(0.25), q(0.5), q(0.75)]
  return v => (v <= 0 ? 0 : v <= t[0] ? 1 : v <= t[1] ? 2 : v <= t[2] ? 3 : 4)
}

function cell(x: number, y: number, w: number, h: number, lvl: number, tip: string): string {
  // One orange at rising strength reads the same on light and dark themes.
  const fill = lvl === 0 ? `fill="#8a8f98" fill-opacity="0.16"` : `fill="#d97757" fill-opacity="${[0, 0.3, 0.55, 0.8, 1][lvl]}"`
  return `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="2" ${fill}><title>${esc(tip)}</title></rect>`
}

function legend(x: number, y: number): string {
  let out = `<text x="${x}" y="${y + 10}" font-size="11" fill="#8a8f98">Less</text>`
  for (let i = 0; i < 5; i++) out += cell(x + 30 + i * 15, y, 12, 12, i, '')
  return out + `<text x="${x + 30 + 5 * 15 + 4}" y="${y + 10}" font-size="11" fill="#8a8f98">More</text>`
}

function calendarHeat(days: [string, number][]): string {
  if (!days.length) return ''
  const S = 14
  const G = 3
  const left = 34
  const top = 22
  const first = new Date(days[0][0] + 'T00:00:00')
  const offset = (first.getDay() + 6) % 7 // Monday = 0
  const lvl = levels(days.map(d => d[1]))
  const weeks = Math.ceil((offset + days.length) / 7)
  let cells = ''
  let months = ''
  let lastMonth = -1
  days.forEach(([iso, v], i) => {
    const idx = offset + i
    const col = Math.floor(idx / 7)
    const row = idx % 7
    const x = left + col * (S + G)
    const d = new Date(iso + 'T00:00:00')
    cells += cell(x, top + row * (S + G), S, S, lvl(v), `${d.getDate()} ${MONTHS[d.getMonth()]}: ${v ? fmt(v) + ' tokens' : 'no usage'}`)
    if (d.getMonth() !== lastMonth && (row === 0 || i === 0)) {
      months += `<text x="${x}" y="${top - 8}" font-size="11" fill="#8a8f98">${MONTHS[d.getMonth()]}</text>`
      lastMonth = d.getMonth()
    }
  })
  const W = Math.max(left + weeks * (S + G) + 10, 260)
  const H = top + 7 * (S + G) + 26
  const labels = [0, 2, 4, 6].map(r => `<text x="0" y="${top + r * (S + G) + 11}" font-size="10" fill="#8a8f98">${DOW[r]}</text>`).join('')
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" font-family="Segoe UI, system-ui, sans-serif">
  ${months}${labels}${cells}${legend(W - 140, H - 14)}
</svg>`
}


// ---- running the scanner ---------------------------------------------------
type Scan = { summary: Summary | null; error: string }

async function scan($: EngineInterface): Promise<Scan> {
  const argv = [PYTHON, '-I', SCRIPT, '--context-stdin']
  let stdin = 'null'
  try {
    // 'summary' is estimated locally: no request is sent, no tokens are used.
    const b = (await $.session.usage({ breakdown: 'summary' })).context.breakdown
    if (b) {
      stdin = JSON.stringify({
        categories: b.categories.map(c => ({ name: c.name, tokens: c.tokens })),
        mcp: b.mcpTools.map(t => ({ server: t.serverName, tool: t.name, tokens: t.tokens, loaded: t.isLoaded })),
      })
    }
  } catch {
    // no breakdown: the coach skips the connector and setup checks
  }
  try {
    const u = await $.session.usage()
    for (const w of u.rateLimits) {
      if (w.kind === 'seven_day') argv.push('--pct7', String(w.percentUsed), ...(w.resetsAt ? ['--reset7', w.resetsAt] : []))
      if (w.kind === 'five_hour') argv.push('--pct5', String(w.percentUsed), ...(w.resetsAt ? ['--reset5', w.resetsAt] : []))
    }
    if (u.context.tokens) argv.push('--ctx', String(u.context.tokens))
  } catch {
    // no readings yet: the scanner reuses the last saved ones
  }
  try {
    const ran = await $.process.run(argv, { timeoutMs: 300000, stdin })
    if (ran.exitCode !== 0) {
      const last = ran.stderr.trim().split('\n').slice(-1)[0] ?? ''
      return { summary: null, error: 'Could not read usage: ' + last }
    }
    return { summary: JSON.parse(ran.stdout) as Summary, error: '' }
  } catch (err) {
    return { summary: null, error: 'Could not read usage: ' + String(err) }
  }
}

export const register: Register = on => {
  let lastRun = 0

  on('session.start', async ($, e, next) => {
    await update($, view, () => 'coach' as View)
    $.ui.invalidate('ui.render')
    const saved = (await $.store.get('bests')) as Partial<Bests> | undefined
    if (saved) await update($, bests, old => ({ ...old, ...saved }))
    await $.command.register({
      name: 'usage-home',
      description: 'Show Claude usage: tokens, weekly limit forecast and 5-hour limit',
    })
    void $.ui.open({ id: PANE, title: TITLE })
    await update($, status, () => 'Updating…')
    const r = await scan($)
    lastRun = Date.now()
    await update($, summary, old => r.summary ?? old)
    await update($, status, () => r.error)

    return next(e)
  })

  on('command.run', { command: 'usage-home' }, async $ => {
    await update($, view, () => 'coach' as View)
    $.ui.invalidate('ui.render')
    await $.ui.open({ id: PANE, title: TITLE })
    await update($, status, () => 'Updating…')
    const r = await scan($)
    lastRun = Date.now()
    await update($, summary, old => r.summary ?? old)
    await update($, status, () => r.error)

    return { text: 'Usage pane opened.' }
  })

  // Limits moved or a turn ended: refresh, at most once a minute.
  on('session.measure', async ($, e, next) => {
    const done = await next(e)
    if (Date.now() - lastRun > 60000 && (e.changed.includes('rateLimits') || e.changed.includes('context'))) {
      lastRun = Date.now()
      const r = await scan($)
      await update($, summary, old => r.summary ?? old)
      if (r.error) await update($, status, () => r.error)
    }

    return done
  })

  // ---- games while Claude works ------------------------------------------------
  let waitTimer: { cancel: () => void } | null = null

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      await update($, busy, () => true)
      waitTimer?.cancel()
      waitTimer = $.clock.after(WAIT_MS, async () => {
        if (!(await read($, busy))) return
        await update($, view, () => 'games' as View)
        await $.ui.open({ id: PANE, title: TITLE })
      })
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) {
      waitTimer?.cancel()
      waitTimer = null
      await update($, busy, () => false)
      await update($, view, () => 'coach' as View)
    }
    return next(e)
  })

  // A game that fails to load or draw: keep the reason so the games page can show it.
  on('ui.fault', async ($, e, next) => {
    if (e.requestId === PANE) {
      const line = `${e.module} (${e.surface}, ${e.phase}): ${e.reason}`
      await update($, fault, () => line)
      await update($, view, () => 'coach' as View)
      $.ui.log('usage-home game error: ' + line)
      $.ui.invalidate('ui.render')
    }
    return next(e)
  })

  // A game posts its new best score; keep it for every chat.
  on('ui.message', async ($, e, next) => {
    const d = e.data as { game?: GameId; best?: number } | null
    if (e.requestId === PANE && d && d.game && typeof d.best === 'number') {
      const g = d.game
      const v = d.best
      const merged = await update($, bests, old => {
        const lowerIsBetter = g === 'sums'
        const prev = old[g] ?? 0
        const better = !prev || (lowerIsBetter ? v < prev : v > prev)
        return better ? { ...old, [g]: v } : old
      })
      await $.store.set('bests', merged ?? (await read($, bests)))
    }
    return next(e)
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    try {
      return await drawPane($, e)
    } catch (err) {
      // Never leave the pane blank: say what went wrong.
      const { Box, Text } = $.ui.resolve(e) as any
      const why = String((err as any)?.stack ?? err).slice(0, 800)
      return (
        <Box flexDirection="column" padding={1} gap={1}>
          <Text color="text-danger">Claude Coach could not draw this page.</Text>
          <Text size="footnote" mono>{why}</Text>
        </Box>
      )
    }
  })
}

// The pane: games page or coach page.
async function drawPane($: EngineInterface, e: any) {
    const { Box, Text, Button, Svg, Progress, Link } = $.ui.resolve(e) as any
    const page = await read($, view)

    if (page === 'games') {
      const { Client } = $.ui.resolve(e) as any
      const picked = await read($, game)
      const pick: GameId = GAME_IDS.includes(picked) ? picked : 'sums'
      const best = await read($, bests)
      const working = await read($, busy)
      return (
        <Box flexDirection="column" gap={1} padding={1}>
          <Box flexDirection="row" justifyContent="space-between" alignItems="center">
            <Text size="heading" weight="semibold">Play while Claude works</Text>
            <Button
              key="to-coach"
              label="Back to coach"
              onPress={async () => {
                await update($, view, () => 'coach' as View)
              }}
            />
          </Box>
          <Text size="footnote" color="subtle">
            {working
              ? 'Claude is still working. This switches back to the coach when the reply is done.'
              : 'Claude is idle. Play on, or go back to the coach.'}
          </Text>
          <Box flexDirection="row" flexWrap="wrap" gap={1}>
            {GAMES.map(g => (
              <Button
                key={`pick-${g.id}`}
                label={g.name}
                variant={g.id === pick ? 'primary' : 'secondary'}
                onPress={async () => {
                  await update($, game, () => g.id)
                }}
              />
            ))}
          </Box>
          <Text size="caption" color="subtle">{GAMES.find(g => g.id === pick)?.blurb}</Text>
          {(await read($, fault)) ? (
            <Text size="footnote" color="text-danger">Last game error: {await read($, fault)}</Text>
          ) : null}
          <Box flexDirection="column" padding={1} borderStyle="round" borderColor="subtle">
            {pick === 'tennis' ? <Client key="game-tennis" module="../games/tennis.tsx" props={{ best: best.tennis }} width="100%" height={20} /> : null}
            {pick === 'sums' ? <Client key="game-sums" module="../games/sums.tsx" props={{ best: best.sums }} width="100%" height={20} /> : null}
          </Box>
          <Text size="caption" color="subtle">Games run on this computer and use no tokens. Best scores are kept across chats.</Text>
        </Box>
      )
    }

    const s = await read($, summary)
    const note = await read($, status)

    if (s === null) {
      return (
        <Box flexDirection="column" gap={1} padding={1}>
          <Text color="subtle">{note || 'Updating…'}</Text>
          <Button
            key="to-games"
            label="Games"
            onPress={async () => {
              await update($, view, () => 'games' as View)
            }}
          />
        </Box>
      )
    }

    const P = s.periods ?? {}
    const w = s.week
    const f = s.five

    const heading = (title: string, sub?: string) => (
      <Box flexDirection="column">
        <Text size="heading" weight="semibold">{title}</Text>
        {sub ? <Text size="footnote" color="subtle">{sub}</Text> : null}
      </Box>
    )
    const card = (label: string, b: any) => (
      <Box key={label} flexDirection="column" flexGrow={1} minWidth={150} padding={1} borderStyle="round" borderColor="subtle">
        <Text size="footnote" color="subtle">{label}</Text>
        <Text size="title" weight="semibold" tabular>{fmt(b?.total)}</Text>
        <Text size="footnote" color="subtle" tabular>
          {fmt(b?.output)} written · {(b?.responses ?? 0).toLocaleString('en-IN')} replies
        </Text>
      </Box>
    )
    const row = (cells: string[], widths: number[], color?: string, bold?: boolean) => (
      <Box flexDirection="row">
        {cells.map((c, i) => (
          <Box key={String(i)} width={widths[i]}>
            <Text size="footnote" color={i === 0 ? undefined : color} weight={bold ? 'semibold' : 'regular'} tabular>{c}</Text>
          </Box>
        ))}
      </Box>
    )

    // ---- weekly limit
    let weekBox: any = (
      <Box flexDirection="column" gap={1} padding={1} borderStyle="round" borderColor="subtle">
        {heading('Weekly limit')}
        <Text color="subtle">No reading yet. It appears after Claude's first reply in a chat.</Text>
      </Box>
    )
    if (w) {
      const pace = w.pace ?? {}
      const answer = pace.runsOut
        ? `No. At your current pace you hit 100% on ${pace.runsOutLabel}, before the limit resets.`
        : `Yes. At your current pace you finish the week at about ${pace.endPct}%.`
      const sc: any[] = w.scenarios ?? []
      const opus = sc.find(x => x.model === 'Opus 5.5')
      const sonnet = sc.find(x => x.model === 'Sonnet 5.5')
      let advice = ''
      if (opus?.runsOut && sonnet && !sonnet.runsOut) {
        advice = `Use Sonnet 5.5 for routine work and keep Opus 5.5 for hard tasks. On Sonnet alone you'd finish the week at about ${sonnet.endPct}%.`
      } else if (sonnet?.runsOut) {
        advice = `Even Sonnet 5.5 alone runs out (${sonnet.runsOutLabel}). Use Haiku 5.5 for simple lookups and cut down long agent runs.`
      } else if (!pace.runsOut) {
        advice = `You have room: about ${opus?.activeHoursLeft ?? '—'} hours of work on Opus 5.5 before the reset.`
      }
      weekBox = (
        <Box flexDirection="column" gap={1} padding={1} borderStyle="round" borderColor={pace.runsOut ? 'warning' : 'subtle'}>
          {heading('Weekly limit', `Resets ${w.resetsLabel} (in ${w.resetsIn})`)}
          <Progress
            label="Weekly limit used"
            value={w.pct}
            max={100}
            valueText={`${Math.round(w.pct)}% used`}
            color={w.pct >= 85 ? 'error' : w.pct >= 60 ? 'warning' : 'success'}
          />
          <Text size="footnote" color="subtle">{w.elapsedPct}% of the week has passed.</Text>
          <Box flexDirection="column">
            <Text weight="semibold">Will it last until the reset?</Text>
            <Text color={pace.runsOut ? 'warning' : 'success'}>{answer}</Text>
            <Text size="footnote" color="subtle">
              Your pace this week: {pace.pctPerDay}% a day, about {w.pctPerActiveHour}% per hour of work.
            </Text>
          </Box>
          <Box flexDirection="column">
            <Text weight="semibold">If you use only one model from now on</Text>
            {row(['Model', 'Weekly limit', 'Hours of work left'], [110, 210, 150], 'subtle', true)}
            {sc.map(x => (
              <Box key={x.model}>
                {row(
                  [x.model, x.runsOut ? `runs out ${x.runsOutLabel}` : `lasts, ends at ~${x.endPct}%`, x.activeHoursLeft != null ? `~${x.activeHoursLeft} h` : '—'],
                  [110, 210, 150],
                  x.runsOut ? 'warning' : 'success',
                )}
              </Box>
            ))}
          </Box>
          {advice ? <Text>Suggestion: {advice}</Text> : null}
        </Box>
      )
    }

    // ---- 5-hour limit
    let fiveBox: any = (
      <Box flexDirection="column" gap={1} padding={1} borderStyle="round" borderColor="subtle">
        {heading('5-hour limit')}
        <Text color="subtle">No reading yet. It appears after Claude's first reply in a chat.</Text>
      </Box>
    )
    if (f) {
      const left = Math.max(0, 100 - f.pct)
      const close = f.pct >= 75
      const bigOk = f.bigPromptPct != null ? left > f.bigPromptPct * 1.2 : null
      const tips: string[] = []
      if (f.thisChatPromptPct != null && f.freshPromptPct != null && f.thisChatPromptPct > f.freshPromptPct * 1.5) {
        tips.push(`Start a new chat. A prompt there uses ~${f.freshPromptPct}% instead of ~${f.thisChatPromptPct}% here, because this chat re-reads ${fmt(f.ctx)} tokens at every step.`)
      }
      if (f.sonnetPromptsLeft != null) tips.push(`Switch to Sonnet 5.5 with /model: about ${f.sonnetPromptsLeft} prompts left instead of ${f.promptsLeft}.`)
      tips.push('Send everything you still need in one message, not several.')
      tips.push('Use /effort low and ask for a short answer.')
      tips.push(`Or wait until ${f.resetsLabel}, when the limit refills.`)
      fiveBox = (
        <Box flexDirection="column" gap={1} padding={1} borderStyle="round" borderColor={close ? 'error' : 'subtle'}>
          {heading('5-hour limit', `Refills at ${f.resetsLabel} (in ${f.resetsIn})`)}
          <Progress
            label="5-hour limit used"
            value={f.pct}
            max={100}
            valueText={`${Math.round(f.pct)}% used`}
            color={f.pct >= 85 ? 'error' : f.pct >= 60 ? 'warning' : 'success'}
          />
          {f.hasEstimate ? (
            <Box flexDirection="column">
              <Text weight="semibold">About {f.promptsLeft} normal prompts or {f.bigPromptsLeft} large ones left</Text>
              <Text size="footnote" color="subtle">
                A normal prompt uses ~{f.promptPct}% of this limit; a large one (long agent run) ~{f.bigPromptPct}%.
                {f.thisChatPromptPct != null ? ` In this chat: ~${f.thisChatPromptPct}% per prompt.` : ''}
              </Text>
              <Text color={bigOk === false ? 'error' : 'success'}>
                {bigOk === false ? 'Not enough left for a large prompt. Follow the steps below.' : 'Safe to start a large prompt.'}
              </Text>
            </Box>
          ) : (
            <Text size="footnote" color="subtle">The prompts-left estimate appears once a few % are used.</Text>
          )}
          <Box flexDirection="column">
            <Text weight="semibold" color={close ? 'error' : undefined}>
              {close ? 'You are close to the limit. To finish one more prompt:' : 'When this passes 75%, to finish one more prompt:'}
            </Text>
            {tips.map((t, i) => (
              <Text key={String(i)} size="footnote" color={close ? undefined : 'subtle'}>{i + 1}. {t}</Text>
            ))}
          </Box>
        </Box>
      )
    }

    // ---- insights
    const ins = s.insights ?? {}
    const hr = (h: number) => `${String(h).padStart(2, '0')}:00`
    const vs = ins.vs
    const vsLine = vs && vs.tokensDiffPct != null
      ? `This week: ${fmt(vs.thisTokens)} tokens, ${Math.abs(vs.tokensDiffPct)}% ${vs.tokensDiffPct >= 0 ? 'more' : 'less'} than your 4-week average (${fmt(vs.avgTokens)}). ` +
        `${vs.thisPrompts} prompts vs ${vs.avgPrompts} usually` +
        (vs.costPerPromptDiffPct != null ? `; each prompt used ${Math.abs(vs.costPerPromptDiffPct)}% ${vs.costPerPromptDiffPct >= 0 ? 'more' : 'less'} than usual.` : '.')
      : null

    const tc = ins.thisChat
    const chatBox = tc ? (
      <Box flexDirection="column" gap={1} padding={1} borderStyle="round" borderColor={tc.level === 'now' ? 'error' : tc.level === 'soon' ? 'warning' : 'subtle'}>
        {heading('This chat: keep going or start fresh?')}
        <Text weight="semibold" color={tc.level === 'now' ? 'error' : tc.level === 'soon' ? 'warning' : 'success'}>
          {tc.level === 'now'
            ? `Start a fresh chat now. It holds ${fmt(tc.ctx)} tokens, so every step costs ~${tc.ratio}× a step in a new chat.`
            : tc.level === 'soon'
              ? `Getting long: ${fmt(tc.ctx)} tokens, so every step costs ~${tc.ratio}× a step in a new chat. Plan to start fresh at about 200k.`
              : `Fine to continue: ${fmt(tc.ctx)} tokens of context (~${tc.ratio}× a new chat per step).`}
        </Text>
        <Text size="footnote" color="subtle">
          How to start fresh: ask Claude for a 5-line summary (decisions, files, next step), open a new chat and paste it. Or run /compact
          here to shrink this chat in place.
        </Text>
        <Text size="footnote" color="subtle">
          Fork vs fresh: a fork copies the whole chat, so it costs the same per step and saves nothing. Fork only to try a side idea
          without cluttering this chat; to save tokens, start fresh.
        </Text>
      </Box>
    ) : null

    const co = s.coach ?? {}
    const doNow: any[] = co.doNow ?? []
    const setup = co.setup
    const saveBox = doNow.length || setup ? (
      <Box flexDirection="column" gap={1} padding={1} borderStyle="round" borderColor="subtle">
        {heading('Save tokens: what to do', 'Each item is about one specific chat, connector or habit of yours.')}
        {doNow.map((t, i) => (
          <Box key={`do-${i}`} flexDirection="column">
            <Text weight="semibold">{i + 1}. {t.title}</Text>
            <Text size="footnote" color="subtle">{t.detail}</Text>
          </Box>
        ))}
        {setup ? (
          <Text size="footnote" color="subtle">
            Every step of this chat starts with {fmt(setup.total)} tokens of setup before your messages:{' '}
            {setup.parts.map((p: [string, number]) => `${p[0]} ${fmt(p[1])}`).join(', ')}.
          </Text>
        ) : null}
      </Box>
    ) : null

    const habits: any[] = co.habits ?? []
    const coachBox = habits.length || co.technique ? (
      <Box flexDirection="column" gap={1} padding={1} borderStyle="round" borderColor="subtle">
        {heading('Prompt coach', 'From your own prompts in the last 30 days. Worked out on this computer; no tokens used.')}
        {co.technique ? (
          <Box flexDirection="column">
            <Text weight="semibold">Technique of the day: {co.technique.title}</Text>
            <Text size="footnote" color="subtle">{co.technique.how}</Text>
          </Box>
        ) : null}
        {habits.map((hb, i) => (
          <Box key={`h-${i}`} flexDirection="column">
            <Text weight="semibold">{hb.title}</Text>
            <Text size="footnote" color="subtle">What we saw: {hb.evidence}</Text>
            <Text size="footnote">Try: {hb.try}</Text>
          </Box>
        ))}
        {(co.playbooks ?? []).map((pb: any, i: number) => (
          <Box key={`pb-${i}`} flexDirection="column">
            <Text weight="semibold">{pb.title}</Text>
            {pb.evidence ? <Text size="footnote" color="subtle">What we saw: {pb.evidence}</Text> : null}
            <Text size="footnote">Paste: “{pb.paste}”</Text>
            {(pb.points ?? []).map((pt: string, j: number) => (
              <Text key={`pbp-${i}-${j}`} size="footnote" color="subtle">• {pt}</Text>
            ))}
            {(pb.links ?? []).map((lk: any, j: number) => (
              <Link key={`pbl-${i}-${j}`} href={lk.url} label={lk.title} />
            ))}
          </Box>
        ))}
        {(co.resources ?? []).length ? (
          <Box flexDirection="column">
            <Text weight="semibold">Worth using for what you're working on</Text>
            {(co.resources ?? []).map((r: any, i: number) => (
              <Box key={`r-${i}`} flexDirection="column">
                <Link href={r.url} label={r.title} />
                <Text size="footnote" color="subtle">{r.why}</Text>
              </Box>
            ))}
          </Box>
        ) : null}
        {(co.toolkit ?? []).map((grp: any, i: number) => (
          <Box key={`tk-${i}`} flexDirection="column">
            <Text weight="semibold">{grp.group}</Text>
            {(grp.items ?? []).map((it: any, j: number) => (
              <Box key={`tki-${i}-${j}`} flexDirection="column">
                <Link href={it.url} label={it.title} />
                <Text size="footnote" color="subtle">{it.why}</Text>
              </Box>
            ))}
          </Box>
        ))}
        {(co.learn ?? []).length ? (
          <Box flexDirection="column">
            <Text weight="semibold">Learn more</Text>
            {(co.learn ?? []).map((r: any, i: number) => (
              <Link key={`l-${i}`} href={r.url} label={r.title} />
            ))}
          </Box>
        ) : null}
      </Box>
    ) : null

    const cal: [string, number][] = ins.calendar ?? []
    const active = cal.filter(d => d[1] > 0).length
    let streak = 0
    let best = 0
    for (const [, v] of cal) {
      streak = v > 0 ? streak + 1 : 0
      best = Math.max(best, streak)
    }
    let current = 0
    for (let i = cal.length - 1; i >= 0 && cal[i][1] > 0; i--) current++
    const calBox = cal.length ? (
      <Box flexDirection="column" gap={1} padding={1} borderStyle="round" borderColor="subtle">
        {heading(
          `${active} active days since ${s.firstDay}`,
          `Tokens per day. Longest streak ${best} days; current streak ${current} day${current === 1 ? '' : 's'}.`,
        )}
        <Svg source={ascii(calendarHeat(cal))} alt={`Calendar of daily token usage: ${active} active days`} isInteractive />
      </Box>
    ) : null

    const hoursLine = ins.topHours?.length
      ? `Your heaviest hours are ${ins.topHours.map(hr).join(', ')}. Late night (22:00 to 04:00) is ${ins.lateNightPct}% of your usage and weekends are ${ins.weekendPct}%.`
      : null

    const y = s.you
    const num = (n: number) => (n ?? 0).toLocaleString('en-IN')
    const stat = (label: string, value: string, sub?: string) => (
      <Box key={label} flexDirection="column" flexGrow={1} minWidth={120}>
        <Text size="footnote" color="subtle">{label}</Text>
        <Text size="heading" weight="semibold" tabular>{value}</Text>
        {sub ? <Text size="caption" color="subtle">{sub}</Text> : null}
      </Box>
    )
    const youBox = y ? (
      <Box flexDirection="column" gap={1} padding={1} borderStyle="round" borderColor="subtle">
        {heading('Your prompts', `Everything you typed since ${s.firstDay}. Pasted text and attached files are not counted.`)}
        {y.persona ? (
          <Box flexDirection="column">
            <Text weight="semibold">Your style: {y.persona}</Text>
            <Text size="footnote" color="subtle">{y.personaWhy}</Text>
          </Box>
        ) : null}
        <Box flexDirection="row" flexWrap="wrap" gap={2}>
          {stat('Prompts', num(y.prompts), `in ${num(y.chats)} chats`)}
          {stat('Words', num(y.words), `about ${num(y.pages)} pages`)}
          {stat('Characters', num(y.chars))}
          {stat('This week', `${num(y.weekWords)} words`, `${num(y.weekPrompts)} prompts`)}
        </Box>
        <Box flexDirection="column">
          <Text weight="semibold">Your prompting style</Text>
          <Text size="footnote">
            • A typical prompt is {y.medianWords} words. {y.shortPct}% are one-liners (10 words or less) and {y.longPct}% are detailed
            briefs (over 60 words). Your longest was {num(y.longestWords)} words.
          </Text>
          <Text size="footnote">
            • {y.questionPct}% are questions.
            {(y.openers ?? []).length ? ` You most often start with ${(y.openers ?? []).map((o: [string, number]) => `"${o[0]}"`).join(', ')}.` : ''}
          </Text>
          {y.tildePct >= 20 ? (
            <Text size="footnote">• Your signature: {y.tildePct}% of your prompts use "~" to link one thought to the next.</Text>
          ) : null}
          <Text size="footnote">
            • You stay in a chat for about {y.promptsPerChat} prompts. You point Claude at a file in {y.filePct}% of prompts and attach
            an image in {y.imagePct}%.
          </Text>
        </Box>
        <Box flexDirection="column">
          <Text weight="semibold">What your prompts say about you</Text>
          {y.followupPct != null ? (
            <Text size="footnote">
              • {y.followupPct}% of your prompts are follow-ups in a running chat, and {y.fixPct}% of those correct or redirect Claude
              ("no", "instead", "actually").
            </Text>
          ) : null}
          {y.monthly?.length >= 2 ? (
            <Text size="footnote">
              • Your typical prompt went from {y.monthly[0].median} words in {y.monthly[0].month} to{' '}
              {y.monthly[y.monthly.length - 1].median} in {y.monthly[y.monthly.length - 1].month}
              {y.monthly[y.monthly.length - 1].median < y.monthly[0].median ? ': you are getting more to the point.' : ': you are giving more detail.'}
            </Text>
          ) : null}
          {y.formats?.length ? (
            <Text size="footnote">
              • The outputs you ask for most: {y.formats.map((f: [string, number]) => `${f[0]} (${f[1]}%)`).join(', ')}.
            </Text>
          ) : null}
          {y.verbs?.length ? <Text size="footnote">• Your go-to instructions: {y.verbs.map((v: string) => `"${v}"`).join(', ')}.</Text> : null}
          <Text size="footnote">
            • {y.numPct}% of your prompts include a number (a date, count or target), and {y.wePct}% say "we" or "let's": you treat
            Claude as a teammate.
          </Text>
          {y.capsPct >= 5 ? (
            <Text size="footnote">• You use CAPS for emphasis in {y.capsPct}% of prompts, most often {(y.capsWords ?? []).join(', ')}.</Text>
          ) : null}
          <Text size="footnote">• You say please or thanks in {y.politePct}% of prompts.</Text>
          {y.shortLateVsFirst != null && y.shortLateVsFirst >= 1.5 ? (
            <Text size="footnote" color="warning">
              • Short follow-ups deep in a chat (10th prompt onward) cost {y.shortLateVsFirst}× your opening prompts. Batch them
              into one message.
            </Text>
          ) : null}
        </Box>
      </Box>
    ) : null

    // ---- side lists
    const list = (title: string, rows: any[]) => (
      <Box flexDirection="column" gap={1} padding={1} borderStyle="round" borderColor="subtle">
        {heading(title, 'Last 30 days, tokens')}
        <Box flexDirection="column">
          {rows.map(r => (
            <Box key={r.name} flexDirection="row" justifyContent="space-between" gap={1}>
              <Text size="footnote" wrap="truncate">{r.name}</Text>
              <Text size="footnote" color="subtle" tabular>{fmt(r.total)}</Text>
            </Box>
          ))}
        </Box>
      </Box>
    )

    const fact = s.fact
    const weekLeft = w ? Math.max(0, 100 - w.pct) : null
    const working = await read($, busy)
    const lastFault = await read($, fault)
    return (
      <Box flexDirection="column" gap={1} padding={1}>
        {lastFault ? (
          <Text size="footnote" color="text-danger">A game failed and was closed: {lastFault}</Text>
        ) : null}
        <Box flexDirection="row" justifyContent="flex-end">
          <Button
            key="to-games"
            label={working ? 'Play while you wait' : 'Games'}
            onPress={async () => {
              await update($, view, () => 'games' as View)
            }}
          />
        </Box>
        <Svg
          source={ascii(header(P.allTime?.total ?? 0, s.firstDay ?? '', P.allTime?.responses ?? 0, P.allTime?.output ?? 0, weekLeft))}
          alt={`All time: ${fmt(P.allTime?.total)} tokens since ${s.firstDay}. Moon shows ${weekLeft == null ? 'no' : Math.round(weekLeft) + '%'} of the weekly limit left.`}
        />
        <Box flexDirection="row" flexWrap="wrap" gap={1}>
          {card('Last 7 days', P.last7)}
          {card('Last 30 days', P.last30)}
          {card('Today', P.today)}
        </Box>
        {vsLine ? <Text size="footnote">{vsLine}</Text> : null}
        {hoursLine ? <Text size="footnote">{hoursLine}</Text> : null}
        {calBox}
        {fact ? (
          <Text size="footnote">
            Your biggest day: {fact.label}, with {fmt(fact.total)} tokens ({fact.timesAvg}× a normal working day)
            {fact.folderShare >= 50 ? `, mostly in "${fact.folder}"` : ''}.
          </Text>
        ) : null}
        {/* One column: each section takes the pane's width, so its text wraps. */}
        {weekBox}
        {fiveBox}
        {chatBox}
        {saveBox}
        {coachBox}
        {youBox}
        <Box flexDirection="row" flexWrap="wrap" gap={1}>
          <Box flexDirection="column" flexGrow={1} minWidth={220}>
            {list('By model', s.models30 ?? [])}
          </Box>
          <Box flexDirection="column" flexGrow={1} minWidth={220}>
            {list('Top folders', s.folders30 ?? [])}
          </Box>
        </Box>
        <Box flexDirection="column" gap={1} padding={1} borderStyle="round" borderColor="subtle">
          {heading('Last 14 days', 'Tokens per day; the highest day is highlighted')}
          <Svg source={ascii(trend(s.days14 ?? []))} alt="Tokens per day over the last 14 days" isInteractive />
        </Box>
        <Box flexDirection="column">
          <Text size="caption" color="subtle">
            Tokens = input + cache writes + cache reads + output, from this computer only. Limit percentages come live from the
            Claude app and include usage elsewhere. Model comparisons use API prices as weights.
          </Text>
          <Box flexDirection="row" gap={2} alignItems="center">
            <Text size="caption" color="subtle">{note || `Updated ${s.generatedAt}`}</Text>
            <Button
              key="refresh"
              label="Refresh"
              onPress={async () => {
                await update($, status, () => 'Updating…')
                const r = await scan($)
                await update($, summary, old => r.summary ?? old)
                await update($, status, () => r.error)
              }}
            />
          </Box>
        </Box>
      </Box>
    )
}
