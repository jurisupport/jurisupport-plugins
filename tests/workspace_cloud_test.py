"""Independent local profiles and a deterministic, account-scoped replica transport."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins/jurisupport/skills/shared-workspace"
sys.path.insert(0, str(SKILL))
import cloud
import shared
import shared_skills


class Service:
    def __init__(self):
        self.account = "alice"
        self.company = "A"
        self.records = {}
        self.seq = 0
        self.drop = False

    def __call__(self, request=None):
        if not request:
            return dict(account=self.account, company=self.company)
        if request["account"] != self.account or request["company"] not in (None, self.company):
            raise cloud.SyncError("auth")
        scope = ("company", self.company) if request["company"] else ("private", self.account)
        if request["op"] == "pull":
            rows = [r for (s, _), r in self.records.items() if s == scope and int(r["seq"]) > int(request["after"])]
            return {"items": sorted(rows, key=lambda r: int(r["seq"]))[:4]}
        key = scope, tuple(request["key"])
        old = self.records.get(key)
        if old and old["body"] == request["body"]:
            return {"revision": old["revision"]}
        if request["expect"] != (old["revision"] if old else 0):
            raise cloud.SyncError("conflict")
        self.seq += 1
        self.records[key] = dict(key=request["key"], seq=str(self.seq),
                                 revision=request["expect"]+1, body=request["body"])
        if self.drop:
            self.drop = False
            raise OSError("connection lost after commit")
        return {"revision": self.records[key]["revision"]}


class ReplicaTest(unittest.TestCase):
    key = ("@office","memory","style")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="workspace-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Service()
        self.addCleanup(patch.stopall)
        patch.object(shared, "HOME").start()
        patch.object(shared, "DB").start()
        patch.object(shared_skills, "HOME").start()
        patch.dict(os.environ, {}).start()
        self.device("mac")

    def device(self, name, enable=True):
        self.home = self.root / name
        self.home.mkdir(exist_ok=True)
        for var, path in {"HOME":self.home, "USERPROFILE":self.home,
                          "CLAUDE_CONFIG_DIR":self.home/".claude","CODEX_HOME":self.home/".codex"}.items():
            os.environ[var] = str(path)
        shared.HOME = shared_skills.HOME = self.home / ".jurisupport"
        shared.DB = shared.HOME / "shared.db"
        self.replica = cloud.Replica(self.api, enable=enable)
        return self.replica

    def put(self, text, version=0, key=None):
        with shared.database(True) as con:
            return shared.save(con, key or self.key, text, "codex", version)

    def read(self, key=None):
        with shared.database() as con:
            row = shared.latest(con, key or self.key)
            return None if row is None else row["body"]

    def test_handoff_and_tombstone(self):
        self.put("style1")
        item = ("C001","handoff","draft")
        body = json.dumps(dict(done="draft",next="check",open="none",artifacts=[]), sort_keys=True)
        self.put(body,key=item)
        self.replica.cycle()
        self.device("windows").cycle()
        self.assertEqual(self.read(item),body)
        self.assertEqual(self.read(),"style1")
        self.put("",1)
        self.replica.cycle()
        self.device("mac").cycle()
        self.assertEqual(self.read(),"")
        self.assertEqual(self.api.seq,3)

    def test_concurrent_offline_changes(self):
        self.put("v1")
        self.replica.cycle()
        self.device("windows").cycle()
        self.put("windows",1)
        self.device("mac")
        self.put("mac",1)
        self.replica.cycle()
        self.device("windows").push()
        self.assertEqual(self.read(),"windows")
        self.assertEqual(cloud.status()["pending"],1)
        self.assertEqual(cloud.resolve(self.key,"review",2,None)["body"],"mac")
        with self.assertRaises(cloud.SyncError):
            cloud.resolve(self.key,"accept",1,2)
        cloud.resolve(self.key,"keep",2,2)
        self.replica.cycle()
        self.device("mac").cycle()
        self.assertEqual(self.read(),"windows")
        self.assertEqual(self.api.seq,3)

    def test_account_switch_and_office(self):
        self.put("rule")
        self.replica.cycle()
        self.assertEqual(self.replica.office_list(),[])
        self.replica.publish(self.key,0,1)
        with self.assertRaises(cloud.SyncError):
            self.replica.publish(("C001","memory","x"),0,1)
        self.api.account = "bob"
        with self.assertRaisesRegex(cloud.SyncError,"account-mismatch"):
            cloud.Replica(self.api,True)
        with self.assertRaisesRegex(cloud.SyncError,"not-enabled"):
            self.device("pc",False)
        self.device("pc").cycle()
        self.assertIsNone(self.read())
        self.assertEqual(self.replica.office_list(self.key)["body"],"rule")
        self.api.company = "B"
        with self.assertRaisesRegex(cloud.SyncError,"auth"):
            self.replica.office_list()
        self.assertEqual(cloud.Replica(self.api).office_list(),[])

    def test_lost_reply_and_pages(self):
        for n in range(10):
            self.put("value"+str(n),key=("@office","memory","k"+str(n)))
        self.api.drop=True
        with self.assertRaises(OSError):
            self.replica.cycle()
        self.replica.cycle()
        self.device("pc").cycle()
        self.assertEqual(self.api.seq,10)
        self.assertEqual(self.read(("@office","memory","k9")),"value9")

    def test_skill_requires_explicit_accept_and_path_validation(self):
        item = ("@office","skill","sample")
        s = self.home/"sample"
        s.mkdir()
        text="---\nname: sample\ndescription: Demo\n---\nSample"
        (s/"SKILL.md").write_text(text)
        payload = shared_skills.snapshot(s,"sample")
        self.put(payload,key=item)
        self.replica.cycle()
        self.device("pc").cycle()
        target = self.home/".agents/skills/sample/SKILL.md"
        self.assertFalse(target.exists())
        self.assertEqual(cloud.status()["pending"],1)
        with self.assertRaises(cloud.SyncError):
            cloud.resolve(item,"accept",2,0)
        cloud.resolve(item,"accept",1,0)
        self.assertEqual(target.read_text(),text)
        self.assertEqual(cloud.status()["pending"],0)
        self.replica.cycle()
        self.assertEqual(self.api.seq,1)
        bad = json.loads(payload)
        bad["../escape.py"] = ["test",False]
        self.put(json.dumps(bad),1,key=item)
        self.replica.cycle()
        self.device("mac").cycle()
        with self.assertRaises(ValueError):
            cloud.resolve(item,"accept",2,1)
        self.assertEqual(self.read(item),payload)

    def test_no_redirect_or_token_on_disk(self):
        with patch("cloud.http.client.HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value.status=302
            with self.assertRaisesRegex(cloud.SyncError,"http-302"):
                cloud.Transport("test-secret")()
            conn.return_value.request.assert_called_once()
            self.assertEqual(conn.return_value.request.call_args.args[1],"/api/workspace-sync/identity")
        self.assertNotIn(b"test-secret",shared.DB.read_bytes())


if __name__ == "__main__":
    unittest.main()
