"""Проверка запущенного loopback-сервера, без внешних запросов."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
QUESTION = 'Где говорили про навыки?'
COMPARE = 'Сравни, где оба автора обсуждают накрутку опыта'

class Server:
    def __init__(self, simulate=False):
        flags = ['--demo-fault'] if simulate else []
        self.p = subprocess.Popen([sys.executable,'-X','utf8','-B',str(ROOT/'server.py'),*flags],
                                  stdout=subprocess.PIPE,text=True)
        self.base = self.p.stdout.readline().strip()
        if not self.base.startswith('http://127.0.0.1:'):
            self.close()
            raise RuntimeError('Сервис не запустился на loopback')
    def close(self):
        self.p.terminate()
        try:
            self.p.wait(timeout=5)
        finally:
            self.p.stdout.close()
    def request(self,path,data=None):
        headers = {'Origin':self.base,'Content-Type':'application/json'}
        req = Request(self.base+'/'+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
        with urlopen(req,timeout=5) as r:
            return json.load(r) if r.headers.get_content_type()=='application/json' else r.read().decode()
    def ask(self,q=QUESTION,mode='offline',scope=''):
        return self.request('ask',dict(q=q,mode=mode,scope=scope))
    def choose(self,r,choice='team'):
        return self.request('clarify',dict(token=r['clarify_id'],choice=choice))

class DialogTest(unittest.TestCase):
    def setUp(self):
        self.s=Server(simulate=True)
        self.addCleanup(self.s.close)

    def test_entrypoint(self):
        self.assertIn('Где об этом говорили?',self.s.request(''))
        self.assertIn('parent_attempt',self.s.request('dashboard'))
        self.assertTrue(self.s.request('demo-config')['simulate'])

    def test_dialog_and_feedback(self):
        first=self.s.ask()
        self.assertEqual(first['status'],'clarify')
        self.assertEqual(first['chapters'],[])
        self.assertEqual([o['id'] for o in first['choices']],['team','about','technical'])
        done=self.s.choose(first)
        self.assertEqual((done['status'],done['route'],done['chapters']),('found','search',['A0512']))
        self.assertEqual(done['sources'][0]['ts'],'05:12')
        self.assertEqual(done['parent_attempt'],first['attempt_id'])
        self.assertEqual(done['previous_same'],'')
        self.assertEqual(done['task_id'],first['task_id'])
        self.assertTrue(self.s.request('feedback',dict(id=done['id'],value='ok'))['saved'])
        rows=self.s.request('events')
        self.assertEqual(rows[-1]['feedback'],'ok')
        self.assertFalse(any(row['model_called'] for row in rows))
        raw=json.dumps(rows,ensure_ascii=False)
        self.assertNotIn(QUESTION,raw)
        self.assertNotIn(first['clarify_id'],raw)
        with self.assertRaises(HTTPError) as cm:
            self.s.choose(first)
        self.assertEqual(cm.exception.code,410)

    def test_scoped_choices_and_rejection(self):
        first=self.s.ask(scope='B')
        self.assertEqual([o['id'] for o in first['choices']],['about'])
        with self.assertRaises(HTTPError) as cm:
            self.s.choose(first,'team')
        self.assertEqual(cm.exception.code,400)
        r=self.s.choose(first,'about')
        self.assertEqual(set(r['chapters']),{'B0525','B1050'})
        self.assertEqual(r['scope'],'B')

    def test_natural_paraphrases(self):
        for q in ('Где обсуждали навыки?', 'Где в архиве обсуждали навыки?',
                  'Навыки, пожалуйста.', 'Какие главы про навыки?'):
            with self.subTest(q=q):
                self.assertEqual(self.s.ask(q)['status'],'clarify')
        technical=self.s.ask('Где говорят про технические навыки?')
        self.assertEqual([x['id'] for x in technical['choices']],['technical'])
        self.assertEqual(self.s.choose(technical,'technical')['chapters'],['A0343'])
        self.assertEqual(self.s.ask('Где говорят про технические навыки?',scope='B')['status'],'abstain')
        with self.assertRaises(HTTPError) as cm:
            self.s.request('feedback',dict(id=technical['id'],value='ok'))
        self.assertEqual(cm.exception.code,400)

    def test_triage(self):
        case=self.s.request('triage-case')
        self.assertEqual(case['case_id'],'TRAIN-A12-01')
        self.assertEqual(self.s.request('triage-check',dict(observation='unknown'))['state'],'needs_evidence')
        with self.assertRaises(HTTPError) as cm:
            self.s.request('triage-decision',dict(observation='unknown',decision='approve'))
        self.assertEqual(cm.exception.code,400)
        for signal in ('auth','timeout'):
            self.assertEqual(self.s.request('triage-check',dict(observation=signal))['state'],'review_plan')
            for dec in ('approve','decline'):
                result=self.s.request('triage-decision',dict(observation=signal,decision=dec))
                self.assertEqual(result['state'],dec)
                self.assertEqual(result['actions_executed'],0)
        self.assertEqual(self.s.request('events'),[])

    def test_other_routes(self):
        r=self.s.ask(COMPARE)
        self.assertEqual(r['chapters'],['A1207','B0405'])
        r=self.s.ask('Точная цитата про стаж')
        self.assertEqual((r['status'],r['model_called']),('abstain',False))
        r=self.s.ask(COMPARE,mode='replay')
        self.assertEqual((r['route'],r['status'],r['model_called']),('replay','generated',False))
        r=self.s.ask('Где обсуждают софт скиллы?')
        self.assertEqual(r['status'],'found')

    def test_simulation(self):
        r=self.s.ask(COMPARE,mode='simulation')
        self.assertEqual((r['route'],r['status'],r['error'],r['chapters'],r['model_called']),
                         ('simulation','fallback','TimeoutError',['A1207','B0405'],False))
        self.assertTrue(self.s.request('events')[-1]['error']=='TimeoutError')
        ordinary=self.s.ask('Точная цитата про стаж',mode='simulation')
        self.assertEqual((ordinary['route'],ordinary['status'],ordinary['error'],ordinary['requested']),
                         ('rules','abstain','','simulation'))

    def test_simulation_off_by_default(self):
        normal=Server()
        self.addCleanup(normal.close)
        self.assertFalse(normal.request('demo-config')['simulate'])
        with self.assertRaises(HTTPError) as cm:
            normal.ask(COMPARE,mode='simulation')
        self.assertEqual(cm.exception.code,400)
        self.assertEqual(normal.request('events'),[])

if __name__=='__main__':
    unittest.main()
