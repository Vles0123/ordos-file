'use strict'
// Called only by run.py. Reject any unrelated service before login or restore.
const assert=require('node:assert/strict')
const {createHash}=require('node:crypto')
const fs=require('node:fs/promises')
const path=require('node:path')
const base=process.env.NEXUS_DESK_ORIGIN
const proof=process.env.NEXUS_DESK_PROOF
const tmp=process.env.NEXUS_DESK_TMP
const year=2026
assert(base&&tmp&&/^[a-f0-9]{64}$/.test(proof||''),'Start the disposable server using run.py')
const parsed=new URL(base)
assert.equal(parsed.origin,base)
assert.equal(parsed.hostname,'127.0.0.1')
assert.equal(parsed.protocol,'http:')
assert(Number(parsed.port)>10000&&Number(parsed.port)!==8731)
assert.equal(path.dirname(tmp),__dirname)
assert(path.basename(tmp).startsWith('.desk-'))

const groups=[],errors=[],writes=[],requested=[]
let current
const sha=data=>createHash('sha256').update(data).digest('hex')
const button=(scope,name)=>scope.getByRole('button',{name,exact:typeof name==='string'})
const main=p=>p.locator('main.nx-main')
const modal=p=>p.locator('.nx-dialog[role=dialog]').last()
const drawer=p=>p.locator('.nx-file-drawer')
const row=(p,name)=>main(p).locator('.nx-file-row').filter({hasText:name})
const picker=(scope)=>scope.locator('input[type=file]').first()
const text=(name,content)=>({name,mimeType:'text/plain',buffer:Buffer.from(content)})
const response=(p,path,method='POST')=>p.waitForResponse(r=>{
 const u=new URL(r.url())
 return u.origin===base&&u.pathname===path&&r.request().method()===method
})
async function ownership() {
  const r=await fetch(base+'/.desk-ownership',{redirect:'error',cache:'no-store'})
  assert(r.ok&&await r.text()===proof,'This is not the isolated test instance')
  const health=await(await fetch(base+'/api/health?menu=true',{redirect:'error'})).json()
  assert(health.ok&&health.app==='nexus'&&health.demo&&health.mail_mode==='local'&&health.ui_ready)
}
async function get(p,site='/api/state') {
 const r=await p.request.get(base+site,{maxRedirects:0})
 assert.equal(r.status(),200,site)
 return r.json()
}
function active(p){current=p;return p}
async function snap(p,name) {
 if(!p||!process.env.NEXUS_DESK_SCREENSHOTS||p.isClosed())return
 const dest=path.join(__dirname,'screenshots')
 await fs.mkdir(dest,{recursive:true})
 await p.screenshot({path:path.join(dest,name+'.png'),animations:'disabled'})
}
async function failure() {
 console.error('Failed after',groups.length,'groups')
 if(current&&!current.isClosed()){
   console.error('Last page',new URL(current.url()).hash)
   const msg=await current.locator('body').innerText({timeout:2000}).catch(()=>'')
   console.error(msg.slice(-740))
   await snap(current,'failure').catch(()=>{})
 }
 if(errors.length)console.error('Browser errors',errors)
}
function passed(name,detail) {
 groups.push({name,detail})
 console.log('PASS '+groups.length+' · '+name+' · '+detail)
}
async function login(p,key) {
 active(p)
 const label={boss:'老板',ops:'综合管理',sales:'销售'}[key]
 await p.getByTitle('以'+label+'身份进入').click()
 await main(p).locator('.nx-home').waitFor()
 const s=await get(p)
 assert(s.config.demo&&s.config.mail_mode==='local')
 assert.equal(s.user.role,key)
 return s
}
async function account(browser,key,phone=false) {
 await ownership()
 const context=await browser.newContext({
   timezoneId:'Asia/Shanghai',locale:'zh-CN',serviceWorkers:'block',
   viewport:phone?{width:375,height:812}:{width:1440,height:960},
   isMobile:phone,hasTouch:phone,reducedMotion:'reduce',
 })
 await context.route('**/*',route=>{
   const req=route.request()
   const url=new URL(req.url())
   if(!['http:','https:'].includes(url.protocol))return route.continue()
   if(url.origin!==base){
     errors.push('Unexpected request outside the disposable workspace')
     return route.abort()
   }
   requested.push(url.pathname)
   if(req.method()!=='GET')writes.push(url.pathname)
   return route.continue()
 })
 const p=active(await context.newPage())
 p.on('pageerror',e=>errors.push(e.message))
 p.setDefaultTimeout(9000)
 // Calendar-relative search must still target the dated fixture on later reruns.
 if(await p.evaluate(()=>new Date().getFullYear())!==year)await p.clock.setFixedTime(new Date('2026-12-15T12:30:00+08:00'))
 await p.goto(base)
 const state=await login(p,key)
 return {p,state}
}
async function nav(p,name){
 active(p)
 const toggle=button(p,'打开导航')
 if(await toggle.isVisible()&&!await p.locator('.nx-mobile-open').count())await toggle.click()
 const item=button(p.locator('.nx-side'),name)
 await item.click()
 await main(p).getByRole('heading',{level:1,name,exact:true}).waitFor()
}
async function find(p,query) {
 active(p)
 const field=p.getByLabel('全局搜索')
 await field.fill(query)
 await field.press('Enter')
 await main(p).getByRole('heading',{level:1,name:'搜索结果'}).waitFor()
 await p.waitForFunction(q=>document.querySelector('[aria-label="在文件中查找"]')?.value===q,query)
 await p.waitForFunction(()=>!document.querySelector('.nx-file-filter .nx-spin'))
}
async function close(p){
 const pop=modal(p)
 await pop.waitFor()
 await p.keyboard.press('Escape')
 await pop.waitFor({state:'detached'})
}
async function fileId(p,id){
 await drawer(p).waitFor()
 const actual=await drawer(p).getByLabel('切换文件版本').inputValue()
 assert.equal(actual,id)
}
async function receiveDownload(p,trigger) {
 const [d]=await Promise.all([p.waitForEvent('download'),trigger.click()])
 assert.equal(await d.failure(),null)
 const data=await fs.readFile(await d.path())
 assert(data.length>0)
 return {name:d.suggestedFilename(),buffer:data}
}
async function finish(browser) {
 assert.deepEqual(errors,[])
 const result={groups,year,node:process.version,playwright:require('playwright/package.json').version,browser:'Chromium '+browser.version()}
 await fs.writeFile(path.join(tmp,'result.json'),JSON.stringify(result))
 console.log('PASS ALL · '+groups.length+' 组')
}
module.exports={assert,base,tmp,sha,errors,groups,writes,requested,button,main,modal,drawer,row,picker,text,
 response,ownership,get,active,snap,failure,passed,login,account,nav,find,close,fileId,receiveDownload,finish}
