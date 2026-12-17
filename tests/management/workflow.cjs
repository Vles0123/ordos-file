/* Only run via tests/research/run.py --workflow, in a one-use application. */
const assert=require('node:assert/strict')
const path=require('node:path')
const fs=require('node:fs')
const {chromium}=require('playwright')
const root=process.env.NEXUS_RESEARCH_TEST_ORIGIN
const proof=process.env.NEXUS_RESEARCH_TEST_PROOF
assert(/^http:\/\/127\.0\.0\.1:\d{5}$/.test(root)&&/^[a-f0-9]{64}$/.test(proof))
const day=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date())
const shift=n=>new Date(Date.parse(day)+86400000*n).toISOString().slice(0,10)
const key='UI-PROCESS-111'
const errors=[]
const modal=p=>p.locator('.biz-modal[role=dialog]')
const btn=(p,name)=>p.getByRole('button',{name,exact:true})
const business=(p,name)=>btn(p.locator('.biz'),name)
const state=async p=>(await p.request.get(root+'/api/state')).json()
const post=async(p,url,data)=>{
 const r=await p.request.post(root+'/api/'+url,{data,headers:{'X-Nexus':'1'}})
 assert.equal(r.status(),200,url+' '+await r.text())
 return r.json()
}
async function signIn(browser,role){
 const ctx=await browser.newContext({viewport:{width:1344,height:910},reducedMotion:'reduce',locale:'zh-CN',timezoneId:'Asia/Shanghai'})
 await ctx.route('**/*',r=>{
   const u=new URL(r.request().url())
   if(['http:','https:'].includes(u.protocol)&&u.origin!==root){errors.push('external request');return r.abort()}
   return r.continue()
 })
 const p=await ctx.newPage()
 p.setDefaultTimeout(7500)
 p.on('pageerror',e=>errors.push(e.message))
 await p.goto(root)
 await p.getByTitle('以'+role+'身份进入').click()
 await p.locator('.nx-shell').waitFor()
 const s=await state(p)
 assert(s.config.demo&&s.config.mail_mode==='local')
 return p
}
async function go(p,route){
 await p.goto(root+'/#/'+route)
 await p.reload()
 await p.locator(route==='home'?'.nx-home':route.startsWith('timeline')?'.rs-stream':'.biz').waitFor()
}
async function submit(p,data={}){
 const m=modal(p)
 for(const [field,value] of Object.entries(data))await m.locator('[name="'+field+'"]').fill(value)
 await m.locator('button[type=submit]').click()
 try{await m.waitFor({state:'detached'})}
 catch(e){throw Error('Failed to complete '+(await m.innerText()).slice(-360)+' '+e.message)}
}
async function upload(p,name){
 const picker=modal(p).locator('.biz-picker')
 await picker.getByRole('button',{name:'上传新文件'}).click()
 await picker.locator('input[type=file]').setInputFiles({name,mimeType:'text/plain',buffer:Buffer.from(name)})
 await picker.getByTitle(name,{exact:true}).first().waitFor()
 await modal(p).locator('fieldset:not(:disabled)').waitFor()
}
async function fit(p,width,name){
 await p.setViewportSize({width,height:910})
 await p.evaluate(async()=>{await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))})
 const overflow=await p.evaluate(()=>[document.documentElement.scrollWidth-innerWidth,
   ...Array.from(document.querySelectorAll('.biz-modal,.nx-dialog-content,.wf-item,.mg-hub,.mg-line,.mg-warning,.mg-conversion,.mg-drawer')).map(el=>el.scrollWidth-el.clientWidth)])
 assert(Math.max(...overflow)<=1,name+': overflow '+width+' '+overflow)
 if(process.env.NEXUS_RESEARCH_TEST_SCREENSHOTS==='1'){
   const dir=path.join(__dirname,'screenshots')
   fs.mkdirSync(dir,{recursive:true})
   await p.screenshot({path:path.join(dir,'workflow-'+name+'-'+width+'.png'),animations:'disabled'})
 }
}
;(async()=>{
 const owned=await fetch(root+'/.research-ownership',{redirect:'error'})
 assert(owned.ok&&await owned.text()===proof)
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH,args:['--disable-background-networking','--no-first-run']})
 try{
   const boss=await signIn(browser,'老板'),sales=await signIn(browser,'销售'),ops=await signIn(browser,'综合管理')
   const cid=(await post(boss,'customers',{name:'星河设备公司',kind:'customer',owner_id:'sales'})).id
   const oid=(await post(boss,'opportunities',{customer_id:cid,title:'节能技术咨询',stage:'lead',next_date:shift(-2)})).id
   await go(boss,'opportunities/'+oid)
   await business(boss,'转为商机').click()
   await submit(boss)
   await business(boss,'新建跟进任务').click()
   assert(await modal(boss).getByLabel(/的跟进计划转为本任务/).isChecked())
   await modal(boss).getByLabel(/执行人/).selectOption('sales')
   await submit(boss,{title:'核实车间数据',due_date:shift(-2)})
   const task=boss.locator('[data-task]').filter({hasText:'核实车间数据'})
   await btn(task,'改期或转交').click()
   await submit(boss,{due_date:shift(-1),reason:'现场时间调整'})
   assert.equal((await state(boss)).opportunities.find(o=>o.id===oid).next_date,'')
   await go(boss,'home')
   await boss.locator('.mg-conversion').click()
   assert((await boss.locator('.mg-drawer').innerText()).includes('节能技术咨询'))
   await boss.keyboard.press('Escape')
   await boss.locator('.mg-person').filter({hasText:'核实车间数据'}).click()
   await boss.locator('.mg-drawer').getByText(/执行人 李娜/).waitFor()
   await btn(boss.locator('.mg-drawer'),'查看任务').click()
   await task.waitFor()
   await go(sales,'home')
   await sales.locator('.nx-home-tabs button').filter({hasText:'待跟进'}).click()
   await sales.locator('.nx-task').filter({hasText:'核实车间数据'}).click()
   await business(sales,'完成任务').click()
   await submit(sales,{note:'已收到能耗清单'})
   await sales.getByText(/已收到能耗清单/).last().waitFor()
   const logs=(await state(sales)).followups.filter(f=>f.opportunity_id===oid)
   assert.equal(logs.length,1)
   console.log('PASS 1 · qualification, reassignment, boss reminder and one employee completion')
   const v=await boss.request.post(root+'/api/files',{headers:{'X-Nexus':'1'},multipart:{opportunity_id:oid,
     file:{name:'contract.txt',mimeType:'text/plain',buffer:Buffer.from('signed demonstration')}}})
   assert.equal(v.status(),200)
   const vid=(await v.json()).version_id
   const k=(await post(boss,'contracts',{opportunity_id:oid,number:'DEMO-AGR',title:'设备诊断报告',version_id:vid,amount:100000})).id
   await post(boss,'contracts/'+k+'/submit',{})
   await post(boss,'contracts/'+k+'/review',{approved:true,version_id:vid})
   const pid=(await post(boss,'contracts/'+k+'/sign',{version_id:vid,signed_date:shift(-5)})).id
   await go(ops,'projects/'+pid)
   for(const [title,amount,due_date] of [['首付款','30000',shift(-2)],['尾款','70000',shift(20)]]){
     await business(ops,'新增分期').click()
     await submit(ops,{title,amount,due_date})
   }
   await business(ops,'登记回款').click()
   await modal(ops).getByLabel(/流水归属/).selectOption({index:1})
   await submit(ops,{amount:'20000',number:key})
   await business(ops,'登记回款').click()
   await modal(ops).locator('input[name=amount]').fill('20000')
   await modal(ops).locator('input[name=number]').fill(key.toLowerCase())
   await modal(ops).locator('button[type=submit]').click()
   await modal(ops).getByRole('alert').getByText(/已经登记/).waitFor()
   await btn(modal(ops),'取消').click()
   const flowed=(await state(ops)).entries.filter(e=>e.project_id===pid)
   assert.equal(flowed.length,1)
   assert.equal(flowed[0].plan_id,(await state(ops)).payment_plans.find(t=>t.project_id===pid&&t.title==='首付款').id)
   await go(boss,'home')
   const overdue=boss.locator('.mg-warning').filter({hasText:'逾期'})
   assert((await overdue.innerText()).replaceAll(',','').includes('10000'))
   await overdue.click()
   await boss.locator('.mg-drawer .mg-detail-line').filter({hasText:'首付款'}).click()
   await boss.locator('[data-plan]').first().waitFor()
   console.log('PASS 2 · split receipts, duplicate prevention, arrears and drill-down')
   await business(ops,'退回补件').click()
   await modal(ops).getByLabel(/执行人/).selectOption('sales')
   await submit(ops,{contact:'张工',note:'缺少设备台账',due_date:shift(1)})
   assert(await business(ops,'登记验收').isDisabled())
   await go(boss,'home')
   for(const w of [320,390,1024,1440])await fit(boss,w,'boss')
   await boss.locator('[data-project="'+pid+'"]').click()
   const details=await boss.locator('.mg-drawer').innerText()
   assert(details.includes('李娜')&&details.includes('缺少设备台账'))
   await go(sales,'projects/'+pid)
   assert.equal(await business(sales,'登记验收').count(),0)
   await business(sales,'提交补件').click()
   await upload(sales,'设备台账明细.txt')
   await submit(sales,{note:'已补齐车间清单'})
   await go(ops,'projects/'+pid)
   for(const w of [390,1280])await fit(ops,w,'project')
   await business(ops,'登记验收').click()
   await upload(ops,'甲方验收回执.txt')
   await fit(ops,390,'receipt')
   await submit(ops,{contact:'张工',note:'补充材料核验通过'})
   await ops.getByText('已验收',{exact:true}).first().waitFor()
   const s=await state(ops)
   assert.equal(s.projects.find(p=>p.id===pid).status,'completed')
   assert.equal(s.acceptance_events.filter(e=>e.project_id===pid).length,2)
   for(const [name,note] of [['甲方验收回执.txt','补充材料核验通过'],['设备台账明细.txt','已补齐车间清单']]){
     if(name==='设备台账明细.txt')await ops.locator('.wf-fold summary').first().click()
     await ops.locator('.biz-version-open[title="'+name+'"]').first().click()
     await ops.locator('.nx-file-tabs').getByRole('button',{name:'业务凭证'}).click()
     await ops.locator('.nx-receipt').filter({hasText:note}).waitFor()
     await ops.keyboard.press('Escape')
     await ops.locator('.nx-file-tabs').waitFor({state:'detached'})
   }
   await go(ops,'timeline/'+pid)
   const timeline=await ops.locator('.rs-stream').innerText()
   assert(timeline.includes('退回补件')&&timeline.includes('验收通过')&&timeline.includes('已补齐车间清单'))
   console.log('PASS 3 · customer return, sales evidence, acceptance, small screens and cross-role timeline')
   await go(ops,'projects/'+pid)
   await business(ops,'登记回款').click()
   await submit(ops,{amount:'5000'})
   await business(ops,'登记回款').click()
   await modal(ops).locator('input[name=amount]').fill('5000')
   await modal(ops).locator('button[type=submit]').click()
   await modal(ops).getByRole('alert').getByText(/无单号/).waitFor()
   await modal(ops).getByLabel(/独立交易/).check()
   await submit(ops)
   assert.equal((await state(ops)).entries.filter(e=>e.project_id===pid).length,3)
   await go(boss,'home')
   assert.equal(await boss.locator('.mg-warning').filter({hasText:'逾期'}).count(),0)
   console.log('PASS 4 · unnumbered transaction confirmation, overdue cleared after acceptance and outstanding tail preserved')
   assert.deepEqual(errors,[])
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
