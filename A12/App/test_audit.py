"""Regression tests for the audit. No live model or external services."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import bench
from engine import ask, public_query, valid_text, retrieve
from verify import proof, check_run, regression

class Audit(unittest.TestCase):
    def setUp(self):
        self.log=json.loads((proof/'control.json').read_text())

    def test_retrieval(self):
        regression()
        self.assertEqual(public_query('Где речь о гейткиперах? текст123','A'),
                         'Сопоставь темы глав по словам из каталога — гейткиперов')
        self.assertEqual(retrieve('В чем отличие аутсорса от аутстаффа?')[0],'B2148')

    def test_valid_channel(self):
        self.assertTrue(valid_text('У «прорвемся дальше» это предупреждение.', ['B0405']))
        self.assertFalse(valid_text('Гарантия результата', ['B0405']))
        self.assertFalse(valid_text('«Выдуманная реплика»', ['B0405']))

    def test_unverified_summary_not_displayed(self):
        r=ask('Где обсуждают софт скиллы?',mode='live',model=lambda *_:{
            'ids':['A0512'],'answer':'Автор сообщил, что общение в команде не нужно.'})
        self.assertEqual(r['status'],'generated')
        self.assertEqual(r['sources'][0]['id'],'A0512')
        self.assertNotIn('не нужно',r['answer'])
        self.assertIn('Критика',r['sources'][0]['title'])

    def test_incomplete(self):
        for pack in ([],self.log[:-1],self.log[::-1]):
            with self.assertRaises(ValueError):
                check_run(pack)

    def test_labels(self):
        for i,key,value in [(0,'expected',[]),(0,'ok',False),(6,'model_called',True),
                            (8,'fault','invalid'),(9,'error','TimeoutError'),(0,'ms',float('nan'))]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                pack=self.log.copy()
                pack[i]=dict(pack[i],**{key:value})
                check_run(pack)

    def test_incident(self):
        log=json.loads((proof/'incidents/run-20261217-150401-924091.json').read_text())
        check_run(log,incident=True)
        for field,value in [('ok',True),('fault','invalid'),('generator','stub'),('model_called',False)]:
            with self.subTest(key=field),self.assertRaises(ValueError):
                pack=log.copy()
                pack[0]=dict(pack[0],**{field:value})
                check_run(pack,incident=True)

    def test_all_fail_and_collision(self):
        def no_model(*args):
            raise TimeoutError()
        def offline(q,mode,model=no_model):
            return ask(q,mode=mode,model=model)
        with tempfile.TemporaryDirectory() as tmp,patch.object(bench,'ask',offline),patch('builtins.print'):
            out=Path(tmp)/'test.json'
            self.assertFalse(bench.run(out))
            previous=out.read_bytes()
            with self.assertRaises(ValueError):
                check_run(json.loads(previous))
            with self.assertRaises(FileExistsError):
                bench.run(out)
            self.assertEqual(previous,out.read_bytes())

if __name__=='__main__':
    unittest.main()
