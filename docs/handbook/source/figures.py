"""Figures for the handbook (matplotlib). Numbers come from the repository's configs and reports."""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import yaml
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

REPO = os.environ.get("BMTC_REPO") or str(Path(__file__).resolve().parents[3])
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figs")
os.makedirs(OUT, exist_ok=True)

BLUE, ORANGE, AQUA, GREY, INK, RED, GREEN, PURPLE = ("#0b5d8f", "#d9822b", "#2a9d8f", "#8a97a6", "#1b2430",
                                                      "#b3471b", "#1f7a4d", "#6b3fa0")
LIGHT = {"blue": "#e3eef7", "orange": "#fbeadb", "aqua": "#e0f2ef", "grey": "#eef1f4", "purple": "#efe8f7",
         "green": "#e4f3ea", "red": "#f9e4dc"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.edgecolor": "#6b7785", "axes.labelcolor": INK,
                     "xtick.color": "#4a5563", "ytick.color": "#4a5563", "axes.titleweight": "bold",
                     "axes.titlesize": 10})
DPI = 220


def save(fig, name):
    fig.savefig(os.path.join(OUT, name), dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def box(ax, x, y, w, h, text, fc="blue", ec=BLUE, fs=8.5, bold=False, align="center", r=0.02):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0.004,rounding_size={r}",
                                fc=LIGHT.get(fc, fc), ec=ec, lw=1.1))
    ha = "center" if align == "center" else "left"
    tx = x + w / 2 if align == "center" else x + 0.012
    ax.text(tx, y + h / 2, text, ha=ha, va="center", fontsize=fs, color=INK,
            fontweight="bold" if bold else "normal", linespacing=1.35)


def arrow(ax, a, b, text=None, color="#4a5563", style="-|>", ls="-", fs=7.5, rad=0.0, tx=None):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle=style, mutation_scale=11, color=color, lw=1.1, ls=ls,
                                 connectionstyle=f"arc3,rad={rad}"))
    if text:
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if tx:
            mx, my = tx
        ax.text(mx, my, text, fontsize=fs, color="#3c4654", ha="center", va="center",
                bbox=dict(fc="white", ec="none", pad=0.6))


def canvas(w=10, h=6):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    return fig, ax


# ---------------------------------------------------------------------------- architecture
def architecture():
    fig, ax = canvas(10, 7.2)
    box(ax, 0.05, 0.86, 0.9, 0.11, "Browser — React 18 + TypeScript SPA (Vite, MUI, Recharts, React Router)\n"
        "/  passenger pages (no login)            /admin/*  administrator pages (JWT cookie)", "blue", BLUE, 9)
    box(ax, 0.05, 0.60, 0.9, 0.17, "", "grey", GREY)
    ax.text(0.5, 0.745, "Flask REST API  (backend/app)  — 43 endpoints", ha="center", fontsize=9.5, fontweight="bold")
    for i, (t, c) in enumerate([("auth", "orange"), ("public", "blue"), ("complaints", "aqua"), ("admin", "purple"),
                                ("ml", "green"), ("recommendations", "red")]):
        box(ax, 0.075 + i * 0.145, 0.66, 0.13, 0.05, t, c, GREY, 8)
    ax.text(0.5, 0.625, "pydantic validation · error mapping · connection pool · db.call()/transaction() · event log",
            ha="center", fontsize=7.6, color="#3c4654")
    box(ax, 0.05, 0.30, 0.26, 0.2, "MySQL 8.4\nsystem of record\n27 tables · 7 views\n11 procedures · 4 functions\n17 triggers",
        "blue", BLUE, 8.3)
    box(ax, 0.37, 0.30, 0.26, 0.2, "MongoDB 7\ncomplaints · ml_runs\noptimization_runs\nevent_logs\n($jsonSchema validators)",
        "aqua", AQUA, 8.3)
    box(ax, 0.69, 0.30, 0.26, 0.2, "Python packages\nbmtc_ml  (forecast)\nbmtc_optim  (ILP)\nimported lazily by the API,\nalso run as CLIs",
        "green", GREEN, 8.3)
    box(ax, 0.05, 0.04, 0.58, 0.15, "Offline: reference/ (GTFS-derived CSVs, ODbL) → datagen/ (config + seed)\n"
        "generates six months of synthetic operations;\nbulk LOAD DATA into MySQL, complaints into MongoDB",
        "orange", ORANGE, 8.2)
    box(ax, 0.69, 0.04, 0.26, 0.15, "Docker Compose\nmysql:8.4 + mongo:7.0\nports bound to 127.0.0.1\ninit scripts auto-run", "grey", GREY, 8.2)
    arrow(ax, (0.5, 0.86), (0.5, 0.775), "REST/JSON over /api (Vite proxy in dev)")
    arrow(ax, (0.18, 0.60), (0.18, 0.50), "parameterised SQL")
    arrow(ax, (0.5, 0.60), (0.5, 0.50), "PyMongo")
    arrow(ax, (0.82, 0.60), (0.82, 0.50), "function calls")
    ax.text(0.82, 0.275, "they open their own MySQL/MongoDB connections", ha="center", fontsize=7, color="#3c4654")
    arrow(ax, (0.18, 0.19), (0.18, 0.30), "bulk load")
    arrow(ax, (0.45, 0.19), (0.45, 0.30), "complaints")
    save(fig, "architecture.png")


def pipeline():
    fig, ax = canvas(10, 4.6)
    steps = [("1  Reference data\nreal routes, stops,\ntimetable (GTFS)", "orange", ORANGE),
             ("2  Synthetic history\n183 days of trips,\nloads, tickets", "orange", ORANGE),
             ("3  MySQL summaries\ndaily_route_demand\nroute_band_profile", "blue", BLUE),
             ("4  ML forecast\nD̂[r] for day d\n(+10/90 % bounds)", "green", GREEN),
             ("5  Two-stage ILP\nwhich bus on\nwhich route", "purple", PURPLE)]
    for i, (t, c, e) in enumerate(steps):
        box(ax, 0.01 + i * 0.2, 0.58, 0.17, 0.3, t, c, e, 8.2)
        if i:
            arrow(ax, (0.18 + (i - 1) * 0.2, 0.73), (0.01 + i * 0.2, 0.73))
    box(ax, 0.62, 0.08, 0.17, 0.3, "6  PENDING\nrecommendation\n(advisory only)", "red", RED, 8.2)
    box(ax, 0.38, 0.08, 0.19, 0.3, "7  Admin review\ncompare · edit lines\napprove / reject", "grey", GREY, 8.2)
    box(ax, 0.08, 0.08, 0.24, 0.3, "8  sp_approve_recommendation\nONE transaction →\ndaily_allocation (official)", "blue", BLUE, 8.2)
    arrow(ax, (0.895, 0.58), (0.72, 0.38), rad=-0.2)
    arrow(ax, (0.62, 0.23), (0.57, 0.23))
    arrow(ax, (0.38, 0.23), (0.32, 0.23), "approve")
    arrow(ax, (0.2, 0.38), (0.3, 0.58), "tomorrow's history", ls="--", rad=-0.3, tx=(0.2, 0.49))
    save(fig, "pipeline.png")


# ---------------------------------------------------------------------------- ER diagram
def er():
    fig, ax = canvas(11, 8.6)
    T = {}

    def table(name, x, y, cols, c="blue", e=BLUE, w=0.19):
        h = 0.03 + 0.024 * len(cols)
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.003,rounding_size=0.008",
                                    fc="white", ec=e, lw=1.1))
        ax.add_patch(FancyBboxPatch((x, y + h - 0.03), w, 0.03, boxstyle="round,pad=0.003,rounding_size=0.008",
                                    fc=e, ec=e, lw=1.1))
        ax.text(x + w / 2, y + h - 0.015, name, ha="center", va="center", color="white", fontsize=8,
                fontweight="bold")
        for k, col in enumerate(cols):
            ax.text(x + 0.008, y + h - 0.045 - 0.024 * k, col, fontsize=6.6, va="center", color=INK,
                    family="DejaVu Sans Mono")
        T[name] = (x, y, w, h)

    table("service_policy", 0.01, 0.80, ["PK service_type", "max_headway_min", "service_start/end"], e=GREY)
    table("route", 0.25, 0.74, ["PK route_id", "UK route_no", "FK service_type", "FK origin/dest stop",
                                "round_trip_min, layover"])
    table("stop", 0.52, 0.80, ["PK stop_id", "UK gtfs_stop_id", "stop_name, lat, lon", "UK ttmc_marker (gen.)"])
    table("route_stop", 0.52, 0.56, ["PK route_id, direction,", "   stop_sequence", "FK stop_id",
                                     "UK (route,dir,stop)", "distance, offset"])
    table("timetable", 0.79, 0.80, ["PK timetable_id", "FK route_id", "direction, day_type", "departure_time"], e=GREY)
    table("fare_slab", 0.79, 0.60, ["PK fare_slab_id", "min/max_intervals", "fare_inr"], e=GREY)
    table("bus_type", 0.01, 0.54, ["PK bus_type_id", "seating < rated", "  < crush capacity"], e=GREY)
    table("route_bus_type_compat", 0.25, 0.56, ["PK route_id,", "   bus_type_id"], e=GREY, w=0.2)
    table("bus", 0.01, 0.30, ["PK bus_id", "UK registration_no", "FK bus_type_id", "lifecycle"])
    table("calendar_date", 0.25, 0.40, ["PK cal_date", "day_of_week (gen.)", "is_weekend (gen.)"], e=GREY)
    table("bus_availability", 0.01, 0.08, ["PK cal_date, bus_id", "status (non-AVAILABLE)", "reason"], c="aqua", e=AQUA)
    table("maintenance_record", 0.24, 0.12, ["PK maintenance_id", "FK bus_id", "start/end_date"], e=AQUA)
    table("daily_allocation", 0.47, 0.30, ["PK cal_date, bus_id", "UK (date,bus,route)", "FK route_id",
                                           "source, FK rec_id"], e=PURPLE)
    table("trip", 0.47, 0.03, ["PK trip_id", "FK (date,bus,route)", "   → daily_allocation", "driver, conductor",
                               "total_boarded", "max_onboard"], e=PURPLE)
    table("trip_ticket_summary", 0.72, 0.03, ["PK trip_id, category,", "   fare_slab_id", "ticket_count, revenue"],
          e=PURPLE, w=0.2)
    table("allocation_recommendation", 0.68, 0.30, ["PK recommendation_id", "target_date, status",
                                                    "UK approved_marker", "mongo_run_id"], e=RED, w=0.23)

    def link(a, b, pa="r", pb="l", lab=None, rad=0.0, pq=None):
        xa, ya, wa, ha = T[a]
        xb, yb, wb, hb = T[b]
        p = {"r": (xa + wa, ya + ha / 2), "l": (xa, ya + ha / 2), "t": (xa + wa / 2, ya + ha), "b": (xa + wa / 2, ya)}[pa]
        q = {"r": (xb + wb, yb + hb / 2), "l": (xb, yb + hb / 2), "t": (xb + wb / 2, yb + hb), "b": (xb + wb / 2, yb)}[pb]
        if pq:
            p, q = pq
        arrow(ax, q, p, lab, style="-|>", color="#6b7785", fs=6.5, rad=rad)

    link("service_policy", "route", "r", "l")
    link("stop", "route", "l", "r")
    link("route", "route_stop", "r", "l")
    link("stop", "route_stop", "b", "t")
    link("route", "timetable", "t", "t", rad=0.12)
    link("bus_type", "bus", "b", "t")
    link("bus_type", "route_bus_type_compat", "r", "l")
    link("route", "route_bus_type_compat", "b", "t")
    link("bus", "bus_availability", "b", "t")
    link("bus", "maintenance_record", "r", "t", pq=((0.20, 0.33), (0.335, 0.21)))
    link("bus", "daily_allocation", "r", "l", pq=((0.20, 0.36), (0.47, 0.36)))
    link("daily_allocation", "trip", "b", "t", "composite FK")
    link("trip", "trip_ticket_summary", "r", "l")
    link("fare_slab", "trip_ticket_summary", "b", "t", pq=((0.905, 0.60), (0.905, T["trip_ticket_summary"][1] + T["trip_ticket_summary"][3])))
    link("allocation_recommendation", "daily_allocation", "l", "r")
    ax.set_ylim(0, 1.06)
    ax.text(0.01, 1.05, "Arrows point from the referencing (child) table to the referenced (parent) table. "
            "PK = primary key, UK = unique key, FK = foreign key, gen. = generated column.\n"
            "Date columns of bus_availability, maintenance_record, daily_allocation and trip also reference "
            "calendar_date (lines omitted for clarity).", fontsize=7.5, color="#3c4654", va="top")
    save(fig, "er_core.png")


def er_decision():
    fig, ax = canvas(10, 4.4)
    box(ax, 0.02, 0.62, 0.2, 0.3, "model_version\nalgorithm, window\nMAE/RMSE/WAPE/R²\nmongo_run_id", "green", GREEN, 8)
    box(ax, 0.30, 0.62, 0.2, 0.3, "demand_prediction\nPK (route, date,\nmodel_version)\npredicted, lower, upper", "green", GREEN, 8)
    box(ax, 0.58, 0.62, 0.2, 0.3, "allocation_\nrecommendation\nstatus · objective\ncreated/reviewed_by", "red", RED, 8)
    box(ax, 0.82, 0.70, 0.17, 0.22, "app_user\nbcrypt hash\nrole = ADMIN", "grey", GREY, 8)
    box(ax, 0.44, 0.08, 0.22, 0.3, "recommendation_line\nPK (rec, bus)\nroute_id\nis_admin_edit", "red", RED, 8)
    box(ax, 0.72, 0.08, 0.26, 0.3, "recommendation_route_summary\nPK (rec, route)\ncurrent vs recommended\nbuses & standee-trips", "red", RED, 8)
    box(ax, 0.02, 0.08, 0.36, 0.3, "daily_route_demand  (summary)\nroute_band_profile (h, α)  (summary)\n"
        "allocation_history  (audit, no FKs)", "blue", BLUE, 8)
    arrow(ax, (0.30, 0.77), (0.22, 0.77))
    arrow(ax, (0.58, 0.77), (0.50, 0.77), "model used", fs=6.5)
    arrow(ax, (0.55, 0.38), (0.64, 0.62))
    arrow(ax, (0.85, 0.38), (0.72, 0.62))
    arrow(ax, (0.78, 0.80), (0.82, 0.80))
    save(fig, "er_decision.png")


# ---------------------------------------------------------------------------- state machines
def states_recommendation():
    fig, ax = canvas(9, 3.4)
    box(ax, 0.03, 0.40, 0.18, 0.22, "PENDING\n(lines editable)", "orange", ORANGE, 9, True)
    box(ax, 0.42, 0.70, 0.18, 0.22, "APPROVED\n(written to\ndaily_allocation)", "green", GREEN, 8.5, True)
    box(ax, 0.42, 0.08, 0.18, 0.22, "REJECTED\n(with note)", "red", RED, 9, True)
    box(ax, 0.78, 0.40, 0.19, 0.22, "SUPERSEDED", "grey", GREY, 9, True)
    arrow(ax, (0.21, 0.56), (0.42, 0.80), "sp_approve_recommendation", fs=7)
    arrow(ax, (0.21, 0.46), (0.42, 0.20), "sp_reject_recommendation", fs=7)
    arrow(ax, (0.21, 0.51), (0.78, 0.51), "another rec. for the same date approved", fs=7)
    arrow(ax, (0.60, 0.80), (0.83, 0.62), "later approval\nfor same date", fs=7)
    ax.text(0.03, 0.95, "created by the optimizer (INSERT … status='PENDING')", fontsize=7.5, color="#3c4654")
    arrow(ax, (0.12, 0.92), (0.12, 0.62))
    save(fig, "states_rec.png")


def states_complaint():
    fig, ax = canvas(9, 3.0)
    ax.set_ylim(-0.25, 1.2)
    box(ax, 0.02, 0.35, 0.17, 0.3, "OPEN", "orange", ORANGE, 9.5, True)
    box(ax, 0.36, 0.35, 0.2, 0.3, "IN_PROGRESS", "blue", BLUE, 9.5, True)
    box(ax, 0.78, 0.65, 0.2, 0.28, "RESOLVED", "green", GREEN, 9.5, True)
    box(ax, 0.78, 0.05, 0.2, 0.28, "REJECTED", "red", RED, 9.5, True)
    arrow(ax, (0.19, 0.5), (0.36, 0.5))
    arrow(ax, (0.56, 0.55), (0.78, 0.78))
    arrow(ax, (0.56, 0.45), (0.78, 0.2))
    arrow(ax, (0.12, 0.65), (0.78, 0.84), rad=-0.25, text="direct", fs=7, tx=(0.42, 1.08))
    arrow(ax, (0.12, 0.35), (0.78, 0.13), rad=0.25, text="direct", fs=7, tx=(0.42, -0.14))
    save(fig, "states_complaint.png")


# ---------------------------------------------------------------------------- demand figures
def demand_curves():
    cfg = yaml.safe_load(open(f"{REPO}/datagen/config.yaml"))
    tod = cfg["demand"]["time_of_day"]
    h = np.linspace(5, 23, 400)
    fig, axes = plt.subplots(1, 4, figsize=(11, 2.9), sharey=True)
    for ax, prof in zip(axes, ["IT_CORRIDOR", "CITY", "SUBURBAN", "AIRPORT"]):
        t = tod[prof]
        for direction, col in (("FROM_TTMC", BLUE), ("TO_TTMC", ORANGE)):
            am, pm = t["am"], t["pm"]
            if direction == "TO_TTMC":
                am, pm = {**am, "weight": pm["weight"]}, {**pm, "weight": am["weight"]}
            for weekend, ls in ((False, "-"), (True, ":")):
                damp = cfg["demand"]["weekend_peak_damping"] if weekend else 1.0
                lam = np.full_like(h, t["base"])
                for p in (am, pm):
                    lam += damp * p["weight"] * np.exp(-0.5 * ((h - p["centre"]) / p["width"]) ** 2)
                if weekend:
                    b = cfg["demand"]["weekend_midday_bump"]
                    lam += b["weight"] * np.exp(-0.5 * ((h - b["centre"]) / b["width"]) ** 2)
                ax.plot(h, lam, color=col, ls=ls, lw=1.6,
                        label=f"{'away from' if direction == 'FROM_TTMC' else 'towards'} TTMC, {'weekend' if weekend else 'weekday'}")
        for b in cfg["time_bands"][1:4:2]:
            s = int(b["start"][:2]) + int(b["start"][3:5]) / 60
            e = int(b["end"][:2]) + int(b["end"][3:5]) / 60
            ax.axvspan(s, e, color="#eef1f4", zorder=0)
        ax.set_title({"IT_CORRIDOR": "IT corridor"}.get(prof, prof.title()))
        ax.set_xticks([6, 9, 12, 15, 18, 21])
        ax.set_xlabel("hour of day")
    axes[0].set_ylabel("relative arrival intensity λ(t)")
    hs, ls_ = axes[0].get_legend_handles_labels()
    fig.legend(hs, ls_, fontsize=7.5, frameon=False, loc="lower center", ncol=4, bbox_to_anchor=(0.5, -0.01))
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    save(fig, "demand_tod.png")

    dow = cfg["demand"]["day_of_week"]
    fig, ax = plt.subplots(figsize=(8, 2.7))
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    x = np.arange(7)
    for k, (prof, col) in enumerate(zip(dow, [BLUE, ORANGE, AQUA, PURPLE])):
        ax.bar(x + (k - 1.5) * 0.2, dow[prof], 0.2, color=col, label=prof.replace("_", " ").title())
    ax.set_xticks(x, days)
    ax.axhline(1, color=GREY, lw=0.8, ls="--")
    ax.set_ylabel("multiplier DOW")
    ax.legend(ncol=4, fontsize=7.5, frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.18))
    save(fig, "demand_dow.png")


def ar1():
    rng = np.random.default_rng(3)
    n = 120
    fig, ax = plt.subplots(figsize=(8.5, 2.6))
    for phi, col in ((0.0, GREY), (0.6, BLUE)):
        u, us = 0.0, []
        g = np.random.default_rng(7)
        for _ in range(n):
            u = phi * u + g.normal(0, 0.07)
            us.append(u)
        ax.plot(np.exp(us), color=col, lw=1.3, label=f"φ = {phi}: {'independent noise' if phi == 0 else 'AR(1) persistence'}")
    ax.set_xlabel("day")
    ax.set_ylabel("exp(u[r,d])")
    ax.legend(frameon=False, fontsize=7.5)
    save(fig, "ar1.png")


# ---------------------------------------------------------------------------- trip schedule
def schedule():
    f, t, layover, n = 34.8, 32.5, 10.0, 5
    cycle = f + t + layover
    half = layover / 2
    start, end = 300.0, 1380.0
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.4), sharey=True)
    for ax, mode in zip(axes, ("even", "bunched")):
        for j in range(n):
            if mode == "even":
                phase = start + j * cycle / n
            else:
                phase = start + (j // 2) * cycle / math.ceil(n / 2) + (0 if j % 2 == 0 else 0)
            col = plt.cm.tab10(j)
            k = 0
            dep = phase
            while dep + f <= 300 + 260 and k < 5:
                ax.plot([dep, dep + f], [0, 1], color=col, lw=1.4)
                ret = dep + f + half
                ax.plot([dep + f, ret], [1, 1], color=col, lw=1.4)
                ax.plot([ret, ret + t], [1, 0], color=col, lw=1.4)
                ax.plot([ret + t, ret + t + half], [0, 0], color=col, lw=1.4)
                dep += cycle
                k += 1
        ax.set_xlim(300, 520)
        ax.set_yticks([0, 1], ["TTMC", "far terminal"])
        ax.set_xticks([300, 360, 420, 480], ["05:00", "06:00", "07:00", "08:00"])
        ax.set_title("even headway cycle / n  (after fix D27)" if mode == "even" else
                     "illustration of uneven departures (bunching)")
    axes[0].set_ylabel("position on route")
    fig.tight_layout()
    save(fig, "schedule.png")


# ---------------------------------------------------------------------------- load along a trip
def load_profile():
    board = np.array([14, 6, 9, 5, 7, 3, 4, 2, 1, 0, 0])
    alight = np.array([0, 1, 2, 3, 4, 6, 7, 8, 6, 5, 9])
    load = np.cumsum(board) - np.cumsum(alight)
    s = np.arange(1, len(board) + 1)
    fig, ax = plt.subplots(figsize=(8.5, 2.9))
    ax.bar(s - 0.2, board, 0.4, color=BLUE, label="boarding")
    ax.bar(s + 0.2, -alight, 0.4, color=ORANGE, label="alighting (negative)")
    ax.step(s, load, where="post", color=INK, lw=1.8, label="on board after the stop")
    ax.axhline(40, color=RED, ls="--", lw=1)
    ax.text(10.6, 41.5, "seats = 40", color=RED, fontsize=7.5, ha="right")
    i = int(np.argmax(load))
    ax.annotate(f"max_onboard = {load.max()}", (s[i] + 0.5, load[i]), (s[i] + 2.2, load[i] + 6), fontsize=8,
                arrowprops=dict(arrowstyle="->", color=INK))
    ax.set_xlabel("stop sequence")
    ax.set_xticks(s)
    ax.set_ylabel("passengers")
    ax.axhline(0, color=GREY, lw=0.6)
    ax.set_ylim(-14, 48)
    ax.legend(frameon=False, fontsize=7.5, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.16))
    ax.text(0.99, 0.02, f"total_boarded = {board.sum()}", transform=ax.transAxes, ha="right", fontsize=8)
    save(fig, "load_profile.png")


# ---------------------------------------------------------------------------- optimizer figures
def standee_curves():
    L, tau, seats = 3000.0, 2.7, 40
    n = np.arange(0, 41)
    cap = n * seats * tau
    plain = np.maximum(0, L - cap)
    rho = np.quantile(np.random.default_rng(1).lognormal(0, 0.35, 5000), (np.arange(20) + 0.5) / 20)
    rho = rho / rho.mean()
    uneven = np.array([np.mean(np.maximum(0, rho * L - c)) for c in cap])
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.3))
    ax = axes[0]
    ax.plot(n, plain, color=GREY, lw=2, label="plain band model  max(0, L − 40·τ·n)")
    ax.plot(n, uneven, color=BLUE, lw=2, label="with uneven loading  (1/J) Σ max(0, ρ_j·L − 40·τ·n)")
    ax.set_xlabel("buses on the route, n")
    ax.set_ylabel("expected standee-trips in band")
    ax.legend(frameon=False, fontsize=7.5)
    ax.set_title("Standee-trips fall convexly as buses are added")
    ax = axes[1]
    mb_p = -np.diff(plain)
    mb_u = -np.diff(uneven)
    ax.bar(n[1:] - 0.2, mb_p, 0.4, color=GREY, label="plain")
    ax.bar(n[1:] + 0.2, mb_u, 0.4, color=BLUE, label="uneven loading")
    ax.set_xlabel("n-th bus added")
    ax.set_ylabel("standee-trips removed by that bus")
    ax.set_title("Marginal benefit is non-increasing (diminishing returns)")
    ax.legend(frameon=False, fontsize=7.5)
    fig.tight_layout()
    save(fig, "standee_curves.png")


def backtest_chart():
    labels = ["Current practice", "Optimized\n(all available)", "Optimized\n(same fleet size)", "Plain band\nmodel"]
    sim = [98855, 77394, 92441, 80653]
    own = [80356, 55159, 70198, 60349]
    fig, ax = plt.subplots(figsize=(8.5, 3.0))
    x = np.arange(4)
    ax.bar(x - 0.2, sim, 0.4, color=BLUE, label="re-simulation (independent check)")
    ax.bar(x + 0.2, own, 0.4, color=ORANGE, label="optimizer's own model (actual demand)")
    for i, v in enumerate(sim):
        ax.text(i - 0.2, v + 1500, f"{v:,}" + ("" if i == 0 else f"\n({(v / sim[0] - 1):+.1%})"), ha="center",
                fontsize=7.2)
    ax.set_xticks(x, labels, fontsize=8)
    ax.set_ylabel("standee-trips, November")
    ax.set_ylim(0, 118000)
    ax.legend(frameon=False, fontsize=7.5, loc="upper right")
    save(fig, "backtest.png")


def two_stage():
    fig, ax = canvas(10, 3.2)
    box(ax, 0.01, 0.15, 0.3, 0.7, "STAGE 1\nminimise  M·Σu + Σ S\n\n1st: meet minimum service\n2nd: fewest standee-trips\n→ optimum (u*, S*)", "purple", PURPLE, 8.5)
    box(ax, 0.36, 0.15, 0.3, 0.7, "STAGE 2\nadd  Σu ≤ u*,  ΣS ≤ S*(1+10⁻⁶)\nminimise (|A|+1)·changes + buses\n\n3rd: fewest changes vs current\n4th: fewest buses used", "purple", PURPLE, 8.3)
    box(ax, 0.71, 0.15, 0.28, 0.7, "NAME BUSES\nper class counts y[c,r]\n→ keep buses on current route,\nreuse released buses,\nthen reserve buses\n(lowest ids first)", "grey", GREY, 8.3)
    arrow(ax, (0.31, 0.5), (0.36, 0.5))
    arrow(ax, (0.66, 0.5), (0.71, 0.5))
    save(fig, "two_stage.png")


# ---------------------------------------------------------------------------- ML figures
def ml_split():
    fig, ax = plt.subplots(figsize=(10, 1.9))
    segs = [("Jun\nlag history\nonly", 0, 30, GREY), ("Train  1 Jul – 30 Sep  (1,840 route-days)", 30, 122, BLUE),
            ("Val\nOct\n(tune)", 122, 153, ORANGE), ("Test\nNov\n(once)", 153, 183, RED)]
    for t, a, b, c in segs:
        ax.barh(0, b - a, left=a, color=c, height=0.56)
        ax.text((a + b) / 2, 0, t, ha="center", va="center", fontsize=7.0, color="white", fontweight="bold",
                linespacing=1.0)
    ax.text(91, -0.42, "June only supplies history for the lag features; validation tunes and selects; "
            "test is scored once.", ha="center", fontsize=7, color=INK)
    ax.annotate("final models refitted on Jul–Oct", (90, 0.3), (90, 0.62), ha="center", fontsize=7.6,
                arrowprops=dict(arrowstyle="-[, widthB=7.5", color=INK))
    ax.annotate("forecast 1 Dec", (184, 0), (196, 0), fontsize=7.6, va="center",
                arrowprops=dict(arrowstyle="<-", color=INK))
    ax.set_xlim(0, 215)
    ax.set_ylim(-0.55, 0.8)
    ax.axis("off")
    save(fig, "ml_split.png")


def ml_lags():
    fig, ax = plt.subplots(figsize=(10, 2.1))
    d = 29
    for k in range(0, 31):
        x = d - k
        col = "#dde3ea"
        if k in (1,):
            col = BLUE
        elif k in (7, 14, 21, 28):
            col = ORANGE
        ax.add_patch(plt.Rectangle((x, 0), 0.9, 0.9, color=col))
    ax.add_patch(plt.Rectangle((d, 0), 0.9, 0.9, color=RED))
    ax.text(d + 0.45, 0.45, "d", ha="center", va="center", color="white", fontweight="bold")
    ax.text(d - 1 + 0.45, -0.35, "lag_1", ha="center", fontsize=7)
    for k in (7, 14, 21, 28):
        ax.text(d - k + 0.45, -0.35, f"lag_{k}", ha="center", fontsize=7)
    ax.plot([d - 7, d], [1.15, 1.15], color=BLUE, lw=2)
    ax.text(d - 3.5, 1.3, "rolling_mean_7 = mean(d−7 … d−1)", ha="center", fontsize=7.2)
    ax.plot([d - 28, d], [1.6, 1.6], color=GREY, lw=2)
    ax.text(d - 14, 1.75, "rolling_mean_28 = mean(d−28 … d−1)", ha="center", fontsize=7.2)
    ax.text(0, -0.75, "orange: same weekday 1–4 weeks back → same_weekday_mean_4w = mean(lag_7, lag_14, lag_21, lag_28). "
            "Everything is strictly before d (red).", fontsize=7.4)
    ax.set_xlim(-0.5, 31)
    ax.set_ylim(-0.9, 2.0)
    ax.axis("off")
    save(fig, "ml_lags.png")


def ml_results():
    models = ["Baseline A\nlast week", "Baseline B\n4-week mean", "Random\nForest", "HistGradient\nBoosting"]
    val = [938, 767, 626, 634]
    test = [1138, 920, 715, 721]
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.0), gridspec_kw={"width_ratios": [1, 1.25]})
    ax = axes[0]
    x = np.arange(4)
    ax.bar(x - 0.2, val, 0.4, color=ORANGE, label="validation (Oct)")
    ax.bar(x + 0.2, test, 0.4, color=BLUE, label="test (Nov)")
    for i in range(4):
        ax.text(i + 0.2, test[i] + 20, f"{test[i]}", ha="center", fontsize=7)
    ax.set_xticks(x, models, fontsize=7.6)
    ax.set_ylabel("MAE (passengers / route-day)")
    ax.legend(frameon=False, fontsize=7.5)
    ax.set_title("Lower is better")
    ax = axes[1]
    feats = ["same_weekday_mean_4w", "lag_7", "lag_14", "deviation_1", "rolling_mean_7", "lag_1", "route_id",
             "rolling_mean_28", "day_of_week", "standee_trips_lag_1"]
    imp = [3255.6, 584.0, 464.4, 107.3, 67.6, 64.7, 48.7, 20.2, 8.5, 5.2]
    ax.barh(feats[::-1], imp[::-1], color=BLUE)
    ax.set_xscale("log")
    ax.set_xlabel("permutation importance: increase in validation MAE (log scale)")
    ax.set_title("Random Forest — top 10 features")
    ax.tick_params(axis="y", labelsize=7.4)
    fig.tight_layout()
    save(fig, "ml_results.png")


def forest():
    fig, ax = canvas(10, 3.4)
    ax.set_ylim(0, 1.12)
    for k in range(3):
        x0 = 0.03 + k * 0.25
        box(ax, x0 + 0.06, 0.78, 0.1, 0.14, "split on\nsame_wkday_4w", "blue", BLUE, 6.5)
        box(ax, x0, 0.45, 0.1, 0.14, "lag_7 ≤ …", "blue", BLUE, 6.5)
        box(ax, x0 + 0.12, 0.45, 0.1, 0.14, "dev_1 ≤ …", "blue", BLUE, 6.5)
        for j in range(4):
            box(ax, x0 + j * 0.055, 0.12, 0.048, 0.13, "leaf\nmean", "grey", GREY, 6)
        arrow(ax, (x0 + 0.11, 0.78), (x0 + 0.05, 0.59))
        arrow(ax, (x0 + 0.11, 0.78), (x0 + 0.17, 0.59))
        for j in range(4):
            arrow(ax, (x0 + (0.05 if j < 2 else 0.17), 0.45), (x0 + j * 0.055 + 0.024, 0.25))
        ax.text(x0 + 0.11, 1.1, f"tree {k + 1}\n(bootstrap sample, 50 % of\nfeatures tried per split)", ha="center",
                fontsize=6.8, va="top")
    ax.text(0.79, 0.5, "…", fontsize=20)
    box(ax, 0.84, 0.35, 0.15, 0.3, "prediction =\naverage of\n400 trees", "orange", ORANGE, 8)
    save(fig, "forest.png")


# ---------------------------------------------------------------------------- web figures
def sequence(name, actors, msgs, h=5.0, w=10):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.axis("off")
    n = len(actors)
    xs = np.linspace(0.07, 0.93, n)
    top = 0.95
    for x, a in zip(xs, actors):
        ax.add_patch(FancyBboxPatch((x - 0.07, top - 0.035), 0.14, 0.07, boxstyle="round,pad=0.004",
                                    fc=LIGHT["blue"], ec=BLUE))
        ax.text(x, top, a, ha="center", va="center", fontsize=7.6, fontweight="bold")
        ax.plot([x, x], [top - 0.04, 0.02], color="#b9c3cf", lw=0.9, ls="--")
    y = top - 0.09
    step = (top - 0.12) / max(1, len(msgs))
    for m in msgs:
        a, b, text = m[0], m[1], m[2]
        style = m[3] if len(m) > 3 else "-"
        if a == b:
            ax.annotate("", (xs[a] + 0.005, y - step * 0.45), (xs[a] + 0.005, y),
                        arrowprops=dict(arrowstyle="-|>", connectionstyle="arc3,rad=-1.6", color=INK, lw=0.9))
            ax.text(xs[a] + 0.03, y - step * 0.2, text, fontsize=7, va="center")
        else:
            ax.annotate("", (xs[b], y), (xs[a], y), arrowprops=dict(arrowstyle="-|>", color=RED if style == "x" else INK,
                                                                    lw=0.9, ls="--" if style == "r" else "-"))
            ax.text((xs[a] + xs[b]) / 2, y + 0.012, text, fontsize=6.9, ha="center", va="bottom",
                    bbox=dict(fc="white", ec="none", pad=0.2))
        y -= step
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    save(fig, name)


def web_figures():
    sequence("seq_login.png", ["Browser (SPA)", "Vite proxy", "Flask /api/auth", "MySQL app_user", "MongoDB"], [
        (0, 1, "POST /api/auth/login {username, password}"),
        (1, 2, "forwarded (same origin)"),
        (2, 2, "rate-limit check (5 / 5 min)"),
        (2, 3, "SELECT … WHERE username = %s"),
        (2, 2, "bcrypt.checkpw (dummy hash if unknown)"),
        (2, 3, "UPDATE last_login_at"),
        (2, 4, "event_logs: auth.login"),
        (2, 0, "200 + Set-Cookie access_token_cookie (HttpOnly) + csrf_access_token", "r"),
        (0, 0, "later: POST/PUT/PATCH/DELETE copy csrf cookie → X-CSRF-TOKEN header"),
        (0, 2, "PATCH /api/admin/… (cookie + X-CSRF-TOKEN)"),
        (2, 2, "verify JWT signature/expiry, CSRF match, role, is_active"),
    ], h=6.2)
    sequence("seq_approve.png", ["Admin UI", "Flask route", "db.call()", "MySQL procedure", "Triggers", "MongoDB"], [
        (0, 1, "POST /api/admin/recommendations/42/approve"),
        (1, 1, "@admin_required → _header(42) → day_operated?"),
        (1, 2, "call('sp_approve_recommendation', (42, uid), uid)"),
        (2, 3, "SET @app_user_id = uid; CALL …"),
        (3, 3, "START TRANSACTION; SELECT … FOR UPDATE"),
        (3, 3, "checks: PENDING, admin active, has lines"),
        (3, 3, "UPDATE others → SUPERSEDED"),
        (3, 4, "DELETE daily_allocation (date) → trg_..._ad audit"),
        (3, 4, "INSERT … SELECT lines → trg_..._bi validates each bus"),
        (4, 4, "trg_..._ai writes allocation_history"),
        (3, 3, "UPDATE status='APPROVED'; COMMIT"),
        (4, 2, "any SIGNAL 45000 → EXIT HANDLER: ROLLBACK; RESIGNAL", "x"),
        (2, 1, "rows / mysql error 1644 → 409 rule_violation", "r"),
        (1, 5, "event_logs: recommendation.approved"),
        (1, 0, "200 {recommendation: …status APPROVED}", "r"),
    ], h=8.0, w=11)


def test_pyramid():
    fig, ax = canvas(9, 4.2)
    layers = [("Browser end-to-end (Playwright) — 15", 0.44, RED),
              ("System integration (pytest over HTTP) — 19", 0.54, ORANGE),
              ("API tests (Flask test client, bmtc_api_test) — 43", 0.64, PURPLE),
              ("Frontend unit & component (Vitest) — 43", 0.72, AQUA),
              ("Database tests (schema, triggers, procedures, transactions) — 141", 0.80, BLUE),
              ("Pure unit tests: generator 14 · ML 13 · optimizer 21", 0.92, GREEN)]
    y = 0.82
    for t, w, c in layers:
        ax.add_patch(plt.Rectangle((0.5 - w / 2, y), w, 0.12, fc=c, ec="white", alpha=0.88))
        ax.text(0.5, y + 0.06, t, ha="center", va="center", color="white", fontsize=8, fontweight="bold")
        y -= 0.135
    ax.text(0.02, 0.92, "slower,\nmore realistic", fontsize=7.5, color="#3c4654")
    ax.text(0.02, 0.06, "faster,\nmore isolated", fontsize=7.5, color="#3c4654")
    save(fig, "test_pyramid.png")


def frontend_tree():
    fig, ax = canvas(10, 4.2)
    box(ax, 0.38, 0.84, 0.24, 0.12, "main.tsx\nThemeProvider · BrowserRouter", "grey", GREY, 8)
    box(ax, 0.42, 0.64, 0.16, 0.1, "App.tsx  <Routes>", "blue", BLUE, 8.5, True)
    box(ax, 0.03, 0.38, 0.32, 0.16, "PublicLayout (header, footer:\n'not an official BMTC service')", "aqua", AQUA, 8)
    box(ax, 0.55, 0.40, 0.42, 0.14, "/admin/* → <AuthProvider>  (GET /api/auth/me)", "orange", ORANGE, 8)
    box(ax, 0.03, 0.04, 0.32, 0.26, "Home · Routes · RouteDetail\n(stops, timetable, crowding)\nSearch · Fare\n"
        "ComplaintForm · TrackComplaint\nNotFound", "aqua", AQUA, 7.8)
    box(ax, 0.42, 0.18, 0.16, 0.12, "LoginPage", "orange", ORANGE, 8)
    box(ax, 0.62, 0.18, 0.35, 0.14, "<RequireAdmin> → <AdminLayout>", "orange", ORANGE, 8)
    box(ax, 0.62, 0.01, 0.35, 0.14, "Dashboard · Fleet · Allocations · History · Maintenance\nDemand · Models · "
        "Recommendations(+Detail)\nComplaints · Settings", "orange", ORANGE, 7.2)
    arrow(ax, (0.5, 0.84), (0.5, 0.74))
    arrow(ax, (0.45, 0.64), (0.2, 0.54))
    arrow(ax, (0.55, 0.64), (0.75, 0.54))
    arrow(ax, (0.19, 0.38), (0.19, 0.30))
    arrow(ax, (0.7, 0.40), (0.5, 0.30), "login")
    arrow(ax, (0.8, 0.40), (0.8, 0.32))
    arrow(ax, (0.8, 0.18), (0.8, 0.15))
    save(fig, "frontend_tree.png")


def datagen_flow():
    fig, ax = canvas(10, 5.0)
    items = [
        (0.02, 0.78, "load_config · load_reference\nload_synthetic_defaults (parse SQL)", "grey", GREY),
        (0.36, 0.78, "trips_per_bus · min_service\ninitial_plan (from real timetable)", "blue", BLUE),
        (0.70, 0.78, "build_fleet (237) · build_staff\nbuild_maintenance", "blue", BLUE),
        (0.02, 0.50, "build_daily_demand\nD[r,d] = Base·DOW·exp(u)", "green", GREEN),
        (0.36, 0.50, "month loop: Planner.allocate_day\nroster_day (crew)", "purple", PURPLE),
        (0.70, 0.50, "Pool(workers): simulate_route_day\nper route × day (spawn)", "purple", PURPLE),
        (0.70, 0.22, "planner.adjust_month\n(move ≤ 2 buses to the\nmost crowded routes)", "purple", PURPLE),
        (0.36, 0.22, "assign trip_id deterministically\ntickets · complaints", "orange", ORANGE),
        (0.02, 0.22, "write CSVs + manifest.json\n(sha256 per file) → load → validate", "orange", ORANGE),
    ]
    for x, y, t, c, e in items:
        box(ax, x, y, 0.28, 0.15, t, c, e, 8)
    arrow(ax, (0.30, 0.855), (0.36, 0.855))
    arrow(ax, (0.64, 0.855), (0.70, 0.855))
    arrow(ax, (0.16, 0.78), (0.16, 0.65))
    arrow(ax, (0.30, 0.575), (0.36, 0.575))
    arrow(ax, (0.64, 0.575), (0.70, 0.575))
    arrow(ax, (0.84, 0.50), (0.84, 0.37))
    arrow(ax, (0.76, 0.37), (0.60, 0.50), "next month", rad=-0.3, fs=7, tx=(0.62, 0.42))
    arrow(ax, (0.70, 0.25), (0.64, 0.27), None)
    arrow(ax, (0.36, 0.295), (0.30, 0.295))
    save(fig, "datagen_flow.png")


def lexi():
    pass


if __name__ == "__main__":
    for f in (architecture, pipeline, er, er_decision, states_recommendation, states_complaint, demand_curves, ar1,
              schedule, load_profile, standee_curves, backtest_chart, two_stage, ml_split, ml_lags, ml_results, forest,
              web_figures, test_pyramid, frontend_tree, datagen_flow):
        f()
        print("ok", f.__name__)
