// Execute the exact page script against the real loopback application offline.
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {fileURLToPath} from 'node:url'
import vm from 'node:vm'
const p=spawn(process.env.PYTHON||'python3',['-X','utf8','-B',fileURLToPath(new URL('server.py',import.meta.url))])
try{
 const [ready]=await once(p.stdout,'data')
 const base=String(ready).trim();assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/)
 const html=await (await fetch(base+'/incident-journal')).text()
 class El{
  constructor(tag){this.tag=tag;this.children=[];this.words='';this.className='';this.att={}}
  set textContent(s){this.words=s;this.children=[]}
  get textContent(){return this.words+this.children.map(x=>x.textContent).join(' ')}
  append(e){this.children.push(e)}
  replaceChildren(){this.children=[];this.words=''}
  focus(){}
  setAttribute(k,v){this.att[k]=v}
  querySelectorAll(tag){return this.children.flatMap(x=>[...(x.tag===tag?[x]:[]),...x.querySelectorAll(tag)])}
 }
 const ids=Object.fromEntries(['work','start','opening','mode','status'].map(k=>[k,new El('div')]))
 ids.start.disabled=true
 const doc={getElementById:k=>ids[k],createElement:t=>new El(t)}
 const sent=[]
 const local=(path,options={})=>{if(options.body)sent.push([path,JSON.parse(options.body)]);return fetch(base+path,{...options,headers:{...options.headers,Origin:base}})}
 vm.runInNewContext(html.match(/<script>([\s\S]*?)<\/script>/)[1],{document:doc,fetch:local})
 for(let i=0;ids.start.disabled&&i<100;i++)await new Promise(r=>setTimeout(r,10))
 assert.equal(ids.start.disabled,false)
 assert.match(ids.mode.textContent,/без модели/)
 await ids.start.onclick()
 assert.equal(ids.opening.hidden,true)
 assert.match(ids.work.textContent,/Прочитано 5 записей. К этой попытке относятся 3/)
 assert.match(ids.work.textContent,/Отказ в доступе — на 25 секунд раньше/)
 assert.match(ids.work.textContent,/09:14:07 · J-103 → 09:14:32 · J-104/)
 assert.match(ids.work.textContent,/Порядок событий не доказывает причину сбоя/)
 assert.match(ids.work.textContent,/Сначала проверьте доступ к источнику/)
 assert.match(ids.work.textContent,/Вывод по правилам, без модели/)
 assert.doesNotMatch(ids.work.textContent,/J-100|J-107/)
 const decision=ids.work.querySelectorAll('button').find(x=>x.textContent==='Принять вывод')
 assert.ok(decision)
 await decision.onclick()
 assert.match(ids.work.textContent,/Вывод принят. В архиве ничего не меняли./)
 assert.equal(ids.status.textContent,'Вывод принят')
 assert.deepEqual(sent.map(x=>x[0]),['/incident-journal/read','/incident-journal/finish','/incident-journal/ack'])
 assert.equal(sent[0][1].case,'TRAIN-204')
 assert.equal(sent[2][1].token,sent[1][1].token)
 console.log('UI: реальный файл → таймлайн → обоснование → подтверждение, без вызова модели.')
} finally{
 p.kill()
 await once(p,'exit')
}
