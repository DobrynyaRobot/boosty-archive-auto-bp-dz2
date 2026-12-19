import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import incident_journal as j
from test_dialog import Server

class Journal(unittest.TestCase):
    def test_real_file_read_order_filter_and_gap(self):
        r=j.read_incident_journal()
        self.assertEqual(r["fixture_sha256"],hashlib.sha256(j.FILE.read_bytes()).hexdigest())
        self.assertEqual(r["input_count"],5)
        self.assertEqual([e['id'] for e in r["events"]],["J-102","J-103","J-104"])
        self.assertEqual(r["elapsed_seconds"],25)
        self.assertEqual(r["expected"],{"earlier":"J-103","later":"J-104","next_check":"review_access"})

    def fixture(self,edit):
        data=json.loads(j.FILE.read_text())
        edit(data)
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p=Path(d.name)/"journal.json"
        p.write_bytes(j.encode(data))
        return p

    def test_not_sorted_by_file_order(self):
        p=self.fixture(lambda rows:rows.reverse())
        with patch.object(j,"FILE",p):
            r=j.read_incident_journal()
        self.assertEqual(r["expected"]["earlier"],"J-103")

    def test_changed_timestamps_change_result(self):
        def change(rows):
            next(e for e in rows if e["id"]=="J-104")["utc"]="2026-12-19T09:14:02Z"
        p=self.fixture(change)
        with patch.object(j,"FILE",p):
            r=j.read_incident_journal()
        self.assertEqual(r["expected"],{"earlier":"J-104","later":"J-103","next_check":"review_timing"})
        self.assertEqual(r["elapsed_seconds"],5)

    def test_equal_missing_and_duplicate_not_guessed(self):
        def tie(rows): next(e for e in rows if e["id"]=="J-104")["utc"]="2026-12-19T09:14:07Z"
        def missing(rows): next(e for e in rows if e["id"]=="J-104").pop("utc")
        def duplicate(rows): rows.append(rows[0])
        for edit in [tie,missing,duplicate]:
            p=self.fixture(edit)
            with patch.object(j,"FILE",p),self.assertRaises(ValueError):
                j.read_incident_journal()

    def test_model_contract_without_network(self):
        calls=[]
        def stub(payload):
            calls.append(payload)
            if payload["phase"]=="select_tool":
                self.assertNotIn("observed_events",payload["fixture"])
                return {"tool":"read_incident_journal","case":"TRAIN-204","attempt":1}
            self.assertEqual([e["id"] for e in payload["fixture"]["observed_events"]],["J-103","J-104"])
            self.assertEqual(payload["schema"]["properties"]["earlier"]["enum"],["J-103","J-104"])
            self.assertEqual(payload["schema"]["properties"]["later"]["enum"],["J-103","J-104"])
            self.assertNotIn("expected",payload["fixture"])
            return {"earlier":"J-103","later":"J-104","next_check":"review_access"}
        s=j.JournalSession(stub)
        a=s.read("TRAIN-204")
        self.assertEqual(a["tool_selection"],"model")
        b=s.finish(a["token"])
        self.assertEqual((b["source"],b["archive_actions"]),("model",0))
        self.assertEqual(s.acknowledge(a["token"],"confirm")["archive_actions"],0)
        with self.assertRaises(ValueError):s.acknowledge(a["token"],"confirm")
        self.assertEqual([c["phase"] for c in calls],["select_tool","interpret_journal"])

    def test_modified_fixture_does_not_reach_model(self):
        p=self.fixture(lambda rows: rows.reverse())
        seen=[]
        def stub(payload):
            seen.append(payload["phase"])
            return {"tool":"read_incident_journal","case":"TRAIN-204","attempt":1}
        with patch.object(j,"FILE",p),self.assertRaisesRegex(ValueError,"digest_mismatch"):
            j.JournalSession(stub).read(j.CASE)
        self.assertEqual(seen,["select_tool"])

    def test_wrong_ai_decision_uses_rules_label(self):
        s=j.JournalSession(lambda _:{"earlier":"J-104","later":"J-103","next_check":"review_timing"})
        a=s.read(j.CASE)
        self.assertEqual(a["tool_selection"],"fallback")
        b=s.finish(a["token"])
        self.assertEqual((b["source"],b["earlier"]["id"],b["archive_actions"]),("fallback","J-103",0))

    def test_actual_offline_http(self):
        s=Server();self.addCleanup(s.close)
        self.assertIn("Проверить журнал",s.request("incident-journal"))
        a=s.request("incident-journal/read",{"case":"TRAIN-204"})
        self.assertEqual(a["tool_selection"],"rules")
        self.assertEqual(a["tool"],"read_incident_journal")
        with self.assertRaises(HTTPError):s.request("incident-journal/ack",{"token":a["token"],"decision":"confirm"})
        b=s.request("incident-journal/finish",{"token":a["token"]})
        self.assertEqual((b["source"],b["elapsed_seconds"],b["earlier"]["id"],b["later"]["id"]),("rules",25,"J-103","J-104"))
        self.assertEqual(s.request("incident-journal/ack",{"token":a["token"],"decision":"review"})["archive_actions"],0)
if __name__=="__main__":unittest.main()
