"""Read-only synthetic incident tool; the configured provider sees fixed fixture data only."""
import hashlib
import json
import os
import subprocess
import time
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from secrets import token_urlsafe
from threading import RLock

CASE = "TRAIN-204"
ATTEMPT = 1
MODEL = "deepseek-ai/DeepSeek-V4.1-Flash"
FILE = Path(__file__).resolve().with_name("incident_fixture.json")
MODEL_CAP = 384
MODEL_FIXTURE_SHA256 = "118ecba77f03ac08ac916be5d84a084ef767288aeeb71cdecc63900adfd856a0"
KNOWN = {"START", "AUTH_DENIED", "TIMEOUT"}
TOOLS = {"read_incident_journal": "Прочитать учебный журнал только этого запуска и попытки."}

TOOL_SCHEMA = {"type":"object","additionalProperties":False,"required":["tool","case","attempt"],
 "properties":{"tool":{"enum":["read_incident_journal"]},"case":{"enum":[CASE]},"attempt":{"enum":[ATTEMPT]}}}
FINDING_SCHEMA = {"type":"object","additionalProperties":False,
 "required":["earlier","later","next_check"],
 "properties":{"earlier":{"type":"string"},"later":{"type":"string"},
 "next_check":{"enum":["review_access","review_timing"]}}}

def encode(x):
    return json.dumps(x,ensure_ascii=False,separators=(",",":")).encode()

def read_incident_journal(expected_digest=None):
    raw = FILE.read_bytes()
    digest=hashlib.sha256(raw).hexdigest()
    if expected_digest is not None and digest!=expected_digest:
        raise ValueError("model_fixture_digest_mismatch")
    if len(raw)>8192:raise ValueError("fixture_too_large")
    all_events=json.loads(raw)
    if type(all_events) is not list or not 2<=len(all_events)<=12:raise ValueError("invalid_fixture")
    seen=set()
    events=[]
    for e in all_events:
        if type(e) is not dict or set(e)!={"id","run","attempt","utc","stage","code"}:
            raise ValueError("invalid_event")
        if not all(isinstance(e[k],str) and 1<=len(e[k])<=90 for k in ("id","run","utc","stage","code")):
            raise ValueError("invalid_event")
        if type(e["attempt"]) is not int or e["code"] not in KNOWN or e["id"] in seen:
            raise ValueError("invalid_event")
        seen.add(e["id"])
        if not e["utc"].endswith("Z"):raise ValueError("expected_utc")
        stamp=datetime.fromisoformat(e["utc"][:-1]+"+00:00")
        if e["run"]==CASE and e["attempt"]==ATTEMPT:
            events.append((stamp,e))
    events.sort(key=lambda v:v[0])
    incidents=[(stamp,e) for stamp,e in events if e["code"]!="START"]
    if len(incidents)!=2 or {e["code"] for _,e in incidents}!={"AUTH_DENIED","TIMEOUT"}:
        raise ValueError("no_comparable_pair")
    (a,first),(b,last)=incidents
    seconds=int((b-a).total_seconds())
    if seconds<=0:raise ValueError("ambiguous_order")
    choice="review_access" if first["code"]=="AUTH_DENIED" else "review_timing"
    return {
        "tool":"read_incident_journal",
        "fixture_sha256":digest,
        "case":CASE,"attempt":ATTEMPT,"input_count":len(all_events),
        "events":[e for _,e in events],
        "expected":{"earlier":first["id"],"later":last["id"],"next_check":choice},
        "elapsed_seconds":seconds
    }

def envelope(phase, result=None):
    if phase=="select_tool":
        payload={"case":CASE,"attempt":ATTEMPT,"symptom":"Синхронизация не завершилась. Данных для вывода пока нет.",
                 "available_tools":TOOLS}
        schema=TOOL_SCHEMA
    elif phase=="interpret_journal":
        if result is None or result.get("tool")!="read_incident_journal":raise ValueError("missing_tool_result")
        errors=[e for e in result["events"] if e["code"]!="START"]
        ids=sorted(e["id"] for e in errors)
        payload={"case":CASE,"attempt":ATTEMPT,"observed_events":errors,
                 "instruction":"Сравни только utc двух записей об ошибках. Поля earlier и later — точные значения id строк, а не время и не код ошибки. В next_check верни ключ подходящей проверки.",
                 "allowed_next_checks":{"review_access":"Проверить доступ, если первым был отказ в доступе.",
                                       "review_timing":"Проверить этап ожидания, если первым был таймаут."}}
        schema={**FINDING_SCHEMA,"properties":{
            **FINDING_SCHEMA["properties"],
            "earlier":{"type":"string","enum":ids},"later":{"type":"string","enum":ids}}}
    else:raise ValueError("unknown_phase")
    return {"model":MODEL,"phase":phase,"fixture":payload,"schema":schema,"max_tokens":MODEL_CAP}

def make_runner(executable):
    f=Path(executable)
    if not f.is_absolute() or not f.is_file() or not os.access(f,os.X_OK):
        raise ValueError("trusted_runner_required")
    f=f.resolve()
    count=0
    def call(body):
        nonlocal count
        if count>=2:raise ValueError("lab_call_limit")
        count+=1
        result=subprocess.run([str(f)],input=encode(body),capture_output=True,timeout=45,check=False)
        if result.returncode or len(result.stdout)>16384:raise ValueError("runner_failed")
        out=json.loads(result.stdout)
        if type(out) is not dict or set(out)!={"reported_model","finish_reason","reply"}:
            raise ValueError("wrong_envelope")
        if out["reported_model"]!=MODEL or out["finish_reason"]!="stop":
            raise ValueError("response_not_accepted")
        return out["reply"]
    return call

def proposed(runner, body, expected):
    if runner is None:return expected,"rules"
    try:
        candidate=runner(body)
        if (type(candidate) is not dict or candidate!=expected
            or any(type(candidate[k]) is not type(v) for k,v in expected.items())):
            raise ValueError("incorrect_tool_or_evidence")
        return candidate,"model"
    except (ValueError,TypeError,KeyError,AttributeError,OSError,subprocess.TimeoutExpired):
        return expected,"fallback"

class JournalSession:
    def __init__(self,runner=None):
        self.runner=runner
        self.state=OrderedDict()
        self.lock=RLock()
    def manifest(self):
        return {"case":CASE,"attempt":ATTEMPT,"mode":"model" if self.runner else "rules"}
    def read(self,case):
        if case!=CASE:raise ValueError("unknown_case")
        with self.lock:
            choice={"tool":"read_incident_journal","case":CASE,"attempt":ATTEMPT}
            _,selected=proposed(self.runner,envelope("select_tool"),choice)
            result=read_incident_journal(MODEL_FIXTURE_SHA256 if self.runner is not None else None)
            token=token_urlsafe(18)
            self.state[token]=(time.monotonic()+600,"read",result)
            while len(self.state)>32:self.state.popitem(last=False)
            public={k:v for k,v in result.items() if k!="expected"}
            return {**public,"token":token,"tool_selection":selected,"archive_actions":0}
    def finish(self,token):
        if not isinstance(token,str) or not 1<=len(token)<=64:raise ValueError("invalid_token")
        with self.lock:
            s=self.state.get(token)
            if s is None or s[1]!="read" or s[0]<time.monotonic():raise ValueError("stale_read")
            end,_,result=s
            finding,source=proposed(self.runner,envelope("interpret_journal",result),result["expected"])
            self.state[token]=(end,"analysed",result)
            by_id={e["id"]:e for e in result["events"]}
            return {"token":token,"case":CASE,"source":source,"model":MODEL if source=="model" else None,
                    "earlier":by_id[finding["earlier"]],"later":by_id[finding["later"]],
                    "elapsed_seconds":result["elapsed_seconds"],"next_check":finding["next_check"],"archive_actions":0}
    def acknowledge(self,token,decision):
        if not isinstance(token,str) or not 1<=len(token)<=64 or decision not in ("confirm","review"):
            raise ValueError("invalid_decision")
        with self.lock:
            s=self.state.get(token)
            if s is None or s[1]!="analysed" or s[0]<time.monotonic():raise ValueError("stale_decision")
            del self.state[token]
            return {"case":CASE,"decision":decision,"archive_actions":0}
