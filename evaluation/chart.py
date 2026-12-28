"""One picture for the write-up and the video: how much each method accepts, and how much of that is wrong. Plain SVG."""
from html import escape
from math import ceil

WIDTH, HEIGHT = 1000, 620
LEFT, RIGHT, TOP, BOTTOM = 90, 40, 120, 80  # around the plot
PAPER, INK, SOFT, GRID = "#ffffff", "#191919", "#666666", "#e7e7e7"
OTHERS, OURS = "#8c8c8c", "#257de0"
STEPS = (0.01, 0.02, 0.05, 0.1, 0.2)


def draw(result: dict, title: str, names: dict[str, str]) -> str:
    """Only methods that accept values can stand here. The thin line is the 95% range of the wrong share."""
    points = []
    for method, name in names.items():
        found = result["methods"].get(method) or {}
        wrong, accepted = found.get("wrong_among_accepted"), found.get("accepted_of_printed")
        if wrong and accepted and wrong["share"] is not None and accepted["share"] is not None:
            low, high = wrong.get("interval95") or (wrong["share"],) * 2
            points.append((accepted["share"], wrong["share"], low, high, method, name, f"{wrong['count']} of {wrong['of']}"))
    top = max([0.05, *(min(p[3], 1) for p in points)])
    step = next((s for s in STEPS if top / s <= 6), STEPS[-1])
    top = min(ceil(top / step - 1e-9) * step, 1)

    def x(share): return LEFT + share * (WIDTH - LEFT - RIGHT)
    def y(share): return HEIGHT - BOTTOM - share / top * (HEIGHT - TOP - BOTTOM)
    def text(at_x, at_y, words, size=15, colour=SOFT, anchor="start", bold=False):
        return (f'<text x="{at_x:.1f}" y="{at_y:.1f}" font-size="{size}" fill="{colour}" text-anchor="{anchor}"'
                f' stroke="{PAPER}" stroke-width="3" paint-order="stroke"'
                f'{" font-weight=" + chr(34) + "700" + chr(34) if bold else ""}>{escape(words)}</text>')

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" font-family="system-ui, sans-serif">',
           "<title>Wrong values among accepted values, against the share of values accepted</title>",
           f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{PAPER}"/>',
           text(LEFT, 38, "How often is an accepted value wrong?", 24, INK, bold=True),
           text(LEFT, 64, f"{title}. {result['documents']} documents. Lower and further right is better."),
           text(LEFT, 86, "Thin lines are 95% ranges. Values with a printed label only. The tables show more methods.")]
    if result["simulated"]:
        out.append(text(WIDTH - RIGHT, 108, "SIMULATED, NOT A RESULT", 20, INK, "end", True))
    for n in range(round(top / step) + 1):
        out.append(f'<line x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(n * step):.1f}" y2="{y(n * step):.1f}" stroke="{GRID}"/>')
        out.append(text(LEFT - 10, y(n * step) + 5, f"{n * step:.0%}", 14, SOFT, "end"))
    for n in range(0, 11, 2):
        out.append(text(x(n / 10), HEIGHT - BOTTOM + 24, f"{n * 10}%", 14, SOFT, "middle"))
    out.append(text(LEFT, TOP - 14, "Wrong among accepted", 14, SOFT))
    out.append(text(WIDTH - RIGHT, HEIGHT - 22, "Accepted of all labelled values", 14, SOFT, "end"))
    points.sort(key=lambda p: p[4] == "kasauti")  # ours is drawn last, on top
    taken: list[tuple[float, float, float, float]] = []
    for share, wrong, low, high, *_ in points:
        taken += [(x(share) - 8, y(wrong) - 8, x(share) + 8, y(wrong) + 8), (x(share) - 3, y(min(high, top)), x(share) + 3, y(low))]
    for share, wrong, low, high, method, name, count in points:
        colour = OURS if method == "kasauti" else OTHERS
        out.append(f'<g><title>{escape(name)}: {count} accepted values wrong ({wrong:.1%}), {share:.1%} accepted</title>'
                   f'<line x1="{x(share):.1f}" x2="{x(share):.1f}" y1="{y(min(high, top)):.1f}" y2="{y(low):.1f}" stroke="{colour}" stroke-width="2"/>'
                   f'<circle cx="{x(share):.1f}" cy="{y(wrong):.1f}" r="7" fill="{colour}" stroke="{PAPER}" stroke-width="2"/></g>')
    for share, wrong, low, high, method, name, count in reversed(points):  # names: ours gets the best free spot
        size = 17 if method == "kasauti" else 14
        words = f"{name}: {count}"
        wide = len(words) * size * 0.56
        for shift, side in sorted(((n, s) for n in range(-30, 31) for s in (1, -1)), key=lambda c: (abs(c[0]), -c[1])):
            at = y(wrong) + 5 + shift * 10
            left = x(share) + 14 if side > 0 else x(share) - 14 - wide
            box = (left, at - size, left + wide, at + 4)
            if TOP + 2 < box[1] and box[3] < HEIGHT - BOTTOM - 2 and LEFT < box[0] and box[2] < WIDTH - 5 and not any(
                    box[0] < t[2] and box[2] > t[0] and box[1] < t[3] and box[3] > t[1] for t in taken):
                break
        taken.append(box)
        if abs(shift) > 1:
            out.append(f'<line x1="{x(share) + side * 8:.1f}" y1="{y(wrong):.1f}" x2="{x(share) + side * 13:.1f}" y2="{at - 5:.1f}" stroke="{SOFT}"/>')
        out.append(text(x(share) + side * 14, at, words, size, INK if method == "kasauti" else SOFT,
                        "start" if side > 0 else "end", method == "kasauti"))
    return "\n".join([*out, "</svg>"]) + "\n"
