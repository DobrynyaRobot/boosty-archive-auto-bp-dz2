"""Offline verification against the fixed test plan, not the log's own verdict."""
import datetime
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys
from bench import spec, passed
from engine import public_query, rows, ROOT, ask, posts, retrieve

proof=ROOT.parent/'Proof'
CONTROL='94b08e872c5881beec2f19358ec34d04aa1b6f38823348c3a8b53ff4023748b7'

def require(condition,message):
    if not condition:
        raise ValueError(message)

def check_run(pack,legacy=False,*,incident=False,require_generator=False):
    require(isinstance(pack,list) and len(pack)==10,'требуются 10 полных случаев')
    for i,record in enumerate(pack):
        x=dict(record)
        target=spec(i)
        for name in ('n','q','expected','fault','allowed'):
            if legacy and name=='allowed' and name not in x: continue
            require(x[name]==target[name],f'№{i+1}, неверное поле {name}')
        if legacy and 'model_called' not in x:
            x['model_called']=target['status']!='abstain'
        failed_first=incident and i==0
        if failed_first:
            target.update(status='fallback',error='ValueError')
        if require_generator or incident:
            require('generator' in x,f'№{i+1}, нет типа генератора')
        if 'generator' in x:
            require(x['generator']==('stub' if x['fault'] else 'codex' if x['model_called'] else 'rules'),f'№{i+1}, генератор')
        require(x['ok'] is (not failed_first) and passed(x,target),f'№{i+1}, неверный исход, этап или ID')
        require(all(rows[r['id']]==r for r in x['sources']),f'№{i+1}, расхождение с каталогом')
        require(type(x['ms']) in (int,float) and math.isfinite(x['ms']) and x['ms']>=0,f'№{i+1}, время')
        require(datetime.datetime.fromisoformat(x['at']).tzinfo is not None,f'№{i+1}, часовой пояс')
        require(isinstance(x['answer'],str) and x['answer'].strip(),f'№{i+1}, пустой ответ')
    return statistics.median(x['ms'] for x in pack if x['status']=='generated')

def check_incident():
    file=proof/'incidents/run-20261217-150401-924091.json'
    pack=json.loads(file.read_text())
    check_run(pack,incident=True)
    require(pack[0]['at']=='2026-12-17T15:04:01+03:00','метка времени инцидента')
    return pack

def regression():
    for key,r in rows.items():
        require(retrieve(r['title'])[:1]==[key],key)
    for q in ['Какое удобрение для картофеля?','Какой главный город Франции?',
              'Точная цитата про стаж','Космос','Как устроены планеты?','Что рассказать о картофеле?', 'Что купить себе на Новый год?', 'Какие аргументы за картофель?']:
        result=ask(q,mode='live',model=lambda *_:None)
        require(result['status']=='abstain' and not result['model_called'],q)
    for q in ['стаж','Обсуждение стажа','Опыт','Накрутка опыта']:
        for scope,keys in [('',{'A1207','B0405'}),('A',{'A1207'}),('B',{'B0405'})]:
            require(set(retrieve(q,scope))==keys,q)
    for q in ('найм','наём','найма'):
        require(retrieve(q)==['B1216'],q)
    require('пример123' not in public_query('пример123 стаж','A'),'свободный текст')
    for model in [lambda q,k:{'ids':['unknown'],'answer':'OK'},
                  lambda q,k:{'ids':k,'answer':'http://bad'},
                  lambda q,k:{'ids':k,'answer':'Гарантия роста зарплаты на 50%'},
                  lambda q,k:None]:
        require(ask('стаж',mode='live',model=model)['status']=='fallback','резерв')

def main():
    control=(proof/'control.json').read_bytes()
    require(hashlib.sha256(control).hexdigest()==CONTROL,'изменён контрольный снимок')
    require(control==(proof/'run-144814.json').read_bytes(),'не совпали копии')
    regression()
    check_incident()
    print('Инцидент 15:04:01 подтверждён отдельно: 1/8, ValueError, fallback')
    print('Контрольный SHA-256',CONTROL)
    paths=[Path(x) for x in sys.argv[1:] if x!='--public'] or sorted(proof.glob('run-*.json'))
    failed=False
    for path in paths:
        try:
            data=json.loads(path.read_text())
            median=check_run(data,path.resolve()==(proof/'run-144534.json').resolve(), require_generator=path.name.startswith('run-20'))
            print(path.name,'OK',median,'мс, ссылок',sum(len(x['sources']) for x in data[:6]))
        except (ValueError,TypeError,KeyError,IndexError,OSError) as exc:
            print(path.name,'FAIL',str(exc))
            failed=True
    if '--public' in sys.argv:
        import subprocess,html
        for post in posts:
            page=html.unescape(subprocess.check_output(['curl','-fsSL','--max-time','20',post['url']]).decode())
            require(all(ts in page for ts,*_ in post['chapters']),'нет отметки')
            if 'video' in post: require(post['video'] in page,'нет видео')
            print(post['url'],len(post['chapters']),'отметок в HTML')
    return int(failed)

if __name__=='__main__':
    sys.exit(main())
