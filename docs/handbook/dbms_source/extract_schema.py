import json, os, datetime, decimal
import mysql.connector, pymongo
cn = mysql.connector.connect(host="127.0.0.1", user="root", password=os.environ["MYSQL_ROOT_PASSWORD"], database="bmtc_ttmc")
cur = cn.cursor(dictionary=True)
def q(s, p=()):
    cur.execute(s, p); return cur.fetchall()
def clean(v):
    if isinstance(v, (datetime.date, datetime.datetime, datetime.timedelta)): return str(v)
    if isinstance(v, decimal.Decimal): return str(v)
    if isinstance(v, (bytes, bytearray)): return v.decode()
    return v
S = "bmtc_ttmc"
out = {"version": q("select @@version v")[0]["v"]}
tables = q("select table_name t, engine e, table_comment c from information_schema.tables where table_schema=%s and table_type='BASE TABLE' order by table_name", (S,))
out["tables"] = {}
for t in tables:
    name = t["t"]
    cols = q("""select column_name name, column_type type, is_nullable nullable, column_default dflt, extra, column_key k, column_comment cmt, generation_expression gen
                from information_schema.columns where table_schema=%s and table_name=%s order by ordinal_position""", (S, name))
    idx = q("""select index_name, non_unique, group_concat(column_name order by seq_in_index) cols
               from information_schema.statistics where table_schema=%s and table_name=%s group by index_name, non_unique""", (S, name))
    fks = q("""select k.constraint_name, group_concat(k.column_name order by k.ordinal_position) cols, k.referenced_table_name rt,
                      group_concat(k.referenced_column_name order by k.ordinal_position) rcols, r.delete_rule, r.update_rule
               from information_schema.key_column_usage k join information_schema.referential_constraints r
                 on r.constraint_schema=k.constraint_schema and r.constraint_name=k.constraint_name and r.table_name=k.table_name
               where k.table_schema=%s and k.table_name=%s and k.referenced_table_name is not null group by k.constraint_name, k.referenced_table_name, r.delete_rule, r.update_rule""", (S, name))
    chk = q("""select c.constraint_name, c.check_clause from information_schema.check_constraints c
               join information_schema.table_constraints t on t.constraint_schema=c.constraint_schema and t.constraint_name=c.constraint_name
               where c.constraint_schema=%s and t.table_name=%s""", (S, name))
    n = q(f"select count(*) n from `{name}`")[0]["n"]
    sample = q(f"select * from `{name}` limit 1")
    out["tables"][name] = {"engine": t["e"], "comment": t["c"], "rows": n,
        "columns": [{k: clean(v) for k, v in c.items()} for c in cols], "indexes": idx, "fks": fks,
        "checks": chk, "sample": {k: clean(v) for k, v in sample[0].items()} if sample else None}
out["views"] = [r["t"] for r in q("select table_name t from information_schema.views where table_schema=%s", (S,))]
out["routines"] = q("select routine_name n, routine_type t from information_schema.routines where routine_schema=%s order by 2,1", (S,))
out["triggers"] = q("select trigger_name n, event_manipulation e, event_object_table t, action_timing w from information_schema.triggers where trigger_schema=%s order by 3,1", (S,))
# some extra stats
out["stats"] = {
 "trip_per_day_avg": clean(q("select avg(n) a from (select count(*) n from trip group by cal_date) x")[0]["a"]),
 "boarded": clean(q("select sum(total_boarded) s from trip")[0]["s"]),
 "staff_roles": q("select role, count(*) n from staff group by role"),
 "maint_types": q("select maint_type, count(*) n from maintenance_record group by maint_type"),
 "avail_status": q("select status, count(*) n from bus_availability group by status"),
 "fare_cat": [{k: clean(v) for k, v in r.items()} for r in q("select fare_category, sum(ticket_count) n, sum(revenue_inr) rev, count(*) rows_ from trip_ticket_summary group by fare_category")],
 "slab_dist": [{k: clean(v) for k, v in r.items()} for r in q("select fare_slab_id, sum(ticket_count) n from trip_ticket_summary group by fare_slab_id")],
 "trip_conductor_null": q("select count(*) n from trip where conductor_id is null")[0]["n"],
 "service_types": q("select service_type, count(*) n from route group by service_type"),
 "stops_ttmc": q("select count(*) n from stop where is_ttmc")[0]["n"],
 "provenance_stop": q("select provenance, count(*) n from stop group by provenance"),
 "max_onboard_max": q("select max(max_onboard) m from trip")[0]["m"],
 "cal_range": [clean(x) for x in q("select min(cal_date) a, max(cal_date) b, count(*) n from calendar_date")[0].values()],
 "hist_actions": q("select action, count(*) n from allocation_history group by action"),
 "mv": [{k: clean(v) for k, v in r.items()} for r in q("select model_version_id, algorithm, train_start, train_end, mae, wape from model_version")],
 "dp_by_model": q("select model_version_id, count(*) n from demand_prediction group by model_version_id"),
 "complaints_by_mongo": None,
}
cl = pymongo.MongoClient("127.0.0.1", username=os.environ["MONGO_INITDB_ROOT_USERNAME"], password=os.environ["MONGO_INITDB_ROOT_PASSWORD"], authSource="admin")
m = cl["bmtc_ttmc"]
mo = {}
for c in sorted(m.list_collection_names()):
    info = m.command("listCollections", filter={"name": c})["cursor"]["firstBatch"][0]
    mo[c] = {"count": m[c].count_documents({}), "indexes": [ {"name": i["name"], "key": list(i["key"].items()), "unique": i.get("unique", False)} for i in m[c].list_indexes()],
             "validationLevel": info["options"].get("validationLevel"), "sample": m[c].find_one({}, {"_id": 0})}
mo["complaints"]["by_category"] = list(m.complaints.aggregate([{"$group": {"_id": "$category", "n": {"$sum": 1}}}]))
mo["complaints"]["by_status"] = list(m.complaints.aggregate([{"$group": {"_id": "$status", "n": {"$sum": 1}}}]))
mo["complaints"]["by_origin"] = list(m.complaints.aggregate([{"$group": {"_id": "$data_origin", "n": {"$sum": 1}}}]))
out["mongo"] = mo
json.dump(out, open("/tmp/claude-0/s/030815999670/scratchpad/dbdoc/meta.json", "w"), indent=1, default=str)
print("ok", len(out["tables"]), "tables", len(out["views"]), "views", len(out["routines"]), "routines", len(out["triggers"]), "triggers")
