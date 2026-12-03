# Claude Coach

A pane inside Claude Code (desktop app) that shows how you use Claude: token usage on this
computer, whether your weekly and 5-hour limits will last, when to start a fresh chat, and a
prompt coach built from your own prompts. **It uses no tokens:** everything is worked out
locally from the session files Claude Code already saves.

## Games while you wait

When a reply runs longer than 10 seconds, the pane switches to two small games. When the
reply is done, it switches back to the coach. Best scores are kept across chats. The
**Games** button at the top of the coach opens them at any time.

- **Quick Sums** (the default): ten sums against the clock; a wrong answer adds 3 seconds.
- **Desk Tennis:** you against the computer, first to 7. Move the mouse over the court, or
  use up/down, to move your paddle; click to serve. Where the ball meets your paddle sets its
  angle, and each return is a little faster. Your best is the longest rally.

Click inside a game once so it takes the keyboard; Esc gives the keyboard back.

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

## Run it

1. Install the plugin from this folder (once):
   ```powershell
   claude plugin marketplace add "D:\Musings\claude-coach"
   ```
   ```powershell
   claude plugin install usage-home@claude-coach --scope user
   ```
2. Start a new chat. The pane opens by itself; `/usage-home` opens it again.
3. After editing files here, run `/reload-plugins` in a chat.

Test the scanner on its own:
```powershell
python -I "D:\Musings\claude-coach\scanner\usage_scan.py" --ctx 150000
```

Needs Python 3.11+ on the PATH (standard library only). No API keys.

## Privacy

Nothing Claude Coach writes holds your prompt text, prompt words, chat titles, file paths,
folder names or connector names. The cache in `data\` keeps token counts and yes/no flags
under hashed keys. Chat titles and folder names are read live from Claude Code's own session
files and are only shown in the pane. `.gitignore` keeps `data\` out of git anyway.

## Before putting it on GitHub

- The scanner path is fixed in `plugin\hooks\register.tsx` (`SCRIPT`); make it relative or
  configurable before sharing. Use GitHub Desktop so `.gitignore` is respected.
