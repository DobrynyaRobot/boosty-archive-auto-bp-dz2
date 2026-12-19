// JS интерфейса + настоящий локальный HTTP; DOM заменён минимальным стендом.
// Node.js нужен только для этой дополнительной проверки, не для запуска приложения.
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {fileURLToPath} from 'node:url'
import vm from 'node:vm'
const py=process.env.PYTHON || 'python3'
const p=spawn(py,['-X','utf8','-B',fileURLToPath(new URL('server.py',import.meta.url)),'--demo-fault'])
try{
 const [ready]=await once(p.stdout,'data')
 const base=String(ready).trim()
 assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/)
 const html=await (await fetch(base)).text()
 class N {
  constructor(tag='div'){this.tag=tag;this.children=[];this.ev={};this.value='';this.text='';this.style={}}
  append(n){this.children.push(n)}
  replaceChildren(){this.children=[];this.text=''}
  set textContent(t){this.text=t;this.children=[]}
  get textContent(){return this.text+this.children.map(x=>x.textContent).join(' ')}
  deep(){return [this,...this.children.flatMap(x=>x.deep())]}
  querySelectorAll(q){return this.deep().slice(1).filter(x=>q[0]==='#'?x.id===q.slice(1):x.tag===q)}
  querySelector(q){return this.querySelectorAll(q)[0]||null}
  focus(){focus=this}
  setAttribute(){}
  addEventListener(k,f){this.ev[k]=f}
  requestSubmit(){last=this.onsubmit({preventDefault(){}});return last}
 }
 let focus,last, form=new N('form')
 const ids=Object.fromEntries(['q','scope','mode','note','picks','result'].map(k=>[k,new N(k==='q'?'input':k==='mode'||k==='scope'?'select':'div')]))
 ids.mode.value='offline'
 const doc={getElementById:k=>ids[k],querySelector:q=>q==='form'?form:null,
   querySelectorAll:()=>[...Object.values(ids).flatMap(x=>x.deep()).filter(x=>['input','button','select'].includes(x.tag))],
   createElement:tag=>new N(tag)}
 const localFetch=(path,opt={})=>fetch(base+path,{...opt,headers:{...opt.headers,Origin:base}})
 vm.runInNewContext(html.match(/<script>([\s\S]*?)<\/script>/)[1],{document:doc,fetch:localFetch})
 const btn=(root,title)=>root.querySelectorAll('button').find(n=>n.textContent===title)
 function capture(id){return {id,text:ids.result.textContent.trim(),buttons:ids.result.querySelectorAll('button').map(b=>b.textContent)}}
 const out=[]
 btn(ids.picks,'Общий вопрос').onclick();await last
 assert.match(ids.result.textContent,/Какие навыки тебя интересуют/)
 assert.equal(focus.textContent,'Общение в команде')
 out.push(capture('clarify'))
 await btn(ids.result,'Общение в команде').onclick()
 assert.match(ids.result.textContent,/05:12/)
 assert.match(ids.result.textContent,/Ты выбрал: Общение в команде/)
 assert.ok(ids.result.querySelectorAll('a').some(n=>n.href.startsWith('https://boosty.to/')))
 out.push(capture('found'))
 await btn(ids.result,'Подтверждаю').onclick()
 assert.match(ids.result.textContent,/Подтверждение сохранено/)
 out.push(capture('confirmed'))
 btn(ids.picks,'Запрос цитаты').onclick();await last
 assert.match(ids.result.textContent,/В открытых главах нет подтверждения/)
 out.push(capture('refusal'))
 let end=Date.now()+3000
 while(!ids.mode.querySelectorAll('option').some(o=>o.value==='simulation')&&Date.now()<end)
   await new Promise(r=>setTimeout(r,15))
 assert.ok(ids.mode.querySelectorAll('option').some(o=>o.value==='simulation'))
 ids.mode.value='simulation';ids.mode.onchange()
 btn(ids.picks,'Сравнить авторов').onclick();await last
 assert.match(ids.result.textContent,/Имитация таймаута/)
 assert.match(ids.result.textContent,/12:07/)
 assert.match(ids.result.textContent,/04:05/)
 out.push(capture('fallback'))
 ids.mode.value='offline'
 btn(ids.picks,'Общий вопрос').onclick();await last
 ids.q.value='Точная цитата про стаж';ids.q.ev.input()
 assert.match(ids.result.textContent,/Запрос изменён/)
 assert.equal(ids.result.querySelectorAll('button').length,0)
 const events=await (await localFetch('/events')).json()
 assert.equal(events.length,5)
 assert.equal(events[1].previous_same,'')
 ids.scope.value='B';ids.scope.ev.change()
 btn(ids.picks,'Сравнить авторов').onclick();await last
 assert.match(ids.result.textContent,/04:05/)
 assert.doesNotMatch(ids.result.textContent,/12:07/)
 assert.equal(ids.scope.value,'B')
 ids.q.value='Другой вопрос';ids.q.ev.input()
 assert.equal(ids.result.querySelectorAll('button').length,0)
 assert.match(ids.result.textContent,/Запрос изменён/)
 assert.equal(events[1].parent_attempt,events[0].attempt_id)
 assert.equal(events[1].feedback,'ok')
 assert.ok(events.every(e=>!e.model_called))
 const init=(await (await localFetch('/triage')).text()).match(/<script>([\s\S]*?)<\/script>/)[1]
 const triageCase=new N('section'),triageOut=new N('section')
 vm.runInNewContext(init,{document:{
   createElement:tag=>new N(tag),querySelector:q=>q==='#case'?triageCase:triageOut
 },fetch:localFetch})
 const deadline=Date.now()+3000
 while(!btn(triageCase,'Код неизвестен')&&Date.now()<deadline)await new Promise(r=>setTimeout(r,15))
 await btn(triageCase,'Код неизвестен').onclick()
 assert.match(triageOut.textContent,/Причину назвать нельзя/)
 assert.equal(triageOut.querySelectorAll('button').length,0)
 const missing=triageOut.textContent.trim()
 await btn(triageCase,'Ошибка доступа').onclick()
 const proposed=triageOut.textContent.trim()
 await btn(triageOut,'Подтвердить план').onclick()
 const accepted=triageOut.textContent.trim()
 assert.match(accepted,/Действия в архиве не запускались/)
 const triage={case:triageCase.textContent.trim(),missing,proposed,accepted}
 if(process.argv[2]==='--evidence')console.log(JSON.stringify({steps:out,events,triage},null,2))
 else console.log('UI + HTTP: уточнение, источник, подтверждение, отказ, резерв, отмена и учебный разбор A12 — OK')
} finally {
 p.kill()
 await once(p,'exit')
}
