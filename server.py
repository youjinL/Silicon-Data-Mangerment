"""Single-workstation HTTP service. Start with python3 server.py."""
import argparse
import io
import json
import mimetypes
import re
import subprocess
import sys
import tempfile
import threading
import zipfile
from contextlib import closing
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

import storage as s

WEB = Path(__file__).resolve().parent / "web"


def seed(db, root):
    pid = s.project(db, "Orion AX1", 1)
    stages = s.rows(db, "SELECT id,name FROM stages WHERE project=? ORDER BY position", (pid,))
    today = date.today()
    source_ids = []
    for idx, stage in enumerate(stages):
        collected = []
        for i in range(16 if idx == 0 else 5):
            state = ([3, 3, 3, 2, 2, 2, 1, 1, 0, 0, 3, 2, 1, 0, 0, 0][i]
                     if idx == 0 else [3, 2, 1, 0, 0][i])
            first = today + timedelta(days={3: -10, 2: -6, 1: -2, 0: 2}[state] + i % 3)
            days = {f"plan_{key}": (first + timedelta(days=delta)).isoformat()
                    for key, delta in zip(s.MILESTONES, [0, 3, 6, 8])}
            for key in s.MILESTONES[:{0: 0, 1: 1, 2: 2, 3: 3}[state]]:
                days["actual_" + key] = days["plan_" + key]
            lot = ["E90C67", "S14B20", "P81A02"][idx] if i < 10 else "E90C68"
            wid = s.add_wafers(db, stage["id"], lot, [f"#{i % 10}"], days)[0]
            if state != 3:
                continue
            name = f"{stage['name']}_{lot}_W{i:02d}.txt"
            groups = [{"name": group, "rows": [
                {"Die ID": f"D{j:03}", "X": j % 4, "Y": j // 4, "Item": item,
                 "Value": val, "Unit": unit, "Result": "Pass"} for j in range(1, 9)]}
                for group, item, val, unit in [("Pin continuity", "Pin voltage", -0.64, "V"),
                    ("DFT scan", "Scan signature", "0xF1", ""), ("DV functional", "Clock frequency", 800, "MHz")]]
            raw = ("Synthetic demonstration data\n" + name + "\n" + json.dumps(groups)).encode()
            rid = s.archive(db, root, io.BytesIO(raw), len(raw), wid, name,
                            dict(tester="ATE-07", program="Orion_R3", probe="PC-AX1"),
                            days["plan_collect"] + "T08:30:00+00:00")
            s.publish(db, rid, {"groups": groups})
            collected.append(rid)
        source_ids.append(collected)
    for j in range(2):
        s.link(db, source_ids[1][0], dict(kind="Stack", label="S001", source_record=source_ids[0][j],
               source_kind="Die", source_label=f"D{j+1:03}"), "Manual")
    s.link(db, source_ids[2][0], dict(kind="Package", label="P001", source_record=source_ids[1][0],
           source_kind="Stack", source_label="S001"), "Manual")
    db.commit()


class Handler(BaseHTTPRequestHandler):
    def reply(self, value, code=200):
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def file(self, stream, size, mime, name=None):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(size))
        self.send_header("X-Content-Type-Options", "nosniff")
        if name:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(name, safe=""))
        self.end_headers()
        while chunk := stream.read(1024 * 1024):
            self.wfile.write(chunk)

    def export(self, db, rid, selected):
        graph = s.trace(db, rid, selected)
        records = sorted({rid, *(n["record"] for n in graph["nodes"])})
        manifest = dict(selected_record=rid, selected_entity=selected, records=[], entities=graph["nodes"], links=graph["links"])
        def safe(name):
            return re.sub(r'[^\w.# -]', "_", name).strip(" .") or "_"
        with tempfile.TemporaryFile() as out:
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                for id_ in records:
                    r = s.one(db, s.IDENTITY + " WHERE r.id=?", (id_,))
                    parts = [r[k] for k in ("project_name", "stage_name", "lot_name", "wafer_name")]
                    path = "/".join(map(safe, parts)) + f"/run-{id_}/" + safe(r["filename"])
                    z.write(self.server.root / "raw" / r.pop("blob"), path)
                    manifest["records"].append(dict(r, archive_path=path))
                z.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
            size = out.tell()
            out.seek(0)
            self.file(out, size, "application/zip", f"silicon-trace-{rid}.zip")

    def do_GET(self):
        self.handle_route(False)

    def do_POST(self):
        self.handle_route(True)

    def handle_route(self, post):
        try:
            url = urlsplit(self.path)
            q = {k: v[-1] for k, v in parse_qs(url.query).items()}
            path = url.path.strip("/")
            if not post and path in ("", "app.js", "forms.js", "style.css"):
                f = WEB / (path or "index.html")
                with f.open("rb") as stream:
                    self.file(stream, f.stat().st_size, mimetypes.guess_type(f.name)[0] or "text/plain")
                return
            if post and self.headers.get("Origin") and urlsplit(self.headers["Origin"]).netloc != self.headers.get("Host"):
                raise ValueError("Use the local workspace to submit changes.")
            with closing(s.connect(self.server.root)) as db, db:
                if post and path == "api/import":
                    rid = s.archive(db, self.server.root, self.rfile, int(self.headers["Content-Length"]),
                                    int(q["wafer"]), q["filename"], q)
                    self.dispatch_parser(db, rid)
                    result = {"id": rid}
                elif post:
                    length = int(self.headers.get("Content-Length", 0))
                    if not 0 <= length <= 128 * 1024 ** 2:
                        raise ValueError("Request body is too large.")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    db.execute("BEGIN IMMEDIATE")
                    result = self.mutate(db, path, data)
                else:
                    result = self.read(db, path, q)
                db.commit()
                if result is not None:
                    self.reply(result)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except LookupError as exc:
            self.reply({"error": str(exc)}, 404 if not isinstance(exc, KeyError) else 400)
        except s.sqlite3.IntegrityError:
            self.reply({"error": "A matching name already exists or the referenced record is unavailable."}, 409)
        except (ValueError, TypeError, AttributeError) as exc:
            self.reply({"error": str(exc)}, 400)
        except Exception:
            import traceback
            traceback.print_exc()
            self.reply({"error": "The operation failed. Check the service log."}, 500)

    def read(self, db, path, q):
        if path == "api/tree":
            return dict(projects=s.rows(db, "SELECT * FROM projects ORDER BY id"),
                        stages=s.rows(db, "SELECT * FROM stages ORDER BY position,id"))
        if path == "api/stage":
            return s.stage_rows(db, int(q["id"]))
        if path == "api/wafer":
            return s.rows(db, "SELECT * FROM records WHERE wafer=? ORDER BY collected DESC,id DESC", (int(q["id"]),))
        if path == "api/record":
            return s.one(db, s.IDENTITY + " WHERE r.id=?", (int(q["id"]),))
        if path == "api/groups":
            groups = s.rows(db, "SELECT id,name,count,outcomes FROM groupset WHERE record=? ORDER BY id", (int(q["id"]),))
            for group in groups:
                group["outcomes"] = json.loads(group["outcomes"])
            return groups
        if path == "api/group":
            g = s.one(db, "SELECT * FROM groupset WHERE id=?", (int(q["id"]),))
            start = max(0, int(q.get("offset", 0)))
            g["rows"] = json.loads(g["rows"])[start:start + 100]
            return g
        if path == "api/sources":
            return s.rows(db, s.IDENTITY + " WHERE s.project=? ORDER BY r.id DESC", (int(q["project"]),))
        if path in ("api/trace", "api/export"):
            rid = int(q["id"])
            selected = int(q["entity"]) if q.get("entity") else None
            return s.trace(db, rid, selected) if path.endswith("trace") else self.export(db, rid, selected)
        if path == "api/raw":
            r = s.one(db, "SELECT * FROM records WHERE id=?", (int(q["id"]),))
            with (self.server.root / "raw" / r["blob"]).open("rb") as stream:
                self.file(stream, r["size"], "application/octet-stream", r["filename"])
            return None
        raise LookupError("Unknown endpoint.")

    def mutate(self, db, path, d):
        if path == "api/projects":
            return {"id": s.project(db, d["name"])}
        if path == "api/settings":
            pid = int(d["id"])
            stages = d["stages"]
            old = [v["id"] for v in s.rows(db, "SELECT id FROM stages WHERE project=?", (pid,))]
            if sorted(v["id"] for v in stages if v["id"]) != sorted(old):
                raise ValueError("Reload project settings and retry.")
            names = [s.label(v["name"]) for v in stages]
            if len(set(names)) != len(names):
                raise ValueError("Stage names must be unique within the project.")
            db.execute("UPDATE projects SET name=? WHERE id=?", (s.label(d["name"]), pid))
            for id_ in old:
                db.execute("UPDATE stages SET name=? WHERE id=?", (s.uuid.uuid4().hex, id_))
            for pos, (v, name) in enumerate(zip(stages, names)):
                if v["id"]:
                    db.execute("UPDATE stages SET name=?,position=? WHERE id=?", (name,pos,v["id"]))
                else:
                    db.execute("INSERT INTO stages(project,name,position) VALUES(?,?,?)", (pid,name,pos))
        elif path == "api/rename":
            table = {"project": "projects", "stage": "stages"}[d["kind"]]
            db.execute(f"UPDATE {table} SET name=? WHERE id=?", (s.label(d["name"]), d["id"]))
        elif path == "api/stages":
            pid = d["project"]
            pos = s.one(db, "SELECT coalesce(max(position),-1)+1 p FROM stages WHERE project=?", (pid,))["p"]
            return {"id": db.execute("INSERT INTO stages(project,name,position) VALUES(?,?,?)",
                (pid, s.label(d["name"]), pos)).lastrowid}
        elif path == "api/order":
            ids = [x["id"] for x in s.rows(db, "SELECT id FROM stages WHERE project=?", (d["project"],))]
            if sorted(ids) != sorted(d["ids"]):
                raise ValueError("Include every stage once.")
            db.executemany("UPDATE stages SET position=? WHERE id=?", enumerate(d["ids"]))
        elif path == "api/wafers":
            return {"ids": s.add_wafers(db, d["stage"], d["lot"], d["names"], d["dates"])}
        elif path == "api/dates":
            db.execute("UPDATE wafers SET dates=? WHERE id=?", (s.dates(d["dates"]), d["id"]))
        elif path == "api/link":
            s.link(db, int(d["record"]), d, "Manual")
        elif path == "api/unlink":
            db.execute("DELETE FROM links WHERE id=?", (d["id"],))
        elif path == "api/results":
            s.publish(db, int(d["record"]), d)
        elif path == "api/parser-error":
            db.execute("UPDATE records SET parser='Failed',error=? WHERE id=?", (str(d["error"])[:2000], d["record"]))
        elif path == "api/retry":
            if not self.server.parser:
                raise ValueError("Configure --parser to run an adapter.")
            self.dispatch_parser(db, int(d["record"]))
        else:
            raise LookupError("Unknown endpoint.")
        return {"ok": True}

    def dispatch_parser(self, db, rid):
        if not self.server.parser:
            return
        s.one(db, "SELECT id FROM records WHERE id=?", (rid,))
        changed = db.execute("UPDATE records SET parser='Running',error='' WHERE id=? AND parser!='Running'", (rid,)).rowcount
        db.commit()
        if not changed:
            return
        root = self.server.root
        cmd = [sys.executable, self.server.parser, "--record", str(rid), "--url",
               f"http://127.0.0.1:{self.server.server_port}"]
        def run():
            try:
                subprocess.run(cmd, check=True, timeout=3600)
                message = "Adapter exited without publishing results."
            except (OSError, subprocess.SubprocessError) as exc:
                message = str(exc)
            with closing(s.connect(root)) as worker, worker:
                worker.execute("UPDATE records SET parser='Failed',error=? WHERE id=? AND parser='Running'", (message, rid))
        threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data-dir", type=Path, default=Path("silicon-data"))
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--empty", action="store_true")
    cli.add_argument("--parser", help="Path to an external Python parser adapter")
    args = cli.parse_args()
    root = args.data_dir.resolve()
    (root / "raw").mkdir(parents=True, exist_ok=True)
    with closing(s.connect(root)) as db, db:
        db.executescript(s.SCHEMA)
        fresh = db.execute("PRAGMA user_version").fetchone()[0] == 0
        if fresh and not args.empty:
            seed(db, root)
        db.execute("PRAGMA user_version=1")
        db.execute("UPDATE records SET parser='Failed',error='Service restarted during parsing.' WHERE parser='Running'")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as http:
        http.root, http.parser = root, args.parser
        print(f"Silicon Data Manager is running at http://127.0.0.1:{http.server_port}", flush=True)
        http.serve_forever()

