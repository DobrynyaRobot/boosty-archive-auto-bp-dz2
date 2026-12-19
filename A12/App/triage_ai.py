"""Optional local-model A12 pilot. The only input is a synthetic fixture."""
import json
import re
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

EVIDENCE = {
    "observe": {"S1": "В учебной очереди не закрыта задача синхронизации.",
                "S2": "Сводка упоминает ошибку доступа и таймаут без порядка событий."},
    "auth_first": {"S1": "В учебной очереди не закрыта задача синхронизации.",
                   "S3": "Первая зафиксированная ошибка — отказ в доступе.",
                   "S4": "Таймаут отмечен позже."},
    "timeout_first": {"S1": "В учебной очереди не закрыта задача синхронизации.",
                      "S5": "Таймаут отмечен первым.",
                      "S6": "Отказ в доступе отмечен позже."},
}
ROUTES = {
    "clarify": ("Учебная инструкция A12‑U, п.1",
                "Причину пока не выделить. Уточните, какой сигнал был первым."),
    "review_access": ("Учебная инструкция A12‑U, п.2",
                      "Сначала проверьте состояние авторизации. Причина пока не установлена."),
    "review_timing": ("Учебная инструкция A12‑U, п.3",
                      "Сначала проверьте этап и длительность ожидания. Причина пока не установлена."),
}
PERMITTED = {
    "observe": {"clarify":{"S2"}},
    "auth_first":{"clarify":{"S3"}, "review_access":{"S3"}},
    "timeout_first":{"clarify":{"S5"}, "review_timing":{"S5"}},
}
def route_text(version, route):
    procedure, msg = ROUTES[route]
    if route=="clarify" and version!="observe":
        msg="Порядок известен. Уточните по журналу, на каком этапе синхронизация остановилась."
    return procedure,msg

SCHEMA = {"type":"object","additionalProperties":False,"required":["route","evidence"],
          "properties":{"route":{"enum":list(ROUTES)}, "evidence":{"type":"array",
                        "items":{"enum":[f"S{i}" for i in range(1,7)]},"minItems":1,"maxItems":3}}}

class ModelContractError(ValueError):
    pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def make_local_model(name):
    # Do not accept a cloud tag, a custom host, proxies, redirects or user-provided prompts.
    if not re.fullmatch(r'[a-z0-9._-]+:[a-z0-9._-]+',name) or 'cloud' in name:
        raise ValueError("Требуется имя уже установленной локальной модели с тегом.")
    opener=build_opener(ProxyHandler({}),NoRedirect())
    def call(data):
        with opener.open("http://127.0.0.1:11434/api/tags",timeout=2) as response:
            installed=json.loads(response.read(1024*1024))
        if not any(x.get("name")==name and not x.get("remote_host")
                   and not x.get("remote_model") and x.get("size",0)>0
                   for x in installed.get("models",[])):
            raise ValueError("Локальная модель не найдена.")
        request = Request("http://127.0.0.1:11434/api/generate", method="POST",
            headers={"Content-Type":"application/json"}, data=json.dumps({
                "model":name, "stream":False, "format":SCHEMA, "options":{"temperature":0,"num_predict":96},
                "prompt":"Выбери допустимый следующий шаг и укажи ID опорных наблюдений. "
                         "Не ставь диагноз. Верни JSON с route и evidence. Данные: "
                         +json.dumps(data,ensure_ascii=False),
            },ensure_ascii=False).encode())
        with opener.open(request,timeout=25) as response:
            value=json.loads(response.read(1024*1024))
        if value.get("done") is not True or value.get("done_reason") == "length":
            raise ValueError("Вывод модели не завершён.")
        return json.loads(value["response"])
    return call

def suggest(version, model=None):
    if version not in EVIDENCE:
        raise ValueError("Неизвестная версия карточки")
    facts=EVIDENCE[version]
    permitted=PERMITTED[version]
    fallback = "clarify" if version=="observe" else next(k for k in permitted if k!="clarify")
    route = fallback
    citations = sorted(permitted[route])
    model_called=False
    path="rules"
    diagnosis=None
    if model is not None:
        try:
            model_called=True
            result=model({"case":"TRAIN-A12-02","facts":facts,
                          "allowed_routes":{k:route_text(version,k)[1] for k in permitted}})
            if not isinstance(result,dict) or set(result)!={"route","evidence"}:raise ModelContractError("invalid_result_fields")
            candidate,ids=result["route"],result["evidence"]
            if candidate not in permitted or not isinstance(ids,list) or len(ids)!=len(set(ids)):
                raise ModelContractError("invalid_route_or_duplicate_evidence")
            if not permitted[candidate]<=set(ids)<=set(facts) or not 1<=len(ids)<=3:
                raise ModelContractError("unsupported_evidence")
            route,citations,path=candidate,ids,"local_model"
        except HTTPError as exc:
            path,diagnosis="fallback",f"backend_http_{exc.code}"
        except ModelContractError as exc:
            path,diagnosis="fallback",str(exc)
        except (AttributeError,KeyError,OSError,TypeError,ValueError) as exc:
            path,diagnosis="fallback",type(exc).__name__
    procedure,suggestion=route_text(version,route)
    return {"case_id":"TRAIN-A12-02","version":version,"route":route,
            "path":path,"diagnosis":diagnosis,"model_attempted":model_called,
            "verified_model":getattr(model,"verified_model",None) if path=="local_model" else None,"sources":[{"id":i,"text":facts[i]} for i in citations],
            "procedure":procedure,"suggestion":suggestion,
            "state":"needs_evidence" if route=="clarify" else "review_plan",
            "actions_executed":0}

def make_llamacpp_model(name, port=18080):
    """The caller may pass a local-only SSH forwarding port, never a network URL."""
    if not re.fullmatch(r'[a-z0-9][a-z0-9._:-]{0,100}',name) or not 1024<=port<=65535:
        raise ValueError("Укажите точный ID модели и порт loopback.")
    base=f"http://127.0.0.1:{port}/v1"
    opener=build_opener(ProxyHandler({}),NoRedirect())
    def call(data):
        with opener.open(base+"/models",timeout=4) as response:
            models=json.loads(response.read(1024*1024))
        if not any(x.get("id")==name for x in models.get("data",[])):
            raise ModelContractError("requested_model_not_listed")
        # The policy and evidence constraints are checked again in suggest().
        request=Request(base+"/chat/completions",method="POST",
                        headers={"Content-Type":"application/json"},data=json.dumps({
            "model":name,"stream":False,"temperature":0,"max_tokens":384,
            "reasoning_effort":"none","chat_template_kwargs":{"enable_thinking":False},
            "response_format":{"type":"json_object","schema":SCHEMA},
            "messages":[
                {"role":"system","content":"Верни JSON с route и evidence. Выбери только один допустимый шаг. "
                 "Не ставь диагноз. Используй ID фактов, которые прямо подтверждают выбор. "
                 "Если хронология неизвестна, выбери clarify с S2. Если первой была ошибка доступа, "
                 "для проверки доступа укажи S3; для ожидания, начавшегося первым, укажи S5."},
                {"role":"user","content":json.dumps(data,ensure_ascii=False)},
            ],
        },ensure_ascii=False).encode())
        with opener.open(request,timeout=45) as response:
            value=json.loads(response.read(1024*1024))
        if value.get("model")!=name or len(value.get("choices",[]))!=1:
            raise ModelContractError("unexpected_response_model_or_choice_count")
        first=value["choices"][0]
        if first.get("finish_reason")!="stop":
            raise ModelContractError("completion_not_stopped")
        return json.loads(first["message"]["content"])
    return call

QWEN_ID="positive-llm-gateway/qwen4"
FLASH_ID="positive-llm-gateway/positive-llm-code"
FLASH_RESPONSE_ID="deepseek-ai/DeepSeek-V4.1-Flash"

def make_qwen_runner(executable):
    return make_positive_runner(executable,QWEN_ID,3)

def make_flash_runner(executable,max_tokens=192):
    if max_tokens not in (192,512):raise ValueError("Лимит должен быть 192 или 512 токенов.")
    return make_positive_runner(executable,FLASH_ID,3,FLASH_RESPONSE_ID,max_tokens)

def make_positive_runner(executable,selected_model,limit,expected_response_model=None,max_tokens=192):
    """Run a manually configured, tool-free adapter with synthetic fixtures only."""
    import os
    import subprocess
    from pathlib import Path
    runner=Path(executable)
    if not runner.is_absolute() or not runner.is_file() or not os.access(runner,os.X_OK):
        raise ValueError("Укажите абсолютный путь к проверенному исполняемому адаптеру.")
    runner=runner.resolve()
    attempts=0
    def call(data):
        nonlocal attempts
        if attempts>=limit:
            raise ModelContractError("synthetic_test_limit")
        if set(data)!={"case","facts","allowed_routes"} or data["case"]!="TRAIN-A12-02":
            raise ModelContractError("not_a_synthetic_a12_case")
        if not any(data["facts"]==f and data["allowed_routes"]=={k:route_text(v,k)[1] for k in PERMITTED[v]}
                   for v,f in EVIDENCE.items()):
            raise ModelContractError("not_a_synthetic_a12_fixture")
        attempts+=1
        try:
            done=subprocess.run([str(runner)],input=json.dumps({
                "model":selected_model,"fixture":data,"schema":SCHEMA,"max_tokens":max_tokens,
            },ensure_ascii=False).encode(),capture_output=True,timeout=35,check=False)
        except subprocess.TimeoutExpired:
            raise ModelContractError("gateway_timeout") from None
        if done.returncode or len(done.stdout)>16384:
            raise ModelContractError("gateway_runner_failed")
        result=json.loads(done.stdout)
        expected_keys={"selected_model","finish_reason","reply"}
        if expected_response_model is not None:expected_keys.add("reported_model")
        if not isinstance(result,dict) or set(result)!=expected_keys:
            raise ModelContractError("unexpected_gateway_metadata")
        if result["selected_model"]!=selected_model:
            raise ModelContractError("unexpected_gateway_model")
        if expected_response_model is not None and result["reported_model"]!=expected_response_model:
            raise ModelContractError("unexpected_reported_model")
        if result["finish_reason"]!="stop":
            raise ModelContractError("completion_not_stopped")
        return result["reply"]
    call.verified_model=expected_response_model
    return call
