"""Claude Code token usage on this machine, with plan-limit forecasts.

Reads the session files under ~/.claude/projects (main chats and subagents),
counts each API response once (by message id), and prints a JSON summary.
A cache next to this script remembers how far each file was read, so later
runs only read new lines.

Optional arguments (from the usage-home mod, read live from the app):
  --pct7 N --reset7 ISO   weekly limit: percent used, reset time
  --pct5 N --reset5 ISO   5-hour limit: percent used, reset time
  --ctx N                 tokens in the current chat's context window
The last readings are kept in limits.json, so a run without them reuses them.

Model weights: the plan's percent is not published per token, so each
response is weighted by API list price (USD per million tokens). The weekly
and 5-hour readings then calibrate "dollars per 1% of the limit".
"""
import argparse
import hashlib
import json
import os
import re
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta

HOME = os.path.expanduser("~")
ROOT = os.path.join(HOME, ".claude", "projects")
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data")  # personal data, kept out of git
os.makedirs(DATA, exist_ok=True)
CACHE = os.path.join(DATA, "cache.json")
LIMITS = os.path.join(DATA, "limits.json")
CACHE_VERSION = 10  # 10: also no paths, folder or connector names (hashes only)
PROMPT_RE = re.compile(rb'"promptId":"([^"]+)"')
TITLE_RE = re.compile(rb'"customTitle":"((?:[^"\\]|\\.)*)"')

# USD per million tokens: input, output, cache write (1-hour), cache read.
PRICES = [
    ("haiku-5-5", (0.10, 0.50, 0.20, 0.01)),
    ("haiku", (1.0, 5.0, 2.0, 0.10)),
    ("sonnet-5-5", (2.0, 10.0, 4.0, 0.10)),
    ("sonnet-5", (2.0, 10.0, 4.0, 0.20)),
    ("sonnet", (3.0, 15.0, 6.0, 0.30)),
    ("opus-5-5", (4.0, 20.0, 8.0, 0.20)),
    ("opus", (5.0, 25.0, 10.0, 0.50)),
    ("fable-5-2", (8.0, 40.0, 16.0, 0.20)),
    ("fable", (10.0, 50.0, 20.0, 0.50)),
]
SCENARIOS = [("Opus 5.5", "opus-5-5"), ("Sonnet 5.5", "sonnet-5-5"), ("Haiku 5.5", "haiku-5-5")]
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def price(model):
    for key, p in PRICES:
        if key in model:
            return p
    return PRICES[5][1]  # unknown: treat as Opus 5.5


def cost_at(rec, model):
    p = price(model)
    return (rec[3] * p[0] + rec[6] * p[1] + rec[4] * p[2] + rec[5] * p[3]) / 1e6


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, obj):
    """Write atomically. Another run (the pane refreshes after each turn) may
    hold the file for a moment: retry briefly, then skip; the next run saves."""
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, separators=(",", ":"))
        for _ in range(10):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                time.sleep(0.2)
    except OSError:
        pass
    try:
        os.remove(tmp)
    except OSError:
        pass


def short_model(m):
    return (m or "unknown").replace("claude-", "").split("[")[0]


PASTE_RE = re.compile(r"<pasted_content[^>]*>.*?</pasted_content[^>]*>", re.S)
TAG_RE = re.compile(r"<[^>]+>")
WORD_RE = re.compile(r"[A-Za-z\u0080-\uffff']+|\d+")
QUESTION_START = ("can ", "could ", "what", "how", "why", "is ", "are ", "do ", "does ", "where", "which", "who", "when", "will ", "should ")


FORMATS = {
    "table": ("table", "tabular"),
    "slides": ("slide", "slides", "deck", "ppt", "pptx", "presentation"),
    "points": ("points", "bullets", "bullet", "pointers"),
    "short answers": ("short", "brief", "concise", "crisp", "one line", "one-line"),
    "html page": ("html", "webpage", "web page", "dashboard"),
    "Excel": ("excel", "xlsx", "spreadsheet", "csv"),
    "chart": ("chart", "graph", "plot", "visual"),
    "Word doc": ("docx", "word doc", "word document"),
}
CORRECT_RE = re.compile(r"\b(no|not|nope|instead|actually|wrong|incorrect|revert|undo|don'?t|stop|why did|that's not|isn'?t)\b", re.I)
POLITE_RE = re.compile(r"\b(please|pls|plz|thanks|thank you|thx|great|good job|perfect|awesome|nice)\b", re.I)
VERBS = {"make", "create", "build", "add", "remove", "give", "show", "write", "change", "update", "check", "fix",
         "find", "run", "send", "save", "keep", "use", "do", "redo", "draft", "prepare", "analyse", "analyze", "tell", "list"}


# Generic words only: emphasis in capitals, and how a prompt starts.
EMPH_WORDS = {"NOT", "ONLY", "DO", "DONT", "NEVER", "ALWAYS", "MUST", "ALL", "NO", "NOW", "IMPORTANT", "EVERY", "EXACTLY", "STOP", "NOTE"}
OPENERS = VERBS | {"yes", "no", "ok", "okay", "sure", "go", "proceed", "continue", "yep", "y", "done", "can", "could",
                   "what", "how", "why", "is", "are", "does", "where", "which", "who", "when", "will", "should",
                   "please", "pls", "i", "we", "let's", "lets", "now", "also", "and", "but", "hi", "hey", "great", "perfect"}
# Topics for the coach's resource links, as tags (never the words themselves)
TOPICS = [
    ("music", r"\b(music|audio|vocal|song|sound)"),
    ("image", r"\b(image|logo|poster|illustration)"),
    ("game", r"\bgames?\b"),
    ("writing", r"\b(linkedin|article|blog|post|copywriting)\b"),
]


def style_flags(text, words):
    low = text.lower()
    first = " ".join(w.lower() for w in words[:8])
    return {
        "fix": bool(CORRECT_RE.search(first)),
        "polite": bool(POLITE_RE.search(low)),
        "caps": [w for w in words if w in EMPH_WORDS][:3],
        "fmt": [k for k, keys in FORMATS.items() if any(re.search(r"\b" + re.escape(x) + r"\b", low) for x in keys)],
        "verb": (words[0].lower() if words and words[0].lower() in VERBS
                 else words[2].lower() if len(words) > 2 and " ".join(w.lower() for w in words[:2]) in ("can you", "could you", "pls", "please") and words[2].lower() in VERBS
                 else ""),
        "num": any(ch.isdigit() for ch in text),
        "we": bool(re.search(r"\b(we|let's|lets|us)\b", low)),
        # yes/no flags for the coach; the prompt text is never stored
        "ex": bool(re.search(r"\b(e\.g\.|for example|like this|such as|sample)\b", low)),
        "think": bool(re.search(r"step by step|think (hard|carefully|deeply)|take your time", low)),
        "dl": "downloads" in low,
        "deck": "slides" in [k for k, keys in FORMATS.items() if any(re.search(r"\b" + re.escape(x) + r"\b", low) for x in keys)],
        "deckNamed": bool(re.search(r"skill|artifact-design|dataviz|design system|brand|theme", low)),
        "ana": bool(re.search(r"\b(analy[sz]\w*|insights?|why did|trends?|compare|deep ?dive|drivers?|root cause|growth|decline)\b", low)),
        "anaNamed": bool(re.search(r"framework|issue tree|mece|pyramid|driver tree|5 whys|2x2|hypothes|pre-?mortem|jtbd|jobs to be done", low)),
        "topics": [t for t, rx in TOPICS if re.search(rx, low)],
    }


def add_prompt(line, entry):
    """One prompt you typed: what you wrote yourself, without pasted blocks
    or lines quoting Claude's earlier reply."""
    try:
        r = json.loads(line)
    except Exception:
        return
    content = (r.get("message") or {}).get("content")
    image = False
    if isinstance(content, list):
        image = any(b.get("type") == "image" for b in content)
        content = "\n".join(b.get("text") or "" for b in content if b.get("type") == "text")
    if not isinstance(content, str):
        return
    pasted = bool(PASTE_RE.search(content))
    text = PASTE_RE.sub(" ", content)
    text = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith(">"))
    text = TAG_RE.sub(" ", text).strip()
    if not text and not image:
        return
    try:
        ts = int(datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")).timestamp())
    except Exception:
        return
    words = WORD_RE.findall(text)
    low = text.lower()
    key = r.get("promptId") or r.get("uuid")
    entry.setdefault("prompts", {})[key] = [
        ts,
        len(text),
        len(words),
        pasted,
        image or "[image" in low,
        "?" in text or low.startswith(QUESTION_START),
        words[0].lower() if words and words[0].lower() in OPENERS else "",
        "~" in text,
        "@" in text and (":\\" in text or "/" in text),
        [],  # prompt words are not kept
        style_flags(text, words),
    ]


def hid(text):
    """A short one-way id, so the cache never holds a path or a name."""
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]


FOLDERS = {}


def folder_of(path):
    """The folder a chat started in, read live from the head of its file; not cached."""
    if path not in FOLDERS:
        name = "?"
        try:
            with open(path, "rb") as f:
                for _ in range(40):
                    line = f.readline()
                    if not line:
                        break
                    if b'"cwd"' in line:
                        try:
                            cwd = json.loads(line).get("cwd")
                        except Exception:
                            cwd = None
                        if cwd:
                            name = os.path.basename(cwd.rstrip("\\/")) or "?"
                            break
        except OSError:
            pass
        FOLDERS[path] = name
    return FOLDERS[path]


def scan_file(path, entry):
    """Read from entry['off'] to the end; add records to entry['msgs']."""
    msgs = entry.setdefault("msgs", {})
    with open(path, "rb") as f:
        f.seek(entry.get("off", 0))
        while True:
            start = f.tell()
            line = f.readline()
            if not line:
                break
            if not line.endswith(b"\n"):
                f.seek(start)  # still being written: read it next time
                break
            if b'"type":"custom-title"' in line:
                continue  # titles are read on demand (Titles), never cached
            if b'"type":"user"' in line and b'"kind":"human"' in line and b'"isMeta":true' not in line:
                add_prompt(line, entry)
            if b'"type":"user"' in line:
                m = PROMPT_RE.search(line)
                if m:
                    entry["prompt"] = m.group(1).decode()
                continue
            if b'"usage"' not in line or b'"assistant"' not in line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            m = r.get("message") or {}
            u = m.get("usage")
            mid = m.get("id") or r.get("requestId")
            if not u or not mid or m.get("model") == "<synthetic>":
                continue
            try:
                ts = int(datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")).timestamp())
            except Exception:
                continue
            for b in m.get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use" and str(b.get("name", "")).startswith("mcp__"):
                    server = hid(b["name"].split("__")[1])
                    used = entry.setdefault("mcp", {})
                    used[server] = max(used.get(server, 0), ts)
            msgs[mid] = [
                ts,
                short_model(m.get("model")),
                "",  # folder: filled in live by read_all, never cached
                u.get("input_tokens") or 0,
                u.get("cache_creation_input_tokens") or 0,
                u.get("cache_read_input_tokens") or 0,
                u.get("output_tokens") or 0,
                entry.get("prompt") or entry.get("sess") or "",
            ]
        entry["off"] = f.tell()


class Titles:
    """A chat's title, read from its own session file when the pane names it.
    Nothing is written to the cache."""

    def __init__(self):
        self.path = {}
        self.got = {}

    def get(self, sess, default=None):
        if sess not in self.got:
            title = None
            p = self.path.get(sess)
            if p:
                try:
                    with open(p, "rb") as f:
                        for line in f:
                            if b'"type":"custom-title"' in line:
                                m = TITLE_RE.search(line)
                                if m:
                                    try:
                                        title = json.loads(b'"' + m.group(1) + b'"')
                                    except Exception:
                                        pass
                except OSError:
                    pass
            self.got[sess] = title
        return self.got[sess] or default


def read_all():
    cache = load_json(CACHE, {})
    if cache.get("v") != CACHE_VERSION:
        cache = {"v": CACHE_VERSION, "files": {}}
    files = cache["files"]
    live = {}  # cache key -> path, this run only
    n = 0
    for dirpath, _, names in os.walk(ROOT):
        for name in names:
            if not name.endswith(".jsonl"):
                continue
            n += 1
            p = os.path.join(dirpath, name)
            try:
                size = os.stat(p).st_size
            except OSError:
                continue
            key = hid(p)
            live[key] = p
            e = files.get(key)
            if e is None or size < e.get("off", 0):
                norm = p.replace("\\", "/")
                is_sub = "/subagents/" in norm
                sess = os.path.basename(os.path.dirname(os.path.dirname(norm))) if is_sub else os.path.basename(norm)[:-6]
                e = files[key] = {"off": 0, "msgs": {}, "sess": sess, "sub": is_sub}
            if size > e.get("off", 0):
                try:
                    scan_file(p, e)
                except OSError:
                    pass
    save_json(CACHE, cache)
    # One count per response across forks and resumes; it stays with the
    # first chat it appeared in. Each row gets [cost placeholder, chat, is_subagent].
    allm = {}
    titles = Titles()
    prompts = {}
    mcp_used = {}
    for key, e in files.items():
        p = live.get(key)
        is_sub = e.get("sub", False)
        sess = e.get("sess", key)
        folder = folder_of(p) if p else "?"
        if p and not is_sub:
            titles.path[sess] = p
        for srv, t in (e.get("mcp") or {}).items():
            mcp_used[srv] = max(mcp_used.get(srv, 0), t)
        if not is_sub:
            for pid, pr in (e.get("prompts") or {}).items():
                if pid not in prompts:
                    prompts[pid] = pr + [sess]
        for mid, rec in e["msgs"].items():
            if mid not in allm:
                allm[mid] = rec[:2] + [folder] + rec[3:8] + [0.0, sess, is_sub]
    return list(allm.values()), n, titles, prompts, mcp_used


def iso_epoch(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def update_limits(args, now):
    lim = load_json(LIMITS, {"history": []})
    for k in ("pct7", "reset7", "pct5", "reset5", "ctx"):
        v = getattr(args, k)
        if v is not None:
            lim[k] = v
            lim[k + "At"] = now
    return lim


def blank():
    return {"input": 0, "cacheWrite": 0, "cacheRead": 0, "output": 0, "responses": 0, "total": 0, "cost": 0.0}


def add(b, r, c):
    b["input"] += r[3]
    b["cacheWrite"] += r[4]
    b["cacheRead"] += r[5]
    b["output"] += r[6]
    b["responses"] += 1
    b["total"] += r[3] + r[4] + r[5] + r[6]
    b["cost"] += c


def fmt_tok(n):
    if n >= 1e9:
        return f"{n / 1e9:.2f}B"
    if n >= 1e6:
        return f"{n / 1e6:.1f}M"
    return f"{n / 1e3:.0f}k"


def fmt_when(ts, now):
    d = datetime.fromtimestamp(ts)
    today = datetime.fromtimestamp(now).date()
    if d.date() == today:
        day = "today"
    elif d.date() == today + timedelta(days=1):
        day = "tomorrow"
    else:
        day = DAY_NAMES[d.weekday()] + " " + str(d.day) + " " + d.strftime("%b")
    return day + " " + d.strftime("%H:%M")


def fmt_dur(sec):
    sec = max(0, int(sec))
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m}m"
    return f"{m}m"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pct7", type=float)
    ap.add_argument("--reset7")
    ap.add_argument("--pct5", type=float)
    ap.add_argument("--reset5")
    ap.add_argument("--ctx", type=int)
    ap.add_argument("--context-stdin", action="store_true")
    args = ap.parse_args()
    ctx_info = None
    if args.context_stdin:
        try:
            ctx_info = json.loads(sys.stdin.read() or "null")
        except Exception:
            ctx_info = None

    now = time.time()
    recs, nfiles, titles, typed, mcp_used = read_all()
    for r in recs:
        r[8] = cost_at(r, r[1])  # weighted cost at its own model

    nowdt = datetime.fromtimestamp(now)
    today = nowdt.date()
    day_of = lambda ts: datetime.fromtimestamp(ts).date()

    # ---- headline periods -------------------------------------------------
    periods = {"allTime": blank(), "last30": blank(), "last7": blank(), "today": blank()}
    by_day = defaultdict(blank)
    models30 = defaultdict(blank)
    folders30 = defaultdict(blank)
    first = None
    c30 = now - 30 * 86400
    c7start = datetime.combine(today - timedelta(days=6), datetime.min.time()).timestamp()
    tstart = datetime.combine(today, datetime.min.time()).timestamp()
    for r in recs:
        first = r[0] if first is None or r[0] < first else first
        add(periods["allTime"], r, r[8])
        add(by_day[day_of(r[0])], r, r[8])
        if r[0] >= c30:
            add(periods["last30"], r, r[8])
            add(models30[r[1]], r, r[8])
            add(folders30[r[2]], r, r[8])
        if r[0] >= c7start:
            add(periods["last7"], r, r[8])
        if r[0] >= tstart:
            add(periods["today"], r, r[8])

    # One fact: the biggest day, and which folder drove it.
    fact = None
    if by_day:
        big = max(by_day, key=lambda d: by_day[d]["total"])
        fold = defaultdict(int)
        for r in recs:
            if day_of(r[0]) == big:
                fold[r[2]] += r[3] + r[4] + r[5] + r[6]
        top = max(fold, key=fold.get)
        share = fold[top] / by_day[big]["total"] * 100
        avg_active = statistics.mean(b["total"] for b in by_day.values())
        fact = {
            "day": big.isoformat(),
            "label": DAY_NAMES[big.weekday()] + " " + str(big.day) + " " + big.strftime("%b"),
            "total": by_day[big]["total"],
            "folder": top,
            "folderShare": round(share),
            "timesAvg": round(by_day[big]["total"] / avg_active, 1),
        }

    days14 = []
    for i in range(13, -1, -1):
        d = today - timedelta(days=i)
        b = by_day.get(d, blank())
        days14.append({"day": d.isoformat(), "label": f"{d.day} {d.strftime('%b')}", "dow": DAY_NAMES[d.weekday()][0],
                       "total": b["total"], "output": b["output"]})

    # ---- usual rhythm (last 28 full days) ---------------------------------
    hist_start = datetime.combine(today - timedelta(days=28), datetime.min.time()).timestamp()
    hist = [r for r in recs if hist_start <= r[0] < tstart]
    span_days = max(1, min(28, (tstart - max(hist_start, first or tstart)) / 86400))
    daily_cost = defaultdict(float)
    hour_cost = defaultdict(float)
    active_hours = set()
    repriced = {key: 0.0 for _, key in SCENARIOS}
    for r in hist:
        dt = datetime.fromtimestamp(r[0])
        daily_cost[dt.date()] += r[8]
        hour_cost[dt.hour] += r[8]
        active_hours.add((dt.date(), dt.hour))
        for _, key in SCENARIOS:
            repriced[key] += cost_at(r, key)
    hist_cost = sum(daily_cost.values())
    mean_day = hist_cost / span_days
    wd_sum = defaultdict(float)
    wd_n = defaultdict(int)
    d = today - timedelta(days=int(span_days))
    while d < today:
        wd_sum[d.weekday()] += daily_cost.get(d, 0.0)
        wd_n[d.weekday()] += 1
        d += timedelta(days=1)
    wd_mean = {w: (wd_sum[w] / wd_n[w] if wd_n[w] else mean_day) for w in range(7)}
    hour_frac = {h: (hour_cost[h] / hist_cost if hist_cost else 1 / 24) for h in range(24)}
    active_days = sum(1 for v in daily_cost.values() if v > 0)
    per_active_hour = hist_cost / len(active_hours) if active_hours else 0
    factor = {key: (repriced[key] / hist_cost if hist_cost else 1) for _, key in SCENARIOS}

    def expected_hour(ts):
        dt = datetime.fromtimestamp(ts)
        return (0.5 * wd_mean[dt.weekday()] + 0.5 * mean_day) * hour_frac[dt.hour]

    def simulate(budget, until, mult):
        """Hour by hour from now: when does expected spend pass the budget?
        Also notes the spend at the end of each day (the candle's marks)."""
        t = now
        spent = 0.0
        marks = []
        while t < until:
            dt = datetime.fromtimestamp(t)
            nxt = min(until, (dt.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)).timestamp())
            rate = expected_hour(t) * mult / 3600
            seg = rate * (nxt - t)
            if spent + seg >= budget and rate > 0:
                return {"runsOutAt": t + (budget - spent) / rate, "spent": budget, "marks": marks}
            spent += seg
            if datetime.fromtimestamp(nxt).date() != dt.date():
                marks.append({"label": DAY_NAMES[dt.weekday()], "spent": spent})
            t = nxt
        return {"runsOutAt": None, "spent": spent, "marks": marks}

    lim = update_limits(args, now)
    hist_l = lim.get("history") or []
    out_week = None
    out_5h = None

    def calibrate(rkey, pkey, ckey, reset):
        """Dollars per 1%, from how the reading moved between runs in this
        window against this machine's spend in the same interval."""
        pts = [h for h in hist_l if h.get(rkey) and abs(h[rkey] - reset) < 120 and h.get(pkey) is not None]
        dp = dc = 0.0
        n = 0
        for a_, b_ in zip(pts, pts[1:]):
            if b_[pkey] > a_[pkey] and b_[ckey] >= a_[ckey]:
                dp += b_[pkey] - a_[pkey]
                dc += b_[ckey] - a_[ckey]
                n += 1
        return (dc / dp, n) if dp >= 3 and dc > 0 else (None, n)

    r7 = iso_epoch(lim.get("reset7") or "")
    r5 = iso_epoch(lim.get("reset5") or "")
    spent7 = sum(r[8] for r in recs if r7 and r[0] >= r7 - 7 * 86400)
    spent5 = sum(r[8] for r in recs if r5 and r[0] >= r5 - 5 * 3600)
    if args.pct7 is not None or args.pct5 is not None:
        entry = {"t": now, "r7": r7, "p7": lim.get("pct7"), "c7": spent7,
                 "r5": r5, "p5": lim.get("pct5"), "c5": spent5}
        last = hist_l[-1] if hist_l else {}
        if (last.get("p7"), last.get("p5"), last.get("r7"), last.get("r5")) != (entry["p7"], entry["p5"], r7, r5):
            hist_l.append(entry)

    # ---- weekly forecast -------------------------------------------------
    if r7 and r7 > now and lim.get("pct7") is not None:
        pct7 = float(lim["pct7"])
        start7 = r7 - 7 * 86400
        elapsed_h = max(1.0, (now - start7) / 3600)
        rate = pct7 / elapsed_h  # % per hour this week, from the app's own readings
        dpp7, n7 = calibrate("r7", "p7", "c7", r7)
        calibrated = dpp7 is not None
        if not calibrated and pct7 >= 1 and spent7 > 0:
            dpp7 = spent7 / pct7
        week = {
            "pct": pct7,
            "resetsLabel": fmt_when(r7, now),
            "resetsIn": fmt_dur(r7 - now),
            "readingAge": fmt_dur(now - lim.get("pct7At", now)),
            "elapsedPct": round((now - start7) / (7 * 86400) * 100),
            "calibrated": calibrated,
            "readings": n7,
        }

        def pace_runout(mult):
            if rate <= 0:
                return None
            t = now + (100 - pct7) / (rate * mult) * 3600
            return t if t < r7 else None

        po = pace_runout(1.0)
        week["pace"] = {
            "pctPerDay": round(rate * 24, 1),
            "endPct": round(pct7 + rate * (r7 - now) / 3600),
            "runsOut": po is not None,
            "runsOutLabel": fmt_when(po, now) if po else None,
            "runsOutIn": fmt_dur(po - now) if po else None,
        }
        # Active hours this week on this machine -> % per hour of real work.
        hrs = {datetime.fromtimestamp(r[0]).strftime("%Y%m%d%H") for r in recs if r[0] >= start7}
        pct_per_active_h = pct7 / len(hrs) if hrs else None
        week["pctPerActiveHour"] = round(pct_per_active_h, 1) if pct_per_active_h else None

        if dpp7:
            budget = (100 - pct7) * dpp7
            base = simulate(budget, r7, 1.0)
            week["usual"] = {
                "runsOut": base["runsOutAt"] is not None,
                "runsOutLabel": fmt_when(base["runsOutAt"], now) if base["runsOutAt"] else None,
                "endPct": round(pct7 + base["spent"] / dpp7) if not base["runsOutAt"] else 100,
                "usualDayPct": round(mean_day / dpp7),
            }
        # The candle's marks: where the wax should be at the end of each day.
        marks = []
        if calibrated:
            for m in simulate(float("inf"), r7, 1.0)["marks"]:
                marks.append({"label": m["label"], "pct": round(min(100, pct7 + m["spent"] / dpp7), 1)})
        else:
            d = nowdt.date()
            while True:
                end = datetime.combine(d + timedelta(days=1), datetime.min.time()).timestamp()
                if end >= r7:
                    break
                marks.append({"label": DAY_NAMES[d.weekday()], "pct": round(min(100, pct7 + rate * (end - now) / 3600), 1)})
                d += timedelta(days=1)
        week["marks"] = marks

        scen = []
        for label, key in SCENARIOS:
            mult = factor[key]
            ro = pace_runout(mult)
            scen.append({
                "model": label,
                "relCost": round(mult, 2),
                "runsOut": ro is not None,
                "runsOutLabel": fmt_when(ro, now) if ro else None,
                "endPct": min(100, round(pct7 + rate * mult * (r7 - now) / 3600)),
                "activeHoursLeft": round((100 - pct7) / (pct_per_active_h * mult), 1) if pct_per_active_h and mult else None,
            })
        week["scenarios"] = scen
        out_week = week

    # ---- 5-hour window ---------------------------------------------------
    week7 = now - 7 * 86400
    prompts = defaultdict(lambda: [0.0, 0, 0])
    for r in recs:
        if r[0] >= week7:
            p = prompts[r[7]]
            p[0] += r[8]
            p[1] += 1
            p[2] += r[3] + r[4] + r[5]  # context read on each step
    pcosts = sorted(v[0] for v in prompts.values() if v[0] > 0)
    steps = sorted(v[1] for v in prompts.values() if v[0] > 0)
    med = pcosts[len(pcosts) // 2] if pcosts else None
    p90 = pcosts[int(len(pcosts) * 0.9)] if pcosts else None
    med_steps = steps[len(steps) // 2] if steps else 0
    ctxs = sorted(v[2] / v[1] for v in prompts.values() if v[1])
    med_ctx = ctxs[len(ctxs) // 2] if ctxs else None
    if r5 and r5 > now and lim.get("pct5") is not None:
        pct5 = float(lim["pct5"])
        dpp5, n5 = calibrate("r5", "p5", "c5", r5)
        calibrated5 = dpp5 is not None
        if not calibrated5 and pct5 >= 2 and spent5 > 0:
            dpp5 = spent5 / pct5
        five = {
            "pct": pct5,
            "resetsLabel": datetime.fromtimestamp(r5).strftime("%H:%M"),
            "resetsIn": fmt_dur(r5 - now),
            "calibrated": calibrated5,
            "hasEstimate": bool(dpp5 and med),
            "ctx": lim.get("ctx"),
            "freshCtx": 40000,
            "medSteps": med_steps,
            "medCtx": round(med_ctx) if med_ctx else None,
        }
        if dpp5 and med:
            left = (100 - pct5) * dpp5
            ctx = lim.get("ctx")
            # A prompt in this chat: each step re-reads the whole context.
            # Cost grows with the context re-read on every step.
            here = med * ctx / med_ctx if ctx and med_ctx else None
            fresh = med * 40000 / med_ctx if med_ctx else med
            five.update({
                "promptPct": round(med / dpp5, 1),
                "bigPromptPct": round(p90 / dpp5, 1),
                "thisChatPromptPct": round(here / dpp5, 1) if here else None,
                "freshPromptPct": round(fresh / dpp5, 1),
                "promptsLeft": int(left / med),
                "bigPromptsLeft": int(left / p90),
                "thisChatPromptsLeft": int(left / here) if here else None,
                "sonnetPromptsLeft": int(left / (med * factor["sonnet-5-5"])) if factor["sonnet-5-5"] else None,
                "haikuPromptsLeft": int(left / (med * factor["haiku-5-5"])) if factor["haiku-5-5"] else None,
            })
        out_5h = five

    lim["history"] = hist_l[-400:]
    save_json(LIMITS, lim)

    # ---- insights ------------------------------------------------------------
    FRESH = 45000  # context of a new chat: system prompt, tools, a short summary
    week_start = now - 7 * 86400
    W = [r for r in recs if r[0] >= week_start]
    wcost = sum(r[8] for r in W) or 1e-9

    # When you work (last 28 days, by weighted usage)
    hc = [0.0] * 24
    for r in recs:
        if r[0] >= now - 28 * 86400:
            hc[datetime.fromtimestamp(r[0]).hour] += r[8]
    htot = sum(hc) or 1e-9
    hours = [round(v / htot * 100, 1) for v in hc]
    top_hours = sorted(range(24), key=lambda h: -hc[h])[:3]
    late = sum(hc[h] for h in (22, 23, 0, 1, 2, 3)) / htot * 100
    wknd = defaultdict(float)
    for r in recs:
        if r[0] >= now - 28 * 86400:
            wknd[datetime.fromtimestamp(r[0]).weekday() >= 5] += r[8]

    # This week vs the four weeks before (7-day blocks ending now)
    blocks = []
    for k in range(5):
        hi = now - k * 7 * 86400
        lo = hi - 7 * 86400
        rows = [r for r in recs if lo <= r[0] < hi]
        blocks.append({"tokens": sum(r[3] + r[4] + r[5] + r[6] for r in rows), "cost": sum(r[8] for r in rows),
                       "prompts": len({r[7] for r in rows})})
    prev = [b for b in blocks[1:] if b["tokens"] > 0]
    avg_tok = sum(b["tokens"] for b in prev) / len(prev) if prev else 0
    avg_prompts = sum(b["prompts"] for b in prev) / len(prev) if prev else 0
    avg_cost = sum(b["cost"] for b in prev) / len(prev) if prev else 0
    vs = {
        "thisTokens": blocks[0]["tokens"],
        "avgTokens": round(avg_tok),
        "tokensDiffPct": round((blocks[0]["tokens"] / avg_tok - 1) * 100) if avg_tok else None,
        "thisPrompts": blocks[0]["prompts"],
        "avgPrompts": round(avg_prompts),
        "costPerPromptDiffPct": round(((blocks[0]["cost"] / max(1, blocks[0]["prompts"])) / (avg_cost / max(1, avg_prompts)) - 1) * 100)
        if avg_cost and avg_prompts and blocks[0]["prompts"] else None,
        "weeks": [round(b["tokens"]) for b in blocks],
    }

    # Most expensive chats this week
    chats = defaultdict(lambda: {"cost": 0.0, "tokens": 0, "peak": 0, "prompts": set(), "sub": 0.0, "folder": "?", "last": 0})
    for r in W:
        c = chats[r[9]]
        c["cost"] += r[8]
        c["tokens"] += r[3] + r[4] + r[5] + r[6]
        c["peak"] = max(c["peak"], r[3] + r[4] + r[5])
        c["prompts"].add(r[7])
        if r[10]:
            c["sub"] += r[8]
        c["folder"] = r[2]
        c["last"] = max(c["last"], r[0])
    top_chats = []
    for sess, c in sorted(chats.items(), key=lambda x: -x[1]["cost"])[:5]:
        top_chats.append({
            "title": titles.get(sess) or f"Untitled chat in {c['folder']}",
            "folder": c["folder"],
            "tokens": c["tokens"],
            "sharePct": round(c["cost"] / wcost * 100),
            "peakCtx": c["peak"],
            "prompts": len(c["prompts"]),
            "subPct": round(c["sub"] / c["cost"] * 100) if c["cost"] else 0,
            "lastLabel": fmt_when(c["last"], now),
        })
    top5_share = sum(t["sharePct"] for t in top_chats)

    # Where tokens could have been saved this week, chat by chat (% of the week's usage)
    def name_of(sess):
        return titles.get(sess) or f"an untitled chat in {chats[sess]['folder']}"

    def q(sess):
        return "“" + name_of(sess) + "”"

    by_chat = defaultdict(list)
    for r in W:
        by_chat[r[9]].append(r)
    for rows in by_chat.values():
        rows.sort(key=lambda r: r[0])

    long_save = defaultdict(float)
    for sess, rows in by_chat.items():
        for r in rows:
            ctx = r[3] + r[4] + r[5]
            if ctx > 200000:
                long_save[sess] += (ctx - FRESH) * price(r[1])[3] / 1e6
    resumes = defaultdict(lambda: [0, 0.0, 0.0])  # count, cost, longest gap (h)
    for sess, rows in by_chat.items():
        for prev_r, r in zip(rows, rows[1:]):
            gap = (r[0] - prev_r[0]) / 3600
            if r[4] > 100000 and gap >= 1:
                x = resumes[sess]
                x[0] += 1
                x[1] += r[4] * price(r[1])[2] / 1e6
                x[2] = max(x[2], gap)
    sub_by_chat = defaultdict(float)
    for r in W:
        if r[10]:
            sub_by_chat[r[9]] += r[8]
    per_prompt = defaultdict(lambda: [0.0, 0.0, 0, 0, "", ""])
    for r in W:
        p = per_prompt[r[7]]
        p[0] += r[8]
        p[1] += cost_at(r, "sonnet-5-5")
        p[2] += r[6]
        p[3] += 1
        p[4] = r[1]
        p[5] = r[9]
    small_opus = [p for p in per_prompt.values() if "opus" in p[4] and p[2] < 2000 and p[3] <= 3]
    small_save = sum(p[0] - p[1] for p in small_opus)

    pct = lambda v: round(v / wcost * 100)
    tips = []
    if long_save:
        ranked_long = sorted(long_save.items(), key=lambda x: -x[1])
        (s1, v1) = ranked_long[0]
        others = sum(v for _, v in ranked_long[1:])
        detail = (f"{q(s1)} grew to {fmt_tok(chats[s1]['peak'])} tokens. Starting fresh at 200k would have saved "
                  f"{pct(v1)}% of your week on that chat alone")
        if len(ranked_long) > 1:
            (s2, v2) = ranked_long[1]
            detail += f"; {q(s2)} another {pct(v2)}%"
        if len(ranked_long) > 2:
            detail += f"; {len(ranked_long) - 2} more chats {pct(sum(v for _, v in ranked_long[2:]))}%"
        detail += "."
        tips.append({"key": "fresh", "savePct": pct(sum(long_save.values())),
                     "title": "Restart long chats at 200k", "detail": detail})
    if resumes:
        total_n = sum(x[0] for x in resumes.values())
        total_c = sum(x[1] for x in resumes.values())
        s1, x1 = max(resumes.items(), key=lambda kv: kv[1][1])
        tips.append({
            "key": "breaks", "savePct": pct(total_c),
            "title": "After a break of an hour or more, don't reopen a long chat",
            "detail": f"You went back to long chats {total_n} times this week after an hour or more away. Each time, the whole chat had to be "
                      f"loaded again. The costliest was {q(s1)}: {x1[0]} times, the longest after {round(x1[2])} h away, "
                      f"{pct(x1[1])}% of your week. After a break, open a new chat with a summary.",
        })
    sub_total = sum(sub_by_chat.values())
    if sub_total / wcost >= 0.05:
        s1, v1 = max(sub_by_chat.items(), key=lambda kv: kv[1])
        tips.append({
            "key": "agents", "savePct": pct(sub_total / 2),
            "title": "Fewer background agents",
            "detail": f"Helper agents used {pct(sub_total)}% of your week; {pct(v1)}% came from {q(s1)}. "
                      f"When you just need a lookup, add “no subagents” to the prompt.",
        })
    if small_save / wcost >= 0.03:
        top_small = defaultdict(int)
        for p in small_opus:
            top_small[p[5]] += 1
        s1 = max(top_small, key=top_small.get)
        tips.append({
            "key": "model", "savePct": pct(small_save),
            "title": "Quick questions on Sonnet 5.5",
            "detail": f"{len(small_opus)} prompts this week got a short answer from Opus 5.5 ({top_small[s1]} of them in {q(s1)}). "
                      f"Sonnet 5.5 would have answered them for about half.",
        })
    tips.sort(key=lambda t: -t["savePct"])
    tips = [t for t in tips if t["savePct"] >= 2]

    # Calendar: every day since the first one; weekday x hour for the last 30 days
    calendar = []
    if first:
        d = datetime.fromtimestamp(first).date()
        while d <= today:
            b = by_day.get(d)
            calendar.append([d.isoformat(), b["total"] if b else 0])
            d += timedelta(days=1)
    grid = [[0] * 24 for _ in range(7)]
    for r in recs:
        if r[0] >= now - 30 * 86400:
            dt = datetime.fromtimestamp(r[0])
            grid[dt.weekday()][dt.hour] += r[3] + r[4] + r[5] + r[6]

    ctx_now = lim.get("ctx")
    this_chat = None
    if ctx_now:
        ratio = ctx_now / FRESH
        level = "ok" if ctx_now < 150000 else ("soon" if ctx_now < 250000 else "now")
        this_chat = {
            "ctx": ctx_now,
            "ratio": round(ratio, 1),
            "level": level,
        }

    insights = {
        "hours": hours,
        "topHours": top_hours,
        "lateNightPct": round(late),
        "weekendPct": round(wknd[True] / htot * 100),
        "vs": vs,
        "topChats": top_chats,
        "top5SharePct": top5_share,
        "chatsThisWeek": len(chats),
        "tips": tips,
        "calendar": calendar,
        "grid": grid,
        "thisChat": this_chat,
    }


    # ---- your prompts ---------------------------------------------------------
    STOP = set("""this that with have from what your about there their they them then than when were will would could should
    also just like into only some more make need want each which other these those does done here over very much give take
    show tell file files data using used same sure okay please thanks thank lets let's what's it's don't can't i'm you're
    because something dont didnt isnt doesnt cant youre thats think know right going well even still really actually maybe""".split())
    pl = sorted(typed.items(), key=lambda kv: kv[1][0])
    prompt_cost = defaultdict(float)
    for r in recs:
        prompt_cost[r[7]] += r[8]
    you = None
    if pl:
        n = len(pl)
        words = [p[2] for _, p in pl]
        chars = sum(p[1] for _, p in pl)
        wsum = sum(words)
        sw = sorted(words)
        openers = defaultdict(int)
        per_chat = defaultdict(int)
        for _, p in pl:
            if len(p[6]) > 1:
                openers[p[6]] += 1
            per_chat[p[-1]] += 1
        # Position of each prompt in its chat (1st, 2nd, ...) and its cost
        pos = {}
        seen_chat = defaultdict(int)
        for pid, p in pl:
            seen_chat[p[-1]] += 1
            pos[pid] = seen_chat[p[-1]]
        def avg_cost(ids):
            vals = [prompt_cost[i] for i in ids if prompt_cost.get(i)]
            return sum(vals) / len(vals) if vals else None
        recent = [(pid, p) for pid, p in pl if p[0] >= now - 30 * 86400]
        first_ids = [pid for pid, _ in recent if pos[pid] == 1]
        late_ids = [pid for pid, _ in recent if pos[pid] >= 10]
        short_late = [pid for pid, p in recent if pos[pid] >= 10 and p[2] <= 15]
        c_first = avg_cost(first_ids)
        c_late = avg_cost(late_ids)
        c_short_late = avg_cost(short_late)
        wk = [p[2] for _, p in pl if p[0] >= now - 7 * 86400]
        you = {
            "prompts": n,
            "words": wsum,
            "chars": chars,
            "pages": round(wsum / 300),
            "medianWords": sw[n // 2],
            "avgWords": round(wsum / n),
            "longestWords": sw[-1],
            "shortPct": round(sum(1 for w in words if w <= 10) / n * 100),
            "longPct": round(sum(1 for w in words if w > 60) / n * 100),
            "questionPct": round(sum(1 for _, p in pl if p[5]) / n * 100),
            "pastePct": round(sum(1 for _, p in pl if p[3]) / n * 100),
            "imagePct": round(sum(1 for _, p in pl if p[4]) / n * 100),
            "filePct": round(sum(1 for _, p in pl if p[8]) / n * 100),
            "tildePct": round(sum(1 for _, p in pl if p[7]) / n * 100),
            "openers": sorted(openers.items(), key=lambda kv: -kv[1])[:5],
            "yesNoPct": round(sum(1 for _, p in pl if p[2] <= 3 and p[6] in ("yes", "no", "ok", "okay", "sure", "go", "proceed", "continue")) / n * 100),
            "promptsPerChat": round(n / max(1, len(per_chat)), 1),
            "chats": len(per_chat),
            "weekPrompts": len(wk),
            "weekWords": sum(wk),
            "lateVsFirst": round(c_late / c_first, 1) if c_first and c_late else None,
            "shortLateVsFirst": round(c_short_late / c_first, 1) if c_first and c_short_late else None,
            "shortLateN": len(short_late),
        }

        # ---- who you are as a prompter ----------------------------------------
        fl = [p[10] for _, p in pl if isinstance(p[10], dict)]
        nf = max(1, len(fl))
        fmt_n = defaultdict(int)
        caps_n = defaultdict(int)
        verb_n = defaultdict(int)
        EMPH = {"NOT", "ONLY", "DO", "DONT", "NEVER", "ALWAYS", "MUST", "ALL", "NO", "NOW", "IMPORTANT", "EVERY", "EXACTLY", "STOP", "NOTE"}
        for f_ in fl:
            f_["caps"] = [w for w in f_["caps"] if w in EMPH]
            for k in f_["fmt"]:
                fmt_n[k] += 1
            for w in f_["caps"]:
                caps_n[w] += 1
            if f_["verb"]:
                verb_n[f_["verb"]] += 1
        later = [pos[pid] > 1 for pid, _ in pl]
        follow_fix = [p[10]["fix"] for pid, p in pl if pos[pid] > 1 and isinstance(p[10], dict)]
        months = defaultdict(list)
        for _, p in pl:
            months[datetime.fromtimestamp(p[0]).strftime("%Y-%m")].append(p[2])
        mkeys = sorted(months)
        med = lambda xs: sorted(xs)[len(xs) // 2] if xs else 0
        trend_m = [{"month": datetime.strptime(k, "%Y-%m").strftime("%b"), "median": med(months[k]), "n": len(months[k])} for k in mkeys]
        fix_pct = round(sum(follow_fix) / max(1, len(follow_fix)) * 100)
        polite_pct = round(sum(1 for f_ in fl if f_["polite"]) / nf * 100)
        caps_pct = round(sum(1 for f_ in fl if f_["caps"]) / nf * 100)
        num_pct = round(sum(1 for f_ in fl if f_["num"]) / nf * 100)
        we_pct = round(sum(1 for f_ in fl if f_["we"]) / nf * 100)
        followup_pct = round(sum(later) / max(1, len(later)) * 100)
        med_all = sw[n // 2]
        # A plain-words label for the overall style, from the measures above.
        if med_all <= 30 and followup_pct >= 70:
            persona = ("The Steerer", "You start with a short ask and shape the result over several follow-ups, rather than writing one long brief up front.")
        elif med_all > 60:
            persona = ("The Briefer", "You write long, detailed briefs so Claude can get it right in one go.")
        else:
            persona = ("The Collaborator", "You mix short asks with detailed briefs and work through problems over a conversation.")
        you.update({
            "persona": persona[0],
            "personaWhy": persona[1],
            "followupPct": followup_pct,
            "fixPct": fix_pct,
            "politePct": polite_pct,
            "capsPct": caps_pct,
            "capsWords": [w for w, _ in sorted(caps_n.items(), key=lambda kv: -kv[1])[:3]],
            "numPct": num_pct,
            "wePct": we_pct,
            "formats": [[k, round(v / nf * 100)] for k, v in sorted(fmt_n.items(), key=lambda kv: -kv[1])[:4]],
            "verbs": [w for w, _ in sorted(verb_n.items(), key=lambda kv: -kv[1])[:4]],
            "monthly": trend_m,
        })

    # ---- prompt coach: rules on your own data; nothing is sent anywhere ------
    def quote(t, n=80):
        t = " ".join(str(t).split())
        return "“" + (t[:n].rstrip() + "…" if len(t) > n else t) + "”"

    def label_server(srv, tools):
        joined = " ".join(tools).lower()
        for keys, name in (
            (("outlook", "teams_", "sharepoint"), "Microsoft 365"),
            (("graphql", "theme_", "create_store", "digital-product"), "Shopify"),
            (("read_file_content", "list_shared_drives", "search_files"), "Google Drive"),
            (("meeting",), "Claude Meetings"),
            (("certify_query", "live_results"), "Certified queries"),
            (("tabs_context", "gif_creator"), "Claude in Chrome"),
        ):
            if any(k in joined for k in keys):
                return name
        return srv if not re.match(r"^[0-9a-f]{8}-", srv) else (tools[0] if tools else srv[:8])

    coach = {"doNow": [], "habits": [], "resources": [], "setup": None}

    # A. Save tokens now: each item is about one named thing you can act on
    # Biggest savers first; skip a chat in use right now (likely this one).
    hot = [(sess, chats[sess]) for sess in long_save
           if chats[sess]["peak"] > 300000 and chats[sess]["last"] < now - 2 * 3600]
    hot.sort(key=lambda kv: -long_save[kv[0]])
    if hot:
        top = hot[:3]
        cost_all = sum(long_save[sess] for sess, _ in hot)
        coach["doNow"].append({
            "title": f"Start a fresh chat sooner: {len(hot)} chat{'s' if len(hot) > 1 else ''} ran far past 200k tokens this week",
            "detail": "Past 200k, every step re-reads the whole chat. "
                      + "; ".join(f"{q(sess)} reached {fmt_tok(c['peak'])} (about {round(c['peak'] / FRESH)}× a new chat)"
                                  for sess, c in top)
                      + f". The part past 200k cost {pct(cost_all)}% of your last 7 days. Next time, when “This chat” above turns "
                        f"amber (150k), ask for a 5-line summary of decisions and open items, and start a new chat with it.",
        })

    if ctx_info:
        per = defaultdict(lambda: [0, []])
        for t in ctx_info.get("mcp") or []:
            if t.get("loaded"):
                per[t.get("server", "?")][0] += int(t.get("tokens") or 0)
            per[t.get("server", "?")][1].append(str(t.get("tool", "")))
        unused = []
        for srv, (tok, tools) in per.items():
            last = mcp_used.get(hid(srv))
            if tok >= 500 and (not last or last < now - 30 * 86400):
                unused.append((label_server(srv, tools), tok))
        if unused:
            unused.sort(key=lambda u: -u[1])
            tot = sum(u[1] for u in unused)
            coach["doNow"].append({
                "title": f"Turn off connectors you don't use: {fmt_tok(tot)} tokens on every step",
                "detail": "These load their tools into every step of this chat, and you haven't used them in 30 days: "
                          + ", ".join(f"{u[0]} ({fmt_tok(u[1])})" for u in unused[:5])
                          + ". Switch them off for this folder in Claude's connector settings.",
            })
        cats = [c_ for c_ in (ctx_info.get("categories") or [])
                if c_.get("tokens") and c_.get("name") not in ("Messages", "Free space", "Autocompact buffer")]
        if cats:
            cats.sort(key=lambda c_: -c_["tokens"])
            coach["setup"] = {"total": sum(c_["tokens"] for c_ in cats),
                              "parts": [[c_["name"], c_["tokens"]] for c_ in cats[:5]]}

    if pl:
        recent_p = [(pid, p) for pid, p in pl if p[0] >= now - 30 * 86400]
        confirms = [pid for pid, p in recent_p
                    if p[2] <= 4 and p[6] in ("yes", "ok", "okay", "go", "proceed", "continue", "sure", "yep", "y", "do", "done")]
        if len(confirms) >= 8:
            cc = sum(prompt_cost.get(pid, 0) for pid in confirms)
            all30 = sum(prompt_cost.get(pid, 0) for pid, _ in recent_p) or 1e-9
            coach["doNow"].append({
                "title": f"Stop approving step by step: {len(confirms)} one-word “yes/ok” replies in 30 days",
                "detail": f"Each one makes Claude re-read the whole chat, about {round(cc / all30 * 100)}% of your usage. "
                          f"End your first message with: “Don't ask me to confirm; go ahead and tell me what you did.”",
            })

        # B. Prompting habits, each with your own example and what to try
        def flags(p):
            return p[10] if isinstance(p[10], dict) else {}

        fixes = [(pid, p) for pid, p in recent_p if pos[pid] > 1 and flags(p).get("fix")]
        if fixes:
            coach["habits"].append({
                "title": "Put the constraints in your first message",
                "evidence": f"{you['fixPct']}% of your follow-ups correct Claude ({len(fixes)} in the last 30 days).",
                "try": "Open with three lines: who it's for, the exact scope (time period, group, region), and what to leave out.",
            })
        DELIV = {"slides", "Excel", "table", "html page", "Word doc"}
        has_fmt = lambda p: bool(DELIV & set(flags(p).get("fmt") or []))
        fmt_first = sum(1 for pid, p in recent_p if pos[pid] == 1 and has_fmt(p))
        fmt_later = sum(1 for pid, p in recent_p if pos[pid] > 1 and has_fmt(p))
        if fmt_later >= 5 and fmt_later > fmt_first:
            coach["habits"].append({
                "title": "Say the output format up front",
                "evidence": f"You asked for a deliverable (slides, Excel, a table, a page) {fmt_later} times in follow-ups and only "
                            f"{fmt_first} times in a first message in the last 30 days.",
                "try": "End the first message with the format, e.g. “Answer as 5 bullet points, then a table.”",
            })
        openers = [(pid, p) for pid, p in recent_p if pos[pid] == 1]
        if openers:
            ow = sorted(p[2] for _, p in openers)
            med_open = ow[len(ow) // 2]
            if med_open <= 20:
                coach["habits"].append({
                    "title": "Give the why, not only the what",
                    "evidence": f"Half your opening prompts are {med_open} words or fewer.",
                    "try": "Add one line on the goal and the audience: “This is for the monthly review deck for my manager; I need to show…”",
                })
        ex_n = sum(1 for _, p in recent_p if flags(p).get("ex"))
        if recent_p and ex_n / len(recent_p) < 0.05:
            coach["habits"].append({
                "title": "Show one example of what you want",
                "evidence": f"Only {ex_n} of your {len(recent_p)} prompts in 30 days include an example.",
                "try": "Paste one row, slide title or sentence you like and say “match this style”.",
            })
        step_n = sum(1 for _, p in recent_p if flags(p).get("think"))
        if step_n >= 3:
            coach["habits"].append({
                "title": "Use /effort instead of “think step by step”",
                "evidence": f"{step_n} prompts in 30 days ask Claude to think harder.",
                "try": "Current models always think; set /effort high for hard tasks and low for quick ones.",
            })
        dl = sum(1 for _, p in recent_p if flags(p).get("dl"))
        if dl >= 5:
            coach["habits"].append({
                "title": "Keep input files in the workspace folder",
                "evidence": f"{dl} prompts in 30 days point at files in Downloads.",
                "try": "Save inputs under this folder (e.g. inputs/) and type @ to pick them; Claude then reads only what it needs.",
            })
        # B2. Playbooks: what to add to the first message for the kinds of work you ask for most
        fl30 = [flags(p) for _, p in recent_p]
        deck_i = [i for i, f_ in enumerate(fl30) if f_.get("deck")]
        deck_named = sum(1 for i in deck_i if fl30[i].get("deckNamed"))
        ana_i = [i for i, f_ in enumerate(fl30) if f_.get("ana")]
        ana_named = sum(1 for i in ana_i if fl30[i].get("anaNamed"))
        coach["playbooks"] = [
            {
                "title": "Making a deck: name the design tools in your first message",
                "evidence": (f"{len(deck_i)} prompts in 30 days asked for slides or a deck; "
                             f"{deck_named} named a design skill or style.") if deck_i else "",
                "paste": "Build this as a Slides artifact (or with the pptx skill if I need a .pptx). Load the "
                         "artifact-design and dataviz skills first. One message per slide, the headline is the "
                         "takeaway, at most 3 colours, charts over tables, no walls of text.",
                "points": [],
                "links": [
                    {"title": "anthropics/skills: pptx, theme-factory, brand-guidelines, canvas-design",
                     "url": "https://github.com/anthropics/skills/tree/main/skills"},
                    {"title": "awesome-design-md: brand design systems to copy a look from",
                     "url": "https://github.com/VoltAgent/awesome-design-md"},
                    {"title": "UI UX Pro Max skill: layouts, palettes and font pairs",
                     "url": "https://github.com/nextlevelbuilder/ui-ux-pro-max-skill"},
                ],
            },
            {
                "title": "Asking for analysis: have Claude pick a framework first",
                "evidence": (f"{len(ana_i)} analysis prompts in 30 days; {ana_named} named a framework.") if ana_i else "",
                "paste": "Before you analyse, pick the framework that fits (driver tree, issue tree, 2x2, before/after "
                         "or 5 whys) and say why in one line, then go ahead. Answer top-down: the so-what first, "
                         "then three reasons, then the numbers.",
                "points": [
                    "Driver tree (revenue = customers × orders each × order value): why did a number move?",
                    "Issue tree, no overlaps and no gaps: an open question such as “how do we grow X?”",
                    "Pyramid, answer first: summaries for a senior reader",
                    "2x2 matrix: choosing between options on two criteria",
                    "5 whys: one specific problem, down to its root cause",
                    "Pre-mortem (“it failed a year from now; why?”): a plan or launch",
                ],
                "links": [
                    {"title": "anthropics/knowledge-work-plugins: data, finance, marketing",
                     "url": "https://github.com/anthropics/knowledge-work-plugins"},
                ],
            },
        ]

    # C. Resources that fit what you've been working on (topic tags, last 30 days)
    recent_topics = {t for pid, p in pl if p[0] >= now - 30 * 86400 and isinstance(p[10], dict) for t in p[10].get("topics", [])}
    for pattern, res in (
        ("music", {"title": "Hugging Face audio models", "url": "https://huggingface.co/models?pipeline_tag=text-to-audio",
                                           "why": "For audio work, start from an open audio model instead of building one."}),
        ("image", {"title": "Hugging Face image models", "url": "https://huggingface.co/models?pipeline_tag=text-to-image",
                                       "why": "For image work, Claude can call an open model rather than draw from scratch."}),
        ("game", {"title": "GitHub: game development projects", "url": "https://github.com/topics/game-development",
                   "why": "For your game ideas, point Claude at an existing open-source template and ask it to adapt it."}),
        ("writing", {"title": "awesome-claude-prompts", "url": "https://github.com/langgptai/awesome-claude-prompts",
                                           "why": "Ready-made role prompts for writing and marketing tasks."}),
    ):
        if pattern in recent_topics:
            coach["resources"].append(res)

    coach["resources"] = coach["resources"][:3]
    coach["toolkit"] = [
        {"group": "Better prompts", "items": [
            {"title": "Anthropic's interactive prompting tutorial", "url": "https://github.com/anthropics/prompt-eng-interactive-tutorial",
             "why": "Nine short chapters with exercises; the best place to start."},
            {"title": "Anthropic courses", "url": "https://github.com/anthropics/courses",
             "why": "Prompting, real-world prompts and tool use, step by step."},
            {"title": "Prompt Engineering Guide (DAIR.AI)", "url": "https://github.com/dair-ai/Prompt-Engineering-Guide",
             "why": "Every technique in one place, with examples."},
            {"title": "awesome-claude-prompts", "url": "https://github.com/langgptai/awesome-claude-prompts",
             "why": "Ready-made role prompts to copy and adapt."},
        ]},
        {"group": "Better design", "items": [
            {"title": "anthropics/skills", "url": "https://github.com/anthropics/skills",
             "why": "Official skills for decks, Word, Excel, brand styles and visual design."},
            {"title": "awesome-design-md", "url": "https://github.com/VoltAgent/awesome-design-md",
             "why": "Design systems of known brands as files; drop one in and say “match this look”."},
            {"title": "UI UX Pro Max skill", "url": "https://github.com/nextlevelbuilder/ui-ux-pro-max-skill",
             "why": "Styles, palettes and font pairs for pages and dashboards."},
        ]},
        {"group": "Better Claude Code", "items": [
            {"title": "awesome-claude-code", "url": "https://github.com/hesreallyhim/awesome-claude-code",
             "why": "Hand-picked commands, hooks, skills and workflows."},
            {"title": "Official plugin directory", "url": "https://github.com/anthropics/claude-plugins-official",
             "why": "Plugins Anthropic reviews; install from the + menu, then Plugins."},
            {"title": "Superpowers", "url": "https://github.com/obra/superpowers",
             "why": "Skills that make Claude plan, test and review before it builds."},
            {"title": "awesome-claude-skills", "url": "https://github.com/ComposioHQ/awesome-claude-skills",
             "why": "A long list of community skills by task."},
        ]},
    ]
    coach["learn"] = [
        {"title": "Prompt engineering overview (Anthropic)", "url": "https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/overview"},
        {"title": "Prompting Claude Opus 5.5", "url": "https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-5"},
        {"title": "CLAUDE.md and memory in Claude Code", "url": "https://code.claude.com/docs/en/memory"},
    ]
    # Technique of the day: one principle, rotating daily, with an example from your kind of work
    TECHNIQUES = [
        ("Wrap inputs in tags", "Put pasted data in <data>…</data> and the ask in <task>…</task>, so Claude never mixes them up."),
        ("Long inputs first, question last", "Paste the table or document first, then ask the question at the end."),
        ("Quotes before answers", "For a long report: “First list the lines that matter, then answer using only those.”"),
        ("Name the format and length", "“5 bullets, each under 15 words, no preamble.”"),
        ("Give a role", "“Act as an experienced analyst reviewing this before it goes to leadership.”"),
        ("Show one example", "“Here is one slide title I like: … Write the rest in that style.”"),
        ("Ask for reasons before a verdict", "“List the evidence for and against, then give your call.”"),
        ("Plan big tasks first", "“Propose a plan in 5 steps; wait for my OK before doing it.”"),
    ]
    tech = TECHNIQUES[int(now // 86400) % len(TECHNIQUES)]
    coach["technique"] = {"title": tech[0], "how": tech[1]}

    def ranked(dct, n):
        rows = [{"name": k, **v} for k, v in dct.items()]
        rows.sort(key=lambda x: -x["total"])
        return rows[:n]

    out = {
        "generatedAt": nowdt.strftime("%Y-%m-%d %H:%M"),
        "firstDay": datetime.fromtimestamp(first).strftime("%d %b %Y") if first else None,
        "files": nfiles,
        "periods": periods,
        "fact": fact,
        "days14": days14,
        "models30": ranked(models30, 6),
        "folders30": ranked(folders30, 6),
        "rhythm": {
            "activeDays": active_days,
            "spanDays": round(span_days),
            "busiestHour": max(range(24), key=lambda h: hour_cost[h]) if hist_cost else None,
        },
        "week": out_week,
        "five": out_5h,
        "insights": insights,
        "you": you,
        "coach": coach,
    }
    json.dump(out, sys.stdout)


if __name__ == "__main__":
    main()
