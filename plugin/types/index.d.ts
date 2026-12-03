// The scanner's JSON (usage_scan.py). Loosely typed: the pane reads what it
// needs and treats every field as optional.
export type Summary = { [key: string]: any }

// Which page the pane shows, which game is picked, and best scores per game
// (Desk Tennis: longest rally, higher is better. Quick Sums: tenths of a second, lower is better; 0 = not played yet).
export type View = 'coach' | 'games'
export type GameId = 'tennis' | 'sums'
export type Bests = { tennis: number; sums: number }

declare module 'claude-code' {
  interface PluginState {
    'usage-home': {
      summary: Shaped<Summary | null>
      status: string
      view: View
      game: GameId
      bests: Bests
      busy: boolean
      fault: string
    }
  }
}
