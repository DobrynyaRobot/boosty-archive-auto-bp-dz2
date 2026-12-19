import json
from pathlib import Path
import tempfile
import unittest
from triage_ai import make_flash_runner,make_qwen_runner,suggest

class RunnerTest(unittest.TestCase):
    def executable(self,body):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        f=Path(root.name)/'bridge'
        f.write_text('#!/usr/bin/env python3\nimport sys,json\nd=json.load(sys.stdin)\n'+body)
        f.chmod(0o700)
        return str(f)

    def test_exact_fixture_and_budget(self):
        exe=self.executable("""
assert d['model']=='positive-llm-gateway/qwen4' and d['max_tokens']==192
assert list(d['fixture']['facts'])==['S1','S2']
assert d['fixture']['case']=='TRAIN-A12-02'
print(json.dumps({'selected_model':d['model'],'finish_reason':'stop','reply':{'route':'clarify','evidence':['S2']}}))
""")
        call=make_qwen_runner(exe)
        for i in range(3):
            r=suggest("observe",call)
            self.assertEqual((r["path"],r["state"],r["sources"][0]["id"]),("local_model","needs_evidence","S2"))
        self.assertEqual(suggest("observe",call)["diagnosis"],"synthetic_test_limit")

    def test_flash_exact_canonical_and_budget(self):
        exe=self.executable("""
assert d['model']=='positive-llm-gateway/positive-llm-code'
print(json.dumps({'selected_model':d['model'],'reported_model':'deepseek-ai/DeepSeek-V4.1-Flash',
                  'finish_reason':'stop','reply':{'route':'clarify','evidence':['S2']}}))
""")
        call=make_flash_runner(exe)
        for _ in range(3):
            r=suggest("observe",call)
            self.assertEqual(r["path"],"local_model")
            self.assertEqual(r["verified_model"],"deepseek-ai/DeepSeek-V4.1-Flash")
        self.assertEqual(suggest("observe",call)["diagnosis"],"synthetic_test_limit")

    def test_flash_does_not_accept_other_or_missing_id(self):
        for reported, expected in (({}, "unexpected_gateway_metadata"),
          ({"reported_model":"positive-llm-code"},"unexpected_reported_model"),
          ({"reported_model":"different"},"unexpected_reported_model")):
            exe=self.executable("print(json.dumps(dict("+repr(reported)+", selected_model=d['model'],finish_reason='stop',reply={'route':'clarify','evidence':['S2']})))")
            result=suggest("observe",make_flash_runner(exe))
            self.assertEqual((result["path"],result["diagnosis"],result["verified_model"]),("fallback",expected,None))

    def test_flash_demo_explicit_cap(self):
        exe=self.executable("""
assert d['max_tokens']==512
print(json.dumps({'selected_model':d['model'],'reported_model':'deepseek-ai/DeepSeek-V4.1-Flash',
                  'finish_reason':'stop','reply':{'route':'clarify','evidence':['S2']}}))
""")
        self.assertEqual(suggest("observe",make_flash_runner(exe,512))["state"],"needs_evidence")
        with self.assertRaises(ValueError):
            make_flash_runner(exe,513)

    def test_wrong_model_or_raw_output_rejected(self):
        for body,reason in (
            ("print(json.dumps({'selected_model':'different','finish_reason':'stop','reply':{}}))","unexpected_gateway_model"),
            ("print(json.dumps({'selected_model':d['model'],'finish_reason':'length','reply':{}}))","completion_not_stopped"),
            ("print('not json')","JSONDecodeError"),
        ):
            r=suggest("observe",make_qwen_runner(self.executable(body)))
            self.assertEqual((r["path"],r["diagnosis"],r["actions_executed"]),("fallback",reason,0))
if __name__=="__main__":unittest.main()
