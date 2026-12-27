#!/usr/bin/env python3
"""
Keeps the profile README alive.

Runs inside GitHub Actions (.github/workflows/update-profile.yml) and:
  * collects public data about the profile owner from the GitHub API,
  * redraws  assets/projects/card-N.svg   (the repositories in FEATURED_REPOS),
  * rewrites the README part between the  <!-- PROJECTS:START/END -->  markers.
    Everything else in the README is left untouched, so it can be edited by hand.

Set SHOW_STATS = True to also redraw assets/dashboard.svg and the
<!-- ACTIVITY:START/END --> section (the README then needs both of them back).

Only the Python standard library is used, so no install step is needed.

Local test without network:  python scripts/update_profile.py --mock data.json
"""
import base64
import datetime as dt
import html
import json
import math
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request

# ---------------------------------------------------------------- settings ---
USER = os.environ.get("PROFILE_USER") or os.environ.get("GITHUB_REPOSITORY_OWNER") or "beyzanurozdemirr"
TOKEN = os.environ.get("GITHUB_TOKEN", "")

# Cards shown under "Featured Projects", in this order, with the text on each card.
# Leave it empty ({}) to show the MAX_PROJECTS most recently pushed repositories.
FEATURED_REPOS = {
    "otonom_atik_ayristirma": "Sorts waste photos into six classes with MobileNetV2 and a Gradio interface",
    "telco-customer-churn": "One telecom dataset, three ML problems: classification, regression and clustering",
    "music-app": "Aurary: music streaming app with a Django REST Framework API and a React interface",
    "portfolyositem": "My portfolio site, built with React and Framer Motion",
}
SHOW_STATS = False        # dashboard and "Recent Activity"
MAX_PROJECTS = 6          # only used when FEATURED_REPOS is empty
MAX_ACTIVITY = 6          # lines shown under "Recent Activity"
ACTIVITY_REPOS = 8        # how many recently pushed repos are checked for commits
MAX_LANGUAGES = 5         # rows in the dashboard language panel
# Repositories to keep off the profile (lower-case names). The profile repo
# itself is always hidden.
EXCLUDE_REPOS = {USER.lower()}
INCLUDE_FORKS = False

ROOT = pathlib.Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
ASSETS = ROOT / "assets"
CARDS = ASSETS / "projects"

# ------------------------------------------------------------------- theme ---
SANS = "'Segoe UI', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Ubuntu, Arial, sans-serif"
MONO = "'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, 'DejaVu Sans Mono', monospace"
INK = "#F1F4FF"          # primary text
INK_2 = "#A3AECB"        # secondary text
INK_3 = "#7F8BB0"        # tertiary text / axis
GRID = "#212B48"
BASE = "#3A4668"
ACCENT = "#4F8CFF"        # single data series colour (validated on the card surface)
LINK = "#7AA2FF"
SURFACE = "#0E1428"

LANG_COLORS = {
    "Python": "#3572A5", "Jupyter Notebook": "#DA5B0B", "JavaScript": "#F1E05A",
    "TypeScript": "#3178C6", "HTML": "#E34C26", "CSS": "#663399", "SCSS": "#C6538C",
    "C#": "#178600", "C++": "#F34B7D", "C": "#555555", "Java": "#B07219",
    "MATLAB": "#E16737", "TSQL": "#E38C00", "PLpgSQL": "#336790", "SQL": "#E38C00",
    "Shell": "#89E051", "PowerShell": "#012456", "R": "#198CE7", "Go": "#00ADD8",
    "Rust": "#DEA584", "Kotlin": "#A97BFF", "Dart": "#00B4AB", "PHP": "#4F5D95",
    "Vue": "#41B883", "Dockerfile": "#384D54", "Swift": "#F05138", "Batchfile": "#C1F12E",
    "Processing": "#0096D8", "Arduino": "#00979D", "Svelte": "#FF3E00", "Ruby": "#701516",
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

OCT_REPO = ("M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 0-1.5h1.75v-2h-8"
            "a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 0 0-1 1v6.708A2.486 2.486 0 0 1 "
            "4.5 9h8ZM5 12.25a.25.25 0 0 1 .25-.25h3.5a.25.25 0 0 1 .25.25v3.25a.25.25 0 0 1-.4.2l-1.45-1.087a.25.25 0 0 0-.3 0"
            "L5.4 15.7a.25.25 0 0 1-.4-.2Z")
OCT_STAR = ("M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.751.751 0 0 "
            "1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611"
            "L7.327.668A.75.75 0 0 1 8 .25Z")
OCT_FORK = ("M5 5.372v.878c0 .414.336.75.75.75h4.5a.75.75 0 0 0 .75-.75v-.878a2.25 2.25 0 1 1 1.5 0v.878a2.25 2.25 0 0 1-2.25 "
            "2.25h-1.5v2.128a2.251 2.251 0 1 1-1.5 0V8.5h-1.5A2.25 2.25 0 0 1 3.5 6.25v-.878a2.25 2.25 0 1 1 1.5 0ZM5 3.25a.75.75 0 "
            "1 0-1.5 0 .75.75 0 0 0 1.5 0Zm6.75.75a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5Zm-3 8.75a.75.75 0 1 0-1.5 0 .75.75 0 0 0 1.5 0Z")


# --------------------------------------------------------------- helpers ---
def esc(s):
    return html.escape(str(s), quote=True)


def fmt_date(d, year=True):
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}" if year else f"{MONTHS[d.month - 1]} {d.day}"


def parse_ts(s):
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def text_width(s, size):
    """Rough rendered width of a sans-serif string, good enough for truncation."""
    w = 0.0
    for ch in s:
        if ch in "il.,:;'|!`ıI":
            w += 0.28
        elif ch in "fjrt()[]{} -":
            w += 0.36
        elif ch in "mwMW@":
            w += 0.86
        elif ch.isupper() or ch.isdigit():
            w += 0.64
        elif ord(ch) > 0x2000:          # emoji & symbols
            w += 1.0
        else:
            w += 0.54
    return w * size


def truncate(s, size, max_w):
    if text_width(s, size) <= max_w:
        return s
    while s and text_width(s + "…", size) > max_w:
        s = s[:-1]
    return s.rstrip() + "…"


def wrap(s, size, max_w, max_lines):
    words = s.split()
    lines, cur, i = [], "", 0
    while i < len(words) and len(lines) < max_lines:
        trial = f"{cur} {words[i]}".strip()
        if not cur or text_width(trial, size) <= max_w:
            cur, i = trial, i + 1
        else:
            lines.append(cur)
            cur = ""
    if cur and len(lines) < max_lines:
        lines.append(cur)
    lines = [truncate(l, size, max_w) for l in lines]
    if i < len(words) and lines:              # text left over: end the last line with an ellipsis
        last = lines[-1].rstrip("…")
        while last and text_width(last + "…", size) > max_w:
            last = last[:-1]
        lines[-1] = last.rstrip(" ,.;:") + "…"
    return lines


# ------------------------------------------------------------------- API ---
def _request(url, data=None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": f"{USER}-profile-updater",
               "X-GitHub-Api-Version": "2022-11-28"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    if data is not None:
        data = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode()), r.headers


def rest(path, paginate=False):
    url = path if path.startswith("http") else f"https://api.github.com{path}"
    out = []
    while url:
        body, headers = _request(url)
        if not paginate:
            return body
        out.extend(body)
        m = re.search(r'<([^>]+)>;\s*rel="next"', headers.get("Link", "") or "")
        url = m.group(1) if m else None
    return out


def graphql(query, variables):
    body, _ = _request("https://api.github.com/graphql", {"query": query, "variables": variables})
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]


CAL_QUERY = """query($login:String!){ user(login:$login){ contributionsCollection{ contributionCalendar{
  totalContributions weeks{ contributionDays{ date contributionCount } } } } } }"""


def collect():
    data = {"repos": rest(f"/users/{USER}/repos?per_page=100&type=owner&sort=pushed", paginate=True)}
    data["languages"] = {}
    for r in data["repos"]:
        if SHOW_STATS and is_shown(r):
            try:
                data["languages"][r["name"]] = rest(r["languages_url"])
            except urllib.error.URLError as e:
                print(f"! languages for {r['name']} failed: {e}", file=sys.stderr)
    data["calendar"] = None
    try:
        cal = graphql(CAL_QUERY, {"login": USER})["user"]["contributionsCollection"]["contributionCalendar"] if SHOW_STATS else None
        data["calendar"] = cal
    except Exception as e:  # dashboard still renders, just without the calendar part
        print(f"! contribution calendar unavailable: {e}", file=sys.stderr)
        data["calendar"] = None
    recent = sorted((r for r in data["repos"] if is_shown(r)), key=lambda r: r.get("pushed_at") or "", reverse=True)
    # cards need a description: when a repo has none, its README's first paragraph is used
    data["readmes"] = {}
    for r in pick_projects(data["repos"]):
        if (r.get("description") or "").strip():
            continue
        try:
            body = rest(f"/repos/{full_name(r)}/readme")
            data["readmes"][r["name"]] = base64.b64decode(body.get("content", "")).decode("utf-8", "replace")
        except (urllib.error.URLError, ValueError) as e:
            print(f"  (no README for {r['name']}: {e})", file=sys.stderr)
    # recent activity is built from real commits, so every line says what changed
    data["commits"] = {}
    for r in recent[:ACTIVITY_REPOS] if SHOW_STATS else []:
        try:
            data["commits"][r["name"]] = rest(f"/repos/{full_name(r)}/commits?per_page=5&author={USER}")
        except urllib.error.URLError as e:          # e.g. 409 for an empty repository
            print(f"  (no commits for {r['name']}: {e})", file=sys.stderr)
    return data


TEMPLATE_READMES = ("bootstrapped with [create react app]", "bootstrapped with create react app",
                    "getting started with create react app", "this template should help get you started",
                    "this project was generated with [angular cli]", "this is a [next.js](")
BOILERPLATE = ("create react app", "this project was generated", "this template should help", "bootstrapped with",
               "getting started with", "welcome to your new", "this readme", "auto-generated", "lorem ipsum",
               "in the project directory", "you can run", "npm start", "npm run")


def full_name(repo):
    return repo.get("full_name") or f"{USER}/{repo['name']}"


def readme_excerpt(text):
    """First real paragraph of a README, as plain text (headings, badges, images,
    tables, lists and code are skipped)."""
    if any(t in text.lower() for t in TEMPLATE_READMES):   # untouched framework template: nothing to say
        return ""
    paras, cur, in_code = [], [], False
    for line in text.splitlines() + [""]:
        st = line.strip()
        if st.startswith(("```", "~~~")):
            in_code = not in_code
            st = ""
        if in_code:
            continue
        skip = (not st or st.startswith(("#", "![", "[![", "<", "|", ">", "---", "***", "===", "- ", "* ", "+ "))
                or re.match(r"^\d+[.)] ", st))
        if skip:
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        cur.append(st)
    for para in paras:
        clean = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", para)              # images
        clean = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", clean)         # links -> text
        clean = re.sub(r"<[^>]+>", "", clean)                            # inline html
        clean = re.sub(r"(\*\*|__|`)", "", clean)
        clean = re.sub(r"(?<!\w)[*_](\S[^*_]*\S|\S)[*_](?!\w)", r"\1", clean)  # *em* / _em_
        clean = re.sub(r"\s+", " ", clean).strip()
        if len(clean) >= 25 and not clean.endswith(":") and not any(b in clean.lower() for b in BOILERPLATE):
            return clean[:300]
    return ""


def is_shown(repo):
    if repo["name"].lower() in EXCLUDE_REPOS:
        return False
    if repo.get("fork") and not INCLUDE_FORKS:
        return False
    if repo.get("archived") or repo.get("private"):
        return False
    return True


def pick_projects(repos):
    """Repositories that get a card: the featured ones, or the latest ones."""
    shown = sorted((r for r in repos if is_shown(r)), key=lambda r: r.get("pushed_at") or "", reverse=True)
    if not FEATURED_REPOS:
        return shown[:MAX_PROJECTS]
    by_name = {r["name"].lower(): r for r in shown}
    for name in FEATURED_REPOS:
        if name.lower() not in by_name:
            print(f"! featured repository {name} not found, skipped", file=sys.stderr)
    return [by_name[n.lower()] for n in FEATURED_REPOS if n.lower() in by_name]


# ---------------------------------------------------------------- metrics ---
def calendar_metrics(cal):
    if not cal:
        return None
    days = [(dt.date.fromisoformat(d["date"]), d["contributionCount"])
            for w in cal["weeks"] for d in w["contributionDays"]]
    days.sort()
    counts = [c for _, c in days]
    # current streak: today may still be empty, so start from yesterday then
    i = len(counts) - 1
    if i >= 0 and counts[i] == 0:
        i -= 1
    cur = 0
    while i >= 0 and counts[i] > 0:
        cur += 1
        i -= 1
    longest = run = 0
    for c in counts:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    weeks = []
    for w in cal["weeks"]:
        ds = w["contributionDays"]
        if ds:
            weeks.append((dt.date.fromisoformat(ds[0]["date"]), sum(d["contributionCount"] for d in ds)))
    return {"total": cal["totalContributions"], "current": cur, "longest": longest, "weeks": weeks,
            "active_days": sum(1 for c in counts if c > 0)}


def language_shares(langs):
    """Every project counts once: its bytes are turned into fractions first,
    so one huge notebook can't drown out everything else."""
    totals = {}
    for repo_langs in langs.values():
        s = sum(repo_langs.values())
        if not s:
            continue
        for lang, b in repo_langs.items():
            totals[lang] = totals.get(lang, 0) + b / s
    grand = sum(totals.values())
    if not grand:
        return []
    ranked = sorted(((k, v / grand) for k, v in totals.items()), key=lambda kv: -kv[1])
    if len(ranked) <= MAX_LANGUAGES:
        return ranked
    head = ranked[:MAX_LANGUAGES - 1]
    return head + [("Other", sum(v for _, v in ranked[MAX_LANGUAGES - 1:]))]


def nice_max(v):
    if v <= 0:
        return 4
    exp = 10 ** math.floor(math.log10(v))
    for m in (1, 2, 4, 5, 10):
        if m * exp >= v and m * exp >= 2:
            return m * exp
    return 10 * exp


# --------------------------------------------------------------- drawing ---
def svg_open(w, h, label):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}">',
            '<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0B1022"/>'
            '<stop offset="1" stop-color="#141533"/></linearGradient>'
            '<linearGradient id="accent" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#22D3EE"/>'
            '<stop offset=".5" stop-color="#4F8CFF"/><stop offset="1" stop-color="#A78BFA"/></linearGradient>'
            f'<clipPath id="card"><rect width="{w}" height="{h}" rx="18"/></clipPath></defs>',
            f'<rect width="{w}" height="{h}" rx="18" fill="url(#bg)"/>']


def svg_close(w, h):
    return [f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="18" fill="none" stroke="#FFFFFF" stroke-opacity=".09"/>', "</svg>"]


def bar_path(x, y, w, yb, r=4):
    h = yb - y
    r = max(0.0, min(r, w / 2, h))
    return (f"M{x:.1f},{yb:.1f}V{y + r:.1f}Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f}H{x + w - r:.1f}"
            f"Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f}V{yb:.1f}Z")


def days(n):
    return " day" if n == 1 else " days"


def draw_dashboard(m, langs, n_projects, stars, today):
    W, H = 1000, 440
    p = svg_open(W, H, f"GitHub statistics for {USER}")
    p.append('<style>.live{animation:pulse 2s ease-in-out infinite}@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}</style>')
    # header
    p.append(f'<text x="36" y="54" font-family="{SANS}" font-size="22" font-weight="700" fill="{INK}">GitHub in numbers</text>')
    p.append(f'<text x="36" y="78" font-family="{SANS}" font-size="13.5" fill="{INK_2}">Redrawn automatically by GitHub Actions · last update {fmt_date(today)}</text>')
    p.append(f'<rect x="{W - 180}" y="34" width="144" height="28" rx="14" fill="#34D399" fill-opacity=".12" stroke="#34D399" stroke-opacity=".5"/>'
             f'<circle class="live" cx="{W - 160}" cy="48" r="4.5" fill="#34D399"/>'
             f'<text x="{W - 148}" y="53" font-family="{MONO}" font-size="12" fill="#A7F3D0">auto-updating</text>')
    # KPI tiles
    dash = "—"
    tiles = [
        ("CONTRIBUTIONS", f"{m['total']:,}" if m else dash, "", "in the last 12 months"),
        ("CURRENT STREAK", str(m["current"]) if m else dash, days(m["current"]) if m else "", "consecutive active days"),
        ("LONGEST STREAK", str(m["longest"]) if m else dash, days(m["longest"]) if m else "", "in the last 12 months"),
        ("PROJECTS", str(n_projects), "", "public repositories"),
        ("STARS", str(stars), "", "earned across projects"),
    ]
    tg = 14
    tx, tw, ty, th = 36, (W - 72 - 4 * tg) / 5, 102, 100
    for i, (label, value, unit, hint) in enumerate(tiles):
        x = tx + i * (tw + tg)
        p.append(f'<rect x="{x:.1f}" y="{ty}" width="{tw:.1f}" height="{th}" rx="14" fill="#FFFFFF" fill-opacity=".035" stroke="#FFFFFF" stroke-opacity=".07"/>')
        p.append(f'<rect x="{x:.1f}" y="{ty + 22}" width="3" height="56" rx="1.5" fill="url(#accent)"/>')
        p.append(f'<text x="{x + 20:.1f}" y="{ty + 28}" font-family="{SANS}" font-size="11.5" font-weight="600" letter-spacing="1" fill="{INK_2}">{label}</text>')
        p.append(f'<text x="{x + 20:.1f}" y="{ty + 66}" font-family="{SANS}" font-size="32" font-weight="700" fill="{INK}">{esc(value)}'
                 f'<tspan font-size="15" font-weight="500" fill="{INK_2}">{unit}</tspan></text>')
        p.append(f'<text x="{x + 20:.1f}" y="{ty + 86}" font-family="{SANS}" font-size="12.5" fill="{INK_3}">{hint}</text>')

    # weekly contributions panel
    px, py, pw, ph = 36, 226, 560, 186
    p.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="14" fill="#FFFFFF" fill-opacity=".03" stroke="#FFFFFF" stroke-opacity=".07"/>')
    p.append(f'<text x="{px + 20}" y="{py + 30}" font-family="{SANS}" font-size="15" font-weight="600" fill="{INK}">Weekly contributions'
             f'<tspan font-weight="400" fill="{INK_2}"> · last 12 months</tspan></text>')
    if m and m["weeks"]:
        weeks = m["weeks"]
        x0, x1, yt, yb = px + 50, px + pw - 18, py + 58, py + ph - 34
        top = nice_max(max(c for _, c in weeks))
        for t in (0, top / 2, top):
            y = yb - (yb - yt) * t / top
            p.append(f'<line x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}" stroke="{BASE if t == 0 else GRID}" stroke-width="1"/>')
            lab = f"{t:g}"
            p.append(f'<text x="{x0 - 10}" y="{y + 4:.1f}" text-anchor="end" font-family="{SANS}" font-size="11.5" fill="{INK_3}" style="font-variant-numeric:tabular-nums">{lab}</text>')
        slot = (x1 - x0) / len(weeks)
        bw = max(2.0, slot - 2)
        peak_i = max(range(len(weeks)), key=lambda k: weeks[k][1])
        last_label_x = -99
        for k, (start, c) in enumerate(weeks):
            x = x0 + k * slot + (slot - bw) / 2
            if c > 0:
                y = yb - (yb - yt) * c / top
                p.append(f'<path d="{bar_path(x, y, bw, yb, r=min(4, bw / 2))}" fill="{ACCENT}">'
                         f'<title>Week of {fmt_date(start)}: {c} contributions</title></path>')
            # month tick at the first week that starts in a new month
            prev = weeks[k - 1][0] if k else None
            if (prev is None or prev.month != start.month) and x - last_label_x > 32:
                p.append(f'<text x="{x:.1f}" y="{yb + 18}" font-family="{SANS}" font-size="11.5" fill="{INK_3}">{MONTHS[start.month - 1]}</text>')
                last_label_x = x
        pc = weeks[peak_i][1]
        if pc > 0:
            pxk = x0 + peak_i * slot + slot / 2
            pyk = yb - (yb - yt) * pc / top
            anchor = "end" if pxk > x1 - 60 else "middle"
            p.append(f'<text x="{pxk:.1f}" y="{pyk - 7:.1f}" text-anchor="{anchor}" font-family="{SANS}" font-size="11.5" font-weight="700" fill="{INK}">{pc}</text>')
    else:
        p.append(f'<text x="{px + pw / 2}" y="{py + ph / 2 + 8}" text-anchor="middle" font-family="{SANS}" font-size="14" fill="{INK_3}">Contribution data will appear after the next run.</text>')

    # languages panel
    lx, lw = px + pw + 16, W - 36 - (px + pw + 16)
    p.append(f'<rect x="{lx}" y="{py}" width="{lw}" height="{ph}" rx="14" fill="#FFFFFF" fill-opacity=".03" stroke="#FFFFFF" stroke-opacity=".07"/>')
    p.append(f'<text x="{lx + 20}" y="{py + 30}" font-family="{SANS}" font-size="15" font-weight="600" fill="{INK}">Languages'
             f'<tspan font-weight="400" fill="{INK_2}"> · share across projects</tspan></text>')
    if langs:
        ry, step = py + 64, 25
        tx0, tx1 = lx + 168, lx + lw - 68
        for k, (lang, share) in enumerate(langs):
            y = ry + k * step
            col = "#6B7280" if lang == "Other" else LANG_COLORS.get(lang, "#8B98B8")
            name = truncate(lang, 13.5, 118)  # leaves a gap before the bar track
            p.append(f'<circle cx="{lx + 26}" cy="{y - 4.5}" r="4.5" fill="{col}"/>')
            p.append(f'<text x="{lx + 38}" y="{y}" font-family="{SANS}" font-size="13.5" fill="{INK}">{esc(name)}</text>')
            p.append(f'<rect x="{tx0}" y="{y - 9}" width="{tx1 - tx0}" height="8" rx="4" fill="#FFFFFF" fill-opacity=".07"/>')
            fw = max(4, (tx1 - tx0) * share)
            p.append(f'<rect x="{tx0}" y="{y - 9}" width="{fw:.1f}" height="8" rx="4" fill="{ACCENT}"/>')
            p.append(f'<text x="{lx + lw - 20}" y="{y}" text-anchor="end" font-family="{SANS}" font-size="12.5" fill="{INK_2}" style="font-variant-numeric:tabular-nums">{share * 100:.1f}%</text>')
    else:
        p.append(f'<text x="{lx + lw / 2}" y="{py + ph / 2 + 8}" text-anchor="middle" font-family="{SANS}" font-size="14" fill="{INK_3}">No language data yet.</text>')
    p += svg_close(W, H)
    return "\n".join(p)


def summary(repo):
    return FEATURED_REPOS.get(repo["name"]) or (repo.get("description") or "").strip() or repo.get("_readme_summary", "")


def draw_card(repo):
    W, H = 400, 150
    name = repo["name"]
    desc = summary(repo)
    p = svg_open(W, H, f"{name}: {desc}")
    p.append(f'<rect clip-path="url(#card)" x="0" y="0" width="4" height="{H}" fill="url(#accent)"/>')
    p.append(f'<g transform="translate(22,21)"><path d="{OCT_REPO}" fill="{INK_2}"/></g>')
    p.append(f'<text x="46" y="35" font-family="{SANS}" font-size="17" font-weight="700" fill="{LINK}">{esc(truncate(name, 17, 330))}</text>')
    if desc:
        for k, line in enumerate(wrap(desc, 13.5, 352, 2)):
            p.append(f'<text x="24" y="{66 + k * 20}" font-family="{SANS}" font-size="13.5" fill="#C3CCE6">{esc(line)}</text>')
    else:
        p.append(f'<text x="24" y="66" font-family="{SANS}" font-size="13.5" fill="{INK_3}">Open the repository to explore →</text>')
    # footer
    y = 128
    x = 24
    lang = repo.get("language")
    if lang:
        p.append(f'<circle cx="{x + 6}" cy="{y - 4.5}" r="6" fill="{LANG_COLORS.get(lang, "#8B98B8")}"/>')
        p.append(f'<text x="{x + 18}" y="{y}" font-family="{SANS}" font-size="12.5" fill="{INK_2}">{esc(lang)}</text>')
        x += 18 + text_width(lang, 12.5) + 16
    if repo.get("stargazers_count"):
        p.append(f'<g transform="translate({x:.1f},{y - 12}) scale(.85)"><path d="{OCT_STAR}" fill="{INK_2}"/></g>')
        p.append(f'<text x="{x + 18:.1f}" y="{y}" font-family="{SANS}" font-size="12.5" fill="{INK_2}">{repo.get("stargazers_count", 0)}</text>')
        x += 18 + text_width(str(repo.get("stargazers_count", 0)), 12.5) + 14
    if repo.get("forks_count"):
        p.append(f'<g transform="translate({x:.1f},{y - 12}) scale(.85)"><path d="{OCT_FORK}" fill="{INK_2}"/></g>')
        p.append(f'<text x="{x + 18:.1f}" y="{y}" font-family="{SANS}" font-size="12.5" fill="{INK_2}">{repo["forks_count"]}</text>')
    pushed = parse_ts(repo["pushed_at"]).date()
    p.append(f'<text x="{W - 22}" y="{y}" text-anchor="end" font-family="{SANS}" font-size="12" fill="{INK_3}">updated {fmt_date(pushed)}</text>')
    p += svg_close(W, H)
    return "\n".join(p)


# ---------------------------------------------------------------- README ---
def replace_section(text, key, body):
    pat = re.compile(rf"(<!-- {key}:START -->)(.*?)(<!-- {key}:END -->)", re.S)
    if not pat.search(text):
        print(f"! marker {key} not found in README, skipped", file=sys.stderr)
        return text
    return pat.sub(lambda m: f"{m.group(1)}\n{body}\n{m.group(3)}", text)


def projects_markdown(repos):
    if not repos:
        return '<p align="center"><sub>Projects will show up here as soon as they are pushed to GitHub.</sub></p>'
    out = ['<p align="center">']
    for i, r in enumerate(repos, 1):
        alt = esc(f"{r['name']} - {summary(r) or 'project'}")
        out.append(f'  <a href="{esc(r["html_url"])}"><img src="assets/projects/card-{i}.svg" width="49%" alt="{alt}"></a>')
    out.append("</p>")
    return "\n".join(out)


def repo_link(full):
    owner, _, name = full.partition("/")
    label = name if owner.lower() == USER.lower() else full
    return f"[{md(label)}](https://github.com/{full})"


def md(s):
    return re.sub(r"([\\`*_\[\]<>|])", r"\\\1", str(s))


COMMIT_ICONS = [
    (("initial commit", "first commit", "ilk"), "🌱"),
    (("fix", "bug", "düzelt", "hata"), "🐛"),
    (("readme", "doc", "açıklama"), "📝"),
    (("add", "create", "new", "ekle", "yeni"), "✨"),
    (("model", "train", "accuracy", "eğit"), "🧠"),
    (("data", "dataset", "veri", "csv"), "📊"),
    (("update", "improve", "refactor", "güncelle", "düzenle"), "🔧"),
    (("upload", "yükle"), "📦"),
]


def commit_icon(msg):
    low = msg.lower()
    for words, icon in COMMIT_ICONS:
        if any(w in low for w in words):
            return icon
    return "🚀"


GENERIC = re.compile(r"^(commit|commits|son|last commit|final|done|update|updates|changes|wip|test|asd+|\.+|"
                     r"add files via upload|initial commit|first commit|(update|create)\s+readme|"
                     r"created using colaboratory|colab(oratory)? (kullanılarak|aracılığıyla) oluşturuldu|"
                     r"(update|create|add|delete|rename)\s+\S+\.\w{1,6})$", re.I)


def is_descriptive(msg):
    return len(msg) >= 8 and not GENERIC.match(msg.strip())


def day_range(newest, oldest, today):
    a, b = oldest.date(), newest.date()
    yr = b.year != today.year
    if a == b:
        return fmt_date(b, year=yr)
    if (a.year, a.month) == (b.year, b.month):
        return f"{MONTHS[a.month - 1]} {a.day} – {b.day}" + (f", {b.year}" if yr else "")
    return f"{fmt_date(a, year=False)} – {fmt_date(b, year=yr)}"


def activity_markdown(commits_by_repo, repos, today):
    """One feed for all projects: descriptive commit messages get their own line,
    routine pushes ("update", "commit", Colab saves...) are summed per project."""
    url = {r["name"]: r["html_url"] for r in repos}
    created = {r["name"]: parse_ts(r["created_at"]) for r in repos
               if r.get("created_at") and (today - parse_ts(r["created_at"]).date()).days <= 120}
    items = []
    for name, commits in commits_by_repo.items():
        if name not in url:
            continue
        cs = []
        for c in commits or []:
            info = c.get("commit") or {}
            msg = ((info.get("message") or "").strip().splitlines() or [""])[0].strip()
            when = (info.get("author") or {}).get("date") or (info.get("committer") or {}).get("date")
            if when and not msg.lower().startswith("merge "):
                cs.append((parse_ts(when), msg, c.get("html_url") or url[name]))
        cs.sort(reverse=True)
        good = [c for c in cs if is_descriptive(c[1])][:2]
        for ts, msg, link in good:
            items.append((ts, "msg", name, msg, link))
        routine = [c for c in cs if c not in good]
        if routine:
            items.append((routine[0][0], "push", name, len(routine), routine[-1][0]))
    pushed = {it[2] for it in items if it[1] == "push"}
    for name, ts in created.items():
        if name not in pushed:
            items.append((ts, "new", name, 0, ts))
    items.sort(key=lambda it: it[0], reverse=True)

    lines = []
    for ts, kind, name, a, b in items:
        repo = f"**[{md(name)}]({url[name]})**"
        if kind == "msg":
            short = a if len(a) <= 72 else a[:71].rstrip() + "…"
            lines.append(f"- {commit_icon(a)} {repo} — [{md(short)}]({b}) <sub>· {fmt_date(ts.date(), year=ts.year != today.year)}</sub>")
        else:
            when = day_range(ts, b, today)
            commits = f"{a} commit{'s' if a != 1 else ''}"
            if name in created and (kind == "new" or created[name] >= b.replace(hour=0, minute=0, second=0) - dt.timedelta(days=1)):
                extra = f" with {commits}" if kind == "push" else ""
                lines.append(f"- 🎉 Started a new project: {repo}{extra} <sub>· {when}</sub>")
            else:
                lines.append(f"- 🚀 Pushed {commits} to {repo} <sub>· {when}</sub>")
        if len(lines) >= MAX_ACTIVITY:
            break
    if not lines:
        return "<sub>Nothing pushed recently. New commits will show up here automatically. 🚀</sub>"
    return "\n".join(lines)


# ------------------------------------------------------------------ main ---
def write_if_changed(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.write_text(content, encoding="utf-8")
    print(f"  updated {path.relative_to(ROOT)}")
    return True


def main(argv):
    if "--mock" in argv:
        data = json.loads(pathlib.Path(argv[argv.index("--mock") + 1]).read_text(encoding="utf-8"))
    else:
        try:
            data = collect()
        except urllib.error.URLError as e:
            sys.exit(f"GitHub API request failed: {e}")
    today = dt.datetime.now(dt.timezone.utc).date()

    shown = [r for r in data["repos"] if is_shown(r)]
    shown.sort(key=lambda r: r.get("pushed_at") or "", reverse=True)
    latest = pick_projects(data["repos"])
    for r in latest:
        if not (r.get("description") or "").strip() and r["name"] in (data.get("readmes") or {}):
            r["_readme_summary"] = readme_excerpt(data["readmes"][r["name"]])
    stars = sum(r.get("stargazers_count", 0) for r in shown)
    langs = language_shares({k: v for k, v in data["languages"].items() if any(r["name"] == k for r in shown)})
    m = calendar_metrics(data.get("calendar"))

    print(f"{USER}: {len(shown)} projects, {len(latest)} cards")
    if SHOW_STATS:
        write_if_changed(ASSETS / "dashboard.svg", draw_dashboard(m, langs, len(shown), stars, today))
    for i, r in enumerate(latest, 1):
        write_if_changed(CARDS / f"card-{i}.svg", draw_card(r))
    for old in CARDS.glob("card-*.svg"):
        if int(re.sub(r"\D", "", old.stem)) > len(latest):
            old.unlink()
            print(f"  removed {old.relative_to(ROOT)}")

    text = README.read_text(encoding="utf-8")
    new = replace_section(text, "PROJECTS", projects_markdown(latest))
    if SHOW_STATS:
        new = replace_section(new, "ACTIVITY", activity_markdown(data.get("commits") or {}, shown, today))
    write_if_changed(README, new)


if __name__ == "__main__":
    main(sys.argv[1:])
