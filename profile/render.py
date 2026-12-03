#!/usr/bin/env python3
"""
Animated GitHub profile README - card generator.

Writes every SVG card into profile/cards/. Each card is self-contained and works
inside GitHub's image sandbox: no JavaScript, only an inline <style> block (CSS
keyframes) and SMIL, fonts subset with fontTools and embedded as base64 WOFF.

  python profile/render.py            # animated cards
  STATIC=1 python profile/render.py   # final frame only (no animation)

Environment: GH_PAT or GITHUB_TOKEN  -> live data from the GitHub GraphQL API.
Without a token (or when a request fails) clearly labelled SAMPLE data is used.

Edit CONFIG below to make the cards yours.
"""
from __future__ import annotations

import base64
import datetime as dt
import io
import json
import math
import os
import random
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
OUT = HERE / "cards"
FONTS = HERE / "fonts"
ICONS = json.loads((HERE / "icons.json").read_text(encoding="utf-8"))
STATIC = os.environ.get("STATIC") == "1"
TOKEN = os.environ.get("GH_PAT") or os.environ.get("GITHUB_TOKEN") or ""

# ════════════════════════════════════════════════════════════════════════════
#  CONFIG  -  edit me
# ════════════════════════════════════════════════════════════════════════════
CONFIG = dict(
    username="yudisuryawan7",
    name="Yudi Suryawan",
    roles=[
        "Fullstack Web Developer",
        "Interest AI Engineer",
    ],
    location="Semarang, Indonesia",
    college="Universitas Negeri Semarang  ·  class of 2023",
    learning="about AI Engineering",
    status="learning AI",
    # logos orbiting the avatar (simple-icons slugs from icons.json)
    orbit=["typescript", "javascript", "python", "react", "nextdotjs", "nodedotjs","docker"],
    # Tech stack: three rings x 12 tools (simple-icons slugs)
    rings=[
        ("FRONTEND  ·  WEB", "tang", ["typescript", "javascript", "react", "nextdotjs", "html5", "css",
                                      "tailwindcss", "vite", "vuedotjs", "nodedotjs", "express", "nestjs"]),
        ("BACKEND  ·  DATA", "sage", ["python", "fastapi", "flask", "postgresql", "mysql", "mongodb",
                                      "redis", "prisma", "docker", "git", "github", "linux"]),
        ("AI  ·  ML  ·  TOOLS", "blush", ["pytorch", "tensorflow", "scikitlearn", "pandas", "numpy", "jupyter",
                                          "opencv", "huggingface", "kaggle", "firebase", "vercel", "postman"]),
    ],
    # Chat bubbles: (question, answer)
    chat=[
        ("こんにちは!  who are you?",
         "I'm Yudi, a fullstack web developer from Semarang. I build things with TypeScript and Python."),
        ("where do you study?",
         "Universitas Negeri Semarang (UNNES), class of 2023."),
        ("what are you into right now?",
         "Machine Learning. The plan: grow from fullstack dev into an AI engineer, one commit at a time."),
        ("how do I reach you?",
         "Scroll down, every link is at the bottom. Or open an issue, I read those too."),
    ],
    # Competitive programming (SAMPLE numbers - replace with yours)
    comp=[
        ("LeetCode", "leetcode", "tang", 120, 500, "problems solved"),
        ("CodeChef", "codechef", "blush", 45, 200, "problems solved"),
        ("GeeksforGeeks", "geeksforgeeks", "sage", 80, 300, "problems solved"),
        ("HackerRank", "hackerrank", "butter", 60, 200, "problems solved"),
    ],
    # Four pinned-style projects (SAMPLE - replace with yours)
    projects=[
        dict(repo="portfolio-sakura", color="tang", lang="TypeScript", langcolor="#3178C6",
             desc="Personal portfolio with a calm Japanese-inspired UI, built with Next.js and Tailwind CSS.",
             tech=["nextdotjs", "typescript", "tailwindcss", "vercel"]),
        dict(repo="ml-playground", color="blush", lang="Python", langcolor="#3572A5",
             desc="Notebooks and small experiments from my machine learning journey: PyTorch and scikit-learn.",
             tech=["python", "pytorch", "scikitlearn", "jupyter"]),
        dict(repo="taskflow-api", color="sage", lang="TypeScript", langcolor="#3178C6",
             desc="REST API for task management with auth, validation and a PostgreSQL database.",
             tech=["nodedotjs", "express", "postgresql", "docker"]),
        dict(repo="campus-connect", color="butter", lang="JavaScript", langcolor="#F1E05A",
             desc="Fullstack web app that helps students share schedules, notes and campus news.",
             tech=["react", "nodedotjs", "mongodb", "firebase"]),
    ],
    # Link buttons: (label, icon slug, url). Edit URLs in README.md too.
    links=[
        ("Email", "gmail", "#EA4335"),
        ("LinkedIn", "linkedin", "#0A66C2"),
        ("GitHub", "github", None),
        ("LeetCode", "leetcode", "#FFA116"),
        ("CodeChef", "codechef", None),
        ("GeeksforGeeks", "geeksforgeeks", "#2F8D46"),
        ("HackerRank", "hackerrank", "#2EC866"),
    ],
    footer="Thanks for stopping by — let's build something that scales.",
)
USER = CONFIG["username"]

# ════════════════════════════════════════════════════════════════════════════
#  palette + colour helpers
# ════════════════════════════════════════════════════════════════════════════
C = dict(
    bg="#0F1012", border="#26292E", text="#F3EEE6", muted="#A29C94", panel="#16181B", panel2="#1C1E22",
    tang="#FF8A3D", butter="#FFD45C", sage="#8FD694", blush="#FF9EB1", ink="#1A1208",
)
HEAT = ["#1C1E22", "#2E4429", "#4C7A38", "#8FD694", "#FFD45C", "#FF8A3D"]
ACCENTS = [C["tang"], C["butter"], C["sage"], C["blush"]]


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def hexc(t):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in t)


def mix(a, b, t):
    ra, rb = rgb(a), rgb(b)
    return hexc([ra[i] + (rb[i] - ra[i]) * t for i in range(3)])


def lighten(c, t):
    return mix(c, "#FFFFFF", t)


def darken(c, t):
    return mix(c, "#000000", t)


def lum(c):
    r, g, b = [v / 255 for v in rgb(c)]
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def on_dark(c):
    """make a brand colour readable on the charcoal background"""
    i = 0
    while lum(c) < 0.22 and i < 12:
        c = lighten(c, 0.18)
        i += 1
    return c


def on_cream(c):
    """make a brand colour readable on the cream 3D balls"""
    i = 0
    while lum(c) > 0.42 and i < 12:
        c = darken(c, 0.12)
        i += 1
    return c


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def n(v, d=1):
    """compact number for svg attributes"""
    s = ("%." + str(d) + "f") % v
    s = s.rstrip("0").rstrip(".") if "." in s else s
    return "0" if s in ("-0", "") else s


def fmt(v):
    return f"{int(v):,}"


def A(key):
    return C[key] if key in C else key


# ════════════════════════════════════════════════════════════════════════════
#  fonts: measure with hmtx, subset to exactly the used characters
# ════════════════════════════════════════════════════════════════════════════
class Face:
    def __init__(self, paths):
        self.paths = [Path(p) for p in paths]
        self.fonts = [TTFont(str(p)) for p in self.paths]
        self.cmaps = [f.getBestCmap() for f in self.fonts]
        self.upm = [f["head"].unitsPerEm for f in self.fonts]
        self.hmtx = [f["hmtx"] for f in self.fonts]
        self._w = {}

    def has(self, ch):
        return any(ord(ch) in c for c in self.cmaps)

    def adv(self, ch):
        if ch in self._w:
            return self._w[ch]
        w = None
        for i, cm in enumerate(self.cmaps):
            g = cm.get(ord(ch))
            if g:
                w = self.hmtx[i][g][0] / self.upm[i]
                break
        if w is None:
            w = 0.55
        self._w[ch] = w
        return w


def _jp_files():
    return sorted((FONTS / "jp").glob("*.woff"))


FACES = {
    "b5": Face([FONTS / "bricolage-grotesque-latin-500-normal.woff"]),
    "b7": Face([FONTS / "bricolage-grotesque-latin-700-normal.woff"]),
    "b8": Face([FONTS / "bricolage-grotesque-latin-800-normal.woff"]),
    "m": Face([FONTS / "fragment-mono-latin-400-normal.woff"]),
    "j": Face(_jp_files()),
}
FAMILY = {"b5": ("BG", 500), "b7": ("BG", 700), "b8": ("BG", 800), "m": ("FM", 400), "j": ("JP", 700)}
STACK = {"b5": "'BG','JP',sans-serif", "b7": "'BG','JP',sans-serif", "b8": "'BG','JP',sans-serif",
         "m": "'FM','JP',monospace", "j": "'JP',sans-serif"}
WEIGHT = {"b5": 500, "b7": 700, "b8": 800, "m": 400, "j": 700}


def tw(s, size, face="b7", ls=0.0):
    """exact text width from the font's hmtx (+ letter spacing)"""
    f = FACES[face]
    jp = FACES["j"]
    total = 0.0
    for ch in s:
        if f.has(ch) or not jp.has(ch):
            total += f.adv(ch)
        else:
            total += jp.adv(ch)
    return total * size + ls * len(s)


def wrap(s, size, face, maxw):
    words, lines, cur = s.split(" "), [], ""
    for w in words:
        t = (cur + " " + w).strip() if cur else w
        if tw(t, size, face) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


_sub_cache = {}


def _subset(path, chars):
    key = (str(path), "".join(sorted(chars)))
    if key in _sub_cache:
        return _sub_cache[key]
    font = TTFont(str(path))
    opt = subset.Options()
    opt.layout_features = ["kern", "liga", "calt"]
    opt.name_IDs = []
    opt.notdef_outline = False
    opt.hinting = False
    opt.glyph_names = False
    opt.legacy_kern = False
    opt.recalc_bounds = False
    ss = subset.Subsetter(opt)
    ss.populate(text="".join(sorted(chars)) + " ")
    ss.subset(font)
    font.flavor = "woff"
    buf = io.BytesIO()
    font.save(buf)
    data = base64.b64encode(buf.getvalue()).decode()
    _sub_cache[key] = data
    return data


class Book:
    """Collects the characters a card uses, emits subset @font-face rules."""

    def __init__(self):
        self.used = {k: set() for k in FACES}

    def use(self, face, s):
        self.used[face].update(s)

    def T(self, x, y, s, size=20, face="b7", fill=None, anchor="start", extra="", ls=0, cls=""):
        """a <text> element; records its glyphs for subsetting"""
        fill = fill or C["text"]
        jp = FACES["j"]
        for ch in s:
            if FACES[face].has(ch) or not jp.has(ch):
                self.used[face].add(ch)
            else:
                self.used["j"].add(ch)
        fam = STACK[face]
        lsa = f' letter-spacing="{n(ls, 2)}"' if ls else ""
        ca = f' class="{cls}"' if cls else ""
        return (f'<text x="{n(x)}" y="{n(y)}" font-family="{fam}" font-weight="{WEIGHT[face]}" '
                f'font-size="{n(size)}" fill="{fill}" text-anchor="{anchor}"{lsa}{ca} {extra}>{esc(s)}</text>')

    def css(self):
        out = []
        for k, chars in self.used.items():
            chars = set(chars) | {" "}
            fam, wt = FAMILY[k]
            if k == "j":
                chars -= {" "}
                if not chars:
                    continue
                f = FACES["j"]
                remaining = set(chars)
                for p, cm in zip(f.paths, f.cmaps):
                    hit = {c for c in remaining if ord(c) in cm}
                    if not hit:
                        continue
                    remaining -= hit
                    rng = ",".join("U+%04X" % ord(c) for c in sorted(hit))
                    out.append(f"@font-face{{font-family:'JP';font-weight:700;src:url(data:font/woff;base64,"
                               f"{_subset(p, hit)}) format('woff');unicode-range:{rng}}}")
                if remaining:
                    print("  ! missing JP glyphs:", "".join(sorted(remaining)), file=sys.stderr)
                continue
            f = FACES[k]
            have = {c for c in chars if f.has(c)}
            miss = chars - have - {"\n"}
            miss = {c for c in miss if not FACES["j"].has(c)}
            if miss:
                print(f"  ! face {k}: missing glyphs {''.join(sorted(miss))!r}", file=sys.stderr)
            if len(chars) <= 1:
                continue
            out.append(f"@font-face{{font-family:'{fam}';font-weight:{wt};font-style:normal;src:url(data:font/woff;base64,"
                       f"{_subset(f.paths[0], have)}) format('woff')}}")
        return "".join(out)


# ════════════════════════════════════════════════════════════════════════════
#  svg scaffolding
# ════════════════════════════════════════════════════════════════════════════
BASE_CSS = ("text{font-kerning:normal}.st{display:none}"
            "@media (prefers-reduced-motion:reduce){*{animation:none!important}.an{display:none}.st{display:inline}}")

PATTERNS = (
    '<pattern id="shippo" width="28" height="28" patternUnits="userSpaceOnUse"><g fill="none" stroke="#FF9EB1" '
    'stroke-opacity=".07" stroke-width="1.2"><circle cx="0" cy="0" r="14"/><circle cx="28" cy="0" r="14"/>'
    '<circle cx="0" cy="28" r="14"/><circle cx="28" cy="28" r="14"/><circle cx="14" cy="14" r="14"/></g></pattern>'
)


def kf(name, stops):
    """@keyframes from [(percent, css)]"""
    return "@keyframes %s{%s}" % (name, "".join(f"{n(p, 3)}%{{{c}}}" for p, c in stops))


def pct(t, total):
    return t / total * 100.0


def smil(animated, static):
    """SMIL cannot be disabled from CSS: ship a static twin shown under reduced motion"""
    if STATIC:
        return static
    return f'<g class="an">{animated}</g><g class="st">{static}</g>'


def document(w, h, body, bk, title, css="", anim="", defs="", frame=True):
    style = bk.css() + BASE_CSS + css + ("" if STATIC else anim)
    fr = (f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="18" fill="{C["bg"]}" stroke="{C["border"]}"/>'
          if frame else "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{esc(title)}"><title>{esc(title)}</title>'
            f'<defs><clipPath id="rnd"><rect x="0" y="0" width="{w}" height="{h}" rx="18"/></clipPath>{PATTERNS}{defs}</defs>'
            f'<style>{style}</style>{fr}<g clip-path="url(#rnd)">{body}</g></svg>')


def icon_path(slug, x, y, size, fill):
    """simple-icons path (24x24 box) placed with its top-left at x,y"""
    ic = ICONS[slug]
    s = size / 24.0
    return f'<path transform="translate({n(x)} {n(y)}) scale({n(s, 4)})" d="{ic["path"]}" fill="{fill}"/>'


def icon_c(slug, cx, cy, size, fill):
    return icon_path(slug, cx - size / 2, cy - size / 2, size, fill)


def brand(slug):
    return "#" + ICONS[slug]["hex"]


def section_head(bk, x, y, title, sub, kanji, accent=None):
    """kanji tile + title + mono subtitle; returns (markup, right_edge_x)"""
    accent = accent or C["tang"]
    m = (f'<rect x="{x}" y="{y - 30}" width="42" height="42" rx="12" fill="{accent}" fill-opacity=".12" '
         f'stroke="{accent}" stroke-opacity=".55"/>')
    m += bk.T(x + 21, y + 1, kanji, 24, "j", accent, "middle")
    m += bk.T(x + 58, y, title, 28, "b8", C["text"])
    w = tw(title, 28, "b8")
    if sub:
        m += bk.T(x + 58 + w + 14, y - 2, sub, 14, "m", C["muted"])
    return m, x + 58 + w


def sample_tag(bk, w, h, flag, top=False):
    if not flag:
        return ""
    return bk.T(w - 20, 26 if top else h - 14, "SAMPLE DATA  ·  add GITHUB_TOKEN for live stats", 11, "m", C["muted"], "end",
                'opacity=".65"')


# ════════════════════════════════════════════════════════════════════════════
#  data: GitHub GraphQL + achievements + avatar, with sample fallbacks
# ════════════════════════════════════════════════════════════════════════════
def http(url, data=None, headers=None, timeout=25):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def gql(query, variables=None):
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    raw = http("https://api.github.com/graphql", body,
               {"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "profile-cards"})
    d = json.loads(raw)
    if d.get("errors") and not d.get("data"):
        raise RuntimeError(d["errors"][0].get("message", "graphql error"))
    return d["data"]


Q_MAIN = """
query($login:String!){ user(login:$login){
  login name avatarUrl createdAt
  followers{totalCount}
  repositories(ownerAffiliations:OWNER,isFork:false,first:100,orderBy:{field:STARGAZERS,direction:DESC}){
    totalCount
    nodes{ stargazerCount languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}} } }
  pullRequests{totalCount}
  issues{totalCount}
  repositoriesContributedTo(first:1,contributionTypes:[COMMIT,ISSUE,PULL_REQUEST,REPOSITORY]){totalCount}
  contributionsCollection{ contributionCalendar{ totalContributions
      weeks{ contributionDays{ date contributionCount weekday } } } }
}}"""


def fetch_live():
    d = gql(Q_MAIN, {"login": USER})["user"]
    created = dt.datetime.fromisoformat(d["createdAt"].replace("Z", "+00:00"))
    now = dt.datetime.now(dt.timezone.utc)
    parts = []
    for y in range(created.year, now.year + 1):
        a = f"{y}-01-01T00:00:00Z"
        b = min(now, dt.datetime(y, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
        parts.append(f'y{y}:contributionsCollection(from:"{a}",to:"{b}"){{totalCommitContributions}}')
    commits = 0
    try:
        q = "query($login:String!){user(login:$login){" + " ".join(parts) + "}}"
        cd = gql(q, {"login": USER})["user"]
        commits = sum(v["totalCommitContributions"] for v in cd.values())
    except Exception as e:  # keep going with what we have
        print("  ! commit totals failed:", e, file=sys.stderr)
    nodes = d["repositories"]["nodes"]
    langs = {}
    for r in nodes:
        for e in r["languages"]["edges"]:
            nm = e["node"]["name"]
            cur = langs.setdefault(nm, [0, e["node"]["color"] or "#888888"])
            cur[0] += e["size"]
    weeks = d["contributionsCollection"]["contributionCalendar"]["weeks"]
    grid = []
    for w in weeks:
        col = [None] * 7
        for day in w["contributionDays"]:
            col[day["weekday"]] = (dt.date.fromisoformat(day["date"]), day["contributionCount"])
        grid.append(col)
    return dict(
        sample=False, name=d["name"] or USER, login=d["login"], avatar_url=d["avatarUrl"],
        followers=d["followers"]["totalCount"], repos=d["repositories"]["totalCount"],
        stars=sum(r["stargazerCount"] for r in nodes), commits=commits,
        prs=d["pullRequests"]["totalCount"], issues=d["issues"]["totalCount"],
        contributed=d["repositoriesContributedTo"]["totalCount"],
        created=created.date(), langs=sorted(([k, v[0], v[1]] for k, v in langs.items()), key=lambda x: -x[1]),
        grid=grid,
    )


def fetch_sample():
    rng = random.Random(2026)
    today = dt.date.today()
    start = today - dt.timedelta(days=364)
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)  # back to Sunday
    grid, d = [], start
    cur_busy = 0.0
    while d <= today:
        col = [None] * 7
        for r in range(7):
            if d > today:
                break
            wk = (d - start).days / 7.0
            base = 0.55 + 0.35 * math.sin(wk / 5.0) + 0.2 * math.sin(wk / 1.7)
            weekend = 0.45 if r in (0, 6) else 1.0
            p = max(0.05, min(0.92, base * weekend))
            cnt = 0
            if rng.random() < p:
                cnt = int(rng.expovariate(1 / 4.2)) + 1
                if rng.random() < 0.05:
                    cnt += rng.randint(8, 22)
            if (today - d).days < 9 and cnt == 0:
                cnt = rng.randint(1, 6)
            if (today - d).days == 9:
                cnt = 0
            col[r] = (d, cnt)
            d += dt.timedelta(days=1)
        grid.append(col)
    return dict(
        sample=True, name=CONFIG["name"], login=USER, avatar_url=None, followers=18, repos=14, stars=21,
        commits=486, prs=34, issues=9, contributed=6, created=today - dt.timedelta(days=int(365 * 3.1)),
        langs=[["TypeScript", 412000, "#3178C6"], ["Python", 268000, "#3572A5"], ["JavaScript", 181000, "#F1E05A"],
               ["HTML", 82000, "#E34C26"], ["CSS", 61000, "#563D7C"], ["Jupyter Notebook", 30000, "#DA5B0B"]],
        grid=grid,
    )


def derive(D):
    """flat day list, totals, streaks, busiest day, weekly sums"""
    days = [c for col in D["grid"] for c in col if c]
    days.sort(key=lambda x: x[0])
    D["days"] = days
    D["total"] = sum(c for _, c in days)
    # streaks
    longest, run, rs = (0, None, None), 0, None
    for dte, cnt in days:
        if cnt > 0:
            if run == 0:
                rs = dte
            run += 1
            if run > longest[0]:
                longest = (run, rs, dte)
        else:
            run = 0
    cur, i = 0, len(days) - 1
    if i >= 0 and days[i][1] == 0:
        i -= 1  # today not done yet - keep yesterday's streak alive
    end = days[i][0] if i >= 0 else None
    while i >= 0 and days[i][1] > 0:
        cur += 1
        i -= 1
    cstart = days[i + 1][0] if cur else None
    D["streak"] = (cur, cstart, end)
    D["longest"] = longest
    D["busiest"] = max(days, key=lambda x: x[1]) if days else (None, 0)
    weeks = [sum(c[1] for c in col if c) for col in D["grid"]]
    D["weekly"] = weeks[-52:]
    D["last60"] = days[-60:]
    D["first"], D["last"] = days[0][0], days[-1][0]
    D["years"] = max(0.1, (dt.date.today() - D["created"]).days / 365.25)
    D["rank"], D["percentile"] = rank_of(D)
    langtot = sum(l[1] for l in D["langs"]) or 1
    D["langpct"] = [(l[0], l[1] / langtot * 100, l[2]) for l in D["langs"]]


def rank_of(D):
    """approximation of the github-readme-stats rank (S, A+, A, A-, B+, B)"""
    ex = lambda x: 1 - 2 ** (-x)
    lg = lambda x: x / (1 + x)
    score = (2 * ex(D["commits"] / 250) + 3 * ex(D["prs"] / 50) + 1 * ex(D["issues"] / 25)
             + 4 * lg(D["stars"] / 50) + 1 * lg(D["followers"] / 10))
    p = (1 - score / 11.0) * 100
    for lim, lab in ((1, "S"), (12.5, "A+"), (25, "A"), (37.5, "A-"), (50, "B+")):
        if p <= lim:
            return lab, p
    return "B", p


def level_fn(counts):
    nz = sorted(c for c in counts if c > 0)
    if not nz:
        return lambda c: 0
    q = [nz[min(len(nz) - 1, int(len(nz) * f))] for f in (0.2, 0.4, 0.6, 0.8)]

    def lv(c):
        if c <= 0:
            return 0
        return 1 + sum(c > x for x in q)

    return lv


def fetch_achievements():
    try:
        html = http(f"https://github.com/{USER}?tab=achievements", headers={"User-Agent": "Mozilla/5.0"}).decode()
        found = []
        marks = list(re.finditer(r'alt="Achievement:\s*([^"]+)"', html))
        for i, m in enumerate(marks):
            seg = html[m.end(): marks[i + 1].start() if i + 1 < len(marks) else m.end() + 1500]
            t = re.search(r">\s*x(\d+)\s*<", seg)
            nm = m.group(1).strip()
            if nm and nm not in [f[0] for f in found]:
                found.append((nm, int(t.group(1)) if t else 1))
        if found:
            return found, False
    except Exception as e:
        print("  ! achievements scrape failed:", e, file=sys.stderr)
    return [("Pull Shark", 2), ("Quickdraw", 1), ("YOLO", 1), ("Starstruck", 1), ("Galaxy Brain", 1),
            ("Pair Extraordinaire", 1)], True


def sample_avatar():
    im = Image.new("RGB", (240, 240))
    px = ImageDraw.Draw(im)
    for y in range(240):
        px.line([(0, y), (240, y)], fill=tuple(int(a + (b - a) * y / 240) for a, b in
                                                  zip(rgb("#2A2226"), rgb("#7A3F3A"))))
    px.ellipse([64, 52, 176, 164], fill=rgb(C["tang"]))
    px.polygon([(0, 240), (0, 190), (70, 150), (120, 128), (170, 150), (240, 190), (240, 240)], fill=rgb("#1C1E22"))
    px.polygon([(120, 128), (100, 150), (110, 146), (120, 154), (130, 146), (140, 150)], fill=rgb(C["text"]))
    for (x, y, r) in ((40, 60, 7), (200, 90, 6), (180, 40, 5), (60, 120, 5), (205, 140, 7), (30, 170, 5)):
        px.ellipse([x - r, y - r * 0.7, x + r, y + r * 0.7], fill=rgb(C["blush"]))
    return im


def get_avatar(D):
    im, real = None, False
    try:
        raw = http(f"https://avatars.githubusercontent.com/{USER}?s=400", headers={"User-Agent": "profile-cards"}, timeout=15)
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        real = True
    except Exception as e:
        print("  ! avatar fetch failed, using sample avatar:", e, file=sys.stderr)
    if im is None:
        im = sample_avatar()
    w, h = im.size
    s = min(w, h)
    im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s)).resize((240, 240), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=84, optimize=True)
    small = im.resize((24, 24), Image.LANCZOS)
    tiles = [[hexc(small.getpixel((i, j))) for i in range(24)] for j in range(24)]
    return dict(b64=base64.b64encode(buf.getvalue()).decode(), tiles=tiles, real=real)


def load_data():
    D = None
    if TOKEN:
        try:
            D = fetch_live()
            print("  live GitHub data for", D["login"])
        except Exception as e:
            print("  ! GraphQL failed, using SAMPLE data:", e, file=sys.stderr)
    else:
        print("  no GITHUB_TOKEN - using SAMPLE data")
    if D is None:
        D = fetch_sample()
    derive(D)
    D["achievements"], D["ach_sample"] = fetch_achievements() if TOKEN else (fetch_achievements()[0], True)
    D["av"] = get_avatar(D)
    return D


# ════════════════════════════════════════════════════════════════════════════
#  small drawing helpers
# ════════════════════════════════════════════════════════════════════════════
PETAL = "M0,-7 C5,-6 7,0 0,7 C-7,0 -5,-6 0,-7Z"


def petals(count, w, h, seed, prefix="pt", y0=-20, dur=(9, 15)):
    """falling sakura petals (CSS only). returns (markup, css)"""
    rng = random.Random(seed)
    m, css = "", ""
    for i in range(count):
        x = rng.uniform(20, w - 20)
        y = rng.uniform(y0, h * 0.6)
        s = rng.uniform(0.55, 1.1)
        d = rng.uniform(*dur)
        dx = rng.uniform(-90, 60)
        css += kf(f"{prefix}{i}", [(0, f"transform:translate(0,0) rotate(0deg);opacity:0"),
                                   (10, "opacity:.9"),
                                   (90, f"transform:translate({n(dx)}px,{n(h + 40 - y)}px) rotate({n(rng.uniform(200, 520))}deg);opacity:.8"),
                                   (100, f"transform:translate({n(dx)}px,{n(h + 60 - y)}px) rotate(560deg);opacity:0")])
        m += (f'<g transform="translate({n(x)} {n(y)}) scale({n(s, 2)})"><path d="{PETAL}" fill="{C["blush"]}" '
              f'fill-opacity=".75" style="animation:{prefix}{i} {n(d)}s linear infinite;animation-delay:-{n(rng.uniform(0, d))}s"/></g>')
    return m, css


def seal(bk, x, y, kanji="桜", size=40, color=None):
    """hanko-style stamp"""
    color = color or C["tang"]
    s = (f'<g transform="translate({n(x)} {n(y)}) rotate(-6)"><rect x="0" y="0" width="{size}" height="{size}" rx="8" '
         f'fill="{color}" fill-opacity=".14" stroke="{color}" stroke-width="2.2"/>')
    s += bk.T(size / 2, size * 0.73, kanji, size * 0.6, "j", color, "middle")
    return s + "</g>"


def torii(x, y, w=34, color=None):
    """tiny torii gate icon, top-left at x,y"""
    color = color or C["tang"]
    k = w / 34.0
    return (f'<g transform="translate({n(x)} {n(y)}) scale({n(k, 3)})" fill="none" stroke="{color}" stroke-width="2.6" '
            f'stroke-linecap="round" stroke-linejoin="round"><path d="M2 6 Q17 2 32 6"/><path d="M5 11 H29"/>'
            f'<path d="M9 6.5 V30 M25 6.5 V30"/><path d="M17 11 V7"/></g>')


# ════════════════════════════════════════════════════════════════════════════
#  1  HEADER
# ════════════════════════════════════════════════════════════════════════════
def ico_pin(x, y, c):
    return (f'<g transform="translate({x} {y})" fill="none" stroke="{c}" stroke-width="1.9" stroke-linecap="round" '
            f'stroke-linejoin="round"><path d="M9 20 C4.5 14 3.5 11.5 3.5 8.7 A5.5 5.5 0 0 1 14.5 8.7 C14.5 11.5 13.5 14 9 20Z"/>'
            f'<circle cx="9" cy="8.6" r="2"/></g>')


def ico_cap(x, y, c):
    return (f'<g transform="translate({x} {y})" fill="none" stroke="{c}" stroke-width="1.9" stroke-linecap="round" '
            f'stroke-linejoin="round"><path d="M0.5 7 L9 2.8 L17.5 7 L9 11.2Z"/><path d="M4 9.2 V13.2 C6.5 15.6 11.5 15.6 14 13.2 V9.2"/>'
            f'<path d="M17.5 7 V12.5"/></g>')


def ico_book(x, y, c):
    return (f'<g transform="translate({x} {y})" fill="none" stroke="{c}" stroke-width="1.9" stroke-linecap="round" '
            f'stroke-linejoin="round"><path d="M9 4.5 C7 3 4 2.8 1.5 3.3 V15 C4 14.5 7 14.7 9 16.2 C11 14.7 14 14.5 16.5 15 V3.3 '
            f'C14 2.8 11 3 9 4.5Z"/><path d="M9 4.5 V16.2"/></g>')


def card_header(D):
    W, H = 1280, 470
    bk, css, anim, defs, body = Book(), "", "", "", ""
    cx, cy, R = 270, 235, 120
    av = D["av"]

    defs += (f'<clipPath id="av"><circle cx="{cx}" cy="{cy}" r="{R}"/></clipPath>'
             f'<linearGradient id="ringG" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{C["tang"]}"/>'
             f'<stop offset=".5" stop-color="{C["butter"]}"/><stop offset="1" stop-color="{C["sage"]}"/></linearGradient>'
             f'<linearGradient id="scanG" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
             f'<stop offset=".5" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
             f'<radialGradient id="glow" cx=".5" cy=".5" r=".5"><stop offset=".6" stop-color="{C["tang"]}" stop-opacity=".16"/>'
             f'<stop offset="1" stop-color="{C["tang"]}" stop-opacity="0"/></radialGradient>')

    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    body += bk.T(1130, 380, "桜", 360, "j", C["blush"], "middle", 'opacity=".05"')
    body += f'<circle cx="{cx}" cy="{cy}" r="228" fill="url(#glow)"/>'
    pm, pcss = petals(10, W, H, 7, "hp")
    anim += pcss

    # ── halo: 52 weekly bars
    wk = D["weekly"][-52:]
    while len(wk) < 52:
        wk.insert(0, 0)
    mx = max(wk) or 1
    lv = level_fn(wk)
    for i, v in enumerate(wk):
        h = 7 + 33 * math.sqrt(v / mx)
        ang = i * 360 / 52
        col = HEAT[lv(v)] if v else HEAT[0]
        if v and lv(v) == 0:
            col = HEAT[1]
        d = 0.015 * i + 0.1
        body += (f'<g transform="rotate({n(ang, 2)} {cx} {cy})"><rect class="hb" x="{n(cx - 2.4)}" y="{n(cy - 140 - h)}" '
                 f'width="4.8" height="{n(h)}" rx="2.4" fill="{col}" style="animation-delay:{n(d, 2)}s"/></g>')
    css += (".hb{transform-box:fill-box;transform-origin:50% 100%}")
    anim += ".hb{animation:hbar 14s ease-in-out infinite both}"
    anim += kf("hbar", [(0, "transform:scaleY(0)"), (5, "transform:scaleY(1.18)"), (8, "transform:scaleY(1)"),
                        (86, "transform:scaleY(1)"), (93, "transform:scaleY(0)"), (100, "transform:scaleY(0)")])

    # ── gradient ring (spins) + dashed orbit + chips
    body += (f'<circle class="spin" cx="{cx}" cy="{cy}" r="{R + 8}" fill="none" stroke="url(#ringG)" stroke-width="6" '
             f'stroke-linecap="round" stroke-dasharray="620 200" style="transform-origin:{cx}px {cy}px"/>')
    anim += ".spin{animation:spin 8s linear infinite}" + kf("spin", [(0, "transform:rotate(0)"), (100, "transform:rotate(360deg)")])

    # ── avatar tiles
    s = 10
    x0, y0 = cx - R, cy - R
    rng = random.Random(11)
    tiles = ""
    for j in range(24):
        for i in range(24):
            if math.hypot(i + .5 - 12, j + .5 - 12) > 12.0:
                continue
            a = rng.uniform(0, math.tau)
            dist = rng.uniform(190, 430)
            tiles += (f'<rect class="tl" x="{x0 + i * s}" y="{y0 + j * s}" width="10.4" height="10.4" fill="{av["tiles"][j][i]}" '
                      f'style="--dx:{n(math.cos(a) * dist, 0)}px;--dy:{n(math.sin(a) * dist, 0)}px;--r:{n(rng.uniform(-220, 220), 0)}deg;'
                      f'animation-delay:{n(rng.uniform(0, 1.6), 2)}s"/>')
    body += f'<g clip-path="url(#av)"><rect x="{x0}" y="{y0}" width="240" height="240" fill="{C["panel"]}"/></g>'
    body += f'<g class="tiles">{tiles}</g>'
    css += ".tl{transform-box:fill-box;transform-origin:center}"
    away = "transform:translate(var(--dx),var(--dy)) rotate(var(--r)) scale(.3);opacity:0"
    anim += ".tl{animation:tile 14s ease-in-out infinite both}" + kf("tile", [
        (0, away), (4, "opacity:1"), (24, "transform:none;opacity:1"), (78, "transform:none;opacity:1"),
        (90, away), (100, away)])
    body += (f'<image class="photo" href="data:image/jpeg;base64,{av["b64"]}" x="{x0}" y="{y0}" width="240" height="240" '
             f'clip-path="url(#av)" preserveAspectRatio="xMidYMid slice"/>')
    anim += ".photo{animation:photo 14s ease-in-out infinite}" + kf("photo", [
        (0, "opacity:0"), (30, "opacity:0"), (38, "opacity:1"), (76, "opacity:1"), (82, "opacity:0"), (100, "opacity:0")])
    band = f"{x0 - 30},{y0 - 10} {x0 + 20},{y0 - 10} {x0 - 14},{y0 + 250} {x0 - 64},{y0 + 250}"
    body += (f'<g clip-path="url(#av)"><polygon class="scan" points="{band}" fill="url(#scanG)" opacity="0"/></g>')
    anim += ".scan{animation:scan 14s ease-in-out infinite}" + kf("scan", [
        (0, "transform:translateX(0);opacity:0"), (42, "transform:translateX(0);opacity:0"), (43, "opacity:1"),
        (54, "transform:translateX(330px);opacity:1"), (55, "transform:translateX(330px);opacity:0"), (100, "opacity:0")])

    # orbit
    OR = 204
    chips = ""
    for k, slug in enumerate(CONFIG["orbit"]):
        a = math.tau * k / len(CONFIG["orbit"]) - math.pi / 2
        px, py = cx + OR * math.cos(a), cy + OR * math.sin(a)
        chips += (f'<g transform="translate({n(px)} {n(py)})"><g class="ctr"><circle r="18" fill="{C["panel"]}" stroke="{C["border"]}"/>'
                  f'{icon_c(slug, 0, 0, 19, on_dark(brand(slug)))}</g></g>')
    body += (f'<circle cx="{cx}" cy="{cy}" r="{OR}" fill="none" stroke="{C["muted"]}" stroke-opacity=".35" stroke-dasharray="2 9" '
             f'stroke-linecap="round"/>')
    body += f'<g class="orb" style="transform-origin:{cx}px {cy}px">{chips}</g>'
    css += ".ctr{transform-box:fill-box;transform-origin:center}"
    anim += (".orb{animation:spin 44s linear infinite}.ctr{animation:spinr 44s linear infinite}"
             + kf("spinr", [(0, "transform:rotate(0)"), (100, "transform:rotate(-360deg)")]))

    # status bubble
    bx, by = cx + 52, cy + 98
    sw = tw(CONFIG["status"], 13, "m") + 44
    body += (f'<g class="float" transform="translate({bx} {by})"><path d="M0 12 Q0 0 12 0 H{n(sw - 12)} Q{n(sw)} 0 {n(sw)} 12 V22 '
             f'Q{n(sw)} 34 {n(sw - 12)} 34 H20 L8 44 L10 34 H12 Q0 34 0 22Z" fill="{C["panel"]}" stroke="{C["border"]}"/>'
             f'<circle class="pulse" cx="17" cy="17" r="4.5" fill="{C["sage"]}"/>'
             + bk.T(30, 22, CONFIG["status"], 13, "m", C["text"]) + "</g>")
    anim += (".float{animation:fl 4s ease-in-out infinite}" + kf("fl", [(0, "translate:0 0"), (50, "translate:0 -4px"), (100, "translate:0 0")])
             + ".pulse{animation:pu 1.8s ease-in-out infinite;transform-box:fill-box;transform-origin:center}"
             + kf("pu", [(0, "transform:scale(1);opacity:1"), (50, "transform:scale(1.5);opacity:.5"), (100, "transform:scale(1);opacity:1")]))
    body += pm

    # ── right side
    X = 540
    body += bk.T(X, 92, "~/github", 20, "m", C["sage"])
    body += bk.T(X + tw("~/github ", 20, "m"), 92, "$", 20, "m", C["tang"])
    body += bk.T(X + tw("~/github $ ", 20, "m"), 92, "whoami", 20, "m", C["text"])
    nm = D["name"] if not D["sample"] else CONFIG["name"]
    body += bk.T(X - 3, 168, nm, 70, "b8", C["text"], ls=-1)
    nw = tw(nm, 70, "b8", -1)
    body += seal(bk, X + nw + 22, 118, "桜", 46)

    # typewriter
    roles = CONFIG["roles"]
    cw = FACES["m"].adv("a") * 28
    body += bk.T(X, 224, ">", 28, "m", C["tang"])
    tx0 = X + cw * 2
    N = len(roles)
    cdefs, cclips, ctexts = "", "", ""
    cur_stops = []
    SLOT = 100.0 / N
    for i, r in enumerate(roles):
        ln = len(r)
        Wd = ln * cw
        p0 = i * SLOT
        t = [(0, "width:0")] if i else [(0, f"width:{n(Wd)}px")]
        if i == 0:
            stops = [(0, f"width:{n(Wd)}px;animation-timing-function:step-end"), (p0 + SLOT * 0.78, f"width:{n(Wd)}px;animation-timing-function:steps({ln})"),
                     (p0 + SLOT * 0.96, "width:0"), (100, "width:0;animation-timing-function:steps(%d)" % ln)]
            # first role starts typed (final frame): loop = type again at the very end
            stops = [(0, f"width:{n(Wd)}px;animation-timing-function:step-end"),
                     (SLOT * 0.78, f"width:{n(Wd)}px;animation-timing-function:steps({ln})"),
                     (SLOT * 0.96, "width:0"),
                     (100 - SLOT * 0.36, f"width:0;animation-timing-function:steps({ln})"),
                     (100, f"width:{n(Wd)}px")]
        else:
            stops = [(0, "width:0"), (p0, f"width:0;animation-timing-function:steps({ln})"),
                     (p0 + SLOT * 0.36, f"width:{n(Wd)}px"), (p0 + SLOT * 0.78, f"width:{n(Wd)}px;animation-timing-function:steps({ln})"),
                     (p0 + SLOT * 0.96, "width:0"), (100, "width:0")]
        anim += kf(f"tw{i}", stops) + f".tw{i}{{animation:tw{i} {N * 5}s linear infinite}}"
        base_w = Wd if i == 0 else 0
        cclips += f'<clipPath id="twc{i}"><rect class="tw{i}" x="{n(tx0)}" y="196" width="{n(base_w)}" height="40"/></clipPath>'
        ctexts += f'<g clip-path="url(#twc{i})">' + bk.T(tx0, 224, r, 28, "m", C["butter"] if i % 2 == 0 else C["text"]) + "</g>"
    # cursor: one block that follows the active role
    cs = []
    r0 = len(roles[0]) * cw
    cs.append((0, f"transform:translateX({n(r0)}px);animation-timing-function:step-end"))
    cs.append((SLOT * 0.78, f"transform:translateX({n(r0)}px);animation-timing-function:steps({len(roles[0])})"))
    cs.append((SLOT * 0.96, "transform:translateX(0)"))
    for i in range(1, N):
        ln = len(roles[i])
        Wd = ln * cw
        p0 = i * SLOT
        cs.append((p0, f"transform:translateX(0);animation-timing-function:steps({ln})"))
        cs.append((p0 + SLOT * 0.36, f"transform:translateX({n(Wd)}px)"))
        cs.append((p0 + SLOT * 0.78, f"transform:translateX({n(Wd)}px);animation-timing-function:steps({ln})"))
        cs.append((p0 + SLOT * 0.96, "transform:translateX(0)"))
    cs.append((100 - SLOT * 0.36, f"transform:translateX(0);animation-timing-function:steps({len(roles[0])})"))
    cs.append((100, f"transform:translateX({n(r0)}px)"))
    cs.sort(key=lambda z: z[0])
    anim += kf("cur", cs) + f".cur{{animation:cur {N * 5}s linear infinite}}"
    anim += ".blink{animation:bl 1s steps(1) infinite}" + kf("bl", [(0, "opacity:1"), (50, "opacity:0"), (100, "opacity:1")])
    defs += cclips
    body += ctexts
    body += (f'<g class="cur" style="transform:translateX({n(r0)}px)"><rect class="blink" x="{n(tx0 + 2)}" y="200" width="{n(cw * .9)}" height="30" '
             f'rx="2" fill="{C["tang"]}"/></g>')

    # info lines
    rows = [(ico_pin, CONFIG["location"]), (ico_cap, CONFIG["college"]), (ico_book, "Learning: " + CONFIG["learning"])]
    for k, (ic, tx) in enumerate(rows):
        yy = 276 + k * 38
        body += ic(X, yy - 17, C["tang"]) + bk.T(X + 34, yy, tx, 21, "b5", C["text"] if k < 2 else C["butter"])

    # stats
    body += f'<line x1="{X}" y1="372" x2="{W - 40}" y2="372" stroke="{C["border"]}"/>'
    stats = [(fmt(D["followers"]), "followers", C["tang"]), (fmt(D["stars"]), "stars earned", C["butter"]),
             (fmt(D["repos"]), "repositories", C["sage"]), (fmt(D["total"]), "contributions · last year", C["blush"])]
    for k, (v, lab, col) in enumerate(stats):
        sx = X + k * 175 + (0 if k < 3 else 0)
        body += f'<g class="rise" style="animation-delay:{n(.15 * k + 1.2, 2)}s">' + bk.T(sx, 422, v, 42, "b8", col) + bk.T(sx, 446, lab, 12, "m", C["muted"]) + "</g>"
    anim += ".rise{animation:rise 14s ease-out infinite both}" + kf("rise", [(0, "transform:translateY(14px);opacity:0"), (4, "transform:none;opacity:1"),
                                                                              (88, "transform:none;opacity:1"), (95, "transform:translateY(-6px);opacity:0"), (100, "opacity:0")])
    body += sample_tag(bk, W, H, D["sample"], top=True)
    return document(W, H, body, bk, f"{CONFIG['name']} - GitHub profile header", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  2  ABOUT (chat app)
# ════════════════════════════════════════════════════════════════════════════
def rpath(x, y, w, h, tl, tr, br, bl):
    return (f"M{n(x + tl)} {n(y)} H{n(x + w - tr)} Q{n(x + w)} {n(y)} {n(x + w)} {n(y + tr)} V{n(y + h - br)} "
            f"Q{n(x + w)} {n(y + h)} {n(x + w - br)} {n(y + h)} H{n(x + bl)} Q{n(x)} {n(y + h)} {n(x)} {n(y + h - bl)} "
            f"V{n(y + tl)} Q{n(x)} {n(y)} {n(x + tl)} {n(y)}Z")


def card_about(D):
    W = 1280
    bk, css, anim, defs, body = Book(), "", "", "", ""
    chat = []
    for q, a in CONFIG["chat"]:
        chat += [("q", q), ("a", a)]
    # layout
    FS, LH, PADX, PADY = 20, 27, 22, 15
    y = 128
    items = []
    for kind, txt in chat:
        maxw = 520 if kind == "q" else 760
        lines = wrap(txt, FS, "b5", maxw)
        bw = max(tw(l, FS, "b5") for l in lines) + PADX * 2
        bh = len(lines) * LH + PADY * 2 - 4
        items.append((kind, lines, bw, bh, y))
        y += bh + 16
    H = int(y + 28)
    LOOP = 22.0
    T0, DT = 1.5, 2.15

    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    body += bk.T(W - 140, H - 40, "話", 300, "j", C["blush"], "middle", 'opacity=".045"')
    # header
    av = D["av"]
    defs += f'<clipPath id="mav"><circle cx="64" cy="58" r="24"/></clipPath>'
    body += f'<rect x="0" y="0" width="{W}" height="104" fill="{C["panel"]}"/><line x1="0" y1="104" x2="{W}" y2="104" stroke="{C["border"]}"/>'
    body += (f'<image href="data:image/jpeg;base64,{av["b64"]}" x="40" y="34" width="48" height="48" clip-path="url(#mav)"/>'
             f'<circle cx="64" cy="58" r="24" fill="none" stroke="{C["tang"]}" stroke-width="2"/>')
    body += f'<circle cx="84" cy="78" r="7.5" fill="{C["panel"]}"/><circle class="pulse" cx="84" cy="78" r="5.5" fill="{C["sage"]}"/>'
    nm = CONFIG["name"]
    body += bk.T(106, 52, nm, 24, "b8", C["text"])
    body += bk.T(106, 76, "online · usually replies in a commit", 14, "m", C["sage"])
    body += seal(bk, W - 96, 28, "話", 46, C["blush"])
    body += bk.T(W - 118, 62, "about.chat", 14, "m", C["muted"], "end")
    anim += (".pulse{animation:pu 1.8s ease-in-out infinite;transform-box:fill-box;transform-origin:center}"
             + kf("pu", [(0, "transform:scale(1);opacity:1"), (50, "transform:scale(1.5);opacity:.5"), (100, "transform:scale(1);opacity:1")]))

    # bubbles
    for i, (kind, lines, bw, bh, by) in enumerate(items):
        left = kind == "q"
        bx = 40 if left else W - 40 - bw
        t = T0 + DT * i
        fill = C["panel2"] if left else C["tang"]
        tc = C["text"] if left else C["ink"]
        stroke = f' stroke="{C["border"]}"' if left else ""
        corners = (18, 18, 18, 5) if left else (18, 18, 5, 18)
        g = f'<path d="{rpath(bx, by, bw, bh, *corners)}" fill="{fill}"{stroke}/>'
        for li, l in enumerate(lines):
            g += bk.T(bx + PADX, by + PADY + 20 + li * LH - 2, l, FS, "b5", tc)
        # keyframes: hidden → pop → hold → fade
        p = lambda s: pct(s, LOOP)
        hidden = "opacity:0;transform:translateY(12px) scale(.96)"
        anim += kf(f"b{i}", [(0, hidden), (p(t - .01), hidden), (p(t + .32), "opacity:1;transform:translateY(-2px) scale(1.02)"),
                             (p(t + .5), "opacity:1;transform:none"), (p(20.0), "opacity:1;transform:none"),
                             (p(21.0), hidden), (100, hidden)])
        ox = bx if left else bx + bw
        body += (f'<g class="bub" style="animation:b{i} {n(LOOP)}s ease-out infinite;transform-origin:{n(ox)}px {n(by + bh)}px">{g}</g>')
        # typing indicator
        tx = bx
        tyw, tyh = 66, 40
        tpx = 40 if left else W - 40 - tyw
        ty = by + (bh - tyh) / 2 if bh > tyh else by
        tg = (f'<path d="{rpath(tpx, ty, tyw, tyh, 18, 18, 18, 5) if left else rpath(tpx, ty, tyw, tyh, 18, 18, 5, 18)}" '
              f'fill="{C["panel2"] if left else mix(C["tang"], C["bg"], .35)}"{stroke if left else ""}/>')
        for k in range(3):
            tg += f'<circle class="dot" cx="{n(tpx + 20 + k * 13)}" cy="{n(ty + 20)}" r="4" fill="{C["muted"] if left else C["tang"]}" style="animation-delay:{n(k * .15, 2)}s"/>'
        anim += kf(f"ty{i}", [(0, "opacity:0"), (p(t - 1.3), "opacity:0"), (p(t - 1.25), "opacity:1"), (p(t - .04), "opacity:1"),
                              (p(t), "opacity:0"), (100, "opacity:0")])
        body += f'<g style="animation:ty{i} {n(LOOP)}s linear infinite;opacity:0">{tg}</g>'
    anim += ".dot{animation:dt .9s ease-in-out infinite;transform-box:fill-box;transform-origin:center}" + kf(
        "dt", [(0, "transform:translateY(0)"), (30, "transform:translateY(-6px)"), (60, "transform:translateY(0)"), (100, "transform:translateY(0)")])
    body += (f'<g opacity=".7"><rect x="40" y="{H - 24}" width="1" height="1" fill="none"/></g>')
    return document(W, H, body, bk, "About me - chat", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  3  TECH STACK (three SMIL-driven 3D rings)
# ════════════════════════════════════════════════════════════════════════════
def ball_defs():
    return (f'<radialGradient id="ballG" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#FFFFFF"/>'
            f'<stop offset=".35" stop-color="#F3ECDF"/><stop offset=".75" stop-color="#CFC5B5"/><stop offset="1" stop-color="#B7AD9E"/></radialGradient>'
            f'<radialGradient id="ballRim" cx=".5" cy=".5" r=".5"><stop offset=".7" stop-color="#3A2F22" stop-opacity="0"/>'
            f'<stop offset="1" stop-color="#3A2F22" stop-opacity=".4"/></radialGradient>'
            f'<radialGradient id="ballSh" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#000" stop-opacity=".5"/>'
            f'<stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>')


def ball(slug, r=21, shadow=True):
    col = on_cream(brand(slug))
    s = (f'<ellipse cx="2" cy="{r + 6}" rx="{r * 0.9}" ry="{r * 0.28}" fill="url(#ballSh)"/>' if shadow else "")
    s += (f'<circle r="{r}" fill="url(#ballG)"/><circle r="{r}" fill="url(#ballRim)"/>'
          f'{icon_c(slug, 0, 1, r * 1.08, col)}'
          f'<ellipse cx="{n(-r * .38)}" cy="{n(-r * .5)}" rx="{n(r * .36)}" ry="{n(r * .2)}" fill="#fff" fill-opacity=".85" '
          f'transform="rotate(-30 {n(-r * .38)} {n(-r * .5)})"/>')
    return s


def card_tech(D):
    W, H = 1280, 410
    bk, css, anim, defs, body = Book(), "", "", "", ""
    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    hd, _ = section_head(bk, 40, 62, "Tech Stack", "// 36 tools, 3 orbits", "技")
    body += hd
    body += bk.T(W - 130, 380, "技", 330, "j", C["blush"], "middle", 'opacity=".045"')
    defs += ball_defs()
    CY, A_, B_ = 262, 172, 64
    PER = 32.0
    STEPS = 36
    SAMPLES = [k / STEPS for k in range(STEPS + 1)]
    layer_back, layer_front = "", ""
    centers = [215, 640, 1065]
    tilts = [-9, 0, 9]
    dirs = [1, -1, 1]
    for ri, (title, ckey, slugs) in enumerate(CONFIG["rings"]):
        col = A(ckey)
        cxr, tilt, dr = centers[ri], tilts[ri], dirs[ri]
        for slug in slugs:
            defs += f'<g id="bl_{ri}_{slug}">{ball(slug)}</g>'
        # ring title + track
        body += bk.T(cxr, 148, title, 14, "m", col, "middle", ls=2.2)
        body += f'<g transform="rotate({tilt} {cxr} {CY})"><ellipse cx="{cxr}" cy="{CY}" rx="{A_}" ry="{B_}" fill="none" stroke="{col}" stroke-opacity=".28" stroke-dasharray="3 7"/>'
        body += f'<ellipse cx="{cxr}" cy="{CY + 30}" rx="{A_ - 14}" ry="{B_ - 10}" fill="{col}" fill-opacity=".05"/></g>'
        items_a, items_s = "", ""
        N = len(slugs)
        for k, slug in enumerate(slugs):
            th0 = math.tau * k / N
            tr, sc, op = [], [], []
            for f in SAMPLES:
                th = th0 + dr * math.tau * f
                x, y, d = cxr + A_ * math.cos(th), CY + B_ * math.sin(th), math.sin(th)
                tr.append(f"{n(x, 1)},{n(y, 1)}")
                sc.append(n(0.74 + 0.46 * (d + 1) / 2, 3))
                op.append(n(0.5 + 0.5 * (d + 1) / 2, 3))
            th = th0
            x, y, d = cxr + A_ * math.cos(th), CY + B_ * math.sin(th), math.sin(th)
            s0 = 0.74 + 0.46 * (d + 1) / 2
            o0 = 0.5 + 0.5 * (d + 1) / 2
            ref = f'<g transform="rotate({-tilt})"><use href="#bl_{ri}_{slug}"/></g>'
            items_a_one = (f'<g transform="translate({n(x, 1)} {n(y, 1)}) scale({n(s0, 3)})" opacity="{n(o0, 2)}">'
                           f'<animateTransform attributeName="transform" type="translate" values="{";".join(tr)}" dur="{n(PER)}s" repeatCount="indefinite"/>'
                           f'<animateTransform attributeName="transform" type="scale" additive="sum" values="{";".join(sc)}" dur="{n(PER)}s" repeatCount="indefinite"/>'
                           f'<animate attributeName="opacity" values="{";".join(op)}" dur="{n(PER)}s" repeatCount="indefinite"/>{ref}</g>')
            items_a += items_a_one
            items_s += (f'<g transform="translate({n(x, 1)} {n(y, 1)}) scale({n(s0, 3)})" opacity="{n(o0, 2)}">{ref}</g>')
        clip_b = f'<clipPath id="cb{ri}"><rect x="{cxr - A_ - 60}" y="{CY - B_ - 60}" width="{2 * A_ + 120}" height="{B_ + 60}"/></clipPath>'
        clip_f = f'<clipPath id="cf{ri}"><rect x="{cxr - A_ - 60}" y="{CY - 0.4}" width="{2 * A_ + 120}" height="{B_ + 90}"/></clipPath>'
        defs += clip_b + clip_f
        rot = f'transform="rotate({tilt} {cxr} {CY})"'
        layer_back += f'<g {rot}><g clip-path="url(#cb{ri})">{smil(items_a, items_s)}</g></g>'
        layer_front += f'<g {rot}><g clip-path="url(#cf{ri})">{smil(items_a, items_s)}</g></g>'
    body += layer_back + layer_front
    return document(W, H, body, bk, "Tech stack - three rotating rings", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  4a  GITHUB STATS: isometric bars + rank coin
# ════════════════════════════════════════════════════════════════════════════
def iso(ox, oy, u, v, h=0):
    return (ox + (u - v) * 0.866, oy + (u + v) * 0.5 - h)


def card_stats(D):
    W, H = 630, 470
    bk, css, anim, defs, body = Book(), "", "", "", ""
    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    hd, _ = section_head(bk, 28, 56, "GitHub Stats", None, "数")
    body += hd
    items = [("COMMITS", D["commits"]), ("PULL REQ", D["prs"]), ("ISSUES", D["issues"]),
             ("STARS", D["stars"]), ("REPOS", D["repos"]), ("FOLLOWERS", D["followers"])]
    vmax = max(v for _, v in items) or 1
    ox, oy, w, step = 122, 248, 34, 50
    HMAX = 112
    # floor
    fl = [iso(ox, oy, -22, -22), iso(ox, oy, 5 * step + w + 22, -22), iso(ox, oy, 5 * step + w + 22, w + 22), iso(ox, oy, -22, w + 22)]
    body += f'<polygon points="{" ".join(f"{n(x)},{n(y)}" for x, y in fl)}" fill="#141619" stroke="{C["border"]}"/>'
    for i in range(0, 6):
        a, b = iso(ox, oy, i * step - 8, -22), iso(ox, oy, i * step - 8, w + 22)
        body += f'<line x1="{n(a[0])}" y1="{n(a[1])}" x2="{n(b[0])}" y2="{n(b[1])}" stroke="{C["border"]}" stroke-opacity=".7"/>'
    LOOP = 12.0
    for i, (lab, v) in enumerate(items):
        col = ACCENTS[i % 4]
        top, left, right = lighten(col, .25), col, darken(col, .38)
        u0 = i * step
        hh = 14 + HMAX * math.log1p(v) / math.log1p(vmax)
        A0, B0, C0, D0 = iso(ox, oy, u0, 0), iso(ox, oy, u0 + w, 0), iso(ox, oy, u0 + w, w), iso(ox, oy, u0, w)

        def faces(h):
            lf = f"M{n(D0[0])},{n(D0[1])} L{n(C0[0])},{n(C0[1])} L{n(C0[0])},{n(C0[1] - h)} L{n(D0[0])},{n(D0[1] - h)}Z"
            rt = f"M{n(C0[0])},{n(C0[1])} L{n(B0[0])},{n(B0[1])} L{n(B0[0])},{n(B0[1] - h)} L{n(C0[0])},{n(C0[1] - h)}Z"
            tp = (f"M{n(A0[0])},{n(A0[1] - h)} L{n(B0[0])},{n(B0[1] - h)} L{n(C0[0])},{n(C0[1] - h)} L{n(D0[0])},{n(D0[1] - h)}Z")
            return lf, rt, tp

        t0 = 0.3 * i
        # SMIL: heights grow from the floor, staggered, hold, shrink at loop end
        kt = [0, (t0 + .01) / LOOP, (t0 + 1.4) / LOOP, 10.6 / LOOP, 11.3 / LOOP, 1]
        hs = [0.01, 0.01, hh, hh, 0.01, 0.01]
        kt = [n(k, 4) for k in kt]
        anim_b, st_b = "", ""
        for (face, fill) in zip(range(3), (left, right, top)):
            vals = ";".join(faces(h)[face] for h in hs)
            anim_b += (f'<path d="{faces(hs[0])[face]}" fill="{fill}"><animate attributeName="d" dur="{n(LOOP)}s" repeatCount="indefinite" '
                       f'keyTimes="{";".join(kt)}" values="{vals}" calcMode="spline" '
                       f'keySplines="0 0 1 1;0.2 0.9 0.3 1;0 0 1 1;0.6 0 0.8 0.4;0 0 1 1"/></path>')
            st_b += f'<path d="{faces(hh)[face]}" fill="{fill}"/>'
        body += smil(anim_b, st_b)
        # value label above top + name on the floor edge
        tx, ty = A0[0], A0[1] - hh - 8
        css += f".v{i}{{transform-box:fill-box;transform-origin:50% 100%}}"
        anim += (f".v{i}{{animation:vp{i} {n(LOOP)}s ease-out infinite;animation-delay:0s}}" +
                 kf(f"vp{i}", [(0, "opacity:0;transform:scale(.4) translateY(8px)"), (pct(t0 + 1.4, LOOP), "opacity:0;transform:scale(.4) translateY(8px)"),
                               (pct(t0 + 1.8, LOOP), "opacity:1;transform:scale(1.25)"), (pct(t0 + 2.1, LOOP), "opacity:1;transform:scale(1)"),
                               (pct(10.4, LOOP), "opacity:1;transform:scale(1)"), (pct(10.9, LOOP), "opacity:0;transform:scale(.6)"), (100, "opacity:0")]))
        body += f'<g class="v{i}">' + bk.T(tx, ty, fmt(v), 17, "b8", lighten(col, .15), "middle") + "</g>"
        body += bk.T(D0[0] - 8, D0[1] + 5, lab, 10.5, "m", C["muted"], "end", ls=1)
    # coin
    ccx, ccy, cr = 522, 235, 64
    defs += ball_defs()
    defs += (f'<linearGradient id="gold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFF0B0"/><stop offset=".45" stop-color="#E7B93C"/>'
             f'<stop offset="1" stop-color="#8E5F10"/></linearGradient>'
             f'<linearGradient id="gold2" x1="1" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFE48A"/><stop offset="1" stop-color="#B27B14"/></linearGradient>'
             f'<linearGradient id="goldEdge" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#7A520D"/><stop offset=".5" stop-color="#F2CB5A"/><stop offset="1" stop-color="#7A520D"/></linearGradient>'
             f'<clipPath id="coinc"><circle r="{cr - 4}"/></clipPath>'
             f'<linearGradient id="shine" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".6"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    rk = D["rank"]
    body += f'<ellipse cx="{ccx}" cy="{ccy + cr + 26}" rx="{cr * .85}" ry="12" fill="url(#ballSh)"/>' if False else ""
    body += f'<ellipse cx="{ccx}" cy="{ccy + cr + 22}" rx="{cr * .95}" ry="12" fill="url(#ballSh)"/>'

    def face(front):
        g = f'<circle cy="6" r="{cr}" fill="#6B470B"/><circle r="{cr}" fill="url(#gold)" stroke="#7A520D" stroke-width="2"/><circle r="{cr - 8}" fill="none" stroke="#7A520D" stroke-opacity=".55" stroke-width="2"/>'
        g += f'<circle r="{cr - 13}" fill="url(#gold2)" stroke="#FFF0B0" stroke-opacity=".6"/>'
        if front:
            fs = 62 if len(rk) == 1 else 50
            g += bk.T(1, 21, rk, fs, "b8", "#FFF3C4", "middle", 'opacity=".8"') + bk.T(0, 19, rk, fs, "b8", "#7A520D", "middle")
            g += bk.T(0, -34, "RANK", 11, "m", "#7A520D", "middle", ls=3)
        else:
            g += bk.T(1, 24, "桜", 66, "j", "#FFF3C4", "middle", 'opacity=".8"') + bk.T(0, 22, "桜", 66, "j", "#7A520D", "middle")
            g += bk.T(0, -34, "GITHUB", 11, "m", "#7A520D", "middle", ls=3)
        g += (f'<g clip-path="url(#coinc)"><polygon class="shn" points="-90,-80 -60,-80 -10,80 -40,80" fill="url(#shine)"/></g>')
        return g

    FL = 12.0
    body += (f'<g transform="translate({ccx} {ccy})"><g class="cfloat"><g class="cfront" style="transform-box:view-box">{face(True)}</g>'
             f'<g class="cback">{face(False)}</g><rect class="cedge" x="-6" y="{-cr}" width="12" height="{2 * cr}" rx="5" fill="url(#goldEdge)" opacity="0"/></g></g>')
    css += ".cfront,.cback,.cedge,.cfloat{transform-box:fill-box;transform-origin:center}.cback{transform:scaleX(0)}"
    sx = lambda a: f"transform:scaleX({a})"
    anim += (f".cfront{{animation:cf {n(FL)}s ease-in-out infinite}}.cback{{animation:cb {n(FL)}s ease-in-out infinite}}.cedge{{animation:ce {n(FL)}s ease-in-out infinite}}"
             f".cfloat{{animation:flo 4s ease-in-out infinite}}.shn{{animation:shn 6s ease-in-out infinite}}"
             + kf("cf", [(0, sx(1)), (40, sx(1)), (46, sx(0)), (95, sx(0)), (100, sx(1))])
             + kf("cb", [(0, sx(0)), (46, sx(0)), (52, sx(1)), (90, sx(1)), (95, sx(0)), (100, sx(0))])
             + kf("ce", [(0, "opacity:0"), (42, "opacity:0"), (46, "opacity:1"), (50, "opacity:0"), (90, "opacity:0"), (95, "opacity:1"), (99, "opacity:0"), (100, "opacity:0")])
             + kf("flo", [(0, "translate:0 0"), (50, "translate:0 -5px"), (100, "translate:0 0")])
             + kf("shn", [(0, "transform:translateX(-40px)"), (55, "transform:translateX(-40px)"), (80, "transform:translateX(130px)"), (100, "transform:translateX(130px)")]))
    body += bk.T(ccx, ccy + cr + 52, f"Rank {rk}", 20, "b8", C["butter"], "middle")
    body += bk.T(ccx, ccy + cr + 72, f"top {n(max(1, D['percentile']), 0)}% · est.", 12, "m", C["muted"], "middle")
    body += sample_tag(bk, W, H, D["sample"])
    return document(W, H, body, bk, "GitHub stats - 3D bars and rank coin", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  4b  MOST USED LANGUAGES: tilted 3D donut
# ════════════════════════════════════════════════════════════════════════════
LANG_COLS = [C["tang"], C["butter"], C["sage"], C["blush"], "#D9C7A6", "#B7745A"]


def card_langs(D):
    W, H = 630, 450
    bk, css, anim, defs, body = Book(), "", "", "", ""
    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    hd, _ = section_head(bk, 28, 56, "Most Used Languages", None, "語", C["sage"])
    body += hd
    L = D["langpct"][:5]
    rest = sum(p for _, p, _ in D["langpct"][5:])
    if rest > 0.4:
        L.append(("Other", rest, "#7A8F9E"))
    tot = sum(p for _, p, _ in L) or 1
    L = [(nm, p / tot * 100, LANG_COLS[i % len(LANG_COLS)]) for i, (nm, p, _) in enumerate(L)]
    cx, cy, Rx, Ry, ri, DEP = 205, 205, 150, 74, 0.52, 28
    Rix, Riy = Rx * ri, Ry * ri

    def P(th, rx, ry, dy=0):
        return cx + rx * math.cos(th), cy + ry * math.sin(th) + dy

    th = -math.pi / 2
    segs = []
    for nm, p, col in L:
        a = p / 100 * math.tau
        segs.append((nm, p, col, th, th + a - (0.012 if len(L) > 1 else 0)))
        th += a
    order = sorted(range(len(segs)), key=lambda i: math.sin((segs[i][3] + segs[i][4]) / 2))
    LOOP = 12.0
    out = ""
    for rank, i in enumerate(order):
        nm, p, col, a0, a1 = segs[i]
        g = ""
        # inner wall (visible on the back half, sin<0)
        b0, b1 = max(a0, -math.pi), min(a1, 0.0)
        # normalise to [-pi, 0] window; segments live in [-pi/2, 3pi/2]
        def clip(lo, hi):
            x0, x1 = max(a0, lo), min(a1, hi)
            return (x0, x1) if x1 - x0 > 1e-4 else None
        inner = [c for c in (clip(math.pi, math.tau), clip(-math.pi / 2, 0)) if c]
        for (x0, x1) in inner:
            pa, pb = P(x0, Rix, Riy), P(x1, Rix, Riy)
            g += (f'<path d="M{n(pa[0])},{n(pa[1])} A{n(Rix)},{n(Riy)} 0 0 1 {n(pb[0])},{n(pb[1])} L{n(pb[0])},{n(pb[1] + DEP)} '
                  f'A{n(Rix)},{n(Riy)} 0 0 0 {n(pa[0])},{n(pa[1] + DEP)}Z" fill="{darken(col, .62)}"/>')
        # top face
        o0, o1 = P(a0, Rx, Ry), P(a1, Rx, Ry)
        i1, i0 = P(a1, Rix, Riy), P(a0, Rix, Riy)
        large = 1 if (a1 - a0) > math.pi else 0
        top = (f'M{n(o0[0])},{n(o0[1])} A{n(Rx)},{n(Ry)} 0 {large} 1 {n(o1[0])},{n(o1[1])} L{n(i1[0])},{n(i1[1])} '
               f'A{n(Rix)},{n(Riy)} 0 {large} 0 {n(i0[0])},{n(i0[1])}Z')
        # outer wall (front half: angle in [0, pi])
        fr = clip(0, math.pi)
        if fr:
            x0, x1 = fr
            pa, pb = P(x0, Rx, Ry), P(x1, Rx, Ry)
            wl = (f'<path d="M{n(pa[0])},{n(pa[1])} A{n(Rx)},{n(Ry)} 0 0 1 {n(pb[0])},{n(pb[1])} L{n(pb[0])},{n(pb[1] + DEP)} '
                  f'A{n(Rx)},{n(Ry)} 0 0 0 {n(pa[0])},{n(pa[1] + DEP)}Z" fill="{darken(col, .42)}"/>')
            g += wl
        # inner front wall edge hint
        g += f'<path d="{top}" fill="{col}"/>'
        g += f'<path d="{top}" fill="none" stroke="{lighten(col, .35)}" stroke-opacity=".55" stroke-width="1"/>'
        d_ = 0.35 * rank + 0.2
        top_one = rank == len(order) - 1 and False
        is_top = i == 0
        inner_g = f'<g class="sl{i}b">{g}</g>' if is_top else g
        out += f'<g class="slc" style="animation-delay:{n(d_, 2)}s">{inner_g}</g>'
        if is_top:
            anim += (f".sl{i}b{{animation:lift {n(LOOP)}s ease-in-out infinite}}" +
                     kf("lift", [(0, "transform:none"), (52, "transform:none"), (58, "transform:translateY(-16px)"), (72, "transform:translateY(-16px)"),
                                 (78, "transform:none"), (100, "transform:none")]))
    anim += (f".slc{{animation:drop {n(LOOP)}s cubic-bezier(.3,.7,.3,1) infinite both}}" +
             kf("drop", [(0, "transform:translateY(-110px);opacity:0"), (6, "transform:translateY(6px);opacity:1"), (8, "transform:none;opacity:1"),
                         (88, "transform:none;opacity:1"), (96, "transform:translateY(-40px);opacity:0"), (100, "transform:translateY(-110px);opacity:0")]))
    body += f'<ellipse cx="{cx}" cy="{cy + DEP + 6}" rx="{Rx + 10}" ry="{Ry + 6}" fill="#000" fill-opacity=".28"/>'
    body += out
    body += bk.T(cx, cy + 5, L[0][0], 17, "b8", C["text"], "middle") + bk.T(cx, cy + 24, f"{n(L[0][1], 1)}%", 13, "m", C["muted"], "middle")
    # legend
    lx, ly = 392, 150
    for k, (nm, p, col) in enumerate(L):
        yy = ly + k * 44
        body += f'<rect x="{lx}" y="{yy - 13}" width="14" height="14" rx="4" fill="{col}"/>'
        body += bk.T(lx + 26, yy, nm, 16, "b7", C["text"])
        body += bk.T(W - 28, yy, f"{n(p, 1)}%", 15, "m", C["muted"], "end")
        body += (f'<rect x="{lx + 26}" y="{yy + 8}" width="{W - 28 - lx - 26}" height="4" rx="2" fill="{C["panel2"]}"/>'
                 f'<rect x="{lx + 26}" y="{yy + 8}" width="{n((W - 28 - lx - 26) * p / 100)}" height="4" rx="2" fill="{col}"/>')
    body += sample_tag(bk, W, H, D["sample"])
    return document(W, H, body, bk, "Most used languages - 3D donut", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  5  STREAK
# ════════════════════════════════════════════════════════════════════════════
def dstr(d, year=True):
    if d is None:
        return "-"
    return d.strftime("%b %-d, %Y" if year else "%b %-d")


FLAME = "M12 1.5 C12.6 5 16.8 7.6 16.8 12.6 A4.8 4.8 0 0 1 12 17.4 A4.8 4.8 0 0 1 7.2 12.6 C7.2 10.6 8 9.2 9 8.2 C9.2 9.8 10 10.6 10.9 10.8 C10.4 7 10.6 4 12 1.5Z"
FLAME_IN = "M12 17.4 A2.7 2.7 0 0 1 9.3 14.7 C9.3 13 10.6 12.2 11.2 10.8 C11.8 12 14.7 12.8 14.7 14.7 A2.7 2.7 0 0 1 12 17.4Z"


def card_streak(D):
    W, H = 1280, 300
    bk, css, anim, defs, body = Book(), "", "", "", ""
    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    hd, _ = section_head(bk, 40, 56, "Contribution Streak", None, "継", C["butter"])
    body += hd
    body += bk.T(W - 40, 50, "継続は力なり", 18, "j", C["muted"], "end", 'opacity=".8"')
    for x in (426, 853):
        body += f'<line x1="{x}" y1="92" x2="{x}" y2="{H - 34}" stroke="{C["border"]}"/>'
    cur, cs, ce = D["streak"]
    lg, ls_, le = D["longest"]
    # column 1
    c1 = 213
    body += f'<g class="rise" style="animation-delay:.1s">' + bk.T(c1, 190, fmt(D["total"]), 66, "b8", C["tang"], "middle")
    body += bk.T(c1, 232, "Total Contributions", 19, "b7", C["text"], "middle")
    body += bk.T(c1, 256, f"{dstr(D['first'])} - {dstr(D['last'])}", 12.5, "m", C["muted"], "middle") + "</g>"
    # column 2: progress ring + flame
    c2, cy2, rr = 640, 154, 62
    circ = 2 * math.pi * rr
    prog = min(1.0, cur / lg) if lg else 0
    defs += (f'<linearGradient id="stkG" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{C["butter"]}"/>'
             f'<stop offset="1" stop-color="{C["tang"]}"/></linearGradient>'
             f'<linearGradient id="flG" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="{C["tang"]}"/><stop offset="1" stop-color="{C["butter"]}"/></linearGradient>')
    body += f'<circle cx="{c2}" cy="{cy2}" r="{rr}" fill="none" stroke="{C["panel2"]}" stroke-width="9"/>'
    body += (f'<circle class="arc" cx="{c2}" cy="{cy2}" r="{rr}" fill="none" stroke="url(#stkG)" stroke-width="9" stroke-linecap="round" '
             f'stroke-dasharray="{n(circ)}" stroke-dashoffset="{n(circ * (1 - prog))}" transform="rotate(-90 {c2} {cy2})"/>')
    anim += (".arc{animation:arc 9s ease-out infinite}" +
             kf("arc", [(0, f"stroke-dashoffset:{n(circ)}"), (18, f"stroke-dashoffset:{n(circ * (1 - prog))}"),
                        (92, f"stroke-dashoffset:{n(circ * (1 - prog))}"), (100, f"stroke-dashoffset:{n(circ)}")]))
    body += (f'<g transform="translate({c2 - 19} {cy2 - 60}) scale(1.6)"><g class="flame"><path d="{FLAME}" fill="url(#flG)"/>'
             f'<path class="fin" d="{FLAME_IN}" fill="{C["butter"]}" fill-opacity=".9"/></g></g>')
    css += ".flame{transform-box:fill-box;transform-origin:50% 100%}.fin{transform-box:fill-box;transform-origin:50% 100%}"
    anim += (".flame{animation:fk 1.3s ease-in-out infinite}.fin{animation:fk2 .9s ease-in-out infinite}" +
             kf("fk", [(0, "transform:scale(1,1) skewX(0)"), (25, "transform:scale(.96,1.08) skewX(-4deg)"), (50, "transform:scale(1.04,.95) skewX(3deg)"),
                       (75, "transform:scale(.97,1.06) skewX(-2deg)"), (100, "transform:scale(1,1) skewX(0)")]) +
             kf("fk2", [(0, "transform:scale(1)"), (50, "transform:scale(.8,.9)"), (100, "transform:scale(1)")]))
    body += bk.T(c2, cy2 + 24, fmt(cur), 46, "b8", C["text"], "middle")
    body += bk.T(c2, cy2 + 6 + 0, "", 1, "b5")
    body += f'<g class="rise" style="animation-delay:.3s">' + bk.T(c2, 244, "Current Streak", 19, "b7", C["text"], "middle")
    rng_txt = f"{dstr(cs, False)} - {dstr(ce)}" if cur else "start one today"
    body += bk.T(c2, 266, rng_txt, 12.5, "m", C["muted"], "middle") + "</g>"
    # column 3
    c3 = 1066
    body += f'<g class="rise" style="animation-delay:.5s">' + bk.T(c3, 190, fmt(lg), 66, "b8", C["sage"], "middle")
    body += bk.T(c3, 232, "Longest Streak", 19, "b7", C["text"], "middle")
    body += bk.T(c3, 256, f"{dstr(ls_, False)} - {dstr(le)}" if lg else "-", 12.5, "m", C["muted"], "middle") + "</g>"
    body += bk.T(c1 + 118, 150, "days" if False else "", 1, "b5")
    anim += (".rise{animation:rise 9s ease-out infinite both}" +
             kf("rise", [(0, "transform:translateY(14px);opacity:0"), (8, "transform:none;opacity:1"), (92, "transform:none;opacity:1"),
                         (98, "transform:translateY(-6px);opacity:0"), (100, "opacity:0")]))
    body += bk.T(c2 + 78, cy2 + 24, "days", 13, "m", C["muted"], "start") if False else ""
    body += sample_tag(bk, W, H, D["sample"])
    return document(W, H, body, bk, "Contribution streak", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  6  CONTRIBUTION TETRIS
# ════════════════════════════════════════════════════════════════════════════
def card_tetris(D):
    W = 1280
    grid = D["grid"]
    cols = len(grid)
    PITCH = min(22.0, (W - 60 - 40) / cols)
    CELL = PITCH - 4
    x0, y0 = 60, 172
    H = 412
    bk, css, anim, defs, body = Book(), "", "", "", ""
    LOOP = 16.0
    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    hd, _ = section_head(bk, 40, 52, "Contribution Tetris", None, "積", C["tang"])
    body += hd
    body += bk.T(W - 40, 50, f"{fmt(D['total'])} contributions in the last year", 14, "m", C["muted"], "end")
    lv = level_fn([c[1] for col in grid for c in col if c])
    # crane structure
    rail_y = 82
    body += f'<rect x="30" y="{rail_y}" width="{W - 60}" height="8" rx="3" fill="#2A2D33"/>'
    for k in range(0, W - 60, 24):
        body += f'<line x1="{30 + k}" y1="{rail_y + 8}" x2="{42 + k}" y2="{rail_y}" stroke="#3A3E45"/>'
    for lx in (38, W - 38):
        body += f'<rect x="{lx - 3}" y="{rail_y}" width="6" height="{y0 + 7 * PITCH - rail_y + 4}" fill="#23262B"/>'
        for yy in range(int(rail_y + 12), int(y0 + 7 * PITCH), 34):
            body += f'<line x1="{lx - 3}" y1="{yy}" x2="{lx + 3}" y2="{yy + 20}" stroke="#34383F"/>'
    # weekday + month labels
    for r, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        body += bk.T(x0 - 10, y0 + r * PITCH + CELL * .75, lab, 11, "m", C["muted"], "end")
    last_c, labels = -9, []
    prev_m = None
    for c, col in enumerate(grid):
        first = next((x for x in col if x), None)
        if not first:
            continue
        m = first[0].month
        if m != prev_m:
            if c - last_c >= 3 or not labels:
                labels.append((c, first[0].strftime("%b")))
                last_c = c
            prev_m = m
    for c, lab in labels:
        body += bk.T(x0 + c * PITCH, y0 - 12, lab, 11.5, "m", C["muted"])
    # cells
    t0s = [0.6 + c * 0.105 for c in range(cols)]
    cells = ""
    claw_y = 132
    for c, col in enumerate(grid):
        for r, cell in enumerate(col):
            if not cell:
                continue
            d_, cnt = cell
            cells += (f'<rect class="c k{c} r{r}" x="{n(x0 + c * PITCH)}" y="{n(y0 + r * PITCH)}" width="{n(CELL)}" height="{n(CELL)}" '
                      f'rx="4" fill="{HEAT[lv(cnt)]}"/>')
    css += ".c{transform-box:fill-box;transform-origin:center}"
    rows_css = "".join(f".r{r}{{animation-delay:{n((6 - r) * .035, 3)}s;--fy:{n(claw_y - (y0 + r * PITCH))}px}}" for r in range(7))
    anim += (f".c{{animation-duration:{n(LOOP)}s;animation-iteration-count:infinite;animation-timing-function:linear;animation-fill-mode:both}}" + rows_css)
    p = lambda s: pct(s, LOOP)
    for c in range(cols):
        t0 = t0s[c]
        hid = "opacity:0;translate:0 var(--fy);scale:1"
        stops = [(0, hid), (p(t0 - .02), hid),
                 (p(t0), "opacity:1;translate:0 var(--fy);animation-timing-function:cubic-bezier(.55,0,1,.45)"),
                 (p(t0 + .5), "translate:0 0;animation-timing-function:ease-out"),
                 (p(t0 + .6), "translate:0 -7px;animation-timing-function:ease-in"),
                 (p(t0 + .72), "translate:0 0;animation-timing-function:ease-out"),
                 (p(t0 + .8), "translate:0 -2.5px;animation-timing-function:ease-in"),
                 (p(t0 + .88), "translate:0 0"),
                 (p(12.0), "opacity:1;translate:0 0;scale:1"),
                 (p(12.7), "opacity:1;scale:1.38"),
                 (p(13.5), "opacity:0;scale:0"), (100, "opacity:0;scale:0")]
        anim += kf(f"col{c}", stops) + f".k{c}{{animation-name:col{c}}}"
    body += f'<g id="board">{cells}</g>'
    # light sweep through the squares (mask)
    defs += (f'<pattern id="cellpat" x="{x0}" y="{y0}" width="{n(PITCH)}" height="{n(PITCH)}" patternUnits="userSpaceOnUse">'
             f'<rect width="{n(CELL)}" height="{n(CELL)}" rx="4" fill="#fff"/></pattern>'
             f'<mask id="gmask" maskUnits="userSpaceOnUse" x="{x0}" y="{y0}" width="{n(cols * PITCH)}" height="{n(7 * PITCH)}">'
             f'<rect x="{x0}" y="{y0}" width="{n(cols * PITCH)}" height="{n(7 * PITCH)}" fill="url(#cellpat)"/></mask>'
             f'<linearGradient id="swG" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
             f'<stop offset=".5" stop-color="#fff" stop-opacity=".5"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    band = f"{x0 - 120},{y0 - 4} {x0 - 40},{y0 - 4} {x0 - 80},{y0 + 7 * PITCH + 4} {x0 - 160},{y0 + 7 * PITCH + 4}"
    body += f'<g mask="url(#gmask)"><polygon class="sweep" points="{band}" fill="url(#swG)" opacity="0"/></g>'
    anim += (".sweep{animation:sw %ss linear infinite}" % n(LOOP) +
             kf("sw", [(0, "transform:translateX(0);opacity:0"), (p(7.0), "transform:translateX(0);opacity:1"),
                       (p(10.2), f"transform:translateX({n(cols * PITCH + 260)}px);opacity:1"), (p(10.3), "opacity:0"), (100, "opacity:0")]))
    # busiest day tooltip + today pulse
    bd, bc = D["busiest"]
    pos = {}
    for c, col in enumerate(grid):
        for r, cell in enumerate(col):
            if cell:
                pos[cell[0]] = (c, r)
    win = lambda a, b: kf  # placeholder to keep names short
    show = kf("show", [(0, "opacity:0"), (p(6.6), "opacity:0"), (p(7.2), "opacity:1"), (p(12.0), "opacity:1"), (p(12.5), "opacity:0"), (100, "opacity:0")])
    anim += show
    if bd in pos and bc > 0:
        c, r = pos[bd]
        txt = f"{fmt(bc)} contributions  ·  {dstr(bd, False)}"
        tw_ = tw(txt, 12, "m") + 24
        cx_ = x0 + c * PITCH + CELL / 2
        bx = max(x0, min(W - 40 - tw_, cx_ - tw_ / 2))
        if r >= 2:
            ty = y0 + r * PITCH - 40
            tail = f"M{n(cx_ - 6)} {n(ty + 28)} L{n(cx_)} {n(ty + 35)} L{n(cx_ + 6)} {n(ty + 28)}Z"
        else:
            ty = y0 + r * PITCH + CELL + 12
            tail = f"M{n(cx_ - 6)} {n(ty)} L{n(cx_)} {n(ty - 7)} L{n(cx_ + 6)} {n(ty)}Z"
        body += (f'<g class="tip"><rect x="{n(bx)}" y="{n(ty)}" width="{n(tw_)}" height="28" rx="8" fill="{C["butter"]}"/>'
                 f'<path d="{tail}" fill="{C["butter"]}"/>' + bk.T(bx + tw_ / 2, ty + 18.5, txt, 12, "m", C["ink"], "middle") + "</g>")
        body += (f'<rect x="{n(x0 + c * PITCH - 2)}" y="{n(y0 + r * PITCH - 2)}" width="{n(CELL + 4)}" height="{n(CELL + 4)}" rx="6" fill="none" '
                 f'stroke="{C["butter"]}" stroke-width="2" class="tip"/>')
    anim += ".tip{animation:show %ss linear infinite}" % n(LOOP)
    lastc = max(c for c, col in enumerate(grid) if any(col))
    lr = max(r for r, x in enumerate(grid[lastc]) if x)
    body += (f'<g class="tip"><rect class="pls" x="{n(x0 + lastc * PITCH - 1)}" y="{n(y0 + lr * PITCH - 1)}" width="{n(CELL + 2)}" height="{n(CELL + 2)}" '
             f'rx="5" fill="none" stroke="{C["tang"]}" stroke-width="2"/></g>')
    css += ".pls{transform-box:fill-box;transform-origin:center}"
    anim += ".pls{animation:pls 1.5s ease-out infinite}" + kf("pls", [(0, "transform:scale(1);opacity:1"), (100, "transform:scale(1.9);opacity:0")])
    # crane (trolley + cable + claw + held block) - drawn last so it floats above
    span = (cols - 1) * PITCH
    cx0 = x0 + CELL / 2
    crane = (f'<line x1="{n(cx0)}" y1="{rail_y + 12}" x2="{n(cx0)}" y2="{claw_y - 22}" stroke="#6A6F78" stroke-width="2"/>'
             f'<rect x="{n(cx0 - 22)}" y="{rail_y - 6}" width="44" height="18" rx="4" fill="{C["butter"]}"/>'
             f'<rect x="{n(cx0 - 16)}" y="{rail_y - 2}" width="12" height="7" rx="2" fill="{C["ink"]}" fill-opacity=".75"/>'
             f'<circle cx="{n(cx0 - 14)}" cy="{rail_y + 14}" r="3" fill="#2A2D33"/><circle cx="{n(cx0 + 14)}" cy="{rail_y + 14}" r="3" fill="#2A2D33"/>'
             f'<rect x="{n(cx0 - 9)}" y="{claw_y - 22}" width="18" height="9" rx="3" fill="{C["butter"]}"/>'
             f'<path d="M{n(cx0 - 9)} {claw_y - 14} L{n(cx0 - 12)} {claw_y - 2} L{n(cx0 - 9.5)} {claw_y + 3}" fill="none" stroke="{C["butter"]}" stroke-width="2.4" stroke-linecap="round"/>'
             f'<path d="M{n(cx0 + 9)} {claw_y - 14} L{n(cx0 + 12)} {claw_y - 2} L{n(cx0 + 9.5)} {claw_y + 3}" fill="none" stroke="{C["butter"]}" stroke-width="2.4" stroke-linecap="round"/>'
             f'<rect class="held" x="{n(cx0 - CELL / 2)}" y="{claw_y - 8}" width="{n(CELL)}" height="{n(CELL)}" rx="4" fill="{C["sage"]}"/>')
    body += f'<g class="crane" style="transform:translateX({n(span)}px)">{crane}</g>'
    anim += (".crane{animation:cr %ss linear infinite}" % n(LOOP) +
             kf("cr", [(0, "transform:translateX(0);animation-timing-function:linear"), (p(t0s[0]), "transform:translateX(0);animation-timing-function:linear"),
                       (p(t0s[-1]), f"transform:translateX({n(span)}px)"), (p(12.6), f"transform:translateX({n(span)}px);animation-timing-function:ease-in-out"),
                       (p(15.4), "transform:translateX(0)"), (100, "transform:translateX(0)")]) +
             ".held{animation:held %ss linear infinite}" % n(LOOP) +
             kf("held", [(0, "opacity:1"), (p(12.0), "opacity:1"), (p(12.7), "opacity:0"), (p(14.6), "opacity:0"), (p(15.2), "opacity:1"), (100, "opacity:1")]))
    # legend
    lx = W - 40 - (6 * (CELL + 4)) - 90
    ly = y0 + 7 * PITCH + 24
    body += bk.T(lx, ly + CELL * .72, "Less", 12, "m", C["muted"], "end")
    for k in range(6):
        body += f'<rect x="{n(lx + 10 + k * (CELL + 4))}" y="{n(ly)}" width="{n(CELL)}" height="{n(CELL)}" rx="4" fill="{HEAT[k]}"/>'
    body += bk.T(lx + 18 + 6 * (CELL + 4), ly + CELL * .72, "More", 12, "m", C["muted"])
    body += bk.T(x0, ly + CELL * .72, "every day is a block - keep stacking", 12, "m", C["muted"], extra='opacity=".7"')
    body += sample_tag(bk, W, H, D["sample"])
    return document(W, H, body, bk, "Contribution Tetris - last year of contributions", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  7  CONTRIBUTION ACTIVITY (3D ribbon, last 60 days)
# ════════════════════════════════════════════════════════════════════════════
def card_activity(D):
    W, H = 1280, 430
    bk, css, anim, defs, body = Book(), "", "", "", ""
    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    hd, _ = section_head(bk, 40, 56, "Contribution Activity", "last 60 days", "動", C["blush"])
    body += hd
    days = D["last60"][-60:]
    N = len(days)
    cnts = [c for _, c in days]
    mx = max(cnts) or 1
    HM = 150
    hs = [4 + HM * (c / mx) ** 0.9 for c in cnts]
    X0, DX, OY = 130, 17.0, 336
    VX, VY = 30, 18

    def P(i, v, h=0):
        return X0 + i * DX + v * VX, OY - v * VY - h

    fmtp = lambda pts: " ".join(f"{n(x)},{n(y)}" for x, y in pts)
    # floor plate + isometric-style grid
    fl = [P(-2, -.9), P(N + 1, -.9), P(N + 1, 1.9), P(-2, 1.9)]
    body += f'<polygon points="{fmtp(fl)}" fill="#141619" stroke="{C["border"]}"/>'
    for v in (-.9, 0, 1, 1.9):
        a, b = P(-2, v), P(N + 1, v)
        body += f'<line x1="{n(a[0])}" y1="{n(a[1])}" x2="{n(b[0])}" y2="{n(b[1])}" stroke="{C["border"]}" stroke-opacity=".8"/>'
    for i in range(-2, N + 2, 5):
        a, b = P(i, -.9), P(i, 1.9)
        body += f'<line x1="{n(a[0])}" y1="{n(a[1])}" x2="{n(b[0])}" y2="{n(b[1])}" stroke="{C["border"]}" stroke-opacity=".6"/>'
    for i in range(0, N, 10):
        a = P(i, -.9)
        body += bk.T(a[0], a[1] + 18, dstr(days[i][0], False), 11, "m", C["muted"], "middle")
    body += bk.T(P(N - 1, -.9)[0], P(N - 1, -.9)[1] + 18, dstr(days[-1][0], False), 11, "m", C["muted"], "middle")
    defs += (f'<linearGradient id="frG" gradientUnits="userSpaceOnUse" x1="0" y1="{OY - HM - 10}" x2="0" y2="{OY}">'
             f'<stop offset="0" stop-color="{C["tang"]}"/><stop offset="1" stop-color="#7A3B14"/></linearGradient>')
    # ribbon
    rib = ""
    front = [P(i, 0, hs[i]) for i in range(N)]
    rib += f'<polygon points="{fmtp(front + [P(N - 1, 0, 0), P(0, 0, 0)])}" fill="url(#frG)"/>'
    cap = [P(N - 1, 0, hs[-1]), P(N - 1, 1, hs[-1]), P(N - 1, 1, 0), P(N - 1, 0, 0)]
    rib += f'<polygon points="{fmtp(cap)}" fill="#8A4216"/>'
    for i in range(N - 1):
        ratio = ((hs[i] + hs[i + 1]) / 2 - 4) / HM
        col = mix(C["butter"], C["tang"], min(1, ratio * 1.15))
        q = [P(i, 0, hs[i]), P(i + 1, 0, hs[i + 1]), P(i + 1, 1, hs[i + 1]), P(i, 1, hs[i])]
        rib += f'<polygon points="{fmtp(q)}" fill="{col}" stroke="{col}" stroke-width=".6" stroke-linejoin="round"/>'
    body += f'<g class="rib" style="transform-origin:{W // 2}px {OY}px">{rib}</g>'
    css += ""
    anim += (".rib{animation:rib 14s cubic-bezier(.2,.8,.2,1) infinite}" +
             kf("rib", [(0, "transform:scaleY(0)"), (4, "transform:scaleY(0)"), (16, "transform:scaleY(1.04)"), (19, "transform:scaleY(1)"),
                        (88, "transform:scaleY(1)"), (95, "transform:scaleY(0)"), (100, "transform:scaleY(0)")]))
    # ridge dot (SMIL) + peak tag
    pk = max(range(N), key=lambda i: hs[i])
    ridge = [P(i, .5, hs[i]) for i in range(N)]
    path = "M" + " L".join(f"{n(x)},{n(y)}" for x, y in ridge)
    dot_a = (f'<g class="dotg"><circle r="11" fill="{C["butter"]}" fill-opacity=".25"/><circle r="5" fill="#fff"/>'
             f'<animateMotion dur="14s" repeatCount="indefinite" path="{path}" keyTimes="0;.19;.86;1" keyPoints="0;0;1;1" calcMode="linear"/></g>')
    dot_s = (f'<g transform="translate({n(ridge[pk][0])} {n(ridge[pk][1])})"><circle r="11" fill="{C["butter"]}" fill-opacity=".25"/><circle r="5" fill="#fff"/></g>')
    body += smil(dot_a, dot_s)
    anim += ".dotg{animation:dg 14s linear infinite}" + kf("dg", [(0, "opacity:0"), (17, "opacity:0"), (19, "opacity:1"), (86, "opacity:1"), (90, "opacity:0"), (100, "opacity:0")])
    px, py = P(pk, .5, hs[pk])
    txt = f"peak  ·  {fmt(cnts[pk])}  ·  {dstr(days[pk][0], False)}"
    tw_ = tw(txt, 12.5, "m") + 26
    tx = max(60, min(W - 60 - tw_, px - tw_ / 2))
    body += (f'<g class="pk"><line x1="{n(px)}" y1="{n(py - 8)}" x2="{n(px)}" y2="{n(py - 24)}" stroke="{C["butter"]}" stroke-width="1.5" stroke-dasharray="3 3"/>'
             f'<rect x="{n(tx)}" y="{n(py - 54)}" width="{n(tw_)}" height="30" rx="9" fill="{C["butter"]}"/>'
             + bk.T(tx + tw_ / 2, py - 34, txt, 12.5, "m", C["ink"], "middle") + "</g>")
    anim += ".pk{animation:pk 14s ease-out infinite}" + kf("pk", [(0, "opacity:0;transform:translateY(12px)"), (17, "opacity:0;transform:translateY(12px)"),
                                                               (22, "opacity:1;transform:none"), (88, "opacity:1;transform:none"), (94, "opacity:0"), (100, "opacity:0")])
    tot = sum(cnts)
    body += bk.T(W - 40, 50, f"{fmt(tot)} contributions  ·  avg {n(tot / max(N, 1), 1)} / day  ·  {sum(1 for c in cnts if c)} active days", 14, "m", C["muted"], "end")
    body += sample_tag(bk, W, H, D["sample"])
    return document(W, H, body, bk, "Contribution activity - last 60 days", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  8  TROPHY CABINET
# ════════════════════════════════════════════════════════════════════════════
METALS = {
    "GOLD": ["#6B4A0F", "#C99A2E", "#FFF1B5", "#E3B947", "#6B4A0F"],
    "SILVER": ["#555B61", "#AEB4BA", "#FFFFFF", "#CBD0D5", "#555B61"],
    "BRONZE": ["#5A3216", "#A8683A", "#F2C79A", "#C98B55", "#5A3216"],
}
METAL_MAIN = {"GOLD": "#E3B947", "SILVER": "#CBD0D5", "BRONZE": "#C98B55"}


def glyph(kind, c):
    s = f'fill="none" stroke="{c}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"'
    if kind == "commits":
        return f'<g {s}><circle r="4.2"/><path d="M-11 0H-4.2M4.2 0H11"/></g>'
    if kind == "stars":
        pts = []
        for k in range(10):
            r_ = 8.5 if k % 2 == 0 else 3.6
            a = -math.pi / 2 + k * math.pi / 5
            pts.append(f"{n(r_ * math.cos(a))},{n(r_ * math.sin(a))}")
        return f'<polygon points="{" ".join(pts)}" {s}/>'
    if kind == "prs":
        return (f'<g {s}><circle cx="-5" cy="-6.5" r="2.5"/><circle cx="-5" cy="6.5" r="2.5"/><circle cx="6" cy="6.5" r="2.5"/>'
                f'<path d="M-5 -4V4M-5 -4C-5 2 6 1 6 4"/></g>')
    if kind == "repos":
        return f'<g {s}><path d="M-6 -8H6V6H-6Z"/><path d="M-6 3H6M-3 -8V8"/></g>'
    if kind == "followers":
        return f'<g {s}><circle cy="-4.5" r="3.6"/><path d="M-8 8C-8 1.5 8 1.5 8 8"/></g>'
    if kind == "issues":
        return f'<g {s}><circle r="7.5"/><circle r="1.6" fill="{c}"/></g>'
    return f'<g {s}><rect x="-8" y="-6.5" width="16" height="14" rx="2.5"/><path d="M-8 -1.5H8M-4 -9V-4M4 -9V-4"/></g>'


def trophy(tier, kind, animated, uid, speed):
    gid = f"mt_{tier}_{'a' if animated else 's'}_{uid}"
    cols = METALS[tier]
    offs = [0, .25, .5, .75, 1]
    stops = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in zip(offs, cols))
    tf = (f'<animateTransform attributeName="gradientTransform" type="translate" from="0 0" to="1 0" dur="{n(speed)}s" repeatCount="indefinite"/>'
          if animated else "")
    gdef = f'<linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="0" spreadMethod="repeat">{stops}{tf}</linearGradient>'
    m = f"url(#{gid})"
    dark = darken(METAL_MAIN[tier], .55)
    g = ""
    g += f'<path d="M-40 0H40V-9Q40-12 36-12H-36Q-40-12 -40-9Z" fill="{m}"/>'
    g += f'<path d="M-26-12H26L22-22H-22Z" fill="{m}"/>'
    g += f'<path d="M-7-22H7L9-62H-9Z" fill="{m}"/><ellipse cy="-42" rx="13" ry="6" fill="{m}"/>'
    g += f'<path d="M-46-146C-84-148 -82-100 -36-92" fill="none" stroke="{m}" stroke-width="8" stroke-linecap="round"/>'
    g += f'<path d="M46-146C84-148 82-100 36-92" fill="none" stroke="{m}" stroke-width="8" stroke-linecap="round"/>'
    g += f'<path d="M-48-158H48C48-110 32-78 11-66H-11C-32-78 -48-110 -48-158Z" fill="{m}"/>'
    g += f'<ellipse cy="-158" rx="48" ry="8" fill="{dark}" stroke="{lighten(METAL_MAIN[tier], .3)}" stroke-width="1.5"/>'
    # cylinder shading
    g += ('<path d="M-48-158H48C48-110 32-78 11-66H-11C-32-78 -48-110 -48-158Z" fill="url(#cylSh)"/>'
          '<path d="M-7-22H7L9-62H-9Z" fill="url(#cylSh)"/><path d="M-40 0H40V-9Q40-12 36-12H-36Q-40-12 -40-9Z" fill="url(#cylSh)"/>')
    # engraved rank + emblem
    ink, hi = darken(METAL_MAIN[tier], .62), lighten(METAL_MAIN[tier], .55)
    g += f'<g transform="translate(0 -128)"><g transform="translate(0 1)" opacity=".6">{glyph(kind, hi)}</g>{glyph(kind, ink)}</g>'
    g += (f'<text x="0" y="-95" text-anchor="middle" font-family="\'FM\',monospace" font-size="13" letter-spacing="2" fill="{hi}" fill-opacity=".6" transform="translate(0 1)">{tier}</text>'
          f'<text x="0" y="-95" text-anchor="middle" font-family="\'FM\',monospace" font-size="13" letter-spacing="2" fill="{ink}">{tier}</text>')
    g += f'<ellipse cx="-24" cy="-138" rx="5" ry="16" fill="#fff" fill-opacity=".35" transform="rotate(8 -24 -138)"/>'
    return gdef, g


def card_trophies(D):
    W, H = 1280, 540
    bk, css, anim, defs, body = Book(), "", "", "", ""
    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    hd, _ = section_head(bk, 40, 56, "Trophy Cabinet", "auto-ranked from live stats", "賞", C["butter"])
    body += hd
    defs += ('<linearGradient id="cylSh" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#000" stop-opacity=".55"/>'
             '<stop offset=".28" stop-color="#000" stop-opacity="0"/><stop offset=".72" stop-color="#000" stop-opacity="0"/>'
             '<stop offset="1" stop-color="#000" stop-opacity=".55"/></linearGradient>'
             '<linearGradient id="cone" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFF3C4" stop-opacity=".2"/>'
             '<stop offset="1" stop-color="#FFF3C4" stop-opacity="0"/></linearGradient>'
             f'<linearGradient id="pedF" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2C2F36"/><stop offset="1" stop-color="#1A1C20"/></linearGradient>'
             '<radialGradient id="pool" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#FFF3C4" stop-opacity=".28"/><stop offset="1" stop-color="#FFF3C4" stop-opacity="0"/></radialGradient>')
    defs += ball_defs()
    yrs = round(D["years"], 1)
    metrics = [
        ("commits", "COMMITS", D["commits"], 1000, 300, fmt(D["commits"])),
        ("stars", "STARS", D["stars"], 100, 25, fmt(D["stars"])),
        ("prs", "PULL REQ", D["prs"], 100, 25, fmt(D["prs"])),
        ("repos", "REPOS", D["repos"], 40, 15, fmt(D["repos"])),
        ("followers", "FOLLOWERS", D["followers"], 100, 25, fmt(D["followers"])),
        ("issues", "ISSUES", D["issues"], 50, 10, fmt(D["issues"])),
        ("years", "YEARS", yrs, 5, 2, f"{yrs:g}"),
    ]
    SLOT = 170
    x_start = (W - 7 * SLOT) / 2
    PT = 392  # pedestal top y
    for k, (kind, label, v, g_, s_, shown) in enumerate(metrics):
        cx = x_start + SLOT * k + SLOT / 2 - 8
        tier = "GOLD" if v >= g_ else "SILVER" if v >= s_ else "BRONZE"
        col = METAL_MAIN[tier]
        nxt, nxt_name = (s_, "SILVER") if tier == "BRONZE" else (g_, "GOLD") if tier == "SILVER" else (None, None)
        prog = 1.0 if nxt is None else min(1.0, v / nxt)
        # spotlight
        body += f'<rect x="{n(cx - 14)}" y="92" width="28" height="12" rx="4" fill="#2C2F36"/><ellipse cx="{n(cx)}" cy="104" rx="9" ry="3" fill="{C["butter"]}"/>'
        body += f'<polygon points="{n(cx - 9)},104 {n(cx + 9)},104 {n(cx + 82)},{PT} {n(cx - 82)},{PT}" fill="url(#cone)"/>'
        body += f'<ellipse cx="{n(cx + 4)}" cy="{PT}" rx="86" ry="16" fill="url(#pool)"/>'
        # pedestal
        body += (f'<polygon points="{n(cx - 56)},{PT + 8} {n(cx + 44)},{PT + 8} {n(cx + 44)},{PT + 72} {n(cx - 56)},{PT + 72}" fill="url(#pedF)" stroke="{C["border"]}"/>'
                 f'<polygon points="{n(cx + 44)},{PT + 8} {n(cx + 66)},{PT - 4} {n(cx + 66)},{PT + 60} {n(cx + 44)},{PT + 72}" fill="#15171A" stroke="{C["border"]}"/>'
                 f'<polygon points="{n(cx - 56)},{PT + 8} {n(cx - 34)},{PT - 4} {n(cx + 66)},{PT - 4} {n(cx + 44)},{PT + 8}" fill="#34383F" stroke="{C["border"]}"/>')
        body += bk.T(cx - 6, PT + 34, label, 10.5, "m", C["muted"], "middle", ls=1.5)
        body += bk.T(cx - 6, PT + 62, shown, 24, "b8", col, "middle")
        # trophy (animated + static twin)
        uid = k
        gdef_a, ga = trophy(tier, kind, True, uid, 5.5 + 0.45 * k)
        gdef_s, gs = trophy(tier, kind, False, uid, 6)
        defs += gdef_a + gdef_s
        shadow = f'<ellipse cx="0" cy="2" rx="36" ry="7" fill="#000" fill-opacity=".4"/>'
        floatc = f"tf{k}"
        anim += f".{floatc}{{animation:flt 4.2s ease-in-out infinite;animation-delay:-{n(k * .7, 2)}s}}"
        body += f'<g transform="translate({n(cx + 4)} {PT + 2})">{shadow}<g class="{floatc}">{smil(ga, gs)}</g></g>'
        # progress
        bx, bw = cx - 56, 100
        body += (f'<rect x="{n(bx)}" y="{PT + 90}" width="{bw}" height="6" rx="3" fill="{C["panel2"]}"/>'
                 f'<rect x="{n(bx)}" y="{PT + 90}" width="{n(bw * prog)}" height="6" rx="3" fill="{col}"/>')
        cap = "MAX TIER" if nxt is None else f"{nxt_name} at {nxt:g}"
        body += bk.T(cx - 6, PT + 114, cap, 10.5, "m", C["muted"], "middle")
    anim += kf("flt", [(0, "translate:0 0"), (50, "translate:0 -6px"), (100, "translate:0 0")])
    body += sample_tag(bk, W, H, D["sample"])
    return document(W, H, body, bk, "Trophy cabinet", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  9  GITHUB ACHIEVEMENTS (hexagon badges)
# ════════════════════════════════════════════════════════════════════════════
def ach_glyph(name, c):
    k = name.lower()
    s = f'fill="none" stroke="{c}" stroke-width="2.7" stroke-linecap="round" stroke-linejoin="round"'
    if "shark" in k:
        return f'<g {s}><path d="M-14 8C-6 8 -4 -2 -2 -14C4 -6 10 0 14 8Z"/><path d="M-16 14q4 -3 8 0t8 0t8 0"/></g>'
    if "quickdraw" in k:
        return f'<g {s}><path d="M4 -15L-9 3H0L-4 15L10 -4H1Z"/></g>'
    if "yolo" in k:
        pts = []
        for j in range(16):
            r_ = 15 if j % 2 == 0 else 8
            a = -math.pi / 2 + j * math.pi / 8
            pts.append(f"{n(r_ * math.cos(a))},{n(r_ * math.sin(a))}")
        return f'<g {s}><polygon points="{" ".join(pts)}"/></g>'
    if "starstruck" in k or "star" in k:
        pts = []
        for j in range(10):
            r_ = 15 if j % 2 == 0 else 6.5
            a = -math.pi / 2 + j * math.pi / 5
            pts.append(f"{n(r_ * math.cos(a))},{n(r_ * math.sin(a))}")
        return f'<g {s}><polygon points="{" ".join(pts)}"/></g>'
    if "galaxy" in k:
        return (f'<g {s}><circle r="11"/><ellipse rx="16" ry="5.5" transform="rotate(-28)"/></g>'
                f'<circle cx="11" cy="-9" r="2.6" fill="{c}"/>')
    if "pair" in k:
        return f'<g {s}><circle cx="-6" r="9.5"/><circle cx="6" r="9.5"/></g>'
    if "arctic" in k or "vault" in k:
        ln = "".join(f'<path d="M0 -15V15" transform="rotate({a})"/>' for a in (0, 60, 120))
        return f'<g {s}>{ln}<circle r="3"/></g>'
    if "sourcerer" in k or "open" in k:
        return (f'<g {s}><circle cx="-7" cy="-9" r="3.2"/><circle cx="7" cy="-9" r="3.2"/><circle cy="11" r="3.2"/>'
                f'<path d="M-7 -5.8V0C-7 4 0 4 0 7.8M7 -5.8V0C7 4 0 4 0 7.8"/></g>')
    if "heart" in k or "sponsor" in k:
        return f'<g {s}><path d="M0 13C-17 1 -11 -13 0 -5C11 -13 17 1 0 13Z"/></g>'
    if "mars" in k:
        return f'<g {s}><circle r="9"/><ellipse rx="17" ry="5" transform="rotate(-22)"/></g>'
    if "highlight" in k:
        return f'<g {s}><path d="M0 -15L10 0L0 15L-10 0Z"/><path d="M-4 -3L0 -8L4 -3"/></g>'
    return f'<g {s}><circle r="12"/><path d="M-6 0L-2 5L7 -5"/></g>'


def card_achievements(D):
    W = 1280
    ach = D["achievements"]
    PER = min(8, max(1, len(ach)))
    rows = math.ceil(len(ach) / PER)
    ROWH = 196
    H = 108 + rows * ROWH + 24
    bk, css, anim, defs, body = Book(), "", "", "", ""
    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    hd, _ = section_head(bk, 40, 56, "GitHub Achievements", None, "栄", C["sage"])
    body += hd
    body += bk.T(W - 40, 50, f"{len(ach)} badge{'s' if len(ach) != 1 else ''} unlocked", 14, "m", C["muted"], "end")
    slot = min(165.0, (W - 80) / PER)
    LOOP = 14.0
    p = lambda s: pct(s, LOOP)
    R = 58
    css += ".ab{transform-box:fill-box;transform-origin:center}"
    for i, (nm, cnt) in enumerate(ach):
        r_, c_ = divmod(i, PER)
        inrow = min(PER, len(ach) - r_ * PER)
        cx = (W - inrow * slot) / 2 + slot * c_ + slot / 2
        cy = 108 + r_ * ROWH + 76
        col = ACCENTS[i % 4]
        pts = " ".join(f"{n(cx + R * math.cos(math.radians(-90 + 60 * j)))},{n(cy + R * math.sin(math.radians(-90 + 60 * j)))}" for j in range(6))
        ri = R - 9
        pts2 = " ".join(f"{n(cx + ri * math.cos(math.radians(-90 + 60 * j)))},{n(cy + ri * math.sin(math.radians(-90 + 60 * j)))}" for j in range(6))
        defs += (f'<linearGradient id="ah{i}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{mix(col, C["bg"], .72)}"/>'
                 f'<stop offset="1" stop-color="{mix(col, C["bg"], .9)}"/></linearGradient>')
        g = f'<polygon points="{pts}" fill="url(#ah{i})" stroke="{col}" stroke-width="3" stroke-linejoin="round"/>'
        g += f'<polygon points="{pts2}" fill="none" stroke="{col}" stroke-opacity=".35" stroke-width="1.4" stroke-linejoin="round"/>'
        g += f'<g transform="translate({n(cx)} {n(cy)})">{ach_glyph(nm, col)}</g>'
        if cnt > 1:
            chx, chy = cx + R * .78, cy - R * .78
            g += (f'<circle cx="{n(chx)}" cy="{n(chy)}" r="15" fill="{C["butter"]}" stroke="{C["bg"]}" stroke-width="3"/>'
                  + bk.T(chx, chy + 4.6, f"x{cnt}", 13, "b8", C["ink"], "middle"))
        t0 = 0.25 + 0.28 * i
        tf = 6.0 + 0.75 * i
        away = "transform:rotate(-200deg) scale(0);opacity:0"
        stops = [(0, away), (p(t0), away), (p(t0 + .55), "transform:rotate(14deg) scale(1.14);opacity:1"), (p(t0 + .85), "transform:rotate(0) scale(1);opacity:1"),
                 (p(tf), "transform:scaleX(1)"), (p(tf + .28), "transform:scaleX(0)"), (p(tf + .56), "transform:scaleX(1)"),
                 (p(12.3), "transform:scale(1);opacity:1"), (p(13.0), "transform:rotate(160deg) scale(0);opacity:0"), (100, away)]
        # keep monotone times
        stops.sort(key=lambda z: z[0])
        anim += kf(f"ab{i}", stops) + f".ab{i}{{animation:ab{i} {n(LOOP)}s ease-in-out infinite both}}"
        body += f'<g class="ab ab{i}">{g}</g>'
        label = nm if tw(nm, 15, "b7") < slot - 10 else nm.replace(" Contributor", "").replace(" Extraordinaire", "")
        body += bk.T(cx, cy + R + 30, label, 15, "b7", C["text"], "middle")
    body += sample_tag(bk, W, H, D["ach_sample"])
    return document(W, H, body, bk, "GitHub achievements", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  10  COMPETITIVE PROGRAMMING
# ════════════════════════════════════════════════════════════════════════════
def card_comp(D):
    W, H = 1280, 348
    bk, css, anim, defs, body = Book(), "", "", "", ""
    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    hd, _ = section_head(bk, 40, 58, "Competitive Programming", "problem-solving grind", "競", C["tang"])
    body += hd
    cw, ch, y0 = (W - 80 - 60) / 4, 200, 100
    defs += ('<linearGradient id="shG" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
             '<stop offset=".5" stop-color="#fff" stop-opacity=".5"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    for i, (plat, slug, ckey, done, target, unit) in enumerate(CONFIG["comp"]):
        col = A(ckey)
        x = 40 + i * (cw + 20)
        defs += f'<clipPath id="cc{i}"><rect x="{n(x)}" y="{y0}" width="{n(cw)}" height="{ch}" rx="18"/></clipPath>'
        g = f'<rect x="{n(x)}" y="{y0}" width="{n(cw)}" height="{ch}" rx="18" fill="{col}"/>'
        g += f'<g clip-path="url(#cc{i})">'
        g += icon_path(slug, x + cw - 138, y0 + ch - 138, 176, C["ink"]).replace("/>", ' fill-opacity=".14"/>', 1) if False else \
            f'<g opacity=".14">{icon_path(slug, x + cw - 140, y0 + ch - 140, 176, C["ink"])}</g>'
        g += f'<polygon class="shn{i}" points="{n(x - 90)},{y0 - 10} {n(x - 40)},{y0 - 10} {n(x - 100)},{y0 + ch + 10} {n(x - 150)},{y0 + ch + 10}" fill="url(#shG)"/>'
        g += "</g>"
        g += bk.T(x + 22, y0 + 40, plat, 24, "b8", C["ink"])
        g += bk.T(x + 22, y0 + 108, fmt(done), 62, "b8", C["ink"], ls=-1)
        g += bk.T(x + 22, y0 + 134, unit, 15, "b7", C["ink"], extra='fill-opacity=".72"')
        bw = cw - 44
        pr = min(1.0, done / target) if target else 0
        g += (f'<rect x="{n(x + 22)}" y="{y0 + 152}" width="{n(bw)}" height="9" rx="4.5" fill="{C["ink"]}" fill-opacity=".18"/>'
              f'<rect class="pb{i}" x="{n(x + 22)}" y="{y0 + 152}" width="{n(bw * pr)}" height="9" rx="4.5" fill="{C["ink"]}"/>')
        g += bk.T(x + 22, y0 + 183, f"{fmt(done)} / {fmt(target)}  ·  {n(pr * 100, 0)}%", 12.5, "m", C["ink"], extra='fill-opacity=".8"')
        body += f'<g class="fl{i}">{g}</g>'
        css += f".pb{i}{{transform-box:fill-box;transform-origin:left center}}"
        anim += (f".fl{i}{{animation:flt 5s ease-in-out infinite;animation-delay:-{n(i * 1.2, 1)}s}}"
                 f".shn{i}{{animation:shs 6s ease-in-out infinite;animation-delay:{n(i * .7, 1)}s}}"
                 f".pb{i}{{animation:pbg 8s ease-out infinite;animation-delay:{n(i * .25, 2)}s}}")
    anim += (kf("flt", [(0, "translate:0 0"), (50, "translate:0 -6px"), (100, "translate:0 0")])
             + kf("shs", [(0, f"transform:translateX(0)"), (45, f"transform:translateX({n(cw + 260)}px)"), (100, f"transform:translateX({n(cw + 260)}px)")])
             + kf("pbg", [(0, "transform:scaleX(0)"), (22, "transform:scaleX(1)"), (92, "transform:scaleX(1)"), (97, "transform:scaleX(0)"), (100, "transform:scaleX(0)")]))
    body += sample_tag(bk, W, H, True).replace("SAMPLE DATA  ·  add GITHUB_TOKEN for live stats", "SAMPLE NUMBERS  ·  edit CONFIG[\"comp\"] in render.py")
    return document(W, H, body, bk, "Competitive programming", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  11  PROJECTS
# ════════════════════════════════════════════════════════════════════════════
def card_heading(title, sub, kanji, accent, extra_r=""):
    W, H = 1280, 92
    bk = Book()
    body = f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    hd, _ = section_head(bk, 40, 58, title, sub, kanji, accent)
    body += hd + (bk.T(W - 40, 54, extra_r, 14, "m", C["muted"], "end") if extra_r else "")
    return document(W, H, body, bk, title)


def ell(lines, size, face, maxw):
    last = lines[-1]
    while last and tw(last + "…", size, face) > maxw:
        last = last[:-1].rstrip()
    return lines[:-1] + [last + "…"]


def card_project(D, i):
    pr = CONFIG["projects"][i]
    W, H = 630, 268
    bk, css, anim, defs, body = Book(), "", "", "", ""
    col = A(pr["color"])
    ink = C["ink"]
    body += f'<rect width="{W}" height="{H}" fill="{col}"/>'
    body += f'<g opacity=".13">{icon_path(pr["tech"][0], W - 190, H - 200, 220, ink)}</g>'
    defs += ('<linearGradient id="shP" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
             '<stop offset=".5" stop-color="#fff" stop-opacity=".5"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    body += f'<polygon class="shp" points="-110,-10 -50,-10 -120,{H + 10} -180,{H + 10}" fill="url(#shP)"/>'
    inner = ""
    inner += (f'<g transform="translate(28 30)" fill="none" stroke="{ink}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">'
              f'<path d="M3 3.5C3 2.4 3.9 1.5 5 1.5H19V19H5.8C4.3 19 3 20.3 3 21.8Z"/><path d="M3 21.8V3.5"/><path d="M19 15H7"/></g>')
    inner += bk.T(64, 50, pr["repo"], 27, "b8", ink)
    cw_ = tw("Public", 12.5, "m") + 26
    inner += (f'<rect x="{n(W - 28 - cw_)}" y="30" width="{n(cw_)}" height="26" rx="13" fill="none" stroke="{ink}" stroke-opacity=".65" stroke-width="1.6"/>'
              + bk.T(W - 28 - cw_ / 2, 47.5, "Public", 12.5, "m", ink, "middle"))
    lines = wrap(pr["desc"], 17.5, "b5", W - 56)
    if len(lines) > 2:
        lines = ell(lines[:2] if tw(lines[1] + "…", 17.5, "b5") <= W - 56 else lines[:2], 17.5, "b5", W - 56)
    for k, l in enumerate(lines[:2]):
        inner += bk.T(28, 98 + k * 26, l, 17.5, "b5", ink)
    # language pill
    lw = tw(pr["lang"], 14, "b7") + 46
    inner += (f'<rect x="28" y="150" width="{n(lw)}" height="32" rx="16" fill="{ink}" fill-opacity=".12"/>'
              f'<circle cx="46" cy="166" r="6" fill="{pr["langcolor"]}" stroke="{ink}" stroke-opacity=".5"/>' + bk.T(60, 171, pr["lang"], 14, "b7", ink))
    body += f'<g class="pf{i}">{inner}</g>'
    # tech chips
    for k, slug in enumerate(pr["tech"]):
        cx, cy = 28 + 21 + k * 52, 222
        body += (f'<g transform="translate({cx} {cy})"><g class="chp" style="animation-delay:{n(.15 * k + .2, 2)}s"><circle r="21" fill="{C["text"]}"/>'
                 f'{icon_c(slug, 0, 0, 23, on_cream(brand(slug)))}</g></g>')
    css += ".chp{transform-box:fill-box;transform-origin:center}"
    anim += (f".pf{i}{{animation:flt 5s ease-in-out infinite;animation-delay:-{n(i * 1.1, 1)}s}}"
             ".shp{animation:shq 7s ease-in-out infinite;animation-delay:%ss}" % n(i * 0.9, 1)
             + ".chp{animation:chp 8s ease-out infinite both}"
             + kf("flt", [(0, "translate:0 0"), (50, "translate:0 -4px"), (100, "translate:0 0")])
             + kf("shq", [(0, "transform:translateX(0)"), (40, f"transform:translateX({W + 320}px)"), (100, f"transform:translateX({W + 320}px)")])
             + kf("chp", [(0, "transform:scale(0)"), (6, "transform:scale(1.15)"), (9, "transform:scale(1)"), (94, "transform:scale(1)"), (98, "transform:scale(0)"), (100, "transform:scale(0)")]))
    svg = document(W, H, body, bk, f"Project: {pr['repo']}", css, anim, defs, frame=False)
    # border on top of solid fill
    return svg.replace("</g></svg>", f'</g><rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="18" fill="none" stroke="{darken(col, .25)}" stroke-opacity=".6"/></svg>')


# ════════════════════════════════════════════════════════════════════════════
#  12  LINK BUTTONS + FOOTER
# ════════════════════════════════════════════════════════════════════════════
def card_button(i):
    label, slug, hexc_ = CONFIG["links"][i]
    W, H = 150, 104
    bk, css, anim, defs, body = Book(), "", "", "", ""
    col = on_dark(hexc_ or brand(slug))
    defs += '<filter id="gl" x="-60%" y="-400%" width="220%" height="900%"><feGaussianBlur stdDeviation="4.5"/></filter>'
    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    body += f'<g class="ib">{icon_c(slug, W / 2, 36, 34, col)}</g>'
    body += bk.T(W / 2, 77, label, 15, "b7", C["text"], "middle")
    body += (f'<g class="ul" style="transform-origin:{W / 2}px 90px"><rect x="{W / 2 - 34}" y="87" width="68" height="6" rx="3" fill="{col}" filter="url(#gl)" opacity=".9"/>'
             f'<rect x="{W / 2 - 34}" y="88.5" width="68" height="3" rx="1.5" fill="{col}"/></g>')
    css += ".ib{transform-box:fill-box;transform-origin:center}"
    anim += (f".ib{{animation:ib 4s ease-in-out infinite;animation-delay:-{n(i * .55, 2)}s}}"
             f".ul{{animation:ul 3.2s ease-in-out infinite;animation-delay:-{n(i * .45, 2)}s}}"
             + kf("ib", [(0, "translate:0 0"), (50, "translate:0 -3px"), (100, "translate:0 0")])
             + kf("ul", [(0, "transform:scaleX(.55);opacity:.6"), (50, "transform:scaleX(1.12);opacity:1"), (100, "transform:scaleX(.55);opacity:.6")]))
    return document(W, H, body, bk, f"{label} link", css, anim, defs)


def card_footer(D):
    W, H = 1280, 120
    bk, css, anim, defs, body = Book(), "", "", "", ""
    text = CONFIG["footer"]
    fs = 22
    cw = FACES["m"].adv("a") * fs
    LOOP = 12.0
    tw_all = len(text) * cw
    x0 = (W - tw_all) / 2
    body += f'<rect width="{W}" height="{H}" fill="url(#shippo)"/>'
    body += torii(x0 - 96, 40, 40, C["tang"]) + torii(x0 + tw_all + 34, 40, 40, C["tang"])
    body += bk.T(x0 - 14, 71, ">", fs, "m", C["tang"], "end")
    p = lambda s: pct(s, LOOP)
    defs += f'<clipPath id="ftc"><rect class="ft" x="{n(x0)}" y="40" width="{n(tw_all)}" height="44"/></clipPath>'
    body += f'<g clip-path="url(#ftc)">' + bk.T(x0, 71, text, fs, "m", C["butter"]) + "</g>"
    ln = len(text)
    anim += (f".ft{{animation:ft {n(LOOP)}s linear infinite}}" +
             kf("ft", [(0, f"width:0;animation-timing-function:steps({ln})"), (p(4.2), f"width:{n(tw_all)}px"), (p(9.6), f"width:{n(tw_all)}px;animation-timing-function:steps({ln})"),
                       (p(11.4), "width:0"), (100, "width:0")]) +
             f".fc{{animation:fc {n(LOOP)}s linear infinite}}" +
             kf("fc", [(0, f"transform:translateX(0);animation-timing-function:steps({ln})"), (p(4.2), f"transform:translateX({n(tw_all)}px)"),
                       (p(9.6), f"transform:translateX({n(tw_all)}px);animation-timing-function:steps({ln})"), (p(11.4), "transform:translateX(0)"), (100, "transform:translateX(0)")]) +
             ".bl{animation:bl 1s steps(1) infinite}" + kf("bl", [(0, "opacity:1"), (50, "opacity:0"), (100, "opacity:1")]))
    body += (f'<g class="fc"><rect class="bl" x="{n(x0 + 2)}" y="48" width="{n(cw * .85)}" height="30" rx="2" fill="{C["tang"]}"/></g>')
    pm, pcss = petals(7, W, H, 21, "fp", y0=-10, dur=(7, 11))
    anim += pcss
    body += pm
    return document(W, H, body, bk, "Footer", css, anim, defs)


# ════════════════════════════════════════════════════════════════════════════
#  main
# ════════════════════════════════════════════════════════════════════════════
BTN_FILES = ["btn_email", "btn_linkedin", "btn_github", "btn_leetcode", "btn_codechef", "btn_gfg", "btn_hackerrank"]


def all_cards(D):
    cards = [("header", card_header), ("about", card_about), ("tech", card_tech), ("stats", card_stats), ("langs", card_langs),
             ("streak", card_streak), ("tetris", card_tetris), ("activity", card_activity), ("trophies", card_trophies),
             ("achievements", card_achievements), ("comp", card_comp)]
    out = [(nm, fn(D)) for nm, fn in cards]
    out.append(("projects_head", card_heading("Projects", "pinned repos · click a card", "作", C["butter"])))
    for i in range(len(CONFIG["projects"])):
        out.append((f"proj_{i + 1}", card_project(D, i)))
    for i, nm in enumerate(BTN_FILES[:len(CONFIG["links"])]):
        out.append((nm, card_button(i)))
    out.append(("footer", card_footer(D)))
    return out


def main():
    OUT.mkdir(exist_ok=True)
    D = load_data()
    keep = set()
    for name, svg in all_cards(D):
        (OUT / f"{name}.svg").write_text(svg, encoding="utf-8")
        keep.add(f"{name}.svg")
        print(f"  {name}.svg  {len(svg) / 1024:.0f} KB")
    for f in OUT.glob("*.svg"):
        if f.name not in keep:
            f.unlink()


if __name__ == "__main__":
    main()
