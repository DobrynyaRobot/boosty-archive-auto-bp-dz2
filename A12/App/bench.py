"""Run a separate dated trial. Only built-in public examples can reach Codex."""
import datetime
import json
import sys
from engine import ask, ROOT

cases = [
    ('Сравни, где оба автора обсуждают накрутку опыта', ['A1207', 'B0405']),
    ('Что рассказать о себе?', ['B0525']),
    ('Где обсуждают софт скиллы?', ['A0512']),
    ('Воронки найма', ['B1216']),
    ('Мотивация для продукта', ['B2034']),
    ('Где спорят про фреймворки?', ['A0343']),
    ('Точная цитата про стаж', []),
    ('Как посадить картофель?', []),
]

def broken(*args):
    raise TimeoutError()

def invalid(*args):
    return dict(ids=['X'], answer='x')

def spec(i):
    q, expected = (cases + cases[:2])[i]
    allowed = set(expected)
    if 'B0525' in expected:
        allowed.add('B1050')
    fault = {8: broken, 9: invalid}.get(i)
    status = 'fallback' if fault else 'generated' if expected else 'abstain'
    error = {8:'TimeoutError', 9:'ValueError'}.get(i, '')
    return dict(n=i+1, q=q, expected=expected, allowed=sorted(allowed),
                fault=fault.__name__ if fault else '', status=status, error=error)

def passed(result, target):
    ids = [s['id'] for s in result['sources']]
    return (len(set(ids)) == len(ids)
            and set(target['expected']) <= set(ids) <= set(target['allowed'])
            and result['status'] == target['status']
            and result['error'] == target['error']
            and result['model_called'] is (target['status'] != 'abstain'))

def run(path):
    log = []
    with path.open('x',encoding='utf8') as output:
        for i in range(10):
            target = spec(i)
            fault = {8:broken,9:invalid}.get(i)
            t = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
            result = ask(target['q'], mode='live', **({'model':fault} if fault else {}))
            ok = passed(result,target)
            record = {**target,**result,'at':t,'ok':ok,
                      'generator':'stub' if fault else 'codex' if result['model_called'] else 'rules'}
            log.append(record)
            print(i+1,result['status'],result['ms'],ok,flush=True)
            output.seek(0)
            json.dump(log,output,ensure_ascii=False,indent=2)
            output.truncate()
            output.flush()
    return all(x['ok'] for x in log)

if __name__=='__main__':
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    path=ROOT.parent/'Proof'/f'run-{stamp}.json'
    print(path.name)
    sys.exit(0 if run(path) else 1)
