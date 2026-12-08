"""Generate the schema-driven parts of the DBMS documentation.

Inputs
  data/schema_snapshot.json  metadata, row counts and one sample row per table, extracted from the
                             running MySQL/MongoDB by extract_schema.py after the documented pipeline
                             (generate -> load -> validate -> ML train/predict -> optimizer recommend)
  ../../../db/mysql/init/01_schema.sql  for human-readable CHECK expressions

Outputs
  content/03_schema.md, content/04_relationships.md and figs/*.png (Graphviz)

Everything about tables, columns, keys, indexes and relationships is read from the snapshot,
never typed by hand, and cross-checked against the SQL source (the script stops on a mismatch).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SNAP = json.loads((HERE / "data" / "schema_snapshot.json").read_text())
SCHEMA_SQL = (REPO / "db" / "mysql" / "init" / "01_schema.sql").read_text()
T = SNAP["tables"]
FIGS = HERE / "figs"
CONTENT = HERE / "content"

# ----------------------------------------------------------------------------- modules (documentation grouping)
MODULES = [
    ("Policy and calendar", "#e8eef7", ["service_policy", "time_band", "calendar_date"]),
    ("Routes, stops and fares (reference network)", "#e6f3ea", ["stop", "route", "route_stop", "timetable", "fare_slab"]),
    ("Fleet and staff", "#fbefe2", ["depot", "bus_type", "bus", "route_bus_type_compat", "staff"]),
    ("Maintenance and availability", "#f6e7ea", ["maintenance_record", "bus_availability"]),
    ("Official daily allocation and audit", "#efe8f7", ["daily_allocation", "allocation_history"]),
    ("Trips and aggregated tickets", "#fff6d6", ["trip", "trip_ticket_summary"]),
    ("ML predictions", "#e3f4f4", ["model_version", "demand_prediction"]),
    ("Allocation recommendations", "#eceff1", ["allocation_recommendation", "recommendation_line",
                                               "recommendation_route_summary"]),
    ("Derived summaries", "#f1f1e6", ["daily_route_demand", "route_band_profile"]),
    ("Administrator accounts", "#f7eaf3", ["app_user"]),
]
MODULE_OF = {t: m for m, _, ts in MODULES for t in ts}
COLOUR_OF = {t: c for _, c, ts in MODULES for t in ts}
assert sorted(MODULE_OF) == sorted(T), "every table must be in exactly one module"

# ----------------------------------------------------------------------------- purpose / record meaning (hand-written)
ABOUT = {
    "service_policy": ("Operating policy per service type: maximum headway (used by the minimum-service rule N3), "
                       "service hours and default reserve fraction.",
                       "One service type (ORDINARY, VAJRA, VAYU_VAJRA)."),
    "time_band": ("The five bands of the day used only to describe demand and evaluate crowding (D1). "
                  "Overlap is prevented by triggers.", "One time band (EARLY … LATE)."),
    "calendar_date": ("Date dimension. Every dated fact references it; weekday and weekend are generated columns. "
                      "No holidays (D11).", "One calendar day."),
    "stop": ("Bus stops of the 20 reference routes (real GTFS data, provenance `verified`). Exactly one stop is "
             "the TTMC.", "One physical stop or merged station."),
    "route": ("The 20 reference routes that start or end at Banashankari TTMC, with service type, terminals, "
              "distance and scheduled round-trip time.", "One BMTC route number."),
    "route_stop": ("Ordered stop pattern of each route and direction; drives the stop-count fare model and the "
                   "passenger search (self-join).", "One position of one stop in one direction of one route."),
    "timetable": ("Scheduled departures from the GTFS feed, by direction and day type (passenger timetable "
                  "pages). Not replayed by the simulator (D16).", "One scheduled departure."),
    "fare_slab": ("Network-wide synthetic stop-count fare slabs (D14), not BMTC fare rules. Overlap is "
                  "prevented by triggers.", "One fare band: a range of stop intervals and its fare."),
    "depot": ("Fleet base; one notional depot in the current scope.", "One depot."),
    "bus_type": ("Bus model with its three capacities. The project fleet uses one synthetic type: "
                 "seating 40 < rated 60 < crush 80 (D12).", "One bus model."),
    "bus": ("The synthetic fleet (237 buses). Long-term lifecycle only; day-level availability is in "
            "`bus_availability`.", "One bus."),
    "route_bus_type_compat": ("Junction table: which bus types may operate which routes (M:N). Checked by "
                              "`fn_allocation_error`.", "One permitted (route, bus type) pair."),
    "staff": ("Synthetic drivers and conductors. A CHECK requires a licence for drivers; triggers require "
              "correct roles on trips.", "One employee."),
    "maintenance_record": ("Scheduled services and breakdowns. The AFTER INSERT trigger marks the bus unavailable "
                           "in `bus_availability` for every day of the period.", "One maintenance or breakdown event."),
    "bus_availability": ("Day-level availability stored by exception: no row means available. Filled by the "
                         "maintenance trigger.", "One bus that is not available on one day."),
    "daily_allocation": ("The **official** allocation: which route each bus serves on each day. Written only by "
                         "admins (manual) or by `sp_approve_recommendation`; validated by triggers.",
                         "One bus assigned to one route for one whole day."),
    "allocation_history": ("Append-only audit trail of every allocation change, written by AFTER triggers. No "
                           "foreign keys so history survives deletions.", "One INSERT, UPDATE or DELETE of an allocation row."),
    "trip": ("Operated one-way trips with crew, times and load. Standing passengers are derived in "
             "`v_trip_load`, never stored.", "One one-way journey of one bus."),
    "trip_ticket_summary": ("Aggregated tickets (D4, D14): counts and revenue per trip × fare category × fare slab. "
                            "No individual ticket rows exist.", "All tickets of one category and slab on one trip."),
    "model_version": ("Registry of trained/baseline forecasting models with test-month metrics; links to the "
                      "MongoDB `ml_runs` document.", "One model (baseline or learned)."),
    "demand_prediction": ("Predicted daily passengers per route and date, with an empirical 10–90 % interval, "
                          "for each model version.", "One model's forecast for one route on one date."),
    "allocation_recommendation": ("Header of an optimizer recommendation and its review state "
                                  "(PENDING → APPROVED / REJECTED / SUPERSEDED).",
                                  "One recommendation for one target date."),
    "recommendation_line": ("Suggested route for each bus in a recommendation. Editable only while PENDING; "
                            "re-validated by triggers.", "One bus → route suggestion."),
    "recommendation_route_summary": ("Per-route comparison of current vs recommended buses and expected "
                                     "standee-trips, as shown to the admin (snapshot).",
                                     "One route's figures in one recommendation."),
    "daily_route_demand": ("Documented summary of `trip` per route and day; the ML target "
                           "(`total_boarded`). Rebuilt by `sp_refresh_daily_demand`.", "One route on one day."),
    "route_band_profile": ("Optimizer input: each band's demand share h and peak-load ratio α per route and "
                           "direction over a window. Rebuilt by `sp_refresh_route_profiles`.",
                           "One route × band × direction."),
    "app_user": ("Administrator accounts (passengers do not log in, D10). bcrypt hashes only, enforced by a "
                 "CHECK.", "One administrator."),
}
assert sorted(ABOUT) == sorted(T)


# ----------------------------------------------------------------------------- helpers
def esc(s) -> str:
    return str(s).replace("|", "\\|")


def check_sources() -> dict[str, str]:
    """CHECK constraints as written in 01_schema.sql (readable), keyed by name."""
    out = {}
    for m in re.finditer(r"CONSTRAINT\s+(\w+)\s+CHECK\s*\(", SCHEMA_SQL):
        i, depth = m.end(), 1
        while depth:
            depth += {"(": 1, ")": -1}.get(SCHEMA_SQL[i], 0)
            i += 1
        out[m.group(1)] = re.sub(r"\s+", " ", SCHEMA_SQL[m.end():i - 1]).strip()
    return out


CHECKS = check_sources()
live_checks = {c["CONSTRAINT_NAME"] for t in T.values() for c in t["checks"]}
assert live_checks == set(CHECKS), f"CHECK mismatch: {live_checks ^ set(CHECKS)}"
src_fks = set(re.findall(r"CONSTRAINT\s+(fk_\w+)\s+FOREIGN KEY", SCHEMA_SQL))
live_fks = {f["CONSTRAINT_NAME"] for t in T.values() for f in t["fks"]}
assert src_fks == live_fks, f"FK mismatch: {src_fks ^ live_fks}"


def fks(name):
    return [{"name": f["CONSTRAINT_NAME"], "cols": f["cols"].split(","), "parent": f["rt"],
             "pcols": f["rcols"].split(","), "del": f["DELETE_RULE"], "upd": f["UPDATE_RULE"]} for f in T[name]["fks"]]


def indexes(name):
    out = []
    for i in T[name]["indexes"]:
        out.append({"name": i["INDEX_NAME"], "unique": int(i["NON_UNIQUE"]) == 0, "cols": i["cols"].split(",")})
    return sorted(out, key=lambda x: (x["name"] != "PRIMARY", not x["unique"], x["name"]))


def pk(name):
    return next(i["cols"] for i in indexes(name) if i["name"] == "PRIMARY")


ALL_FKS = [(c, f) for c in T for f in fks(c)]
INCOMING = {t: [(c, f) for c, f in ALL_FKS if f["parent"] == t] for t in T}


def short_type(t: str) -> str:
    t = t.replace(" unsigned", " unsig.")
    if t.startswith("enum("):
        vals = re.findall(r"'([^']*)'", t)
        return "ENUM(" + ", ".join(vals) + ")"
    if t == "tinyint(1)":
        return "BOOLEAN"
    return t.upper().replace("UNSIG.", "unsigned")


def default_of(c) -> str:
    d, extra = c["dflt"], (c.get("extra") or c.get("EXTRA") or "")
    if c["gen"]:
        return "generated"
    if "auto_increment" in extra:
        return "auto-inc."
    if d is None:
        return "NULL" if c["nullable"] == "YES" else "—"
    d = str(d)
    if d.upper().startswith("CURRENT_TIMESTAMP"):
        return "now()"
    if c["type"] == "tinyint(1)":
        return {"1": "TRUE", "0": "FALSE"}.get(d, d)
    return d


def key_of(name, col) -> str:
    tags = []
    if col in pk(name):
        tags.append("PK")
    for f in fks(name):
        if col in f["cols"]:
            tags.append("FK")
    for i in indexes(name):
        if i["unique"] and i["name"] != "PRIMARY" and col in i["cols"]:
            tags.append("UQ")
    return ", ".join(dict.fromkeys(tags))


def note_of(name, c) -> str:
    parts = []
    for f in fks(name):
        if c["name"] in f["cols"]:
            parts.append(f"→ `{f['parent']}`")
    if c["gen"]:
        parts.append("`" + re.sub(r"`|_utf8mb4\\'|\\'", "", c["gen"]).replace("_utf8mb4", "") + "`")
    if c["cmt"]:
        parts.append(c["cmt"])
    return "; ".join(parts)


def fmt_sample(name) -> str:
    s = T[name]["sample"]
    if not s:
        return ""
    out = []
    for k, v in s.items():
        if v is None:
            v = "NULL"
        v = str(v)
        if len(v) > 22:
            v = v[:20] + "…"
        out.append(f"{k}={v}")
    return "; ".join(out)


# ----------------------------------------------------------------------------- Section 3
def schema_md() -> str:
    L = ["# Complete MySQL database schema {#schema}", ""]
    n_cols = sum(len(t["columns"]) for t in T.values())
    L += [f"The schema in `db/mysql/init/01_schema.sql` defines **{len(T)} InnoDB tables with {n_cols} columns**. "
          "Every profile below was generated from `information_schema` on the running MySQL 8.4.13 server, "
          "so names, types, NULL rules, defaults, keys and indexes are the implemented ones. Row counts are those "
          "after the documented pipeline (Section 10). Each example record is the first real row of the table, "
          "except `app_user`, which is empty until an administrator is created.", "",
          "**How to read a profile.** Columns are listed in table order, split into two halves side by side; column *N* says whether NULL is allowed (Y/N); the marker after a name is PK (primary key), FK (foreign key) or UQ (part of a UNIQUE constraint). The line under each table lists the composite PK, FKs (parent column named only when it differs), UNIQUE, CHECK (as declared) and secondary indexes; indexes that InnoDB creates for FKs carry the FK name and are not repeated. "
          "*Default*: `—` = NOT NULL without default; `generated` = stored generated column. Types are shown as "
          "MySQL reports them (BOOLEAN is `TINYINT(1)`). There is **no passenger table and no complaint table** in "
          "MySQL: passengers exist only as aggregated counts (`trip`, `trip_ticket_summary`), and complaints are "
          "MongoDB documents (Section 5).", ""]
    for mi, (mod, _, tables) in enumerate(MODULES, 1):
        L += [f"## {mod}", ""]
        for name in tables:
            t = T[name]
            purpose, record = ABOUT[name]
            L += [f"### `{name}` — {t['rows']:,} rows, {len(t['columns'])} columns", ""]
            L += [f"{purpose} *Each record:* {record}", ""]
            cols = t["columns"]
            half = (len(cols) + 1) // 2
            def cell(c):
                k = key_of(name, c["name"])
                nm = f"`{c['name']}`" + (f" **{k}**" if k else "")
                return [nm, esc(short_type(c["type"])), "Y" if c["nullable"] == "YES" else "N", esc(default_of(c))]
            L += ["| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |",
                  "|---|---|---|---|---|---|---|---|"]
            for r in range(half):
                a = cell(cols[r])
                b = cell(cols[r + half]) if r + half < len(cols) else ["", "", "", ""]
                L.append("| " + " | ".join(a + b) + " |")
            L.append("")
            parts = [f"**PK** ({', '.join(pk(name))})"] if len(pk(name)) > 1 else []
            gens = [f"`{c['name']}` = {note_of(name, c).split(';')[0]}" for c in t["columns"] if c["gen"]]
            if gens:
                parts.append("**Generated** " + "; ".join(gens))
            fk_txt = [f"`{f['name']}` ({', '.join(f['cols'])}) → {f['parent']}"
                      + ("" if f["cols"] == f["pcols"] else f"({', '.join(f['pcols'])})")
                      + (" ON DELETE CASCADE" if f["del"] == "CASCADE" else "") for f in fks(name)]
            if fk_txt:
                parts.append("**FK** " + "; ".join(fk_txt))
            uq = [f"`{i['name']}` ({', '.join(i['cols'])})" for i in indexes(name) if i["unique"] and i["name"] != "PRIMARY"]
            if uq:
                parts.append("**UNIQUE** " + "; ".join(uq))
            ck = [f"`{c['CONSTRAINT_NAME']}` {CHECKS[c['CONSTRAINT_NAME']]}" for c in
                  sorted(t["checks"], key=lambda c: c["CONSTRAINT_NAME"])]
            if ck:
                parts.append("**CHECK** " + "; ".join(ck))
            fk_cols = {tuple(f["cols"]) for f in fks(name)}
            fk_names = {f["name"] for f in fks(name)}
            ix = [f"`{i['name']}` ({', '.join(i['cols'])})" for i in indexes(name)
                  if not i["unique"] and i["name"] not in fk_names]
            if ix:
                parts.append("**Index** " + "; ".join(ix))
            inc = [f"{c}.{','.join(f['cols'])}" for c, f in INCOMING[name]]
            if inc:
                pass  # incoming FKs are listed in Section 4
            L += ["@small " + " · ".join(parts), ""]
            ex = fmt_sample(name)
            if ex:
                L += ["@small *Example (actual row):* `" + ex.replace("`", "") + "`", ""]
            else:
                L += ["@small *Example (illustrative; the table is empty until `python -m backend.manage "
                      "create-admin` is run):* `user_id=1; username=admin1; password_hash=$2b$12$…; full_name=Demo Admin; "
                      "role=ADMIN; is_active=1; created_at=2026-12-01 09:00:00; last_login_at=NULL`", ""]
    return "\n".join(L)


# ----------------------------------------------------------------------------- Section 4
def card(child, f) -> tuple[str, str]:
    child_cols = set(f["cols"])
    unique_child = any(set(i["cols"]) == child_cols for i in indexes(child) if i["unique"])
    nullable = any(c["nullable"] == "YES" for c in T[child]["columns"] if c["name"] in child_cols)
    return ("1 : 1" if unique_child else "1 : N"), ("optional" if nullable else "mandatory")


FK_HEAD = ["| {w:3,40,30,7,9,12} # | Child (FK columns) | Parent (referenced key) | Card. | Child side | ON DELETE |",
           "|---|---|---|---|---|---|"]
FK_SPLIT = 16  # the full-page ER figure is placed after this many FK rows (layout only)


def relationships_md(fig: str = "") -> str:
    L = list(FK_HEAD)
    order = [t for _, _, ts in MODULES for t in ts]
    k = 0
    for child in order:
        for f in fks(child):
            k += 1
            if fig and k == FK_SPLIT + 1:
                L += ["", fig, ""] + FK_HEAD
            c, m = card(child, f)
            L.append(f"| {k} | `{child}` ({', '.join(f['cols'])}) | `{f['parent']}` ({', '.join(f['pcols'])}) | {c} | "
                     f"{m} | {'CASCADE' if f['del'] == 'CASCADE' else 'RESTRICT'} |")
    assert k == len(ALL_FKS)
    return "\n".join(L)


# ----------------------------------------------------------------------------- figures (Graphviz)
FONT = "DejaVu Sans"


def dot(src: str, out: str, dpi=220):
    (FIGS / (out + ".dot")).write_text(src)
    subprocess.run(["dot", "-Tpng", f"-Gdpi={dpi}", "-o", str(FIGS / (out + ".png"))], input=src.encode(), check=True)
    (FIGS / (out + ".dot")).unlink()


def edge_attrs(child, f):
    _, m = card(child, f)
    head = "teetee" if m == "mandatory" else "teeodot"
    return f'dir=both arrowtail=crowodot arrowhead={head} arrowsize=0.8'


def table_label(name, detail=True, stub=False):
    bg = "#d9dde3" if stub else COLOUR_OF[name]
    rows = [f'<tr><td bgcolor="{"#8a96a3" if stub else "#0b5d8f"}" align="left"><font color="white"><b>{name}</b></font></td></tr>']
    if detail and not stub:
        keycols = set(pk(name)) | {c for f in fks(name) for c in f["cols"]}
        shown = 0
        for c in T[name]["columns"]:
            n = c["name"]
            tags = []
            if n in pk(name):
                tags.append("PK")
            if any(n in f["cols"] for f in fks(name)):
                tags.append("FK")
            if n in keycols:
                txt = f'{"<b>" if "PK" in tags else ""}{n}{"</b>" if "PK" in tags else ""}  <font color="#6b7785">{",".join(tags)}</font>'
                rows.append(f'<tr><td align="left" bgcolor="{bg}">{txt}</td></tr>')
                shown += 1
        rest = len(T[name]["columns"]) - shown
        if rest:
            rows.append(f'<tr><td align="left" bgcolor="{bg}"><font color="#6b7785"><i>+ {rest} other column{"s" if rest > 1 else ""}</i></font></td></tr>')
    elif stub:
        rows.append(f'<tr><td align="left" bgcolor="{bg}"><font color="#5b6675">{", ".join(pk(name))}  PK</font></td></tr>')
    return "<<table border='0' cellborder='1' cellspacing='0' cellpadding='3'>" + "".join(rows) + "</table>>"


def er_detail(out, tables, rankdir="LR", extra=""):
    nodes, edges, stubs = [], [], set()
    for child in tables:
        for f in fks(child):
            p = f["parent"]
            if p not in tables:
                stubs.add(p)
            edges.append(f'"{child}" -> "{p}" [{edge_attrs(child, f)} xlabel="{",".join(f["cols"])}"]')
    for t in tables:
        nodes.append(f'"{t}" [label={table_label(t)}]')
    for s in sorted(stubs):
        nodes.append(f'"{s}" [label={table_label(s, stub=True)}]')
    src = (f'digraph G {{ rankdir={rankdir}; nodesep=0.25; ranksep=0.55; splines=true; {extra}\n'
           f'node [shape=plaintext fontname="{FONT}" fontsize=10]; edge [fontname="{FONT}" fontsize=7.5 color="#4a5a6a" fontcolor="#7a4a10"];\n'
           + "\n".join(nodes) + "\n" + "\n".join(edges) + "\n}")
    dot(src, out)


def er_overview():
    clusters = []
    for i, (mod, col, ts) in enumerate(MODULES):
        body = "\n".join(f'"{t}" [style="filled,rounded" fillcolor="{col}" label="{t}"]' for t in ts)
        clusters.append(f'subgraph cluster_{i} {{ label="{mod}"; fontsize=9; fontcolor="#0b5d8f"; color="#c9d3de"; style=rounded;\n{body}\n}}')
    edges = [f'"{c}" -> "{f["parent"]}" [{edge_attrs(c, f)}]' for c, f in ALL_FKS]
    src = (f'digraph G {{ rankdir=LR; nodesep=0.18; ranksep=0.6; compound=true; newrank=true;\n'
           f'node [shape=box fontname="{FONT}" fontsize=10 height=0.3 margin="0.08,0.03"]; edge [color="#5b6675" arrowsize=0.7];\n'
           f'graph [fontname="{FONT}"];\n' + "\n".join(clusters) + "\n" + "\n".join(edges) + "\n}")
    dot(src, "er_overview")


def architecture():
    src = f'''digraph A {{ rankdir=LR; nodesep=0.3; ranksep=0.45; splines=true;
node [shape=box style="rounded,filled" fontname="{FONT}" fontsize=10 fillcolor="#eef3f8" color="#8aa4bd"];
edge [fontname="{FONT}" fontsize=8 color="#4a5a6a" fontcolor="#7a4a10"];
ref [label="Reference data (real)\\nreference/data/*.csv\\nbmtc-gtfs, ODbL\\nroutes · stops · patterns · timetable" fillcolor="#e6f3ea"];
gen [label="Synthetic generator\\ndatagen generate\\n(seed 20260601)\\n→ CSV + complaints.jsonl" fillcolor="#fff6d6"];
load [label="Loader\\nLOAD DATA LOCAL INFILE\\n(triggers active)\\n+ Mongo insert_many" fillcolor="#fff6d6"];
val [label="Validator\\n39 checks\\nvalidation_report.md" fillcolor="#fff6d6"];
subgraph cluster_db {{ label="Databases (Docker Compose, ports bound to 127.0.0.1)"; fontname="{FONT}"; fontsize=9; color="#c9d3de"; style=rounded;
mysql [label="MySQL 8.4 · bmtc_ttmc\\nsystem of record\\n27 tables · 7 views\\n4 functions · 11 procedures · 17 triggers" fillcolor="#dbe9f6" color="#0b5d8f" penwidth=1.6];
mongo [label="MongoDB 7.0 · bmtc_ttmc\\ncomplaints · ml_runs\\noptimization_runs · event_logs\\n($jsonSchema validators)" fillcolor="#e9f5ec" color="#1f7a4d" penwidth=1.6];
}}
ml [label="ML pipeline (bmtc_ml)\\ntrain · predict" fillcolor="#e3f4f4"];
opt [label="Optimizer (bmtc_optim)\\nPuLP + CBC" fillcolor="#e3f4f4"];
api [label="Flask API (43 endpoints)\\nconnection pool · pymongo" fillcolor="#efe8f7"];
ui [label="React frontend\\npassenger site · admin console" fillcolor="#f7eaf3"];
ref -> gen; gen -> load [label="CSV / JSONL"]; load -> mysql [label="15 tables"]; load -> mongo [label="complaints"];
mysql -> val [label="SQL checks" style=dashed]; mongo -> val [style=dashed];
mysql -> ml [label="v_route_daily_summary, route"]; ml -> mysql [label="model_version,\\ndemand_prediction"]; ml -> mongo [label="ml_runs"];
mysql -> opt [label="predictions, profiles,\\nsp_available_buses"]; opt -> mysql [label="PENDING recommendation\\n(never daily_allocation)"]; opt -> mongo [label="optimization_runs"];
api -> mysql [dir=both label="views, procedures,\\nparameterised SQL"]; api -> mongo [dir=both label="complaints, event_logs"];
ui -> api [dir=both label="JSON over HTTP\\n(/api)"];
{{ rank=same; ml; opt; }}
}}'''
    dot(src, "architecture")


def workflow():
    steps = ["Synthetic\\ngeneration", "Bulk load\\n(triggers on)", "Validation\\n(39 checks)", "Summaries\\nrefreshed",
             "ML training\\n& forecast", "Optimizer\\n(PENDING rec.)", "Admin review\\n& approval", "Frontend\\npresentation"]
    tables = ["CSV, JSONL", "15 tables +\\ncomplaints", "report", "daily_route_demand\\nroute_band_profile",
              "model_version\\ndemand_prediction", "allocation_recommendation\\n+ lines, summary", "daily_allocation\\n(sp_approve_…)", "views via API"]
    nodes = "\n".join(f'n{i} [label="{s}"]; t{i} [label="{t}" shape=note fillcolor="#fbf6e3" fontsize=8];' for i, (s, t) in enumerate(zip(steps, tables)))
    chain = " -> ".join(f"n{i}" for i in range(len(steps)))
    links = "\n".join(f'n{i} -> t{i} [style=dashed arrowhead=none];' for i in range(len(steps)))
    ranks = "\n".join(f'{{ rank=same; n{i}; t{i}; }}' for i in range(len(steps)))
    src = f'''digraph W {{ rankdir=LR; nodesep=0.12; ranksep=0.22;
node [shape=box style="rounded,filled" fontname="{FONT}" fontsize=9 fillcolor="#dbe9f6" color="#0b5d8f"];
edge [color="#0b5d8f"];
{nodes}
{chain};
{links}
}}'''
    dot(src, "workflow")


def er_full():
    clusters = []
    for i, (mod, col, ts) in enumerate(MODULES):
        body = "\n".join(f'"{t}" [label={table_label(t)}]' for t in ts)
        clusters.append(f'subgraph cluster_{i} {{ label="{mod}"; fontsize=12; fontcolor="#0b5d8f"; color="#c9d3de"; style=rounded;\n{body}\n}}')
    edges = [f'"{c}" -> "{f["parent"]}" [{edge_attrs(c, f)} xlabel="{",".join(f["cols"])}"]' for c, f in ALL_FKS]
    src = (f'digraph G {{ rankdir=LR; nodesep=0.22; ranksep=0.5; splines=true; newrank=true;\n'
           f'node [shape=plaintext fontname="{FONT}" fontsize=11]; edge [fontname="{FONT}" fontsize=8.5 color="#4a5a6a" fontcolor="#7a4a10"];\n'
           f'graph [fontname="{FONT}"];\n' + "\n".join(clusters) + "\n" + "\n".join(edges) + "\n}")
    dot(src, "er_full")


def main():
    FIGS.mkdir(exist_ok=True)
    (CONTENT / "03_schema.md").write_text(schema_md())
    rel_tpl = (CONTENT / "04_relationships.md.tpl").read_text()
    fig = next(ln for ln in rel_tpl.splitlines() if ln.startswith("@fig er_full"))
    rel_tpl = rel_tpl.replace(fig + "\n", "")
    (CONTENT / "04_relationships.md").write_text(rel_tpl.replace("@@FK_TABLE@@", relationships_md(fig)))
    architecture()
    er_full()
    workflow()
    print("generated:", len(T), "tables,", len(ALL_FKS), "foreign keys,", len(CHECKS), "checks")


if __name__ == "__main__":
    main()
