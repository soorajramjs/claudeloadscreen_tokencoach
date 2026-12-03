# Handover: Claude Coach ("usage-home" mod)

> Lives in the /musing project `D:\Musings\claude-coach`, installed as `usage-home@claude-coach`
> from that folder.

A pane inside the Claude desktop app that shows my Claude Code token usage on this machine,
forecasts my plan limits, and coaches my prompting. Built 3–4 Dec 2026.

**It uses no tokens.** Everything is computed on this computer: a Python script reads the
session files Claude Code already saves, and the limit figures and context breakdown come from
the app's own local status calls (`$.session.usage()`, `breakdown: 'summary'`), which send no
request. Nothing is sent to Claude and the pane never enters a chat's context.

---

## How to open it

- Type **`/usage-home`** in the chat box. (`/usage` is Claude Code's built-in command; ours
  could not use that name.)
- It also opens by itself when a chat starts, **if the mod is loaded in that chat** (below).

## Making it load in every new chat (done 4 Dec 2026)

**Done:** the mod is installed as a plugin, `usage-home@claude-coach`, at user scope.
`D:\Musings\claude-coach` is a local marketplace (`.claude-plugin\marketplace.json`),
and the plugin is read straight from `D:\Musings\claude-coach\plugin`: edit the files there, then run
`/reload-plugins` (or start a new chat). Turn it off: `claude plugin disable usage-home@claude-coach`.
(A `CLAUDE_CODE_PLUGIN_DIRS` entry in `settings.json` was tried first; it did not load in a
new chat.)

To change the mod in a new chat: ask Claude to load the **plugin-authoring** skill and edit the
files in the permanent folder.

---

## Files

| File | What it does |
| --- | --- |
| `D:\Musings\claude-coach\scanner\usage_scan.py` | Scanner. Reads `~/.claude/projects/**/*.jsonl`, prints one JSON summary. |
| `D:\Musings\claude-coach\data\cache.json` | How far each session file was read, plus per-reply token counts and per-prompt numbers and yes/no flags. Keys are short hashes. A full rescan takes ~15 s and happens when `CACHE_VERSION` changes; later runs ~1 s. |
| `D:\Musings\claude-coach\data\limits.json` | Weekly and 5-hour limit readings and their history (numbers only; calibrates forecasts). |
| `D:\Musings\claude-coach\plugin\hooks\register.tsx` | The pane (mod). Runs the scanner, draws everything. |
| `D:\Musings\claude-coach\plugin\types\index.d.ts` | State contract (`summary`, `status`). |
| `D:\Musings\claude-coach\plugin\.claude-plugin\plugin.json`, `hooks\hooks.json` | Manifest and hook list. |

Test the scanner by hand (prints to the screen; nothing else is written):
```powershell
python -I "D:\Musings\claude-coach\scanner\usage_scan.py" --ctx 150000
```

**Privacy (4 Dec 2026):** nothing written to `data\` holds prompt text, prompt words, chat
titles, file paths, folder names or connector names. Flags (asked for slides, named a
framework, has an example, topic tags) are worked out as each prompt is read, and only the
flags are kept. Chat titles and folder names are read live from Claude Code's own session
files when the pane needs them, and are only shown in the pane.
Optional arguments: `--pct7 N --reset7 ISO --pct5 N --reset5 ISO --ctx N --context-stdin`
(stdin: `{"categories":[{name,tokens}], "mcp":[{server,tool,tokens,loaded}]}`).

---

## What the pane shows (top to bottom)

1. **Header** (SVG): all-time tokens since 10 Sep 2026; faint pine forest; moon top right
   whose phase = weekly limit left (full → new).
2. **Cards:** Last 7 days, Last 30 days, Today.
3. Lines: this week vs 4-week average; heaviest hours / late night / weekend share; biggest day.
4. **Calendar heatmap** (SVG, GitHub-style, orange): one square per day since 10 Sep, streaks.
5. **Weekly limit:** progress bar, "Will it last until the reset?" (yes/no at this week's
   pace), "If you use only one model from now on" table, one suggestion.
6. **5-hour limit:** progress bar, normal/large prompts left, safe to start a large prompt,
   numbered last-prompt plan (turns red above 75%).
7. **This chat: keep going or start fresh?** Live context size; amber 150k–250k, red above.
   Fork vs fresh explanation (a fork copies the whole chat, so it saves nothing).
8. **Save tokens: what to do:** specific items: don't reopen named long chats; turn off
   connectors loaded but unused for 30 days (with token cost); stop one-word approvals;
   setup tokens per step.
9. **Prompt coach:** technique of the day (8 rotating, from Anthropic's prompting docs);
   habits found in my prompts with counts and "Try:" (no quotes from prompts); resources
   matched to topic tags (max 3); playbooks; toolkit; Learn more links.
10. **Your prompts:** prompts, words (~pages), characters, this week; style label; style
    bullets; "What your prompts say about you" (no top-words list).
11. **By model / Top folders** (last 30 days), side by side or stacked.
12. **Last 14 days** bar chart (SVG). Footer notes and a Refresh button.

Refresh: at chat start, `/usage-home`, the Refresh button, and after turns when limits or
context move (at most once a minute).

---

## Definitions and method

- **Tokens** = input + cache writes + cache reads + output, from this computer only. Each API
  reply counted once by message id (forks/resumes copy history); it stays with the first chat
  it appeared in. Subagent files are included.
- **Weighted cost** uses API list prices as relative weights (Opus 5.5 $4/$20, cache write
  $8, read $0.20; Sonnet 5.5 $2/$10, write $4, read $0.10; Haiku 5.5 $0.10/$0.50).
  The plan's own weights are not published.
- **Limit %** comes live from the app and includes usage elsewhere (claude.ai, other
  devices). This week's machine spend implied 150–290% for earlier weeks, so forecasts lead
  with **pace from the app's own % readings**; the "usual week" forecast is marked rough until
  calibrated from reading-to-reading changes in `limits.json`.
- **Typed prompts** = user records with `"kind":"human"`, not `isMeta`; pasted blocks and
  lines starting with `>` removed.
- **Long-chat saving** = (context − 45k) × cache-read price for every step above 200k.
- **Break re-write** = a step with >100k cache-write tokens after ≥1 h gap in the same chat.

---

## My preferences (decided in the build chat)

- Standard app theme, plain words, the message first. Only the header keeps the forest and
  moon. No black-metal styling.
- Token-saving tips must name a specific chat, connector or habit with numbers. Never generic.
- No "most expensive chats" table. No hour-of-day heatmap (it drew blank; removed). No SVG
  hover tricks.
- Nothing may cost tokens. No model calls from the mod.
- Insights as short points; one fact per line.

---

## Gotchas found while building

- **Never name a JSX-scope variable `h`.** JSX compiles to the global `h`; `habits.map((h) => …)`
  broke the whole pane ("h is not a function").
- **Svg in the pane:** keep it plain. CSS `:hover` styles inside an interactive SVG made it
  draw blank. Every SVG goes through `ascii()` (non-ASCII as `&#…;`).
- **Box props:** `flexBasis` is not supported. A two-column row made text run off the right
  edge; the layout is one column.
- **Scanner writes:** two runs can collide on `cache.json`; `save_json` retries, then skips.
- **`claude plugin validate`** on this PATH is 2.1.273, older than the app's engine
  (2.1.330); it rejects valid mods, even Anthropic's bundled examples. Trust the in-app load.
- **Shell quoting:** patch files via a script file, not `python -c "…"` in bash (a `\x00`
  once became a real NUL byte in the source).

## Changes on 4 Dec 2026 (second chat)

- "Don't reopen <chat>" tips replaced by one habit item: "Start a fresh chat sooner", naming
  the biggest chats past 200k this week and the share of the last 7 days they cost.
- Prompt coach gained **playbooks** (`coach.playbooks`): decks (name Slides artifact / pptx,
  artifact-design and dataviz skills up front) and analysis (pick a framework first: driver
  tree, issue tree, pyramid, 2x2, 5 whys, pre-mortem), each with a line to paste
  and counts from my own prompts.
- Prompt coach gained a **toolkit** (`coach.toolkit`) of GitHub repos in three groups: Better
  prompts, Better design, Better Claude Code (all checked as live on 4 Dec).

## Games while you wait (4 Dec 2026)

- `turn.start` (main loop only) starts a 10 s timer (`WAIT_MS`); if the reply is still running,
  the pane's view becomes `games` and the pane opens. `turn.complete` sets it back to `coach`.
- Each game is a `Client` surface module in `plugin\games\` (text-cell drawing, its own frame
  clock, keys and pointer). A new best is posted to the hooks (`ui.message`) and saved in
  `$.store` under `bests`, so it carries across chats.
- Two games: **Quick Sums** (`sums.tsx`, the default) and **Desk Tennis** (`tennis.tsx`, you
  vs the computer, mouse or up/down, first to 7). Night Run, Square Words, Hand Cricket and Echo
  were tried and dropped.
- Each game area needs an explicit size (`width="100%" height={20}`); without one the desktop
  pane drew nothing.
- Safety nets: the pane's drawing is wrapped in try/catch (an error prints in red instead of a
  blank pane); a failing game (`ui.fault`) sends the pane back to the coach page, names the
  error there and asks the engine to redraw (`$.ui.invalidate`); opening the pane always starts
  on the coach page.
- Original games only: no names, art or levels from existing games.
- Tests: `plugin\games.test.tsx` (both games play on the desktop surface) and
  `plugin\switch.test.tsx` (10 s switch and switch-back). Run them with the app's own engine;
  the `claude` on PATH (2.1.273) is too old.

## Open items

- ~~Load in every new chat~~ done: installed as `usage-home@claude-coach`.
- The connector tip was tested on sample data only; check it in a real chat.
- Forecast calibration improves as `limits.json` collects readings.
