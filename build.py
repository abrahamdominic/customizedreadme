#!/usr/bin/env python3
"""Builds the GitHub profile card for abrahamdominic.

    print.svg     the portrait drawn as fingerprint ridges, with the intro
                  and live stats beside it
    timeline.svg  every product shipped, in order

Only needs Python 3 and ffmpeg (used to read the avatar's pixels). Live numbers
come from the GitHub API through the local `gh` login, so no token is stored
anywhere. They are saved to stats.json; pass --offline to reuse them while
tweaking the design.

    python3 build.py [--offline]
"""
import datetime
import json
import math
import pathlib
import re
import subprocess
import sys
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).parent
LOGIN = "abrahamdominic"
X_HANDLE = "Abrahamonchain"
AVATAR = ROOT / "avatar.jpg"

# ---- What the card says. Edit freely, then rerun. -------------------------
MOTTO = ("MAKING WEB3 SAFE", "ONE {CONTRACT} AT A TIME")
TRAITS = [ "SECURITY RESEARCHER", "BUILDER"]
STATEMENT = "I build and audit smart contracts."
OPEN_TO = ["Security audits", "Hackathon team-ups", "Collabs"]
BUILDS = [  # (date, short name, one-line description) — selected public repos
    ("2025-11-20", "AiPersonal", "Base mini app"),
    ("2025-11-24", "Newcaster", "Farcaster client"),
    ("2026-02-09", "Stablecoin", "DeFi build"),
    ("2026-03-24", "Ethernaut", "Yul exploits"),
    ("2026-04-28", "FoundryDAO", "DAO with Foundry"),
    ("2026-05-05", "Checklist", "IR playbook"),
    ("2026-10-27", "Newine", "audio downloader"),
    ("2026-11-22", "CloneSkill", "contract cloning"),
    ("2026-11-25", "ThunderLoan", "protocol audit"),
]

# Ink on a dark card. One red accent.
C = {
    "bg": "#0c0d10", "ink": "#f2ebe4", "red": "#ff4d43", "faint": "#23262d",
    "muted": "#7d8089", "line": "#2c3038",
}
SANS = "'Segoe UI', Inter, 'Helvetica Neue', Arial, sans-serif"
MONO = "Consolas, Menlo, 'DejaVu Mono', monospace"

W = 1006
ART = 460              # the print is drawn in a square this big
PRINT_X, PRINT_Y = 24, 40
SPACING = 4.6          # gap between ridges
STEP = 3.0             # length of each ridge piece
TEXT_X = PRINT_X + ART + 44


# ---- GitHub -----------------------------------------------------------------
def gql(query, **variables):
    """Runs a GraphQL query through the local `gh` login."""
    res = subprocess.run(["gh", "api", "graphql", "--input", "-"], capture_output=True,
                         input=json.dumps({"query": query, "variables": variables}).encode())
    body = json.loads(res.stdout or b"{}")
    if res.returncode or body.get("errors") or "data" not in body:
        sys.exit(f"GitHub API error: {body.get('errors') or res.stderr.decode()}")
    return body["data"]


def fetch():
    me = gql("{ viewer { id login createdAt } }")["viewer"]
    if me["login"] != LOGIN:
        sys.exit(f"gh is logged in as {me['login']}, expected {LOGIN}")

    repos, cursor = [], None
    while True:
        page = gql("""query($cursor: String) { viewer {
            repositories(first: 50, after: $cursor, ownerAffiliations: OWNER, isFork: false) {
              pageInfo { hasNextPage endCursor }
              nodes { name isPrivate }
            } } }""", cursor=cursor)["viewer"]["repositories"]
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]

    total = 0
    for year in range(int(me["createdAt"][:4]), datetime.date.today().year + 1):
        total += gql("""query($from: DateTime!, $to: DateTime!) { viewer {
            contributionsCollection(from: $from, to: $to) {
              contributionCalendar { totalContributions } } } }""",
            **{"from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"},
        )["viewer"]["contributionsCollection"]["contributionCalendar"]["totalContributions"]

    lines = 0
    for repo in repos:
        cursor = None
        while True:
            ref = gql("""query($name: String!, $id: ID!, $cursor: String) {
                repository(owner: "%s", name: $name) { defaultBranchRef { target {
                  ... on Commit { history(first: 100, after: $cursor, author: {id: $id}) {
                    pageInfo { hasNextPage endCursor } nodes { additions } } } } } } }""" % LOGIN,
                name=repo["name"], id=me["id"], cursor=cursor)["repository"]["defaultBranchRef"]
            if not ref:
                break
            history = ref["target"]["history"]
            lines += sum(c["additions"] for c in history["nodes"])
            if not history["pageInfo"]["hasNextPage"]:
                break
            cursor = history["pageInfo"]["endCursor"]

    return {
        "repos": len(repos),
        "contributions": total,
        "lines": lines,
        "since": datetime.date.fromisoformat(me["createdAt"][:10]).strftime("%b %Y").upper(),
    }


def motto_parts(line):
    """Splits a motto line into the text around its {accent} (or bare {}) bit.
    The middle part is None when the line has no placeholder at all."""
    match = re.search(r"\{([^{}]*)\}", line)
    if not match:
        return line, None, ""
    return line[:match.start()], match.group(1), line[match.end():]


def fmt(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 10_000:
        return f"{round(n / 1000)}K"
    return f"{n:,}"


# ---- The print ------------------------------------------------------------------
def image(blur):
    """The avatar scaled to the art square, as rows of (r, g, b)."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(AVATAR),
         "-vf", f"scale={ART}:{ART},gblur=sigma={blur}",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True).stdout
    return [[tuple(raw[(y * ART + x) * 3:(y * ART + x) * 3 + 3]) for x in range(ART)]
            for y in range(ART)]


def backdrop(px):
    """True where the pixel is the flat colour behind the face (mint grid,
    white, a solid avatar background, ...). Flooded in from the edges so pale
    bits inside the face (eye whites, shirt) stay in."""
    corners = (px[0][0], px[0][ART - 1], px[ART - 1][0], px[ART - 1][ART - 1])
    ref = tuple(sum(c[i] for c in corners) // 4 for i in range(3))

    def like(r, g, b):
        flat = max(abs(r - ref[0]), abs(g - ref[1]), abs(b - ref[2])) < 45
        return flat or (g - r > 18 and b - r > 12) or (min(r, g, b) > 205 and g >= r)

    bg = [[False] * ART for _ in range(ART)]
    todo = [(x, 0) for x in range(ART)] + [(e, y) for y in range(ART) for e in (0, ART - 1)]
    while todo:
        x, y = todo.pop()
        if 0 <= x < ART and 0 <= y < ART and not bg[y][x] and like(*px[y][x]):
            bg[y][x] = True
            todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    # Soft pixels along the grid lines escape the flood; anything mostly
    # surrounded by backdrop counts as backdrop too.
    near = [[sum(bg[j][i] for j in range(max(0, y - 3), min(ART, y + 4))
                 for i in range(max(0, x - 3), min(ART, x + 4))) for x in range(ART)]
            for y in range(ART)]
    return [[bg[y][x] or near[y][x] > 28 for x in range(ART)] for y in range(ART)]


def ridges():
    """The face as a whorl of ridges. Each ridge is cut into short pieces whose
    thickness follows how bright the photo is there, so the face shows up in the
    ridges the way a portrait shows up in an engraving."""
    px, sharp = image(1.4), image(0.6)
    bg = backdrop(sharp)
    lum = [[0.299 * r + 0.587 * g + 0.114 * b for r, g, b in row] for row in px]

    def hair(r, g, b):
        return r > 60 and r > 2.6 * g and r > 2.0 * b

    def edge(x, y):
        gx = lum[y][min(x + 2, ART - 1)] - lum[y][max(x - 2, 0)]
        gy = lum[min(y + 2, ART - 1)][x] - lum[max(y - 2, 0)][x]
        return min(1.0, math.hypot(gx, gy) / 80)

    cx, cy = ART * 0.5, ART * 0.52       # whorl centre, between the eyes and nose
    rx, ry = ART * 0.49, ART * 0.50      # the oval of the thumbprint
    pieces = {}                          # (band, colour, width) -> path data
    rings = int(max(rx, ry) * 1.15 / SPACING)
    for i in range(1, rings):
        r0 = i * SPACING
        band = min(7, i * 8 // rings)
        n = max(12, int(2 * math.pi * r0 / STEP))
        run, last = [], None
        for k in range(n + 1):
            t = 2 * math.pi * k / n
            # A touch of wobble so it reads as skin, not a target.
            r = r0 * (1 + 0.035 * math.sin(2 * t + 0.6)) + 1.6 * math.sin(5 * t + i * 0.22)
            x, y = cx + r * math.cos(t) * 0.94, cy + r * math.sin(t) * 1.04
            key = None
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1 and 0 <= x < ART and 0 <= y < ART:
                ix, iy = int(x), int(y)
                if bg[iy][ix]:
                    key = (band, "faint", 0.7)
                else:
                    # Light ink on a dark card: bright skin gets fat ridges,
                    # and the drawn lines (eyes, brows, glasses) thin them out.
                    light = lum[iy][ix] / 255
                    red = hair(*px[iy][ix])
                    w = 0.35 + 3.2 * (min(1, light * 2.2) if red else light ** 1.1)
                    w -= 2.2 * edge(ix, iy) ** 1.1
                    w = round(max(0.4, min(SPACING * 0.82, w)) / 0.4) * 0.4
                    key = (band, "red" if red else "ink", round(w, 1))
            if key != last and run:
                if len(run) > 1:
                    pieces.setdefault(last, []).append(
                        "M" + "L".join(f"{a:.1f} {b:.1f}" for a, b in run))
                run = run[-1:] if key else []
            if key:
                run.append((x, y))
            last = key
        if last and len(run) > 1:
            pieces.setdefault(last, []).append("M" + "L".join(f"{a:.1f} {b:.1f}" for a, b in run))
    return pieces, (cx, cy, rx, ry)


def print_card(stats):
    pieces, (cx, cy, rx, ry) = ridges()
    H = PRINT_Y + ART + 46
    # The head tilts as the scanner reaches the eyes, then settles. The scan
    # covers the oval in the first 55% of its cycle, so time the tilt to that.
    hit = 0.55 * (ART * 0.42 - (cy - ry)) / (2 * ry) * 100
    tilt = (f"0%,{hit - 2:.0f}%{{{{transform:none}}}}{hit + 3:.0f}%{{{{transform:rotate(-3deg) translateY(-2px)}}}}"
            f"{hit + 9:.0f}%{{{{transform:rotate(2.2deg)}}}}{hit + 14:.0f}%{{{{transform:rotate(-1deg)}}}}"
            f"{hit + 19:.0f}%,100%{{{{transform:none}}}}").replace("{{", "{").replace("}}", "}")
    label_motto = " ".join(MOTTO).replace("{", "").replace("}", "")
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'role="img" aria-label="ABRAHAM. {escape(label_motto)}. Solidity dev, '
           f'security researcher, builder. I build and audit smart contracts.">',
           f"""<defs>
<clipPath id="oval"><ellipse cx="{PRINT_X + cx}" cy="{PRINT_Y + cy}" rx="{rx}" ry="{ry}"/></clipPath>
<linearGradient id="scan" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="{C['red']}" stop-opacity="0"/>
<stop offset=".85" stop-color="{C['red']}" stop-opacity=".16"/>
<stop offset="1" stop-color="{C['red']}" stop-opacity=".9"/></linearGradient>
</defs>
<style>
.r{{fill:none;stroke-linecap:round;stroke-linejoin:round;opacity:0;transform-origin:{PRINT_X + cx}px {PRINT_Y + cy}px;animation:press .9s cubic-bezier(.2,.7,.2,1) forwards}}
.ink{{stroke:{C['ink']}}}.red{{stroke:{C['red']}}}.faint{{stroke:{C['faint']}}}
.t{{opacity:0;animation:rise .6s ease-out forwards}}
.scan{{animation:scan 7s ease-in-out 2.6s infinite;opacity:0}}
.blink{{animation:blink 1.2s steps(1) infinite}}
.head{{transform-origin:{PRINT_X + cx}px {PRINT_Y + ART * 0.86:.0f}px;animation:tilt 7s ease-in-out 2.6s infinite}}
@keyframes tilt{{{tilt}}}
@keyframes press{{from{{opacity:0;transform:scale(1.035)}}to{{opacity:1;transform:scale(1)}}}}
@keyframes rise{{from{{opacity:0;transform:translateY(6px)}}to{{opacity:1;transform:none}}}}
@keyframes scan{{0%{{opacity:0;transform:translateY(0)}}8%{{opacity:1}}55%{{opacity:1;transform:translateY({2 * ry:.0f}px)}}62%,100%{{opacity:0;transform:translateY({2 * ry:.0f}px)}}}}
@keyframes blink{{50%{{opacity:0}}}}
@media (prefers-reduced-motion:reduce){{.r,.t{{opacity:1;animation:none}}.scan{{display:none}}.head{{animation:none}}}}
</style>""",
           f'<rect width="{W}" height="{H}" rx="16" fill="{C["bg"]}"/>',
           f'<text x="{PRINT_X}" y="26" font-family="{MONO}" font-size="11" letter-spacing="3" '
           f'fill="{C["muted"]}">PRINT / 001 · {LOGIN.upper()}</text>']

    # Ridges press in from the centre outwards, then a scanner sweeps the print.
    # The face and hair sit in their own group so they can move while the
    # background ridges hold still.
    for layer in ("back", "head"):
        out.append(f'<g class="{layer}"><g transform="translate({PRINT_X} {PRINT_Y})">')
        for key in sorted(pieces):
            band, colour, width = key
            if (colour == "faint") == (layer == "back"):
                out.append(f'<path class="r {colour}" stroke-width="{width}" '
                           f'style="animation-delay:{0.15 + band * 0.16:.2f}s" d="{"".join(pieces[key])}"/>')
        out.append("</g></g>")
    top = PRINT_Y + cy - ry
    out.append(f'<g clip-path="url(#oval)"><rect class="scan" x="{PRINT_X}" y="{top - 60:.0f}" '
               f'width="{ART}" height="62" fill="url(#scan)"/></g>')

    # Right side: the motto, who, what, open to, and the numbers.
    d = [0.9]

    def t(svg):
        out.append(f'<g class="t" style="animation-delay:{d[0]:.2f}s">{svg}</g>')
        d[0] += 0.12

    x = TEXT_X
    t(f'<text x="{x}" y="66" font-family="{MONO}" font-size="11" letter-spacing="3" '
      f'fill="{C["red"]}">ABRAHAM.</text>')
    line1, line2 = MOTTO
    before, word, after = motto_parts(line2)
    accent = (f'<tspan fill="{C["red"]}" font-family="{MONO}">'
              f'{escape(word) if word else "{{}}"}</tspan>') if word is not None else ""
    t(f'<text x="{x}" y="112" font-family="{SANS}" font-size="38" font-weight="800" '
      f'letter-spacing="-.5" fill="{C["ink"]}">{escape(line1)}</text>')
    t(f'<text x="{x}" y="156" font-family="{SANS}" font-size="38" font-weight="800" '
      f'letter-spacing="-.5" fill="{C["ink"]}">{escape(before)}{accent}{escape(after)}</text>')

    y = 200
    traits, cx_ = [], x
    for i, word in enumerate(TRAITS):
        traits.append(f'<text x="{cx_}" y="{y}" font-family="{MONO}" font-size="13" '
                      f'letter-spacing="2" fill="{C["ink"]}">{escape(word)}</text>')
        cx_ += len(word) * 7.8 + len(word) * 2 + 16
        if i < len(TRAITS) - 1:
            traits.append(f'<circle cx="{cx_ - 9}" cy="{y - 4.5}" r="2.2" fill="{C["red"]}"/>')
    t("".join(traits))
    t(f'<text x="{x}" y="{y + 34}" font-family="{SANS}" font-size="18" fill="{C["muted"]}">'
      f'{escape(STATEMENT)}</text>')

    y += 78
    t(f'<text x="{x}" y="{y}" font-family="{MONO}" font-size="11" letter-spacing="3" '
      f'fill="{C["muted"]}">OPEN TO</text>')
    y += 14
    chips, cx_, cy_ = [], x, y
    for word in OPEN_TO:
        w = len(word) * 7.6 + 26
        if cx_ + w > W - 28:
            cx_, cy_ = x, cy_ + 38
        chips.append(f'<rect x="{cx_}" y="{cy_}" width="{w:.0f}" height="28" rx="14" fill="none" '
                     f'stroke="{C["red"]}" stroke-opacity=".7"/>'
                     f'<text x="{cx_ + 13}" y="{cy_ + 19}" font-family="{SANS}" font-size="14" '
                     f'fill="{C["ink"]}">{escape(word)}</text>')
        cx_ += w + 10
    t("".join(chips))

    y = cy_ + 80
    t(f'<line x1="{x}" y1="{y - 30}" x2="{W - 28}" y2="{y - 30}" stroke="{C["line"]}"/>')
    cols = [(fmt(stats["repos"]), "REPOS"), (fmt(stats["contributions"]), "CONTRIBUTIONS"),
            (fmt(stats["lines"]), "LINES OF CODE")]
    col_w = (W - 28 - x) / len(cols)
    for i, (num, label) in enumerate(cols):
        t(f'<text x="{x + i * col_w:.0f}" y="{y + 10}" font-family="{SANS}" font-size="34" '
          f'font-weight="800" fill="{C["ink"]}">{num}</text>'
          f'<text x="{x + i * col_w:.0f}" y="{y + 32}" font-family="{MONO}" font-size="10.5" '
          f'letter-spacing="2" fill="{C["muted"]}">{label}</text>')

    t(f'<text x="{x}" y="{H - 34}" font-family="{MONO}" font-size="12.5" fill="{C["muted"]}">'
      f'<tspan fill="{C["red"]}">@</tspan>{X_HANDLE}   ·   building since {stats["since"].title()}'
      f'<tspan class="blink" fill="{C["red"]}"> _</tspan></text>')
    out.append("</svg>")
    return "\n".join(out)


# ---- The timeline -----------------------------------------------------------------
def timeline():
    """Selected public builds, evenly spaced so the busy months stay readable.
    The line draws itself left to right and each stop lights up as it is reached."""
    H = 172
    left, right, base = 64, W - 64, 92
    gap = (right - left) / (len(BUILDS) - 1)
    draw = 3.2  # seconds for the line to cross
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'role="img" aria-label="Selected public builds: {", ".join(n for _, n, _ in BUILDS)}">',
           f"""<style>
.line{{stroke-dasharray:{right - left};stroke-dashoffset:{right - left};animation:draw {draw}s cubic-bezier(.4,0,.2,1) .3s forwards}}
.stop{{opacity:0;animation:pop .45s ease-out forwards}}
@keyframes draw{{to{{stroke-dashoffset:0}}}}
@keyframes pop{{from{{opacity:0;transform:translateY(4px)}}to{{opacity:1;transform:none}}}}
@media (prefers-reduced-motion:reduce){{.line{{stroke-dashoffset:0;animation:none}}.stop{{opacity:1;animation:none}}}}
</style>""",
           f'<rect width="{W}" height="{H}" rx="16" fill="{C["bg"]}"/>',
           f'<text x="24" y="30" font-family="{MONO}" font-size="11" letter-spacing="3" '
           f'fill="{C["muted"]}">SELECTED BUILDS · PUBLIC REPOS</text>',
           f'<line x1="{left}" y1="{base}" x2="{right}" y2="{base}" stroke="{C["line"]}" stroke-width="2"/>',
           f'<line class="line" x1="{left}" y1="{base}" x2="{right}" y2="{base}" stroke="{C["red"]}" stroke-width="2"/>']
    for i, (date, name, what) in enumerate(BUILDS):
        x = left + i * gap
        when = datetime.date.fromisoformat(date).strftime("%d %b").upper()
        latest = i == len(BUILDS) - 1
        delay = 0.3 + draw * (i / (len(BUILDS) - 1)) ** 1.0
        ring = (f'<circle cx="{x:.1f}" cy="{base}" r="11" fill="none" stroke="{C["red"]}" '
                f'stroke-opacity=".35"><animate attributeName="r" values="7;14;7" dur="2.4s" '
                f'repeatCount="indefinite"/></circle>') if latest else ""
        out.append(
            f'<g class="stop" style="animation-delay:{delay:.2f}s">{ring}'
            f'<circle cx="{x:.1f}" cy="{base}" r="6" fill="{C["bg"]}" stroke="{C["red"]}" stroke-width="2"/>'
            f'<circle cx="{x:.1f}" cy="{base}" r="2.5" fill="{C["red"]}"/>'
            f'<text x="{x:.1f}" y="{base - 22}" text-anchor="middle" font-family="{SANS}" font-size="16" '
            f'font-weight="700" fill="{C["ink"]}">{escape(name)}</text>'
            f'<text x="{x:.1f}" y="{base + 30}" text-anchor="middle" font-family="{MONO}" font-size="10.5" '
            f'letter-spacing="1.5" fill="{C["red"]}">{when}</text>'
            f'<text x="{x:.1f}" y="{base + 48}" text-anchor="middle" font-family="{SANS}" font-size="12" '
            f'fill="{C["muted"]}">{escape(what)}</text></g>')
    out.append("</svg>")
    return "\n".join(out)


if __name__ == "__main__":
    cache = ROOT / "stats.json"
    if "--offline" in sys.argv and cache.exists():
        stats = json.loads(cache.read_text())
    else:
        stats = fetch()
        cache.write_text(json.dumps(stats, indent=2) + "\n")
    (ROOT / "print.svg").write_text(print_card(stats))
    (ROOT / "timeline.svg").write_text(timeline())
    print(f"built: {stats['repos']} repos, {stats['contributions']} contributions, "
          f"{stats['lines']} lines")
