from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from engine import ROOT,ask,public_query,generate
from bench import cases
from dialog import choices
from triage import SNAPSHOT, assess, decide
from incident_journal import JournalSession, make_runner as make_journal_runner
from triage_ai import make_flash_runner, make_llamacpp_model, make_local_model, make_qwen_runner, suggest
from collections import OrderedDict
import sys
import webbrowser,json,datetime,threading,time,secrets,hashlib
VERSION="ABP-19.2"
SIMULATE="--demo-fault" in sys.argv[1:]
A12_MODEL = None
if "--a12-local-model" in sys.argv[1:]:
    index=sys.argv.index("--a12-local-model")
    if len(sys.argv)<=index+1:raise SystemExit("Укажите тег установленной локальной модели.")
    A12_MODEL=make_local_model(sys.argv[index+1])
if "--a12-llamacpp-model" in sys.argv[1:]:
    index=sys.argv.index("--a12-llamacpp-model")
    if A12_MODEL is not None or len(sys.argv)<=index+1:raise SystemExit("Выберите один режим модели.")
    A12_MODEL=make_llamacpp_model(sys.argv[index+1])
if "--a12-qwen-runner" in sys.argv[1:]:
    index=sys.argv.index("--a12-qwen-runner")
    if A12_MODEL is not None or len(sys.argv)<=index+1:raise SystemExit("Выберите один режим модели.")
    A12_MODEL=make_qwen_runner(sys.argv[index+1])
if "--a12-flash-runner" in sys.argv[1:]:
    index=sys.argv.index("--a12-flash-runner")
    if A12_MODEL is not None or len(sys.argv)<=index+1:raise SystemExit("Выберите один режим модели.")
    cap=192
    if "--a12-flash-max-tokens" in sys.argv[1:]:
        capindex=sys.argv.index("--a12-flash-max-tokens")
        if len(sys.argv)<=capindex+1 or sys.argv[capindex+1] not in ("192","512"):
            raise SystemExit("Укажите лимит 192 или 512 токенов.")
        cap=int(sys.argv[capindex+1])
    A12_MODEL=make_flash_runner(sys.argv[index+1],cap)
triage_tokens=OrderedDict()
journal_runner=None
if "--a12-journal-runner" in sys.argv[1:]:
    index=sys.argv.index("--a12-journal-runner")
    if A12_MODEL is not None or len(sys.argv)<=index+1:raise SystemExit("Выберите один режим модели.")
    journal_runner=make_journal_runner(sys.argv[index+1])
journal=JournalSession(journal_runner)
pending=OrderedDict()

def simulate_timeout(*_):
    raise TimeoutError("Учебная имитация")
RUN=secrets.token_hex(5)
SALT=secrets.token_bytes(32)
def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='milliseconds')
def task_key(q,scope):
    # Only a per-session opaque reference survives. No query text in /events.
    return hashlib.blake2s(json.dumps([q.strip().casefold(),scope]).encode(),key=SALT,digest_size=8).hexdigest()

address='127.0.0.1'
lock=threading.Lock()
events=[]
class UI(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def reply(self,data,mime='application/json',code=200):
        if not isinstance(data,bytes): data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(code)
        for k,v in [('Content-Type',mime+'; charset=utf-8'),('Cache-Control','no-store'),('X-Frame-Options','DENY'),('Content-Length',str(len(data))),('Content-Security-Policy',"default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'")]:
            self.send_header(k,v)
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if self.path in ('/','/dashboard','/triage','/triage-ai','/incident-journal'):
            return self.reply((ROOT/{'/':'index.html','/dashboard':'dashboard.html','/triage':'triage.html','/triage-ai':'triage_ai.html','/incident-journal':'incident_journal.html'}[self.path]).read_bytes(),'text/html')
        if self.path=='/incident-journal/manifest':return self.reply(journal.manifest())
        if self.path=='/triage-case':return self.reply(SNAPSHOT)
        if self.path=='/triage-ai-status':return self.reply({'enabled':A12_MODEL is not None})
        if self.path=='/events':return self.reply(events[-100:])
        if self.path=='/demo-config':return self.reply({'simulate':SIMULATE})
        self.send_error(404)
    def do_POST(self):
        host=address+':'+str(self.server.server_port)
        if self.headers.get('Host')!=host or self.headers.get('Origin')!='http://'+host or self.headers.get('Content-Type')!='application/json':
            return self.send_error(403)
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=3000:raise ValueError
            d=json.loads(self.rfile.read(n))
            if self.path=='/incident-journal/read':
                if set(d)!={'case'}:return self.send_error(400)
                try:return self.reply(journal.read(d['case']))
                except (OSError,ValueError):return self.reply({"error":"journal_unavailable"},code=422)
            if self.path=='/incident-journal/finish':
                if set(d)!={'token'}:return self.send_error(400)
                return self.reply(journal.finish(d['token']))
            if self.path=='/incident-journal/ack':
                if set(d)!={'token','decision'}:return self.send_error(400)
                return self.reply(journal.acknowledge(d['token'],d['decision']))
            if self.path=='/triage-ai-check':
                if type(d.get('model')) is not bool:return self.send_error(400)
                if d['model'] and A12_MODEL is None:return self.reply({'error':'local_model_disabled'},code=409)
                if not lock.acquire(False):return self.reply({},code=409)
                try:
                    former=d.get('supersedes')
                    if isinstance(former,str):triage_tokens.pop(former,None)
                    result=suggest(d['version'],A12_MODEL if d['model'] else None)
                    if result['state']=='review_plan':
                        token=secrets.token_urlsafe(18)
                        triage_tokens[token]=(result['case_id'],result['version'],time.monotonic()+600)
                        while len(triage_tokens)>100:triage_tokens.popitem(last=False)
                        result['decision_token']=token
                finally:
                    lock.release()
                return self.reply(result)
            if self.path=='/triage-ai-decision':
                result=triage_tokens.pop(d['token'],None)
                if result is None or result[1]!=d['version'] or result[2]<time.monotonic() or d['decision'] not in ('approve','decline'):
                    return self.send_error(400)
                return self.reply({'case_id':result[0],'version':result[1],'state':d['decision'],'actions_executed':0})
            if self.path=='/triage-check':
                return self.reply(assess(d['observation']))
            if self.path=='/triage-decision':
                return self.reply(decide(d['observation'],d['decision']))
            if self.path=='/feedback' and d['value'] in ['ok','review']:
                ev=next((e for e in events if e['id']==d['id']),None)
                if ev is None:return self.reply({},code=410)
                if ev['status']=='clarify':return self.send_error(400)
                ev.update(feedback=d['value'],feedback_utc=utc())
                return self.reply({'saved':True})
            token=choice=None
            if self.path=='/clarify':
                token,choice=d['token'],d['choice']
                if not isinstance(token,str) or not isinstance(choice,str) or len(token)>50 or len(choice)>50:raise ValueError
            elif self.path=='/ask':
                q=d['q'].strip()
                scope=d['scope']
                mode=requested=d['mode']
                if not 0<len(q)<=240 or scope not in ('','A','B') or mode not in ('live','offline','replay','simulation'):raise ValueError
                if mode=='simulation' and not SIMULATE:raise ValueError
            else:raise ValueError
        except (AttributeError,KeyError,TypeError,ValueError):return self.send_error(400)
        if not lock.acquire(False):return self.reply({},code=409)
        try:
            before=time.perf_counter()
            started=utc()
            parent_attempt=''
            task=None
            if token is not None:
                state=pending.get(token)
                if not state or state['until']<before:
                    pending.pop(token,None)
                    return self.reply({'error':'expired'},code=410)
                if choice not in state['options']:return self.send_error(400)
                del pending[token]
                option=state['options'][choice]
                q,scope,mode=option['query'],state['scope'],state['mode']
                requested=mode
                parent_attempt,task=state['parent'],state['task']
            options=choices(q,scope) if token is None and mode in ('offline','live') else []
            r=None
            if options:
                r=dict(status='clarify',answer='Какие навыки тебя интересуют?',sources=[],ms=round((time.perf_counter()-before)*1000,3),error='')
            elif mode=='simulation':
                r=ask(q,scope,mode='live',model=simulate_timeout)
                if r['status']=='fallback':r['answer']='В тесте генерация не ответила. Показываю главы из поиска.'
            elif mode=='replay':
                try:
                    saved=json.loads((ROOT.parent/'Proof'/'control.json').read_text())
                    r=next((x for x in saved if not x['fault'] and x['q']==q and not scope),None)
                except (OSError, KeyError, TypeError, ValueError):
                    r=None
                if not r:mode='offline'
            preset=q in [c[0] for c in cases]
            def safe_model(question,keys):
                return generate(question if preset else public_query(question,scope),keys)
            if r is None:r=ask(q,scope,mode,model=safe_model)
            route=('clarify' if options else 'simulation' if mode=='simulation' and r['status']=='fallback' else
                   'replay' if mode=='replay' else 'model' if r.get('model_called') else
                   'rules' if r['status']=='abstain' else 'search')
            task=task or task_key(q,scope)
            previous=next((e for e in reversed(events) if e['task_id']==task and e['mode']==mode
                           and e['route']==route and e['parent_attempt']==parent_attempt),None)
            number=(events[-1]['id']+1 if events else 1)
            finished=utc()
            event=dict(id=number,task_id=task,attempt_id=f'{RUN}-{number}',run_id=RUN,
                previous_same=previous['attempt_id'] if previous else '',parent_attempt=parent_attempt,version=VERSION,
                started_utc=started,finished_utc=finished,time=finished[11:19],
                route=route,requested=requested,scope=scope,chapters=[s['id'] for s in r['sources']],
                model_called=route=='model',session_ms=round((time.perf_counter()-before)*1000,3),
                mode=mode,status=r['status'],ms=r['ms'],error=r['error'],feedback='',feedback_utc='')
            if options:
                handoff=secrets.token_urlsafe(18)
                pending[handoff]=dict(scope=scope,mode=mode,parent=event['attempt_id'],task=task,
                                      until=before+600,options={o['id']:o for o in options})
                while len(pending)>100:pending.popitem(last=False)
                r.update(clarify_id=handoff,choices=[{k:o[k] for k in ('id','label')} for o in options])
            events.append(event)
            del events[:-100]
            self.reply(dict(r,**event))
        finally:lock.release()
if __name__=='__main__':
    server=ThreadingHTTPServer((address,0),UI)
    url='http://%s:%d'%server.server_address
    print(url,flush=True)
    if '--open' in sys.argv[1:]:webbrowser.open(url)
    server.serve_forever()
