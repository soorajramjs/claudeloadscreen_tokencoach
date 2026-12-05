<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <img src="docs/assets/banner-light.svg" alt="Claude Coach: token usage, limit forecasts, a prompt coach and games, in a Claude Code pane" width="100%">
  </picture>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-d97757?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Claude%20Code-desktop%20pane-0e1522?style=flat-square" alt="Claude Code desktop pane">
  <img src="https://img.shields.io/badge/Python-3.11%2B-0e1522?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/tokens%20used-0-d97757?style=flat-square" alt="Tokens used: zero">
</p>

<p align="center">
  <b>A pane inside Claude Code that shows how you use Claude.</b><br>
  Worked out on your own computer, so it uses no tokens. And a couple of games while a long reply runs.
</p>

<p align="center">
  <a href="#how-it-works">How it works</a> ·
  <a href="#what-you-get">What you get</a> ·
  <a href="#run-your-own">Run your own</a> ·
  <a href="docs/setup.md">Setup guide</a>
</p>

<br>

## What is this

I wanted to know where my Claude tokens go, and whether my weekly and 5-hour limits would last.

Claude Coach is a pane in the Claude Code desktop app. It shows token usage on this computer, forecasts your limits, tells you when to start a fresh chat, and coaches your prompting from your own prompts.

**It uses no tokens.** A small Python script reads the session files Claude Code already saves. Nothing is sent to Claude, and the pane never enters a chat's context.

## Why open source

The useful part isn't my numbers. Those stay in `data\`, which never goes into git.

It's the method: how to count tokens from local session files, forecast limits from the app's own readings, and turn that into specific tips.

Clone it, point it at your own folder, and you have the same pane.

## Caveats

- **The scanner path is fixed.** `plugin\hooks\register.tsx` points at `D:\Musings\claude-coach\scanner\usage_scan.py`. Change it before you run it anywhere else.
- **This computer only.** Token counts come from this machine's session files. The limit % comes from the app and includes claude.ai and other devices, so the two won't match.
- **Forecasts are rough at first.** The "usual week" forecast gets better as `limits.json` collects readings.
- **Cost is a relative guess.** It uses API list prices as weights. The plan's own weights are not published.
- **Desktop app only.** It's a pane, so it needs the Claude Code desktop app. Tests need the app's own engine; the older `claude` on the PATH rejects valid mods.
- **One tip is half-tested.** The "turn off unused connectors" tip was only checked on sample data.

## How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/how-it-works-dark.svg">
    <img src="docs/assets/how-it-works-light.svg" alt="Session files are read by a local Python scanner, which feeds the pane; long replies switch the pane to games" width="100%">
  </picture>
</p>

The pane runs the scanner at chat start, on `/usage-home`, on Refresh, and after turns when limits or context move (at most once a minute).

| Step | Where | What happens |
|---|---|---|
| Read | `scanner/usage_scan.py` | Reads `~/.claude/projects/**/*.jsonl`, counts each reply once |
| Remember | `data/` | Keeps how far each file was read, plus numbers and yes/no flags under hashed keys |
| Show | `plugin/hooks/register.tsx` | Draws the pane from one JSON summary |
| Wait | `plugin/games/` | A reply past 10 s switches to the games; when it ends, back to the coach |

## What you get

| | |
|---|---|
| **All-time header** | Total tokens, with a moon whose phase shows the weekly limit left |
| **Usage cards** | Last 7 days, last 30 days and today, plus a calendar heatmap and a 14-day bar chart |
| **Weekly limit** | "Will it last until the reset?" at this week's pace, and what happens if you use only one model |
| **5-hour limit** | Prompts left, whether it's safe to start a large one, and a plan as you near the limit |
| **Keep going or start fresh** | Live context size for this chat, amber from 150k, red above 250k |
| **Save tokens** | Specific items with numbers: chats to leave, unused connectors, one-word approvals |
| **Prompt coach** | A technique of the day, habits found in your prompts with a "Try:", playbooks and a toolkit |
| **Your prompts** | Counts, a style label, and what your prompts say about you. No quotes from your prompts |
| **By model, by folder** | Last 30 days, side by side |
| **Games while you wait** | Quick Sums and Desk Tennis. Best scores carry across chats |

## Run your own

You need the Claude Code desktop app and Python 3.11+. No API keys.

```powershell
claude plugin marketplace add "<path-to-this-repo>"
claude plugin install usage-home@claude-coach --scope user
```

Start a new chat and the pane opens. The [setup guide](docs/setup.md) covers the scanner path, testing and privacy.

## Files that matter

| File | What it holds |
|---|---|
| [`plugin/hooks/register.tsx`](plugin/hooks/register.tsx) | The pane: runs the scanner, draws everything, switches to the games |
| [`scanner/usage_scan.py`](scanner/usage_scan.py) | Reads the session files and prints one JSON summary |
| `plugin/games/` | `sums.tsx` and `tennis.tsx` |
| [`.claude-plugin/marketplace.json`](.claude-plugin/marketplace.json) | Makes this folder a plugin source Claude Code can install from |
| [`docs/handover.md`](docs/handover.md) | Design notes, definitions and gotchas |

## License

MIT. Use it, fork it, build your own.

No third-party code or assets are bundled. The games are original. The prompt coach links out to Anthropic's prompting docs and to GitHub repos; it doesn't copy them.
