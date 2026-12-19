// Exact browser JS + actual loopback server, with a small DOM test double.
// Offline test only; checked Chrome recording is separate.
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {fileURLToPath} from 'node:url'
import vm from 'node:vm'
const proc=spawn(process.env.PYTHON||'python3',['-X','utf8','-B',fileURLToPath(new URL('server.py',import.meta.url))])
try{
 const [ready]=await once(proc.stdout,'data')
 const base=String(ready).trim()
 assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/)
 const html=await (await fetch(base+'/triage-ai')).text()
 class El{
  constructor(tag){this.tag=tag;this._t='';this.children=[];this.attributes={}}
  set textContent(t){this._t=t;this.children=[]}
  get textContent(){return this._t+this.children.map(x=>x.textContent).join(' ')}
  append(e){this.children.push(e)}
  replaceChildren(){this.children=[];this._t=''}
  setAttribute(n,v){this.attributes[n]=v}
  removeAttribute(n){delete this.attributes[n]}
  focus(){this.focused=true}
  querySelectorAll(tag){return this.children.flatMap(e=>[...(e.tag===tag?[e]:[]),...e.querySelectorAll(tag)])}
 }
 const ids=Object.fromEntries(['work','begin','step1','step2','step3','start','decision-state','signal','engine'].map(k=>[k,new El(k==='begin'?'button':'div')]))
 ids.begin.disabled=true
 const sent=[]
 const fetchLocal=async(path,options={})=>{
  if(options.body)sent.push([path,JSON.parse(options.body)])
  return fetch(base+path,{...options,headers:{...options.headers,Origin:base}})
 }
 async function waitFor(fn){
  for(let i=0;i<100;i++){if(fn())return;await new Promise(r=>setTimeout(r,15))}
  assert.fail('wait for UI state')
 }
 function button(text){return ids.work.querySelectorAll('button').find(x=>x.textContent===text)}
 const js=html.match(/<script>([\s\S]*?)<\/script>/)[1]
 vm.runInNewContext(js,{document:{getElementById:k=>ids[k],createElement:t=>new El(t)},fetch:fetchLocal})
 await waitFor(()=>!ids.begin.disabled)
 assert.match(ids.engine.textContent,/без модели/)
 await ids.begin.onclick()
 assert.equal(ids.step2.attributes['aria-current'],'step')
 assert.match(ids.work.textContent,/Нужен ещё один факт/)
 assert.match(ids.work.textContent,/Ответ по правилам/)
 assert.equal(button('Принять план'),undefined)
 await button('Сначала ошибка доступа').onclick()
 assert.equal(ids.step3.attributes['aria-current'],'step')
 assert.match(ids.work.textContent,/Что проверить сначала/)
 assert.match(ids.work.textContent,/Основание · S3/)
 await button('Отклонить план').onclick()
 assert.match(ids.work.textContent,/План отклонён. Действия не выполнялись./)
 assert.equal(ids['decision-state'].textContent,'План отклонён')
 button('Начать заново').onclick()
 assert.equal(ids.step1.attributes['aria-current'],'step')
 await ids.begin.onclick()
 const count=sent.length
 button('Порядок неизвестен').onclick()
 assert.equal(sent.length,count)
 assert.match(ids.work.textContent,/Разбор отложен/)
 assert.equal(ids['decision-state'].textContent,'Отложено')
 assert.deepEqual(sent.filter(x=>x[0]==='/triage-ai-check').map(x=>x[1].model),[false,false,false])
 console.log('Экран оператора: карточка, уточнение, план, отказ и пауза — OK без модели')
}finally{
 proc.kill()
 await once(proc,'exit')
}
