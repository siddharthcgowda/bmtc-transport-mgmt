"""Draws the explanatory diagrams used in the User & Administrator Manual.

Run:  python docs/manual/source/diagrams.py   (writes PNG files to docs/manual/source/figs/)
The diagrams are drawn from facts checked in the code; they are not screenshots.
"""
from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "figs")
os.makedirs(OUT, exist_ok=True)

INK = "#1b2430"
BLUE = "#0b5d8f"
GREEN = "#2e7d32"
ORANGE = "#c0631a"
RED = "#c62828"
GREY = "#5b6675"
LIGHT = {"blue": "#e3f0f9", "green": "#e8f5e9", "orange": "#fdf0e4", "red": "#fdecea", "grey": "#f1f3f5"}

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})


def box(ax, x, y, w, h, text, fc, ec, size=9.5, bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fc, ec=ec, lw=1.4))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size, color=INK,
            fontweight="bold" if bold else "normal", wrap=True)


def arrow(ax, x1, y1, x2, y2, color=GREY, text=None, style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style, mutation_scale=14, color=color, lw=1.4,
                                 linestyle=ls))
    if text:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.12, text, ha="center", va="bottom", fontsize=8, color=color)


def save(fig, name):
    fig.savefig(os.path.join(OUT, name), dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def overview():
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.set_xlim(0, 10); ax.set_ylim(0, 4.6); ax.axis("off")
    box(ax, 0.1, 3.2, 2.9, 1.1, "Passenger website\n(no login)\nRoutes · Journey · Fare ·\nComplaints", LIGHT["green"], GREEN, 9)
    box(ax, 0.1, 1.5, 2.9, 1.1, "Administrator website\n(login required)\nFleet · Allocations · ML ·\nRecommendations · Settings", LIGHT["blue"], BLUE, 9)
    box(ax, 3.9, 1.9, 2.2, 2.0, "Web API\n(Flask)\n\nchecks every input;\nadmin pages need a\nsigned-in ADMIN", LIGHT["grey"], GREY, 9)
    box(ax, 7.0, 3.0, 2.9, 1.3, "MySQL\nroutes, stops, timetables, buses,\ntrips, allocations, maintenance,\nfares, forecasts, recommendations", LIGHT["orange"], ORANGE, 8.5)
    box(ax, 7.0, 1.2, 2.9, 1.3, "MongoDB\ncomplaints & feedback,\nML training runs, optimizer runs,\naudit event log", LIGHT["orange"], ORANGE, 8.5)
    box(ax, 3.9, 0.1, 2.2, 1.1, "Offline tools (command line)\ndata generator · ML training\n· optimizer", LIGHT["grey"], GREY, 8.2)
    arrow(ax, 3.0, 3.75, 3.9, 3.3)
    arrow(ax, 3.0, 2.05, 3.9, 2.5)
    arrow(ax, 6.1, 3.3, 7.0, 3.6)
    arrow(ax, 6.1, 2.5, 7.0, 1.9)
    arrow(ax, 6.1, 0.65, 7.0, 1.4, ls="--")
    arrow(ax, 6.1, 0.85, 7.0, 3.1, ls="--")
    save(fig, "overview.png")


def capacity():
    fig, ax = plt.subplots(figsize=(10, 3.4))
    ax.set_xlim(0, 100); ax.set_ylim(-1.6, 3.5); ax.axis("off")
    ax.add_patch(Rectangle((0, 0.9), 40, 1.0, fc="#c8e6c9", ec=GREEN, lw=1.2))
    ax.add_patch(Rectangle((40, 0.9), 20, 1.0, fc="#ffe0b2", ec=ORANGE, lw=1.2))
    ax.add_patch(Rectangle((60, 0.9), 20, 1.0, fc="#ffcdd2", ec=RED, lw=1.2))
    ax.text(20, 1.4, "40 seats", ha="center", va="center", fontsize=11, fontweight="bold", color=INK)
    ax.text(50, 1.4, "+20 standing", ha="center", va="center", fontsize=10, color=INK)
    ax.text(70, 1.4, "+20 more (crush)", ha="center", va="center", fontsize=10, color=INK)
    for x, lab, col, ha in ((40, "Seating capacity = 40", GREEN, "right"), (60, "Rated capacity = 60", ORANGE, "center"),
                            (80, "Crush capacity = 80", RED, "left")):
        ax.plot([x, x], [0.7, 2.25], color=col, lw=2)
        ax.text(x + {"right": -1, "center": 0, "left": 1}[ha], 2.45, lab, ha=ha, fontsize=9.5, color=col, fontweight="bold")
    ax.annotate("", xy=(52, 0.55), xytext=(0, 0.55), arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.6))
    ax.text(26, 0.1, "Example: 52 people on board at the busiest moment", ha="center", fontsize=9.5, color=INK)
    ax.annotate("", xy=(52, -0.45), xytext=(40, -0.45), arrowprops=dict(arrowstyle="<|-|>", color=ORANGE, lw=1.6))
    ax.text(46, -0.95, "standing passengers = 52 − 40 = 12", ha="center", fontsize=9.5, color=ORANGE, fontweight="bold")
    ax.text(0, -1.45, "Standing passengers = max(0, people on board at the busiest point − 40 seats).  "
            "A trip with at least one standing passenger counts as an overcrowded trip.", fontsize=8.6, color=GREY)
    ax.text(0, 3.2, "One bus type (D12, synthetic figures). The optimizer only uses the seat count.", fontsize=8.6, color=GREY)
    save(fig, "capacity.png")


def workflow():
    fig, ax = plt.subplots(figsize=(10, 5.4))
    ax.set_xlim(0, 10); ax.set_ylim(0, 5.4); ax.axis("off")
    steps = [
        (0.1, 4.0, "1  Past trips\n(synthetic history)\nload of every trip", LIGHT["grey"], GREY),
        (2.1, 4.0, "2  Daily demand\nper route (riders,\nstanding passengers)", LIGHT["grey"], GREY),
        (4.1, 4.0, "3  ML forecast\npassengers per route\nfor the target day", LIGHT["blue"], BLUE),
        (6.1, 4.0, "4  Optimizer\nbuses per route\nand which bus where", LIGHT["blue"], BLUE),
        (8.1, 4.0, "5  Recommendation\nstored as PENDING\n(advice only)", LIGHT["orange"], ORANGE),
    ]
    for x, y, t, fc, ec in steps:
        box(ax, x, y, 1.8, 1.1, t, fc, ec, 8.3)
    for x in (1.9, 3.9, 5.9, 7.9):
        arrow(ax, x, 4.55, x + 0.2, 4.55)
    box(ax, 6.1, 2.0, 3.8, 1.3, "6  Administrator reviews\ncompares current vs recommended,\nmay move / add / take out bus lines", LIGHT["orange"], ORANGE, 8.5)
    arrow(ax, 9.0, 4.0, 8.4, 3.3)
    box(ax, 6.1, 0.1, 1.8, 1.2, "7a  Approve\n(tick the review box)\none database\ntransaction", LIGHT["green"], GREEN, 8.2)
    box(ax, 8.1, 0.1, 1.8, 1.2, "7b  Reject\n(optional note)\nnothing else\nchanges", LIGHT["red"], RED, 8.2)
    arrow(ax, 7.0, 2.0, 7.0, 1.3, GREEN)
    arrow(ax, 9.0, 2.0, 9.0, 1.3, RED)
    box(ax, 2.6, 0.1, 2.8, 1.2, "Official allocation for that day\n(replaced; every change logged\nin Allocation history)", LIGHT["green"], GREEN, 8.4, bold=True)
    arrow(ax, 6.1, 0.7, 5.4, 0.7, GREEN)
    ax.text(0.1, 2.9, "What changes the database?", fontsize=9.5, fontweight="bold", color=INK)
    ax.text(0.1, 2.0, "• Steps 3 and 4 write forecasts and a\n  PENDING recommendation only.\n"
            "• Only step 7a changes which bus runs\n  on which route.\n• No bus is ever moved automatically.",
            fontsize=8.6, color=INK, va="center")
    save(fig, "workflow.png")


def complaint_flow():
    fig, ax = plt.subplots(figsize=(10, 2.9))
    ax.set_xlim(0, 10); ax.set_ylim(-0.4, 2.6); ax.axis("off")
    box(ax, 0.1, 0.9, 1.8, 0.9, "Passenger submits\n(tracking code\nCMP-…)", LIGHT["grey"], GREY, 8.5)
    box(ax, 2.5, 0.9, 1.5, 0.9, "OPEN", LIGHT["orange"], ORANGE, 11, True)
    box(ax, 4.9, 0.9, 1.9, 0.9, "IN_PROGRESS", LIGHT["blue"], BLUE, 11, True)
    box(ax, 7.8, 1.6, 2.0, 0.8, "RESOLVED (final)", LIGHT["green"], GREEN, 10, True)
    box(ax, 7.8, 0.2, 2.0, 0.8, "REJECTED (final)", LIGHT["red"], RED, 10, True)
    arrow(ax, 1.9, 1.35, 2.5, 1.35)
    arrow(ax, 4.0, 1.35, 4.9, 1.35, BLUE)
    arrow(ax, 6.8, 1.5, 7.8, 2.0, GREEN)
    arrow(ax, 6.8, 1.2, 7.8, 0.6, RED)
    arrow(ax, 3.25, 1.8, 7.8, 2.25, GREEN, ls="--")
    arrow(ax, 3.25, 0.9, 7.8, 0.4, RED, ls="--")
    ax.text(0.1, -0.3, "Only an administrator changes the status. Dashed arrows: an OPEN complaint can be closed directly.",
            fontsize=8.4, color=GREY)
    save(fig, "complaint_flow.png")


def solver_status():
    fig, ax = plt.subplots(figsize=(10, 2.2))
    ax.set_xlim(0, 10); ax.set_ylim(0, 2.2); ax.axis("off")
    box(ax, 0.1, 0.6, 2.2, 1.0, "Stage 1\nleast crowding\n(+ minimum service)", LIGHT["blue"], BLUE, 8.8)
    box(ax, 3.0, 0.6, 2.2, 1.0, "Stage 2\nsame crowding,\nfewest changes", LIGHT["blue"], BLUE, 8.8)
    box(ax, 6.0, 1.15, 3.9, 0.8, "Both Optimal → saved as PENDING", LIGHT["green"], GREEN, 8.8)
    box(ax, 6.0, 0.1, 3.9, 0.8, "Any other status → error, nothing saved", LIGHT["red"], RED, 8.8)
    arrow(ax, 2.3, 1.1, 3.0, 1.1)
    arrow(ax, 5.2, 1.25, 6.0, 1.5, GREEN)
    arrow(ax, 5.2, 0.95, 6.0, 0.5, RED)
    save(fig, "solver.png")


if __name__ == "__main__":
    overview(); capacity(); workflow(); complaint_flow(); solver_status()
    print("diagrams written to", OUT)
