"""SQLite model, lifecycle rules and trace traversal."""
import hashlib
import json
import os
import re
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS stages(id INTEGER PRIMARY KEY, project INTEGER NOT NULL REFERENCES projects, name TEXT NOT NULL, position INTEGER NOT NULL, UNIQUE(project,name));
CREATE TABLE IF NOT EXISTS lots(id INTEGER PRIMARY KEY, stage INTEGER NOT NULL REFERENCES stages, name TEXT NOT NULL, UNIQUE(stage,name));
CREATE TABLE IF NOT EXISTS wafers(id INTEGER PRIMARY KEY, lot INTEGER NOT NULL REFERENCES lots, name TEXT NOT NULL, dates TEXT NOT NULL, UNIQUE(lot,name));
CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY, wafer INTEGER NOT NULL REFERENCES wafers, filename TEXT NOT NULL, blob TEXT NOT NULL, hash TEXT NOT NULL, size INTEGER NOT NULL, collected TEXT NOT NULL, tester TEXT NOT NULL, program TEXT NOT NULL, probe TEXT NOT NULL, parser TEXT NOT NULL DEFAULT 'Pending', error TEXT NOT NULL DEFAULT '', UNIQUE(wafer,hash));
CREATE TABLE IF NOT EXISTS groupset(id INTEGER PRIMARY KEY, record INTEGER NOT NULL REFERENCES records, name TEXT NOT NULL, rows TEXT NOT NULL, count INTEGER NOT NULL, outcomes TEXT NOT NULL, UNIQUE(record,name));
CREATE TABLE IF NOT EXISTS entities(id INTEGER PRIMARY KEY, record INTEGER NOT NULL REFERENCES records, kind TEXT NOT NULL, label TEXT NOT NULL, UNIQUE(record,kind,label));
CREATE TABLE IF NOT EXISTS links(id INTEGER PRIMARY KEY, child INTEGER NOT NULL REFERENCES entities, source INTEGER NOT NULL REFERENCES entities, origin TEXT NOT NULL, UNIQUE(child,source));
"""
IDENTITY = """SELECT r.*,w.name wafer_name,l.name lot_name,s.id stage_id,s.name stage_name,s.project,p.name project_name
FROM records r JOIN wafers w ON w.id=r.wafer JOIN lots l ON l.id=w.lot
JOIN stages s ON s.id=l.stage JOIN projects p ON p.id=s.project"""
STATES = ["Awaiting manufacture", "Awaiting test", "Awaiting collection", "Data collected"]
MILESTONES = ["manufacture", "start", "finish", "collect"]


def connect(root):
    db = sqlite3.connect(root / "catalog.sqlite", timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]


def one(db, sql, args=()):
    row = db.execute(sql, args).fetchone()
    if row is None:
        raise LookupError("Record does not exist.")
    return dict(row)


def label(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 160:
        raise ValueError("Enter a name between 1 and 160 characters.")
    return value.strip()


def dates(value):
    if not isinstance(value, dict):
        raise ValueError("Expected a milestone object.")
    result = {}
    for prefix in ["plan", "actual"]:
        previous = ""
        for key in MILESTONES if prefix == "plan" else MILESTONES[:3]:
            field = prefix + "_" + key
            day = value.get(field)
            if day:
                day = date.fromisoformat(day).isoformat()
                if day < previous:
                    raise ValueError("Keep " + prefix + " milestones in chronological order.")
                result[field] = previous = day
    return json.dumps(result)


def status(d, total):
    if total:
        return 3
    if d.get("actual_start") or d.get("actual_finish"):
        return 2
    return int(bool(d.get("actual_manufacture")))


def project(db, name, demo=0):
    pid = db.execute("INSERT INTO projects(name,demo) VALUES(?,?)", (label(name), demo)).lastrowid
    db.executemany("INSERT INTO stages(project,name,position) VALUES(?,?,?)",
                   [(pid, name, i) for i, name in enumerate(["KGD", "KGS", "KGP"])])
    return pid


def add_wafers(db, stage, lot, names, milestones):
    if not isinstance(names, list) or not 1 <= len(names) <= 1000:
        raise ValueError("Create between 1 and 1,000 wafers per batch.")
    lot = label(lot)
    db.execute("INSERT INTO lots(stage,name) VALUES(?,?) ON CONFLICT DO NOTHING", (stage, lot))
    lid = one(db, "SELECT id FROM lots WHERE stage=? AND name=?", (stage, lot))["id"]
    timing = dates(milestones)
    return [db.execute("INSERT INTO wafers(lot,name,dates) VALUES(?,?,?)",
                       (lid, label(name), timing)).lastrowid for name in names]


def stage_rows(db, sid):
    result = rows(db, """SELECT w.*, l.name lot_name, count(r.id) records, min(r.collected) collected
        FROM wafers w JOIN lots l ON l.id=w.lot LEFT JOIN records r ON r.wafer=w.id
        WHERE l.stage=? GROUP BY w.id ORDER BY l.id,w.id""", (sid,))
    for w in result:
        w["dates"] = json.loads(w["dates"])
        w["status"] = status(w["dates"], w["records"])
    return result


def entity(db, rid, kind, name):
    if kind not in ("Package", "Stack", "Die", "Unit"):
        raise ValueError("Choose a supported entity kind.")
    args = (rid, kind, label(name))
    db.execute("INSERT INTO entities(record,kind,label) VALUES(?,?,?) ON CONFLICT DO NOTHING", args)
    return one(db, "SELECT id FROM entities WHERE record=? AND kind=? AND label=?", args)["id"]


def link(db, rid, data, origin):
    source = int(data["source_record"])
    a = one(db, IDENTITY + " WHERE r.id=?", (rid,))
    b = one(db, IDENTITY + " WHERE r.id=?", (source,))
    if a["project"] != b["project"] or rid == source:
        raise ValueError("Select another source record in this project.")
    if a["stage_id"] == b["stage_id"]:
        raise ValueError("Select a source record from another testing stage.")
    if data["kind"] == "Package" and data["source_kind"] not in ("Stack", "Unit"):
        raise ValueError("Link the package to its stack or an intermediate stage unit.")
    child = entity(db, rid, data["kind"], data["label"])
    parent = entity(db, source, data["source_kind"], data["source_label"])
    if data["kind"] == "Package" and db.execute(
            "SELECT 1 FROM links WHERE child=? AND source!=?", (child, parent)).fetchone():
        raise ValueError("This package already has a source. Remove its current link to replace it.")
    cycle = db.execute("""WITH RECURSIVE upstream(id) AS
        (SELECT ? UNION SELECT source FROM links JOIN upstream ON links.child=upstream.id)
        SELECT 1 FROM upstream WHERE id=?""", (parent, child)).fetchone()
    if cycle:
        raise ValueError("This relationship would create a cycle.")
    db.execute("""INSERT INTO links(child,source,origin) VALUES(?,?,?) ON CONFLICT(child,source)
        DO UPDATE SET origin=CASE WHEN excluded.origin='Manual' THEN 'Manual' ELSE links.origin END""",
               (child, parent, origin))


def trace(db, rid, selected=None):
    record = one(db, IDENTITY + " WHERE r.id=?", (rid,))
    nodes = rows(db, """SELECT e.*,w.name wafer_name,l.name lot_name,s.name stage_name FROM entities e
        JOIN records r ON r.id=e.record JOIN wafers w ON w.id=r.wafer JOIN lots l ON l.id=w.lot
        JOIN stages s ON s.id=l.stage WHERE s.project=?""", (record["project"],))
    byid = {n["id"]: n for n in nodes}
    roots = [n["id"] for n in nodes if n["record"] == rid and (selected is None or n["id"] == selected)]
    if selected is not None and not roots:
        raise ValueError("Select an entity on this record.")
    links = rows(db, """SELECT k.* FROM links k JOIN entities e ON e.id=k.child
        JOIN records r ON r.id=e.record JOIN wafers w ON w.id=r.wafer JOIN lots l ON l.id=w.lot
        JOIN stages s ON s.id=l.stage WHERE s.project=?""", (record["project"],))
    outgoing = {}
    for edge in links:
        outgoing.setdefault(edge["child"], []).append(edge)
    seen, edges, queue = set(), [], roots.copy()
    while queue:
        node = queue.pop()
        if node in seen:
            continue
        seen.add(node)
        for edge in outgoing.get(node, []):
            edges.append(edge)
            queue.append(edge["source"])
    downstream = [dict(edge, unit=byid[edge["child"]]) for edge in links if edge["source"] in roots]
    return dict(roots=roots, nodes=[byid[i] for i in sorted(seen)], links=edges, downstream=downstream)


def publish(db, rid, payload):
    groups = payload["groups"]
    if not isinstance(groups, list):
        raise ValueError("Expected a groups array.")
    one(db, "SELECT id FROM records WHERE id=?", (rid,))
    db.execute("DELETE FROM groupset WHERE record=?", (rid,))
    for group in groups:
        values = group["rows"]
        if not isinstance(values, list) or any(not isinstance(row, dict) for row in values):
            raise ValueError("Each measurement row must be an object.")
        outcomes = {}
        for row in values:
            result = str(row.get("Result", row.get("result", ""))).strip()
            if result:
                outcomes[result] = outcomes.get(result, 0) + 1
        db.execute("INSERT INTO groupset(record,name,rows,count,outcomes) VALUES(?,?,?,?,?)",
                   (rid, label(group["name"]), json.dumps(values), len(values), json.dumps(outcomes)))
    db.execute("DELETE FROM links WHERE origin='Parser' AND child IN (SELECT id FROM entities WHERE record=?)", (rid,))
    for edge in payload.get("links", []):
        link(db, rid, edge, "Parser")
    db.execute("UPDATE records SET parser='Parsed',error='' WHERE id=?", (rid,))


def archive(db, root, stream, size, wafer, filename, meta, stamp=None):
    filename = label(filename.replace("\\", "/").split("/")[-1])
    if not filename.lower().endswith(".txt") or not 0 < size <= 100 * 1024 ** 2:
        raise ValueError("Choose a nonempty TXT file up to 100 MiB.")
    one(db, "SELECT id FROM wafers WHERE id=?", (wafer,))
    blob = uuid.uuid4().hex
    target = root / "raw" / blob
    temp = target.with_suffix(".part")
    digest = hashlib.sha256()
    remaining = size
    try:
        with temp.open("xb") as out:
            while remaining:
                chunk = stream.read(min(remaining, 1024 ** 2))
                if not chunk:
                    raise ValueError("Upload interrupted. Import the file again.")
                out.write(chunk)
                digest.update(chunk)
                remaining -= len(chunk)
        try:
            rid = db.execute("""INSERT INTO records(wafer,filename,blob,hash,size,collected,tester,program,probe)
                VALUES(?,?,?,?,?,?,?,?,?)""", (wafer, filename, blob, digest.hexdigest(), size,
                stamp or datetime.now(timezone.utc).isoformat(), *[label(meta.get(k) or "default")
                for k in ("tester", "program", "probe")])).lastrowid
        except sqlite3.IntegrityError as exc:
            raise ValueError("This TXT has already been collected for this wafer.") from exc
        os.replace(temp, target)
        db.commit()
        return rid
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        temp.unlink(missing_ok=True)

