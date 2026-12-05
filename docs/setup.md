# Setup

Everything you need to install, run and change Claude Coach. Full design notes, definitions and
gotchas live in [handover.md](handover.md).

## What you need

- The Claude Code desktop app (the pane is a Claude Code mod).
- Python 3.11+ on the PATH (standard library only).
- No API keys.

## Install

1. Install the plugin from this folder (once):
   ```powershell
   claude plugin marketplace add "D:\Musings\claude-coach"
   ```
   ```powershell
   claude plugin install usage-home@claude-coach --scope user
   ```
2. Start a new chat. The pane opens by itself; `/usage-home` opens it again.
   (`/usage` is Claude Code's built-in command, so the pane could not use that name.)
3. After editing files here, run `/reload-plugins` in a chat.

Turn it off: `claude plugin disable usage-home@claude-coach`.

## Before you run it on your own machine

The scanner path is fixed in `plugin\hooks\register.tsx` (`SCRIPT`):

```ts
const SCRIPT = 'D:\\Musings\\claude-coach\\scanner\\usage_scan.py'
```

Change it to where you cloned the repo (or make it relative or configurable). Python is taken
from the PATH (`PYTHON = 'python'`). Use GitHub Desktop or plain git so `.gitignore` is respected
and `data\` stays out of the repo.

## Test the scanner on its own

Prints one JSON summary to the screen; nothing else is written:

```powershell
python -I "D:\Musings\claude-coach\scanner\usage_scan.py" --ctx 150000
```

Optional arguments: `--pct7 N --reset7 ISO --pct5 N --reset5 ISO --ctx N --context-stdin`
(stdin: `{"categories":[{name,tokens}], "mcp":[{server,tool,tokens,loaded}]}`).

A full rescan takes about 15 s and happens when `CACHE_VERSION` changes; later runs take about 1 s.

## Tests

```powershell
claude plugin test plugin
```

- `plugin\games.test.tsx`: both games play on the desktop surface.
- `plugin\switch.test.tsx`: the 10 s switch to the games and the switch back.

Run them with the app's own engine. The `claude` on the PATH (2.1.273 when this was built) is
older than the app's engine (2.1.330); its `claude plugin validate` rejects valid mods. Trust the
in-app load.

## What's here

```
claude-coach\
├── .claude-plugin\marketplace.json   makes this folder a plugin source Claude Code can install from
├── plugin\                           the pane (a Claude Code mod)
│   ├── .claude-plugin\plugin.json
│   ├── hooks\register.tsx            draws the pane, runs the scanner, switches to the games
│   ├── games\                        sums.tsx, tennis.tsx
│   ├── *.test.tsx                    tests: run with `claude plugin test plugin`
│   └── types\index.d.ts
├── scanner\usage_scan.py             reads ~/.claude/projects/**/*.jsonl, prints one JSON summary
├── docs\handover.md                  full design notes, definitions, gotchas
└── data\                             cache and limit readings: numbers and flags only (not in git)
```

## Games

When a reply runs longer than 10 seconds, the pane switches to two small games. When the reply is
done, it switches back to the coach. Best scores are kept across chats. The **Games** button at
the top of the coach opens them at any time.

- **Quick Sums** (the default): ten sums against the clock; a wrong answer adds 3 seconds.
- **Desk Tennis:** you against the computer, first to 7. Move the mouse over the court, or use
  up/down, to move your paddle; click to serve. Where the ball meets your paddle sets its angle,
  and each return is a little faster. Your best is the longest rally.

Click inside a game once so it takes the keyboard; Esc gives the keyboard back.

## Privacy

Nothing Claude Coach writes holds your prompt text, prompt words, chat titles, file paths, folder
names or connector names. The cache in `data\` keeps token counts and yes/no flags under hashed
keys. Chat titles and folder names are read live from Claude Code's own session files and are
only shown in the pane. `.gitignore` keeps `data\` out of git anyway.
