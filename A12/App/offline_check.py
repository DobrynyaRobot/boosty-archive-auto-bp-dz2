"""Local retrieval checks only. No model, user study or network."""
import datetime as dt
import hashlib
import json
from engine import ROOT, ask

tests=[
 ('Где обсуждают общение в команде?', '', ['A0512']),
 ('Хочу найти тему про наём', '', ['B1216']),
 ('Где разбирают обучение новичков?', '', ['A0947']),
 ('О стаже у первого автора','A',['A1207']),
 ('О стаже у второго автора','B',['B0405']),
 ('Покажи оба обсуждения опыта','',['A1207','B0405']),
 ('Какие главы про самопрезентацию?', 'B',['B0525','B1050']),
 ('Где найти разбор гейткиперов?', 'A',['A2112']),
 ('Что сказано про фреймворки?', 'B',[]),
 ('Какова точная цитата про опыт?', '',[]),
 ('Покажи прогноз погоды на завтра', '',[]),
 ('Рекомендации по найму', '',[])]
def report():
    results=[]
    for n,(q,scope,want) in enumerate(tests,1):
        r=ask(q,scope,mode='offline')
        ids=[s['id'] for s in r['sources']]
        results.append(dict(test=n,query=q,author=scope or 'AB',expected=want,actual=ids,
            outcome=r['status'],passed=sorted(want)==sorted(ids) and
            r['status']==('found' if want else 'abstain') and not r['model_called']))
    return dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
        mode='offline',version={f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest()
        for f in ['corpus.json','engine.py','offline_check.py']},tests=results)
if __name__=='__main__':
    result=report()
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(int(not all(t['passed'] for t in result['tests'])))
