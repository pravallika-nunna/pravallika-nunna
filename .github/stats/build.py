"""Draw the activity sky and achievement patches from live GitHub data.

Usage: python build.py OUTPUT_DIR   (needs GITHUB_TOKEN and GITHUB_REPOSITORY_OWNER)
"""
import datetime as dt
import json
import math
import os
import random
import sys
import urllib.request
from pathlib import Path

GOLD, CORAL, TEAL = "#ffc46b", "#f0805a", "#6fd3c7"
STAR, DIM, SKY = "#eef4ff", "#a9c1d9", "#0b1b2e"
FONTS = json.loads((Path(__file__).parent / "glyphs.json").read_text())
CSS = (
    ".t{animation:tw 4s ease-in-out infinite}@keyframes tw{50%{opacity:.6}}"
    "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
)


# ---------- data

def graphql(query, **variables):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": query, "variables": variables}).encode(),
        {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        body = json.load(response)
    if body.get("errors"):
        raise SystemExit(f"GitHub API error: {body['errors']}")
    return body["data"]


CALENDAR = "contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}"


def days_of(collection):
    return {
        day["date"]: day["contributionCount"]
        for week in collection["contributionCalendar"]["weeks"]
        for day in week["contributionDays"]
    }


def fetch(login):
    data = graphql(
        "query($l:String!,$prs:String!){user(login:$l){"
        "repositories(privacy:PUBLIC,isFork:false,ownerAffiliations:OWNER){totalCount}"
        "contributionsCollection{contributionYears %s}}"
        "search(query:$prs,type:ISSUE){issueCount}}" % CALENDAR,
        l=login,
        prs=f"author:{login} is:pr is:merged is:public -user:{login}",
    )
    user = data["user"]
    year = days_of(user["contributionsCollection"])
    everything = {}
    for y in user["contributionsCollection"]["contributionYears"]:
        past = graphql(
            "query($l:String!,$a:DateTime!,$b:DateTime!){user(login:$l){"
            "contributionsCollection(from:$a,to:$b){%s}}}" % CALENDAR,
            l=login, a=f"{y}-01-01T00:00:00Z", b=f"{y}-12-31T23:59:59Z",
        )
        everything.update(days_of(past["user"]["contributionsCollection"]))
    today = max(year)
    everything = {d: n for d, n in everything.items() if d <= today}
    everything.update(year)
    return {
        "year": year,
        "all": everything,
        "repos": user["repositories"]["totalCount"],
        "prs": data["search"]["issueCount"],
    }


def streaks(days):
    """Return (current, longest). A quiet day so far today does not end a streak."""
    longest = run = previous = 0
    for date in sorted(days):
        previous = run
        run = run + 1 if days[date] else 0
        longest = max(longest, run)
    return (run or previous), longest


# ---------- drawing

def text(value, x, y, size, fill, font="mono", anchor="start"):
    face = FONTS[font]
    scale = size / face["upm"]
    glyphs = [face["glyphs"][c] for c in value]
    width = sum(g[0] for g in glyphs) * scale
    x -= {"start": 0, "middle": width / 2, "end": width}[anchor]
    parts, offset = [], 0
    for advance, path in glyphs:
        if path:
            parts.append(f'<path transform="translate({offset} 0)" d="{path}"/>')
        offset += advance
    return (
        f'<g fill="{fill}" transform="translate({x:.1f} {y}) scale({scale:.5f} {-scale:.5f})">'
        + "".join(parts) + "</g>"
    )


def sparkle(x, y, r, fill, extra=""):
    q = r * 0.14
    return (
        f'<path fill="{fill}" {extra} d="M{x},{y - r}Q{x + q},{y - q} {x + r},{y}Q{x + q},{y + q} {x},{y + r}'
        f'Q{x - q},{y + q} {x - r},{y}Q{x - q},{y - q} {x},{y - r}Z"/>'
    )


def svg(width, height, label, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}" role="img" aria-label="{label}"><style>{CSS}</style>'
        f'<rect width="{width}" height="{height}" rx="14" fill="{SKY}"/>{body}</svg>'
    )


def activity(year):
    """The past year as a night sky: one star per day, brighter on busier days."""
    dates = sorted(year)
    first = dt.date.fromisoformat(dates[0])
    lead = (first.weekday() + 1) % 7  # columns start on Sunday, as on GitHub
    busy = sorted(n for n in year.values() if n)
    cut = [busy[int(len(busy) * q)] for q in (0.35, 0.7, 0.9)] if busy else [1, 1, 1]
    body, month, label_end = [], None, 0
    rng = random.Random(4)
    for i, date in enumerate(dates):
        day, n = dt.date.fromisoformat(date), year[date]
        x = 56 + (i + lead) // 7 * 20.6
        y = 112 + (i + lead) % 7 * 24
        if day.month != month and day.day <= 7:
            month = day.month
            if x >= label_end and x < 1120:
                body.append(text(day.strftime("%b"), round(x - 6), 300, 15, DIM))
                label_end = x + 50
        if not n:
            body.append(f'<circle cx="{x:.1f}" cy="{y}" r="1.7" fill="{DIM}" opacity=".4"/>')
            continue
        level = sum(n > c for c in cut)
        radius, fill = [(5.5, "#7fa6c9"), (7.5, TEAL), (9.5, GOLD), (12, STAR)][level]
        twinkle = f'class="t" style="animation-delay:-{rng.uniform(0, 4):.1f}s"' if level > 1 else ""
        body.append(sparkle(round(x, 1), y, radius, fill, twinkle))
    total = sum(year.values())
    body.append(text(f"{total:,} contributions", 46, 60, 25, STAR, "display"))
    body.append(text("one star per day, past year", 1154, 58, 15, DIM, anchor="end"))
    return svg(1200, 330, f"{total:,} contributions in the past year", "".join(body))


def patch(value, label, detail, milestones, color):
    """A mission patch. The ring fills towards the next milestone; stars mark those reached."""
    reached = sum(value >= m for m in milestones)
    goal = milestones[min(reached, len(milestones) - 1)]
    progress = min(1, value / goal)
    around = 2 * math.pi * 78
    cx, cy = 130, 112
    body = [
        f'<circle cx="{cx}" cy="{cy}" r="90" fill="#112a40"/>',
        f'<circle cx="{cx}" cy="{cy}" r="78" fill="none" stroke="#24435e" stroke-width="7"/>',
        f'<circle cx="{cx}" cy="{cy}" r="78" fill="none" stroke="{color}" stroke-width="7" stroke-linecap="round" '
        f'stroke-dasharray="{around * progress:.1f} {around:.1f}" transform="rotate(-90 {cx} {cy})"/>',
    ]
    for i in range(reached):
        body.append(sparkle(cx + (i - (reached - 1) / 2) * 20, 70, 8, color,
                            f'class="t" style="animation-delay:-{i * 0.8:.1f}s"'))
    number = f"{value:,}"
    body.append(text(number, cx, 126, 40 if len(number) < 4 else 30, STAR, "display", "middle"))
    if reached < len(milestones):
        body.append(text(f"next {goal:,}", cx, 153, 12, DIM, anchor="middle"))
    body.append(text(label, cx, 234, 16, color, "display", "middle"))
    body.append(text(detail, cx, 258, 13, DIM, anchor="middle"))
    return svg(260, 280, f"{label}: {number}, {detail}", "".join(body))


def main(out):
    data = fetch(os.environ["GITHUB_REPOSITORY_OWNER"])
    out.mkdir(parents=True, exist_ok=True)
    current, longest = streaks(data["all"])
    total = sum(data["year"].values())
    active = sum(1 for n in data["year"].values() if n)
    best_date, best = max(data["year"].items(), key=lambda item: item[1])
    best_day = dt.date.fromisoformat(best_date)

    streak = (current, "Day streak", f"longest {longest}") if current > 1 else (longest, "Best streak", "days in a row")
    if data["prs"]:
        builder = (data["prs"], "Open source", "merged PRs", [1, 5, 10, 25, 50, 100])
    else:
        builder = (data["repos"], "Launches", "public repos", [5, 10, 25, 50, 100])
    files = {
        "activity": activity(data["year"]),
        "patch-streak": patch(*streak, [7, 30, 100, 365], CORAL),
        "patch-year": patch(total, "Past year", f"over {active} days", [100, 500, 1000, 2500, 5000], GOLD),
        "patch-day": patch(best, "Busiest day", f"{best_day:%b} {best_day.day}", [10, 25, 50, 100], TEAL),
        "patch-builder": patch(*builder, CORAL),
    }
    for name, content in files.items():
        (out / f"{name}.svg").write_text(content)
    print(f"streak {current}/{longest}, year {total}, busiest {best}, repos {data['repos']}, merged PRs {data['prs']}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
