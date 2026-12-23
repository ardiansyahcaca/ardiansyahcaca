#!/usr/bin/env python3
"""
Generate the custom SVG assets for Caca Ardiansyah's GitHub profile README.

Assets written to OUT_DIR (default: assets/):
  hero.svg
  about.svg
  skills.svg
  project-artgram.svg
  project-peminjaman.svg
  project-royal-champions.svg
  stats.svg
  activity.svg
  footer.svg

Data comes from the public GitHub REST API, the public contribution calendar
and the bundled icon paths in scripts/stack_icons.json (Simple Icons, CC0).
Live fetch failures fall back to scripts/profile_stats.json, the last good
snapshot, which is refreshed on every successful run.

Env vars:
  GITHUB_LOGIN  - username (default: ardiansyahcaca)
  GITHUB_TOKEN  - optional token for higher API rate limits
  OUT_DIR       - output directory (default: assets)
"""

import html
import json
import os
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape as _xml_escape

LOGIN = os.environ.get("GITHUB_LOGIN", "ardiansyahcaca")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUT_DIR = Path(os.environ.get("OUT_DIR", "assets"))

HERE = Path(__file__).resolve().parent
ICONS_PATH = HERE / "stack_icons.json"
SNAPSHOT_PATH = HERE / "profile_stats.json"

# ---------------------------------------------------------------------------
# Palette (matched to ardiansyahcaca.vercel.app) and fonts
# ---------------------------------------------------------------------------
BG = "#0a0a0a"
PANEL = "#111110"
PANEL_2 = "#141412"
CARD = "#0f0f0e"
BORDER = "#272724"
GRID = "#1b1b18"

TEXT = "#f1eee4"
TEXT_SOFT = "#d6d3c9"
MUTED = "#b6b6af"
MUTED_2 = "#8a8a83"
MUTED_3 = "#6d6d67"
DIM = "#3b3a35"

SERIF = "Georgia, 'Times New Roman', serif"
SANS = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, 'Courier New', monospace"

LEVEL_COLORS = ["#171715", "#33332f", "#6d6d67", "#b6b6af", "#f1eee4"]
LANG_COLORS = ["#f1eee4", "#d6d3c9", "#b6b6af", "#8a8a83", "#6d6d67", "#55554f", "#3b3a35"]


def esc(value):
    return _xml_escape(str(value), {'"': "&quot;", "'": "&apos;"})


def text_el(x, y, content, *, size=12, fill=TEXT, font=SANS, weight=None,
            spacing=None, anchor=None, opacity=None, cls=None, style=None):
    attrs = [
        f'x="{x}"', f'y="{y}"', f'font-family="{font}"', f'font-size="{size}"',
        f'fill="{fill}"',
    ]
    if weight is not None:
        attrs.append(f'font-weight="{weight}"')
    if spacing is not None:
        attrs.append(f'letter-spacing="{spacing}"')
    if anchor is not None:
        attrs.append(f'text-anchor="{anchor}"')
    if opacity is not None:
        attrs.append(f'opacity="{opacity}"')
    if cls is not None:
        attrs.append(f'class="{cls}"')
    if style is not None:
        attrs.append(f'style="{style}"')
    return f'<text {" ".join(attrs)}>{esc(content)}</text>'


BASE_CSS = """
      .fade { opacity: 0; animation: fadeUp .65s cubic-bezier(.22, 1, .36, 1) both; }
      @keyframes fadeUp {
        from { opacity: 0; transform: translateY(7px); }
        to { opacity: 1; transform: translateY(0); }
      }
      @keyframes fadeIn { from { opacity: 0; } to { opacity: 1; } }
      @keyframes blink { 0%, 49% { opacity: 1; } 50%, 100% { opacity: 0; } }
      .blink { animation: blink 1.1s steps(1) infinite; }
      @media (prefers-reduced-motion: reduce) {
        .fade, .pulse, .blink, .cell, .bar {
          animation: none !important;
          opacity: 1 !important;
          transform: none !important;
        }
      }
"""


def svg_document(width, height, title, desc, css, body, defs=""):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="svgTitle svgDesc">
  <title id="svgTitle">{esc(title)}</title>
  <desc id="svgDesc">{esc(desc)}</desc>
  <defs>
    <style>{css}
      {BASE_CSS}
    </style>{defs}
  </defs>
{body}
</svg>
"""


# ---------------------------------------------------------------------------
# GitHub data
# ---------------------------------------------------------------------------
def api_headers():
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ardiansyahcaca-profile-generator",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    return headers


def fetch_core(session, cached_repo_langs=None):
    cached_repo_langs = dict(cached_repo_langs or {})
    headers = api_headers()
    user_resp = session.get(f"https://api.github.com/users/{LOGIN}", headers=headers, timeout=20)
    user_resp.raise_for_status()
    user = user_resp.json()

    repos = []
    url = f"https://api.github.com/users/{LOGIN}/repos?per_page=100&type=owner"
    seen = set()
    while url:
        if url in seen:
            raise RuntimeError("GitHub repository pagination repeated a URL")
        seen.add(url)
        resp = session.get(url, headers=headers, timeout=20)
        resp.raise_for_status()
        batch = resp.json()
        if not isinstance(batch, list):
            raise RuntimeError("unexpected repositories response")
        repos.extend(batch)
        url = resp.links.get("next", {}).get("url")

    owned = [r for r in repos if not r.get("fork")]
    stars = sum(int(r.get("stargazers_count") or 0) for r in owned)

    repo_langs = {}
    live_fetched = 0
    for repo in owned:
        name = repo.get("name") or ""
        lang_url = repo.get("languages_url")
        if not lang_url:
            continue
        try:
            lr = session.get(lang_url, headers=headers, timeout=15)
            lr.raise_for_status()
            repo_langs[name] = {str(k): int(v) for k, v in lr.json().items() if int(v) > 0}
            live_fetched += 1
        except Exception as exc:  # keep going; reuse the cached breakdown for this repo
            print(f"warning: languages failed for {name}: {exc}", file=sys.stderr)
            if name in cached_repo_langs:
                repo_langs[name] = dict(cached_repo_langs[name])

    lang_bytes = defaultdict(int)
    for repo in owned:
        for name, amount in repo_langs.get(repo.get("name") or "", {}).items():
            lang_bytes[name] += int(amount)

    if not lang_bytes:
        counts = defaultdict(int)
        for repo in owned:
            if repo.get("language"):
                counts[repo["language"]] += 1
        lang_bytes.update(counts)

    languages = sorted(
        ([name, int(amount)] for name, amount in lang_bytes.items() if amount > 0),
        key=lambda item: item[1],
        reverse=True,
    )
    return {
        "repos": int(user.get("public_repos") or len(repos)),
        "stars": stars,
        "followers": int(user.get("followers") or 0),
        "languages": languages,
        "_repo_languages": repo_langs,
        "_live_language_repos": live_fetched,
    }


def fetch_contributions(session):
    url = f"https://github.com/users/{LOGIN}/contributions"
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; profile-card-generator)",
        "Accept": "text/html,application/xhtml+xml",
    }
    resp = session.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    page = resp.text

    tooltips = {}
    for m in re.finditer(r"<tool-tip\b([^>]*)>(.*?)</tool-tip>", page, re.S):
        id_match = re.search(r'for="([^"]+)"', m.group(1))
        if id_match:
            clean = re.sub(r"<[^>]+>", "", m.group(2))
            tooltips[id_match.group(1)] = html.unescape(clean).strip()

    day_map = {}
    for m in re.finditer(r"<td\b([^>]*)>", page):
        attrs = m.group(1)
        date_match = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', attrs)
        id_match = re.search(r'id="([^"]+)"', attrs)
        level_match = re.search(r'data-level="(\d+)"', attrs)
        if not (date_match and id_match):
            continue
        tip = tooltips.get(id_match.group(1), "")
        count_match = re.match(r"(\d[\d,]*)\s+contributions?\b", tip)
        count = int(count_match.group(1).replace(",", "")) if count_match else 0
        day_map[date_match.group(1)] = {
            "d": date_match.group(1),
            "c": count,
            "l": int(level_match.group(1)) if level_match else 0,
        }

    if not day_map:
        raise RuntimeError("no contribution cells parsed from GitHub")
    ordered = [day_map[key] for key in sorted(day_map)]
    return {"total": sum(day["c"] for day in ordered), "days": ordered}


def load_snapshot():
    try:
        return json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def gather_data():
    prev = load_snapshot()
    data = {}
    repo_langs = dict(prev.get("repo_languages") or {})
    try:
        import requests
        session = requests.Session()
    except Exception as exc:
        print(f"warning: requests unavailable ({exc}); using snapshot", file=sys.stderr)
        session = None

    if session is not None:
        try:
            core = fetch_core(session, repo_langs)
            fetched_langs = core.pop("_repo_languages", None)
            live_count = core.pop("_live_language_repos", 0)
            if fetched_langs:
                repo_langs.update(fetched_langs)
            if not core["languages"] and prev.get("core", {}).get("languages"):
                core["languages"] = prev["core"]["languages"]
                print("using cached languages from snapshot", file=sys.stderr)
            data["core"] = core
            print(f"fetched live core ({live_count} language breakdowns refreshed)")
        except Exception as exc:
            print(f"warning: core fetch failed: {exc}", file=sys.stderr)
            if "core" in prev:
                data["core"] = prev["core"]
                print("using cached core from snapshot", file=sys.stderr)

        try:
            data["contributions"] = fetch_contributions(session)
            print("fetched live contributions")
        except Exception as exc:
            print(f"warning: contributions fetch failed: {exc}", file=sys.stderr)
            if "contributions" in prev:
                data["contributions"] = prev["contributions"]
                print("using cached contributions from snapshot", file=sys.stderr)
    else:
        for key in ("core", "contributions"):
            if key in prev:
                data[key] = prev[key]

    data.setdefault("core", {"repos": 0, "stars": 0, "followers": 0, "languages": []})
    data.setdefault("contributions", {"total": 0, "days": []})

    snapshot = {
        "login": LOGIN,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "core": data["core"],
        "contributions": data["contributions"],
        "repo_languages": repo_langs,
    }
    # Keep the timestamp stable when nothing actually changed, so scheduled
    # runs do not produce empty-content commits.
    tracked = ("login", "core", "contributions", "repo_languages")
    if all(prev.get(k) == snapshot[k] for k in tracked) and prev.get("updated_at"):
        snapshot["updated_at"] = prev["updated_at"]
    try:
        SNAPSHOT_PATH.write_text(
            json.dumps(snapshot, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    except OSError as exc:
        print(f"warning: could not write snapshot: {exc}", file=sys.stderr)
    return data


def compute_streaks(days):
    """days: list of (date, count). Returns current/longest/active numbers."""
    if not days:
        return {"current": 0, "longest": 0, "active": 0}
    counts = {d: c for d, c in days}
    longest = current = 0
    previous = None
    for d, c in days:
        if c > 0:
            current = current + 1 if previous is not None and d - previous == timedelta(days=1) else 1
            longest = max(longest, current)
        else:
            current = 0
        previous = d

    end = days[-1][0]
    if counts.get(end, 0) == 0:
        end -= timedelta(days=1)
    streak = 0
    cursor = end
    while counts.get(cursor, 0) > 0:
        streak += 1
        cursor -= timedelta(days=1)

    active = sum(1 for _, c in days if c > 0)
    return {"current": streak, "longest": longest, "active": active}


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------
def build_hero():
    w, h = 840, 300
    css = """
      .pulse { transform-box: fill-box; transform-origin: center; animation: pulse 2.4s ease-out infinite; }
      @keyframes pulse {
        0% { transform: scale(1); opacity: .55; }
        70%, 100% { transform: scale(2.7); opacity: 0; }
      }
    """
    defs = f"""
    <linearGradient id="heroWarm" x1="1" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#f1eee4" stop-opacity=".10"/>
      <stop offset=".55" stop-color="#f1eee4" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="heroRadial" cx="84%" cy="16%" r="68%">
      <stop offset="0" stop-color="#f1eee4" stop-opacity=".12"/>
      <stop offset="1" stop-color="#f1eee4" stop-opacity="0"/>
    </radialGradient>
    <pattern id="heroGrid" width="42" height="42" patternUnits="userSpaceOnUse">
      <path d="M42 0H0V42" fill="none" stroke="{GRID}" stroke-width="1"/>
    </pattern>
    <clipPath id="heroClip"><rect width="{w}" height="{h}" rx="18"/></clipPath>"""
    body = []

    body.append(f'''  <g clip-path="url(#heroClip)">
    <rect width="{w}" height="{h}" fill="{BG}"/>
    <rect width="{w}" height="{h}" fill="url(#heroGrid)" opacity=".55"/>
    <rect width="{w}" height="{h}" fill="url(#heroWarm)"/>
    <rect width="{w}" height="{h}" fill="url(#heroRadial)"/>
  </g>
  <rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="17.5" fill="none" stroke="{BORDER}"/>''')

    # status line
    body.append(f'''  <g class="fade" style="animation-delay:.04s">
    <circle cx="49" cy="43" r="3" fill="{TEXT}"/>
    <circle cx="49" cy="43" r="3" fill="none" stroke="{TEXT}" stroke-width="1" class="pulse"/>
    {text_el(60, 46.5, "OPEN TO COLLABORATION", size=9.2, fill=MUTED, font=MONO, spacing=2)}
  </g>''')

    body.append("  " + text_el(44, 84, "WEB & GAME DEVELOPER", size=10.5, fill=MUTED_2,
                                font=MONO, spacing=3, cls="fade",
                                style="animation-delay:.10s"))
    body.append(f'''  <text class="fade" style="animation-delay:.18s" x="42" y="155" font-family="{SERIF}" font-size="64" fill="{TEXT}" letter-spacing="-1.5">Caca <tspan font-style="italic" fill="{TEXT_SOFT}">Ardiansyah</tspan></text>''')
    body.append("  " + text_el(45, 190, "Siswa Rekayasa Perangkat Lunak di SMKN 1 Banjar, Jawa Barat.",
                                size=13, fill="#c7c4bb", cls="fade", style="animation-delay:.26s"))
    body.append("  " + text_el(45, 211, "Memadukan pemrograman, desain digital, dan fotografi",
                                size=11.5, fill=MUTED_2, cls="fade", style="animation-delay:.32s"))
    body.append("  " + text_el(45, 228, "menjadi karya digital yang fungsional dan bermakna.",
                                size=11.5, fill=MUTED_2, cls="fade", style="animation-delay:.35s"))

    # focus pills
    pills = ["WEB DEVELOPMENT", "GAME DEVELOPMENT", "UI/UX DESIGN", "PHOTOGRAPHY"]
    px = 44
    pill_svg = []
    for i, label in enumerate(pills):
        cw = round(len(label) * 5.85 + 24, 1)
        pill_svg.append(
            f'<rect x="{px}" y="246" width="{cw}" height="26" rx="13" fill="#101010" stroke="{BORDER}"/>'
            + text_el(round(px + cw / 2, 1), 262.6, label, size=8.2, fill=MUTED, weight=600,
                      spacing=1.1, anchor="middle")
        )
        px += cw + 7
    body.append(f'  <g class="fade" style="animation-delay:.40s">\n    ' + "\n    ".join(pill_svg) + "\n  </g>")

    # terminal panel
    tx, ty, tw, th = 588, 44, 212, 214
    term = []
    term.append(f'<rect x="{tx}" y="{ty}" width="{tw}" height="{th}" rx="12" fill="{CARD}" stroke="{BORDER}"/>')
    term.append(f'<path d="M{tx},{ty + 12} a12,12 0 0 1 12,-12 h{tw - 24} a12,12 0 0 1 12,12 v14 h-{tw} z" fill="{PANEL_2}"/>')
    term.append(f'<line x1="{tx}" y1="{ty + 26}" x2="{tx + tw}" y2="{ty + 26}" stroke="{BORDER}"/>')
    for i, color in enumerate((DIM, MUTED_3, MUTED)):
        term.append(f'<circle cx="{tx + 14 + i * 12}" cy="{ty + 13}" r="2.8" fill="{color}"/>')
    term.append(text_el(tx + tw / 2, ty + 16.5, "caca@portfolio: ~", size=7.6,
                        fill=MUTED_3, font=MONO, anchor="middle"))
    lines = [
        ("$ whoami", MUTED_3, False),
        ("caca ardiansyah", TEXT, True),
        ("$ cat focus.txt", MUTED_3, False),
        ("web . game . design", MUTED, False),
        ("$ ls stack/", MUTED_3, False),
        ("react laravel flutter", MUTED, False),
        ("c# mysql figma", MUTED, False),
    ]
    lx = tx + 14
    for i, (line, color, strong) in enumerate(lines):
        ly = ty + 50 + i * 16 + (16 if i >= 2 else 0) + (16 if i >= 4 else 0)
        term.append(text_el(lx, ly, line, size=9.2, fill=color, font=MONO,
                            weight=700 if strong else None))
    cursor_y = ty + 190
    term.append(text_el(lx, cursor_y + 5, "$", size=9.2, fill=TEXT, font=MONO, weight=700))
    term.append(f'<rect x="{lx + 12}" y="{cursor_y - 5.5}" width="5.6" height="11.5" fill="{TEXT}" class="blink"/>')
    body.append('  <g class="fade" style="animation-delay:.32s">\n    ' + "\n    ".join(term) + "\n  </g>")

    return svg_document(
        w, h,
        "Caca Ardiansyah - Web & Game Developer",
        "Editorial hero banner for Caca Ardiansyah, a web and game developer and software engineering student at SMKN 1 Banjar.",
        css, "\n".join(body), defs,
    )


def build_about():
    w, h = 840, 150
    items = [
        ("01 / SEKARANG", "Siswa kelas 12 RPL", "SMKN 1 Banjar, Jawa Barat"),
        ("02 / FOKUS", "Web, Aplikasi & Game", "Full stack web dan game 2D"),
        ("03 / DI LUAR LAYAR", "Desain & Fotografi", "Eksplorasi visual dan cerita"),
    ]
    xs = [38, 302, 566]
    body = [f'  <rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="16.5" fill="{BG}" stroke="{BORDER}"/>']
    body.append(f'  <line x1="282" y1="32" x2="282" y2="118" stroke="{BORDER}"/>')
    body.append(f'  <line x1="546" y1="32" x2="546" y2="118" stroke="{BORDER}"/>')
    for i, (x, (eyebrow, main, sub)) in enumerate(zip(xs, items)):
        delay = 0.08 + i * 0.09
        body.append(f'  <g class="fade" style="animation-delay:{delay:.2f}s">')
        body.append("    " + text_el(x, 43, eyebrow, size=8.8, fill=MUTED_2, font=MONO, spacing=2.2))
        body.append("    " + text_el(x - 1, 81, main, size=19.5, fill=TEXT, font=SERIF))
        body.append("    " + text_el(x, 104, sub, size=10.5, fill=MUTED_2))
        body.append("  </g>")
    return svg_document(
        w, h, "Tentang Caca Ardiansyah",
        "Sekilas tentang Caca: siswa kelas 12 RPL di SMKN 1 Banjar, fokus pada web, aplikasi, dan game, serta menekuni desain dan fotografi.",
        "", "\n".join(body),
    )


SKILL_GROUPS = [
    ("01", "FRONTEND", [
        ("html5", "HTML5"), ("css3", "CSS3"), ("javascript", "JavaScript"),
        ("typescript", "TypeScript"), ("react", "React"), ("tailwindcss", "Tailwind CSS"),
    ]),
    ("02", "BACKEND & DATABASE", [("php", "PHP"), ("laravel", "Laravel"), ("mysql", "MySQL")]),
    ("03", "MOBILE & GAME", [("dart", "Dart"), ("flutter", "Flutter"), ("csharp", "C#")]),
    ("04", "TOOLS & DESIGN", [
        ("git", "Git"), ("github", "GitHub"), ("visualstudiocode", "VS Code"), ("figma", "Figma"),
    ]),
]


def build_skills():
    w, h = 840, 348
    icons = json.loads(ICONS_PATH.read_text(encoding="utf-8-sig"))
    body = [f'  <rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="17.5" fill="{BG}" stroke="{BORDER}"/>']
    body.append(f'''  <g class="fade" style="animation-delay:.04s">
    {text_el(38, 46, "TECH STACK & TOOLS", size=8.8, fill=MUTED_2, font=MONO, spacing=2.4)}
    {text_el(36, 80, "Tools I build with", size=26, fill=TEXT, font=SERIF)}
    {text_el(802, 47, "16 TOOLS / 04 GROUPS", size=8.4, fill=MUTED_3, font=MONO, spacing=1.8, anchor="end")}
    <line x1="36" y1="98" x2="804" y2="98" stroke="{BORDER}"/>
  </g>''')

    row_top = 114
    for gi, (index, name, items) in enumerate(SKILL_GROUPS):
        delay = 0.12 + gi * 0.08
        rows = [
            f'<g class="fade" style="animation-delay:{delay:.2f}s">',
            "  " + text_el(38, row_top + 21, index, size=8.4, fill=MUTED_3, font=MONO, spacing=1.6),
            "  " + text_el(64, row_top + 21, name, size=9.2, fill="#c7c4bb", weight=700, spacing=1.7),
        ]
        cx = 214.0
        for slug, label in items:
            cw = round(45 + len(label) * 5.85, 1)
            rows.append(f'  <rect x="{cx:.1f}" y="{row_top}" width="{cw}" height="34" rx="8" fill="{PANEL}" stroke="{BORDER}"/>')
            paths = icons.get(slug, [])
            if paths:
                d_attr = " ".join(f'<path d="{d}"/>' for d in paths)
                rows.append(
                    f'  <g transform="translate({cx + 10:.1f},{row_top + 8.5}) scale(0.7083)" fill="{TEXT}">{d_attr}</g>'
                )
            rows.append("  " + text_el(round(cx + 34, 1), row_top + 21.6, label, size=10.2, fill=TEXT_SOFT, weight=500))
            cx += cw + 7
        rows.append("</g>")
        body.append("\n".join(rows))
        row_top += 56

    return svg_document(
        w, h, "Tech Stack & Tools",
        "Tech stack dan tools: HTML5, CSS3, JavaScript, TypeScript, React, Tailwind CSS, PHP, Laravel, MySQL, Dart, Flutter, C#, Git, GitHub, VS Code, dan Figma.",
        "", "\n".join(body),
    )


PROJECTS = [
    {
        "file": "project-artgram.svg", "index": "01", "category": "WEB APP", "title": "Artgram",
        "tags": ["React", "Laravel"],
        "lines": ["Media sosial terinspirasi Instagram", "dengan posting dan komentar", "antar pengguna."],
    },
    {
        "file": "project-peminjaman.svg", "index": "02", "category": "WEB APP", "title": "Sistem Peminjaman",
        "tags": ["PHP", "MySQL"],
        "lines": ["Sistem informasi manajemen peralatan", "sekolah: data siswa, kategori, transaksi,", "dan riwayat peminjaman."],
    },
    {
        "file": "project-royal-champions.svg", "index": "03", "category": "GAME 2D", "title": "Royal Champions",
        "tags": ["C#", "Game Dev"],
        "lines": ["Game 2D RPG pixel-art bergaya retro:", "jelajahi lima wilayah, lawan skeleton,", "hancurkan Dark Tower."],
    },
]


def build_project(project):
    w, h = 272, 196
    body = [f'  <rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="15.5" fill="{CARD}" stroke="{BORDER}"/>']
    body.append("  " + text_el(254, 80, project["index"], size=72, fill="#151513", font=SERIF, anchor="end"))
    body.append('  <g class="fade" style="animation-delay:.06s">')
    body.append("    " + text_el(18, 32, f'{project["index"]} / {project["category"]}', size=8.4,
                                fill=MUTED_2, font=MONO, spacing=1.8))
    body.append("    " + text_el(17, 70, project["title"], size=22, fill=TEXT, font=SERIF))
    for i, line in enumerate(project["lines"]):
        body.append("    " + text_el(18, 98 + i * 15.4, line, size=10.3, fill="#9b978e"))
    tx = 18.0
    for tag in project["tags"]:
        cw = round(len(tag) * 5.2 + 16, 1)
        body.append(f'    <rect x="{tx:.1f}" y="158" width="{cw}" height="21" rx="10.5" fill="{PANEL_2}" stroke="{BORDER}"/>')
        body.append("    " + text_el(round(tx + cw / 2, 1), 172, tag, size=8.4, fill="#c7c4bb",
                                    font=MONO, anchor="middle"))
        tx += cw + 6
    body.append("    " + text_el(242, 172.5, "Lihat proyek", size=8.4, fill=TEXT, font=MONO, anchor="end"))
    body.append(f'    <path d="M247.5 169.5h6.5m-3-3 3 3-3 3" fill="none" stroke="{TEXT}" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>')
    body.append("  </g>")
    return svg_document(
        w, h, project["title"],
        f'{project["title"]} - {project["category"]} - {" ".join(project["lines"])}',
        "", "\n".join(body),
    )


def prepare_languages(raw_languages, limit=6):
    items = [(str(name), int(amount)) for name, amount in raw_languages if int(amount) > 0]
    items.sort(key=lambda item: item[1], reverse=True)
    if len(items) > limit:
        other = sum(amount for _, amount in items[limit:])
        items = items[:limit] + [("Other", other)]
    total = sum(amount for _, amount in items)
    if total <= 0:
        return []
    return [(name, amount, amount / total * 100) for name, amount in items]


def build_stats(core, contribution_total):
    w = 840
    css = """
      .bar {
        transform-box: fill-box;
        transform-origin: left center;
        opacity: 0;
        animation: growBar .9s cubic-bezier(.22, 1, .36, 1) both;
      }
      @keyframes growBar {
        from { opacity: 0; transform: scaleX(0); }
        to { opacity: 1; transform: scaleX(1); }
      }
    """
    langs = prepare_languages(core.get("languages", []))
    lang_top = 248
    step = 25
    rows_bottom = lang_top + max(0, len(langs) - 1) * step + 7
    h = int(rows_bottom + 32)

    body = [f'  <rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="17.5" fill="{BG}" stroke="{BORDER}"/>']
    body.append(f'''  <g class="fade" style="animation-delay:.04s">
    {text_el(36, 44, "GITHUB STATS", size=8.8, fill=MUTED_2, font=MONO, spacing=2.4)}
    {text_el(35, 76, "GitHub in numbers", size=25, fill=TEXT, font=SERIF)}
    {text_el(804, 45, f"@{LOGIN}", size=8.6, fill=MUTED_3, font=MONO, spacing=1.4, anchor="end")}
  </g>''')

    tiles = [
        ("01", f'{int(core.get("repos", 0)):,}', "PUBLIC REPOSITORIES"),
        ("02", f'{int(core.get("stars", 0)):,}', "STARS EARNED"),
        ("03", f'{int(core.get("followers", 0)):,}', "FOLLOWERS"),
        ("04", f'{int(contribution_total):,}', "CONTRIBUTIONS / YEAR"),
    ]
    tile_y, tile_h, gap = 98, 94, 12
    tile_w = (w - 72 - gap * 3) / 4
    for i, (index, value, label) in enumerate(tiles):
        tx = 36 + i * (tile_w + gap)
        delay = 0.08 + i * 0.07
        body.append(f'''  <g class="fade" style="animation-delay:{delay:.2f}s">
    <rect x="{tx:.1f}" y="{tile_y}" width="{tile_w:.1f}" height="{tile_h}" rx="12" fill="{PANEL}" stroke="{BORDER}"/>
    {text_el(round(tx + tile_w - 14, 1), tile_y + 24, index, size=8, fill=DIM, font=MONO, anchor="end", spacing=1.2)}
    {text_el(round(tx + 18, 1), tile_y + 48, value, size=33, fill=TEXT, font=SERIF)}
    {text_el(round(tx + 18, 1), tile_y + 74, label, size=8.2, fill=MUTED_2, font=MONO, spacing=1.45)}
  </g>''')

    body.append(f'''  <g class="fade" style="animation-delay:.30s">
    {text_el(36, 228, "LANGUAGES BY CODE VOLUME", size=8.8, fill=MUTED_2, font=MONO, spacing=2.2)}
    {text_el(804, 228, "TOP 6 + OTHER", size=8.2, fill=MUTED_3, font=MONO, spacing=1.6, anchor="end")}
  </g>''')

    track_x, track_w = 152, 560
    for i, (name, _amount, pct) in enumerate(langs):
        ty = lang_top + i * step
        delay = 0.34 + i * 0.05
        color = LANG_COLORS[min(i, len(LANG_COLORS) - 1)]
        bar_w = max(3.0, track_w * pct / 100.0)
        pct_label = "<0.1%" if 0 < pct < 0.1 else f"{pct:.1f}%"
        body.append(f'''  <g class="fade" style="animation-delay:{delay:.2f}s">
    {text_el(36, ty + 7, name, size=13.5, fill=TEXT, font=SERIF)}
    <rect x="{track_x}" y="{ty}" width="{track_w}" height="7" rx="3.5" fill="#171715"/>
    <rect class="bar" x="{track_x}" y="{ty}" width="{bar_w:.2f}" height="7" rx="3.5" fill="{color}" style="animation-delay:{delay + 0.12:.2f}s"/>
    {text_el(804, ty + 6.5, pct_label, size=8.8, fill=MUTED, font=MONO, anchor="end")}
  </g>''')

    return svg_document(
        w, h, "GitHub Stats",
        "Statistik GitHub: jumlah repositori publik, bintang, followers, kontribusi setahun terakhir, dan distribusi bahasa pemrograman.",
        css, "\n".join(body),
    )


def build_activity(contributions):
    w, h = 840, 360
    css = """
      .cell { opacity: 0; animation: fadeIn .45s ease-out both; }
    """
    raw_days = contributions.get("days", [])
    days = []
    for item in raw_days:
        try:
            days.append((date.fromisoformat(item["d"]), int(item["c"]), int(item.get("l", 0))))
        except Exception:
            continue
    if not days:
        today = date.today()
        start = today - timedelta(days=364)
        days = [(start + timedelta(days=i), 0, 0) for i in range(365)]

    first, last = days[0][0], days[-1][0]
    start_sunday = first - timedelta(days=(first.weekday() + 1) % 7)
    records = []
    max_col = 0
    for d, c, level in days:
        delta = (d - start_sunday).days
        col, row = delta // 7, (d.weekday() + 1) % 7
        max_col = max(max_col, col)
        records.append((d, c, level, col, row))
    weeks = max_col + 1

    grid_top = 128
    x0 = 64.0
    available = 804.0 - x0
    pitch = available / weeks
    cell = pitch - 3.0
    radius = 2.2

    total = sum(c for _, c, _ in days)
    streaks = compute_streaks([(d, c) for d, c, _ in days])

    body = [f'  <rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="17.5" fill="{BG}" stroke="{BORDER}"/>']
    body.append(f'''  <g class="fade" style="animation-delay:.04s">
    {text_el(36, 44, "CONTRIBUTION ACTIVITY", size=8.8, fill=MUTED_2, font=MONO, spacing=2.4)}
    {text_el(35, 76, "A year of building", size=25, fill=TEXT, font=SERIF)}
    {text_el(804, 66, f"{total:,} contributions", size=27, fill=TEXT, font=SERIF, anchor="end")}
    {text_el(804, 86, f"{first.strftime('%b %Y').upper()} - {last.strftime('%b %Y').upper()}", size=8.4, fill=MUTED_3, font=MONO, spacing=1.6, anchor="end")}
  </g>''')

    # month labels
    month_labels = []
    last_label_x = -999.0
    for d, _c, _l, col, _row in records:
        if d.day == 1:
            lx = x0 + col * pitch
            if lx - last_label_x >= 34:
                month_labels.append((lx, d.strftime("%b").upper()))
                last_label_x = lx
    for lx, label in month_labels:
        body.append("  " + text_el(round(lx, 1), grid_top - 12, label, size=8.2, fill=MUTED_2,
                                    font=MONO, spacing=1.0, cls="fade", style="animation-delay:.08s"))

    # weekday labels
    for row, label in ((1, "MON"), (3, "WED"), (5, "FRI")):
        wy = grid_top + row * pitch + cell * 0.78
        body.append("  " + text_el(36, round(wy, 1), label, size=7.8, fill=MUTED_3, font=MONO, spacing=0.8))

    # heatmap cells
    for d, c, level, col, row in records:
        cx = x0 + col * pitch
        cy = grid_top + row * pitch
        delay = min(0.85, 0.10 + col * 0.012 + row * 0.004)
        tip = (f"{c} contribution{'s' if c != 1 else ''} on {d.strftime('%b %d, %Y')}"
               if c else f"No contributions on {d.strftime('%b %d, %Y')}")
        body.append(
            f'  <rect class="cell" x="{cx:.2f}" y="{cy:.2f}" width="{cell:.2f}" height="{cell:.2f}" '
            f'rx="{radius}" fill="{LEVEL_COLORS[max(0, min(level, 4))]}" style="animation-delay:{delay:.3f}s">'
            f"<title>{esc(tip)}</title></rect>"
        )

    # legend
    legend_y = grid_top + 7 * pitch + 15
    less_w, more_w, sw, sw_gap = 23, 26, 10, 4
    squares_w = 5 * sw + 4 * sw_gap
    start_x = 804 - (less_w + 6 + squares_w + 6 + more_w)
    body.append("  " + text_el(round(start_x, 1), round(legend_y + 8.5, 1), "LESS", size=8.0,
                                fill=MUTED_3, font=MONO, spacing=1.0))
    sq_x = start_x + less_w + 6
    for i, color in enumerate(LEVEL_COLORS):
        body.append(f'  <rect x="{sq_x + i * (sw + sw_gap):.1f}" y="{legend_y:.1f}" width="{sw}" height="{sw}" rx="2.5" fill="{color}"/>')
    body.append("  " + text_el(round(sq_x + squares_w + 6, 1), round(legend_y + 8.5, 1), "MORE", size=8.0,
                                fill=MUTED_3, font=MONO, spacing=1.0))

    # streak strip
    sep_y = legend_y + 30
    body.append(f'  <line x1="36" y1="{sep_y}" x2="804" y2="{sep_y}" stroke="{BORDER}"/>')
    body.append(f'  <line x1="282" y1="{sep_y + 14}" x2="282" y2="{sep_y + 68}" stroke="{BORDER}"/>')
    body.append(f'  <line x1="546" y1="{sep_y + 14}" x2="546" y2="{sep_y + 68}" stroke="{BORDER}"/>')

    def day_word(n):
        return "day" if n == 1 else "days"

    stats_cols = [
        (36, "CURRENT STREAK", streaks["current"], day_word(streaks["current"])),
        (300, "LONGEST STREAK", streaks["longest"], day_word(streaks["longest"])),
        (564, "ACTIVE DAYS", streaks["active"], f"of {len(days)} days"),
    ]
    for i, (sx, label, value, unit) in enumerate(stats_cols):
        delay = 0.18 + i * 0.08
        body.append(f'''  <g class="fade" style="animation-delay:{delay:.2f}s">
    {text_el(sx, sep_y + 28, label, size=8.2, fill=MUTED_2, font=MONO, spacing=1.8)}
    <text x="{sx}" y="{sep_y + 62}" font-family="{SERIF}" font-size="27" fill="{TEXT}">{esc(value)}<tspan font-family="{SANS}" font-size="11.5" fill="{MUTED_2}" dx="7">{esc(unit)}</tspan></text>
  </g>''')

    return svg_document(
        w, h, "Contribution Activity",
        f"Peta kontribusi GitHub setahun terakhir: {total} kontribusi, streak terpanjang {streaks['longest']} hari, {streaks['active']} hari aktif.",
        css, "\n".join(body),
    )


def build_footer():
    w, h = 840, 112
    body = [f'  <rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="16.5" fill="{BG}" stroke="{BORDER}"/>']
    body.append('  <g class="fade" style="animation-delay:.05s">')
    body.append("    " + text_el(420, 36, "LET'S BUILD SOMETHING TOGETHER", size=8.6, fill=MUTED_2,
                                font=MONO, spacing=2.4, anchor="middle"))
    body.append(f'''    <text x="420" y="66" text-anchor="middle" font-family="{SERIF}" font-style="italic" font-size="17.5" fill="{TEXT}">Terbuka untuk kolaborasi dalam pengembangan web, game, dan desain UI/UX.</text>''')
    body.append("    " + text_el(420, 92, "ardiansyahcaca.vercel.app   /   github.com/ardiansyahcaca   /   Banjar, Jawa Barat",
                                size=8.4, fill=MUTED_3, font=MONO, spacing=1.3, anchor="middle"))
    body.append("  </g>")
    return svg_document(
        w, h, "Mari berkarya bersama",
        "Terbuka untuk kolaborasi dalam pengembangan web, game, dan desain UI/UX. Portfolio: ardiansyahcaca.vercel.app",
        "", "\n".join(body),
    )


def write_asset(name, content):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / name
    path.write_text(content, encoding="utf-8")
    print(f"wrote {path}")


def main():
    data = gather_data()
    core = data["core"]
    contributions = data["contributions"]

    write_asset("hero.svg", build_hero())
    write_asset("about.svg", build_about())
    write_asset("skills.svg", build_skills())
    for project in PROJECTS:
        write_asset(project["file"], build_project(project))
    write_asset("stats.svg", build_stats(core, contributions.get("total", 0)))
    write_asset("activity.svg", build_activity(contributions))
    write_asset("footer.svg", build_footer())


if __name__ == "__main__":
    main()
