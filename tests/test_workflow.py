import hashlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path


class Workflow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.start()

    def start(self, extra=()):
        self.proc = subprocess.Popen([sys.executable, "server.py", "--port", "0", "--empty",
                                     "--data-dir", self.tmp.name, *extra], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, cwd=Path(__file__).resolve().parents[1])
        self.addCleanup(self.stop, self.proc)
        self.base = self.proc.stdout.readline().strip().split()[-1]

    @staticmethod
    def stop(proc):
        if proc.poll() is None:
            proc.terminate()
            proc.wait(5)
        proc.stdout.close()

    def request(self, path, payload=None, binary=False):
        data = payload if isinstance(payload, bytes) else None if payload is None else json.dumps(payload).encode()
        with urllib.request.urlopen(self.base + "/api/" + path, data=data, timeout=8) as response:
            return response.read() if binary else json.load(response)

    def test_plan_collect_parse_trace_export(self):
        req = self.request
        project = req("projects", {"name": "Production"})["id"]
        stages = req("tree")["stages"]
        new_stage = req("stages", {"name": "BIST", "project": project})["id"]
        settings = dict(id=project, name="Production rev B", stages=[
            {"id": i["id"], "name": i["name"]} for i in stages] + [{"id": new_stage, "name": "BIST"}])
        settings["stages"].insert(1, settings["stages"].pop())
        req("settings", settings)
        self.assertEqual([s["name"] for s in req("tree")["stages"]], ["KGD", "BIST", "KGS", "KGP"])
        wafers = [req("wafers", dict(stage=s["id"], lot="LOT-A", names=["#0","#1"], dates={}))["ids"][0]
                  for s in stages]
        stage = "stage?id=" + str(stages[0]["id"])
        self.assertEqual(req(stage)[0]["status"], 0)
        for status, dates in [(1, {"actual_manufacture": "2026-01-01"}),
                              (2, {"actual_manufacture": "2026-01-01", "actual_start": "2026-01-02"})]:
            req("dates", dict(id=wafers[0], dates=dates))
            self.assertEqual(req(stage)[0]["status"], status)
        with self.assertRaises(urllib.error.HTTPError):
            req("dates", dict(id=wafers[0], dates={"plan_start":"2026-02-01","plan_finish":"2026-01-01"}))

        def upload(wid, content):
            return req("import?" + urllib.parse.urlencode(dict(wafer=wid,filename="wafer.txt")), content)["id"]
        die, stack, package = [upload(w, str(w).encode()) for w in wafers]
        retest = upload(wafers[0], b"retest")
        with self.assertRaises(urllib.error.HTTPError):
            upload(wafers[0], b"retest")
        self.assertEqual(req(stage)[0]["status"], 3)
        self.assertEqual(req("record?id="+str(die))["parser"], "Pending")
        self.assertEqual(req("record?id="+str(die))["tester"], "default")
        req("results", {"record":die, "groups":[{"name":"DFT","rows":[{"result":"Pass"}]}]})
        group = req("groups?id="+str(die))[0]
        self.assertEqual(group["outcomes"], {"Pass":1})
        self.assertEqual(req("group?id="+str(group["id"]))["rows"], [{"result":"Pass"}])
        edge = dict(record=stack,kind="Stack",label="S1",source_record=die,source_kind="Die",source_label="D1")
        req("link", edge)
        req("link", dict(edge,label="S2",source_record=retest,source_label="D2"))
        p = dict(record=package,kind="Package",label="P1",source_record=stack,source_kind="Stack",source_label="S1")
        req("results", dict(record=package,groups=[],links=[p, dict(p,label="P2",source_label="S2")]))
        with self.assertRaises(urllib.error.HTTPError):
            req("link", dict(p,source_label="S2"))
        with self.assertRaises(urllib.error.HTTPError):
            req("link", dict(record=die,kind="Die",label="D1",source_record=package,source_kind="Package",source_label="P1"))
        g = req("trace?id="+str(package))
        entity = next(n["id"] for n in g["nodes"] if n["label"]=="P1")
        with zipfile.ZipFile(io.BytesIO(req(f"export?id={package}&entity={entity}",binary=True))) as archive:
            m = json.loads(archive.read("manifest.json"))
            self.assertEqual({r["id"] for r in m["records"]}, {die,stack,package})
            self.assertEqual(len(m["links"]), 2)
            for r in m["records"]:
                self.assertEqual(hashlib.sha256(archive.read(r["archive_path"])).hexdigest(),r["hash"])
        self.stop(self.proc)
        self.start()
        self.assertEqual(req("raw?id="+str(retest),binary=True), b"retest")
        self.assertEqual(len(req("trace?id="+str(package))["links"]), 4)

    def test_external_adapter_and_retry(self):
        self.stop(self.proc)
        adapter = Path(self.tmp.name) / "adapter.py"
        adapter.write_text("raise SystemExit(1)\n")
        self.start(["--parser", str(adapter)])
        self.request("projects", {"name": "Adapter test"})
        stage = self.request("tree")["stages"][0]["id"]
        wid = self.request("wafers", dict(stage=stage, lot="A", names=["#0"], dates={}))["ids"][0]
        rid = self.request(f"import?wafer={wid}&filename=run.txt", b"synthetic")["id"]

        def wait_for(expected):
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if self.request(f"record?id={rid}")["parser"] == expected:
                    return
                time.sleep(0.05)
            self.fail(f"Parser did not reach {expected}")

        wait_for("Failed")
        self.assertEqual(self.request(f"stage?id={stage}")[0]["status"], 3)
        adapter.write_text(
            "import sys, json, urllib.request\n"
            "record, base = int(sys.argv[2]), sys.argv[4]\n"
            "assert urllib.request.urlopen(base + '/api/raw?id=' + str(record)).read() == b'synthetic'\n"
            "urllib.request.urlopen(base + '/api/results', data=json.dumps("
            "{'record': record, 'groups': [{'name':'DV', 'rows':[{'result':'Pass'}]}]}).encode()).read()\n"
        )
        self.request("retry", {"record":rid})
        wait_for("Parsed")
        self.assertEqual(self.request(f"groups?id={rid}")[0]["count"], 1)

