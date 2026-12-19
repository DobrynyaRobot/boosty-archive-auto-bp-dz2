import unittest
from urllib.error import HTTPError
from triage_ai import make_local_model,suggest
from test_dialog import Server

class A12LocalTest(unittest.TestCase):
    def test_no_model_by_default(self):
        r=suggest("observe")
        self.assertEqual((r["route"],r["path"],r["state"]),("clarify","rules","needs_evidence"))
        self.assertFalse(r["model_attempted"])
        self.assertEqual(r["actions_executed"],0)

    def test_accepted_structured_reply_from_stub(self):
        def stub(payload):
            self.assertEqual(set(payload),{"case","facts","allowed_routes"})
            self.assertNotIn("user",repr(payload))
            return {"route":"review_access","evidence":["S3"]}
        r=suggest("auth_first",stub)
        self.assertEqual((r["route"],r["path"],r["sources"][0]["id"]),("review_access","local_model","S3"))

    def test_reject_unsupported_or_uncited(self):
        for bad in ({"route":"review_timing","evidence":["S5"]},
                    {"route":"review_access","evidence":["S1"]},
                    {"route":"review_access","evidence":["S3"],"actions":["rerun"]},
                    {"route":"review_access","evidence":["S3","S3"]}):
            self.assertEqual(suggest("auth_first",lambda _:bad)["path"],"fallback")
        r=suggest("observe",lambda _:{"route":"review_access","evidence":["S2"]})
        self.assertEqual((r["path"],r["route"],r["state"]),("fallback","clarify","needs_evidence"))

    def test_known_order_never_asks_for_order_again(self):
        r=suggest("auth_first",lambda _:{"route":"clarify","evidence":["S3"]})
        self.assertEqual(r["state"],"needs_evidence")
        self.assertIn("Порядок известен",r["suggestion"])
        self.assertIn("этапе",r["suggestion"])
        self.assertNotIn("какой сигнал был первым",r["suggestion"])

    def test_failed_provider_and_cloud_tags(self):
        def offline(_):raise TimeoutError
        self.assertEqual(suggest("timeout_first",offline)["path"],"fallback")
        for name in ("qwen:cloud","https://example.invalid","notag"):
            with self.assertRaises(ValueError):make_local_model(name)

    def test_http_requires_enabled_model_and_bound_token(self):
        s=Server()
        self.addCleanup(s.close)
        self.assertFalse(s.request("triage-ai-status")["enabled"])
        self.assertIn("Что проверить",s.request("triage-ai"))
        with self.assertRaises(HTTPError) as cm:
            s.request("triage-ai-check",{"version":"observe","model":True})
        self.assertEqual(cm.exception.code,409)
        r=s.request("triage-ai-check",{"version":"observe","model":False})
        self.assertNotIn("decision_token",r)
        r=s.request("triage-ai-check",{"version":"auth_first","model":False})
        token=r["decision_token"]
        rev=s.request("triage-ai-check",{"version":"timeout_first","model":False,"supersedes":token})
        with self.assertRaises(HTTPError):
            s.request("triage-ai-decision",{"version":"auth_first","token":token,"decision":"approve"})
        new_token=rev["decision_token"]
        done=s.request("triage-ai-decision",{"version":"timeout_first","token":new_token,"decision":"decline"})
        self.assertEqual((done["state"],done["actions_executed"]),("decline",0))
        with self.assertRaises(HTTPError):
            s.request("triage-ai-decision",{"version":"timeout_first","token":new_token,"decision":"approve"})
if __name__=="__main__":unittest.main()
