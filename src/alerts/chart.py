"""The analyst's chart (SP-D, SP_D_HANDOFF.md section 11): 18K's daily candles with EMA20 and
EMA50, the support and resistance levels the analyst computed, the volume profile's value
area where volume exists, the paper account's trades, and today's live price.

DRAFT for the owner's review: not sent by any message until its layout is approved.
Rendered with matplotlib's Agg backend (no display), returned as PNG bytes for Telegram's
sendPhoto. Prices in M toman, as every message shows them.
"""

import io

import numpy as np

RIAL_PER_M_TOMAN = 1e7
COLORS = {"up": "#2e7d32", "down": "#c62828", "ema20": "#1565c0", "ema50": "#ef6c00", "support": "#2e7d32",
          "resistance": "#c62828", "value_area": "#9e9e9e", "live": "#6a1b9a", "grid": "#e0e0e0", "fib": "#8d6e63",
          "pattern": "#00838f", "target": "#00838f"}


def _apart(fig, labels, fixed=(), pad=1.5, passes=40):
    """Move labels that overlap another apart, vertically, in the order given: the later one goes up when its
    centre is at or above the other's, down when below. Text against text, and against `fixed` boxes (the legend);
    a label keeps its x. The right-hand price labels (gid "gutter") stand in one column and collide on height
    alone: a trend line's end at 26.70 and a level at 26.68 are read as one pair though they sit at different x."""
    from matplotlib.text import Annotation, Text
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    scale = 72.0 / fig.dpi                        # pixels to points, for an annotation's offset

    def box(t):
        return t if hasattr(t, "x0") else Text.get_window_extent(t, renderer)

    def shift(t, dy):
        if isinstance(t, Annotation):
            x, y = t.xyann
            t.xyann = (x, y + dy * scale)
        else:
            ax = t.axes
            px = ax.transData.transform(t.get_position())
            t.set_position(ax.transData.inverted().transform((px[0], px[1] + dy)))

    def overlaps(t, p):
        b, o = box(t), box(p)
        both = hasattr(p, "get_gid") and t.get_gid() == p.get_gid() == "gutter"
        return (both or (b.x0 < o.x1 + pad and o.x0 < b.x1 + pad)) and b.y0 < o.y1 + pad and o.y0 < b.y1 + pad

    placed = list(fixed)
    for t in labels:
        for _ in range(passes):
            hit = next((p for p in placed if overlaps(t, p)), None)
            if hit is None:
                break
            b, o = box(t), box(hit)
            up = (b.y0 + b.y1) / 2 >= (o.y0 + o.y1) / 2
            shift(t, (o.y1 - b.y0 + pad) if up else -(b.y1 - o.y0 + pad))
        placed.append(t)


def render(dates, opens, highs, lows, closes, ema20=None, ema50=None, supports=(), resistances=(),
           value_area=None, trades=(), live=None, title="18K", days=120, trend=None, fib=(), project=10,
           patterns=None, live_label="now", trades_label=None, levels=(), live_note=""):
    """PNG bytes. `supports`/`resistances`: prices (rial); `value_area`: {"val","vah","poc"};
    `trades`: (date, "BUY"|"SELL", price); `live`: today's price, drawn after the last candle;
    `trend`: caluclator.technical.trendlines() on the same arrays, drawn from their first
    swing and projected `project` days ahead (dotted); `fib`: [(ratio, price)] retracements.
    `live_label`: what the live price is called ("Daric sell"); `trades_label`: the legend's words for the B and
    S markers. `levels`: [(price, "support"|"resistance", words)], a flat line with its words above it (the two
    levels /Direction prints). `live_note`: what follows the live figure ("(market, tgju)"). Labels that would
    print over each other are moved apart vertically (_apart)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    k = max(0, len(closes) - days)
    o, h, l, c = (np.asarray(x[k:], dtype=float) / RIAL_PER_M_TOMAN for x in (opens, highs, lows, closes))
    ds = list(dates[k:])
    x = np.arange(len(c))
    fig, ax = plt.subplots(figsize=(9, 5.2), dpi=110)
    labels, markers = [], []                     # the texts _apart may move; the B and S, which sit on a price, stay
    ax.set_facecolor("white")
    ax.grid(True, color=COLORS["grid"], linewidth=0.6)
    for i in range(len(c)):
        color = COLORS["up"] if c[i] >= o[i] else COLORS["down"]
        ax.vlines(x[i], l[i], h[i], color=color, linewidth=0.8)
        lo_body, hi_body = sorted((o[i], c[i]))
        ax.add_patch(plt.Rectangle((x[i] - 0.35, lo_body), 0.7, max(hi_body - lo_body, 1e-3),
                                   facecolor=color, edgecolor=color, linewidth=0.5))
    if ema20 is not None:
        ax.plot(x, np.asarray(ema20[k:]) / RIAL_PER_M_TOMAN, color=COLORS["ema20"], linewidth=1.2, label="20D EMA")
    if ema50 is not None:
        ax.plot(x, np.asarray(ema50[k:]) / RIAL_PER_M_TOMAN, color=COLORS["ema50"], linewidth=1.2, label="50D EMA")
    if value_area:
        ax.axhspan(value_area["val"] / RIAL_PER_M_TOMAN, value_area["vah"] / RIAL_PER_M_TOMAN,
                   color=COLORS["value_area"], alpha=0.12, label="value area (volume)")
        ax.axhline(value_area["poc"] / RIAL_PER_M_TOMAN, color=COLORS["value_area"], linewidth=0.8, linestyle=":")
    last = len(c) - 1
    for kind, line in (trend or {}).items():
        if not line:
            continue
        # the most-touched resistance line beside the closest, thin and dashed (owner, 2026-10-18: option C)
        tested = kind == "resistance_tested"
        color = COLORS["resistance" if tested else kind]
        label = f"longer resistance line, touched {line['touches']} times" if tested else f"{kind} trend line"
        slope = (line["y2"] - line["y1"]) / (line["i2"] - line["i1"])
        start = max(line["i1"], k)
        xs = np.arange(start, k + last + 1)
        ys = (line["y1"] + slope * (xs - line["i1"])) / RIAL_PER_M_TOMAN
        ax.plot(xs - k, ys, color=color, linewidth=0.9 if tested else 1.4, linestyle="--" if tested else "-",
                alpha=0.75 if tested else 1.0, label=label)
        ahead = np.array([k + last, k + last + project])
        ya = (line["y1"] + slope * (ahead - line["i1"])) / RIAL_PER_M_TOMAN
        ax.plot(ahead - k, ya, color=color, linewidth=1.2, linestyle=":")
        labels.append(ax.text(last + project + 0.3, ya[-1], f"{ya[-1]:.2f}", color=color, fontsize=7, va="center",
                              gid="gutter"))
    for ratio, price in fib:
        y = price / RIAL_PER_M_TOMAN
        ax.axhline(y, color=COLORS["fib"], linewidth=0.7, linestyle=(0, (1, 3)), alpha=0.9)
        labels.append(ax.text(0.5, y, f"Fib {ratio * 100:.1f}% {y:.2f}", color=COLORS["fib"], fontsize=7, va="bottom"))
    for price, kind, words in levels:
        y = price / RIAL_PER_M_TOMAN
        ax.axhline(y, color=COLORS[kind], linewidth=1.1, linestyle="--", alpha=0.9)
        labels.append(ax.text(0.5, y, words, color=COLORS[kind], fontsize=7, va="bottom"))
    right = len(c) + 1.5
    for price, kind in [(p, "support") for p in supports] + [(p, "resistance") for p in resistances]:
        y = price / RIAL_PER_M_TOMAN
        ax.axhline(y, color=COLORS[kind], linewidth=0.9, linestyle="--", alpha=0.8)
        labels.append(ax.text(right, y, f"{y:.2f}", color=COLORS[kind], fontsize=8, va="center", gid="gutter"))
    index = {d: i for i, d in enumerate(ds)}
    drawn_trades = False
    for day, action, price in trades:
        if day in index:
            drawn_trades = True
            markers.append(ax.annotate("B" if action == "BUY" else "S", (index[day], price / RIAL_PER_M_TOMAN),
                        color="white", fontsize=7, ha="center", va="center", fontweight="bold",
                        bbox=dict(boxstyle="circle,pad=0.25", fc=COLORS["up"] if action == "BUY" else COLORS["down"],
                                  ec="none")))
    # the chart reader's findings (SP_D_HANDOFF.md section 37.4): ranges as boxes, events as markers,
    # a live pattern's measured target as a dotted line; nothing is drawn unless passed
    pat = patterns or {}
    for start, end, lo, hi, label in pat.get("boxes", ()):
        if end < ds[0]:
            continue
        x0 = index.get(start, 0) if start >= ds[0] else 0
        x1 = index.get(end, len(c) - 1)
        ax.add_patch(plt.Rectangle((x0 - 0.5, lo / RIAL_PER_M_TOMAN), x1 - x0 + 1, (hi - lo) / RIAL_PER_M_TOMAN,
                                   facecolor=COLORS["pattern"], alpha=0.10, edgecolor=COLORS["pattern"], linewidth=0.9))
        labels.append(ax.text(x0, hi / RIAL_PER_M_TOMAN, label, color=COLORS["pattern"], fontsize=7, va="bottom"))
    for day, price, label in pat.get("marks", ()):
        if day in index:
            labels.append(ax.annotate(label, (index[day], price / RIAL_PER_M_TOMAN), xytext=(0, -16),
                                      textcoords="offset points", color=COLORS["pattern"], fontsize=7, ha="center",
                                      arrowprops=dict(arrowstyle="->", color=COLORS["pattern"], lw=0.8)))
    for price, label in pat.get("targets", ()):
        y = price / RIAL_PER_M_TOMAN
        ax.axhline(y, color=COLORS["target"], linewidth=0.9, linestyle=(0, (4, 3)))
        labels.append(ax.text(len(c) + 1.5, y, f"{y:.2f} {label}", color=COLORS["target"], fontsize=7, va="center",
                              gid="gutter"))
    if live:
        y = live / RIAL_PER_M_TOMAN
        ax.scatter([len(c)], [y], color=COLORS["live"], s=28, zorder=5)
        labels.append(ax.text(len(c) + 0.6, y, f" {live_label} {y:.2f} {live_note}".rstrip(), color=COLORS["live"], fontsize=8,
                              va="center", fontweight="bold"))
    ticks = list(range(0, len(c), max(1, len(c) // 6)))
    ax.set_xticks(ticks)
    from timeutil import persian_day
    # the Persian dates every message uses (owner, 2026-10-22: "turn all into persian")
    ax.set_xticklabels([persian_day(ds[t]) for t in ticks], fontsize=8)
    ax.set_xlim(-1, len(c) + (23 if live_note else 16))      # room for the words around the live figure
    ax.tick_params(axis="y", labelsize=8)
    ax.set_ylabel("M toman", fontsize=8)
    ax.set_title(title, fontsize=10, loc="left")
    from matplotlib.legend_handler import HandlerTuple
    from matplotlib.lines import Line2D
    handles, names = ax.get_legend_handles_labels()
    if trades_label and drawn_trades:
        handles.append(tuple(Line2D([], [], marker="o", linestyle="", markersize=6, markerfacecolor=COLORS[k],
                                    markeredgecolor="none") for k in ("up", "down")))
        names.append(trades_label)
    legend = ax.legend(handles, names, loc="upper left", fontsize=7, frameon=False,
                       handler_map={tuple: HandlerTuple(ndivide=None, pad=0.3)})
    fig.tight_layout()
    fig.canvas.draw()
    _apart(fig, labels, fixed=[legend.get_window_extent(fig.canvas.get_renderer())]
           + [m.get_bbox_patch().get_window_extent(fig.canvas.get_renderer()) for m in markers])
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()
