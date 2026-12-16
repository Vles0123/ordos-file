/**
 * Optional UI acceptance checks for a disposable demo server.
 * Requires Playwright and Chromium. No SMTP or live workspace is accepted.
 * NEXUS_ACCEPTANCE_URL=http://127.0.0.1:18982 node acceptance.cjs
 * A fresh temporary NEXUS_DATA_DIR is recommended, as the test creates linked business records.
 */
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const fs=require('node:fs/promises')
const {randomUUID}=require('node:crypto')

const server=new URL(process.env.NEXUS_ACCEPTANCE_URL||'http://127.0.0.1:18982')
assert.equal(server.protocol,'http:')
assert(['127.0.0.1','localhost','[::1]'].includes(server.hostname),'Only run against a local demo server')
const base=server.origin
const marker='验收-'+randomUUID().slice(0,7)
const customerName=marker+'冬储基地'
const opportunityName=marker+'秋季备货'
const sample=(name,body)=>({name:name+'.txt',mimeType:'text/plain',buffer:Buffer.from(body)})
const nameOf={boss:'老板',sales:'销售',ops:'综合管理'}
const errors=[]
let current
const dialog=p=>p.locator('.biz-modal[role=dialog]')
const role=(p,text)=>p.getByRole('button',{name:text,exact:typeof text==='string'})
const ui=(p,text)=>role(p.locator('.biz'),text)
const modalButton=(p,text)=>role(dialog(p),text)
const input=(p,name)=>dialog(p).locator('[name="'+name+'"]')
async function fill(p,data){
  for(const [name,value] of Object.entries(data))await input(p,name).fill(String(value))
}
async function submit(p,label){
  const root=dialog(p)
  const button=label?modalButton(p,label):root.locator('[type=submit]')
  await button.click()
  try{await root.waitFor({state:'detached',timeout:5000})}catch(err){
    const warning=await root.locator('[role=alert]').allTextContents()
    throw new Error('Dialog did not close: '+warning.join(', ')+' '+err.message)
  }
}
async function route(p,path){
  current=p
  await p.goto(base+'/#/'+path)
  await p.reload()
  await p.locator('.biz').waitFor()
}
async function state(p) {
  const response=await p.request.get(base+'/api/state')
  assert.equal(response.status(),200)
  return response.json()
}
async function account(browser,key){
  const p=await browser.newPage({locale:'zh-CN',timezoneId:'Asia/Shanghai',viewport:{width:1400,height:920}})
  current=p
  p.setDefaultTimeout(6500)
  p.on('pageerror',err=>errors.push(err.message))
  await p.goto(base)
  await p.getByTitle('以'+nameOf[key]+'身份进入').click()
  await p.locator('.nx-shell').waitFor()
  const s=await state(p)
  assert.equal(s.user.role,key)
  assert.equal(s.config.demo,true,'Only demo accounts may be tested')
  assert.equal(s.config.mail_mode,'local','External delivery is forbidden here')
  return p
}
async function attach(p,files){
  const picker=dialog(p).locator('.biz-picker')
  const button=picker.getByRole('button',{name:/上传新文件|上传新版本/})
  if(await button.count())await button.click()
  const input=picker.locator('input[type=file]')
  await input.setInputFiles(files)
  const expected=Array.isArray(files)?files[files.length-1].name:files.name
  await picker.getByTitle(expected,{exact:true}).first().waitFor()
  await dialog(p).locator('fieldset:not(:disabled)').waitFor()
}
async function grants(boss,cid,enabled) {
  await route(boss,'customers/'+cid)
  await ui(boss,'授权').click()
  const check=dialog(boss).getByRole('checkbox')
  await check.setChecked(enabled)
  await submit(boss,'保存授权')
}
async function competitor(boss){
  await route(boss,'customers')
  await ui(boss,/^竞争对手/).click()
  await ui(boss,'新建竞争对手').click()
  await fill(boss,{name:marker+'对手',preference:'参与行业竞标',recent_deal:'待核实'})
  await submit(boss,'创建竞争对手')
  assert.equal(await ui(boss,'新建商机').count(),0)
  await ui(boss,'记录动态').click()
  await dialog(boss).getByLabel('信息性质').selectOption('销售判断')
  await fill(boss,{source:'现场沟通',source_date:'2026-12-13',body:'可能调整备货规模'})
  await submit(boss)
  const row=boss.locator('.biz-timeline').first()
  assert((await row.innerText()).includes('销售判断'))
  await row.getByRole('button',{name:'更正',exact:true}).click()
  assert.equal(await input(boss,'source').inputValue(),'现场沟通')
  assert.equal(await input(boss,'source_date').inputValue(),'2026-12-13')
  await modalButton(boss,'取消').click()
}
async function makeCustomer(boss,sales) {
  await route(boss,'customers')
  await ui(boss,'新建客户').click()
  await dialog(boss).getByLabel(/负责人/).selectOption('ops')
  await fill(boss,{name:customerName,phone:'12345678',industry:'测试养殖',address:'演示地址',preference:'按批次结算',recent_deal:'无',notes:'仅供测试'})
  await submit(boss,'创建客户')
  const customer=(await state(boss)).customers.find(c=>c.name===customerName)
  assert(customer)
  assert.equal(customer.owner_id,'ops')
  await route(sales,'customers/'+customer.id)
  await sales.getByText('无法查看客户档案',{exact:true}).waitFor()
  assert(!(await state(sales)).customers.some(c=>c.id===customer.id))
  await grants(boss,customer.id,true)
  await route(sales,'customers/'+customer.id)
  await sales.locator('.biz-head-title').filter({hasText:customerName}).waitFor()
  assert.equal(await ui(sales,'授权').count(),0)
  await ui(sales,/^联系人/).click()
  await ui(sales,'新增联系人').click()
  await fill(sales,{name:'联系人甲',email:'buyer@example.test',position:'采购',notes:'仅限演示'})
  await submit(sales,'添加联系人')
  await ui(sales,'编辑').last().click()
  await fill(sales,{phone:'12340000'})
  await submit(sales,'保存修改')
  assert.equal((await state(sales)).contacts.find(c=>c.customer_id===customer.id).phone,'12340000')
  console.log('PASS 1/8 竞争对手建档与来源、客户授权、联系人维护和受限销售不可见详情')
  return customer.id
}
async function makeOpportunity(sales,cid) {
  await ui(sales,'新建商机').click()
  await dialog(sales).getByLabel(/商机阶段/).selectOption('negotiation')
  await fill(sales,{title:opportunityName,amount:'1000.35',notes:'分两期采购',next_date:'2026-12-14'})
  await submit(sales,'创建商机')
  const opp=(await state(sales)).opportunities.find(o=>o.customer_id===cid)
  assert.equal(opp.stage,'negotiation')
  await ui(sales,'写跟进').first().click()
  await fill(sales,{body:'同意分期采购，保留报价与附件',next_date:'2026-12-18'})
  await attach(sales,[sample('初次报价','报价 1000.35'),sample('品种说明','测试样例')])
  await submit(sales,'记录跟进')
  const s=await state(sales)
  const followup=s.followups.find(f=>f.opportunity_id===opp.id)
  assert.equal(followup.version_ids.length,2)
  assert.equal(s.opportunities.find(o=>o.id===opp.id).next_date,'2026-12-18')
  console.log('PASS 2/8 商机推进、双附件上传与下次跟进同步')
  return opp.id
}
async function makeContract(sales,boss,oid,num) {
  const title=marker+'合同'+num
  const number=marker+'-'+num
  await route(sales,'opportunities/'+oid)
  await ui(sales,'新建合同').click()
  await fill(sales,{title,number,amount:num===1?'900.19':'100.16'})
  await attach(sales,sample(title,'测试合同 · 第一版'))
  await submit(sales,'保存草稿')
  const created=(await state(sales)).contracts.find(c=>c.number===number)
  const path='contracts/'+created.id
  assert.equal(created.status,'draft')
  await ui(sales,'提交审批').click()
  await submit(sales,'确认提交')
  assert.equal(await ui(sales,'审批合同').count(),0)
  if(num===1){
    await route(boss,path+'/review')
    await modalButton(boss,'驳回修改').click()
    await fill(boss,{comment:'补充分期付款约定'})
    await submit(boss,'确认驳回')
    await route(sales,path)
    await ui(sales,'编辑合同').click()
    await attach(sales,sample(title+'修订','测试合同 · 第二版 · 分期付款'))
    await submit(sales,'保存修改')
    const s=await state(sales)
    const edited=s.contracts.find(c=>c.id===created.id)
    assert.equal(edited.status,'draft')
    const v=s.versions.find(v=>v.id===edited.version_id)
    assert.equal(v.version,2)
    assert.equal(v.document_id,s.versions.find(v=>v.id===created.version_id).document_id)
    await ui(sales,'提交审批').click()
    await submit(sales)
  }
  await route(boss,path)
  await ui(boss,'审批合同').click()
  await modalButton(boss,'审批通过').click()
  await fill(boss,{comment:'确认此版'})
  await submit(boss,'确认通过')
  const approved=(await state(boss)).contracts.find(c=>c.id===created.id)
  assert.equal(approved.status,'approved')
  assert.equal(approved.project_id,'')
  await route(sales,path+'/sign')
  assert(await modalButton(sales,'确认签约并立项').isDisabled())
  await dialog(sales).getByRole('checkbox').check()
  await submit(sales,'确认签约并立项')
  const after=await state(sales)
  const project=after.projects.find(p=>p.contract_id===created.id)
  assert(project?.id)
  assert.equal(after.contracts.find(c=>c.id===created.id).version_id,approved.version_id)
  assert.equal(after.projects.filter(p=>p.contract_id===created.id).length,1)
  assert.equal(await ui(sales,'登记回款').count(),0)
  assert.equal(await ui(sales,'新建交付批次').count(),0)
  assert.equal(await ui(sales,'编辑项目').count(),0)
  if(num===1)console.log('PASS 3/8 驳回、修订版 V2、审批未立项、实际签约后立项')
  if(num===2){
    assert.equal(after.projects.filter(x=>x.opportunity_id===oid).length,2)
    assert.equal(after.opportunities.filter(o=>o.id===oid&&o.stage==='won').length,1)
    assert.equal(after.followups.filter(f=>f.opportunity_id===oid).length,1)
    await route(sales,'opportunities/'+oid)
    const summary=await sales.locator('.biz-notice').first().innerText()
    assert(summary.includes('1 次转化')&&summary.includes('2 份合同')&&summary.includes('2 个项目'))
    console.log('PASS 4/8 同一商机两次签约、两个项目、一次转化、保留原跟进')
  }
  return project.id
}
async function ledger(ops,pid) {
  await route(ops,'projects/'+pid)
  assert.equal(await ui(ops,'授权').count(),0)
  await ui(ops,'编辑项目').click()
  await fill(ops,{notes:'更新项目进展',due_date:'2026-12-25'})
  await submit(ops,'保存修改')
  for(const [kind,amount,number] of [
    ['开票','350.01','FP-01'],['开票','549.10','FP-02'],['回款','390.11','PAY-01'],['回款','59.01','PAY-02'],['退款','29.53','TK-01']
  ]){
    await ui(ops,'登记'+kind).click()
    await fill(ops,{amount,number,note:'分期测试'})
    if(number==='FP-01')await attach(ops,sample('开票凭证','测试开票凭证'))
    await submit(ops,'确认登记')
  }
  let rows=(await state(ops)).entries.filter(e=>e.project_id===pid)
  assert.equal(rows.length,5)
  assert.equal(rows.find(e=>e.number==='FP-01').version_ids.length,1)
  let stats=await ops.locator('.biz-stats').innerText()
  assert(stats.includes('899.11')&&stats.includes('419.59')&&stats.includes('480.60'),stats)
  await ui(ops,'登记退款').click()
  await fill(ops,{amount:'9999.00'})
  await modalButton(ops,'确认登记').click()
  await dialog(ops).getByRole('alert').waitFor()
  await modalButton(ops,'取消').click()
  await route(ops,'entries/'+rows.find(x=>x.kind==='refund').id)
  await ui(ops,'更正记录').click()
  await fill(ops,{amount:'29.52',note:'更正测试'})
  await submit(ops)
  await ui(ops,/^归档退款/).click()
  await fill(ops,{reason:'暂时移除'})
  await submit(ops)
  await route(ops,'projects/'+pid)
  assert((await ops.locator('.biz-stats').innerText()).includes('449.12'))
  await ui(ops,/^票款记录/).click()
  await ui(ops,'已归档').click()
  await ui(ops,/查看退款TK-01/).click()
  await ui(ops,/^恢复退款/).click()
  await fill(ops,{reason:'已复核'})
  await submit(ops)
  await route(ops,'projects/'+pid)
  stats=await ops.locator('.biz-stats').innerText()
  assert(stats.includes('419.60')&&stats.includes('480.59'),stats)
  console.log('PASS 5/8 分批开票、分期回款、退款上限与更正、归档恢复、按分核算')
}
async function delivery(ops,pid,num) {
  const title=marker+'交付批次'+num
  await route(ops,'projects/'+pid+'/delivery')
  await fill(ops,{title,body:'验收邮件，仅限本地',due_date:'2026-12-20'})
  await modalButton(ops,/联系人甲/).click()
  if(num===1)await attach(ops,sample(title,'首次发送内容'))
  else{
    const s=await state(ops)
    const d=s.documents.find(x=>x.name===marker+'合同1.txt'||x.name===marker+'合同1修订.txt')
    assert(d)
    await dialog(ops).getByLabel('选择关联文件').selectOption(d.id)
    const original=s.versions.find(v=>v.document_id===d.id&&v.version===1)
    await dialog(ops).getByLabel('文件版本').selectOption(original.id)
    await modalButton(ops,'保存草稿').click()
    await dialog(ops).getByRole('alert').filter({hasText:'还有未添加的附件'}).waitFor()
    await modalButton(ops,'添加').click()
  }
  await submit(ops,'保存草稿')
  const draft=(await state(ops)).deliveries.find(d=>d.title===title)
  assert.equal(draft.mode,'local')
  assert.equal(draft.status,'draft')
  await ui(ops,'模拟发送').click()
  assert(await modalButton(ops,'模拟发送并留档').isDisabled())
  if(num===2)assert((await dialog(ops).innerText()).includes('合同附件与获批版本不同'))
  await dialog(ops).getByRole('checkbox').check()
  await submit(ops,'模拟发送并留档')
  const stateAfter=await state(ops)
  const sent=stateAfter.deliveries.find(d=>d.title===title)
  assert.equal(sent.to_email,'buyer@example.test')
  assert.equal(sent.cc_email,stateAfter.config.cc_email)
  assert.equal(sent.status,'sent')
  assert(sent.message_id)
  assert.deepEqual(sent.version_ids,draft.version_ids)
  assert.equal(await ui(ops,'编辑草稿').count(),0)
  await ui(ops,'核验留档邮件').click()
  await ops.locator('.nx-proof .nx-status-ok').waitFor()
  const [download]=await Promise.all([ops.waitForEvent('download'),ui(ops,'下载原始邮件 .eml').click()])
  const raw=await fs.readFile(await download.path(),'utf8')
  assert(raw.includes('To: buyer@example.test'))
  assert(raw.includes('Cc: '+stateAfter.config.cc_email))
  assert(raw.includes('X-Nexus-Mode: local'))
  assert(raw.includes(Buffer.from(num===1?'首次发送内容':'测试合同 · 第一版').toString('base64')))
  if(num===1){
    await ui(ops,'核对手头文件').click()
    const drawer=ops.locator('.nx-file-drawer')
    const picker=drawer.locator('input[type=file]').first()
    await picker.setInputFiles(sample('不同文件名','首次发送内容'))
    await drawer.getByText('与 V1 内容一致',{exact:true}).waitFor()
    await picker.setInputFiles(sample(title,'已改过的发送内容'))
    await drawer.getByText('与 V1 内容不一致',{exact:true}).waitFor()
    await ops.keyboard.press('Escape')
    await drawer.waitFor({state:'detached'})
  }
  if(num===2)console.log('PASS 6/8 两批本地邮件、实发版本、抄送留档、原始 EML 下载与指纹核验、获批版差异提醒、同名修改与不同名相同内容')
}
async function checkRoutes(ops) {
  const seeded=(await state(ops)).deliveries.find(d=>d.project_id==='p-beimu'&&d.title.includes('第二批'))
  assert(seeded)
  await route(ops,'deliveries/'+seeded.id)
  const cmp=ops.locator('.biz-proof-pair').first()
  assert((await cmp.innerText()).includes('V2'))
  assert((await cmp.innerText()).includes('V3'))
  await ui(ops,'对比 V2 / V3').click()
  const drawer=ops.locator('.nx-file-drawer')
  const versions=(await state(ops)).versions
  const from=await drawer.getByLabel('原文版本').inputValue()
  const to=await drawer.getByLabel('对照版本').inputValue()
  assert.equal(from,seeded.version_ids[0])
  assert.equal(versions.find(v=>v.id===to).version,3)
  await ops.keyboard.press('Escape')
  await drawer.waitFor({state:'detached'})
  for(const path of ['customers/c-beimu','opportunities/o-beimu','projects/p-beimu']){
    await route(ops,path)
    await ui(ops,/^关联文件/).click()
    await ops.locator('.biz').getByLabel('版本年度').selectOption('2025')
    await ui(ops,/第二批交付清单.pdf/).first().click()
    await drawer.waitFor()
    assert.equal(await drawer.getByLabel('切换文件版本').inputValue(),from)
    await ops.keyboard.press('Escape')
    await drawer.waitFor({state:'detached'})
  }
  for(const width of [1366,1024,375]){
    await ops.setViewportSize({width,height:864})
    for(const path of ['customers','customers/c-beimu','opportunities','opportunities/o-beimu','contracts','contracts/k-beimu','projects','projects/p-beimu','entries','deliveries','deliveries/'+seeded.id]){
      await route(ops,path)
      await ops.locator('.biz .nx-page-title').waitFor()
      assert.equal(await ops.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth),false,path+' overflows at '+width)
    }
  }
  console.log('PASS 7/8 客户、商机、项目的年度入口均指向实发 V2，与最新 V3 对比，11 条路由在 1366、1024、375 宽度无页面横向溢出')
}
async function revoke(boss,sales,cid,pid) {
  await route(sales,'customers/'+cid)
  await ui(sales,'编辑').first().click()
  await dialog(sales).waitFor()
  await grants(boss,cid,false)
  // Simulate returning to the browser after a grant was withdrawn during editing.
  await sales.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')))
  await dialog(sales).waitFor({state:'detached'})
  assert(!(await sales.locator('body').innerText()).includes(customerName))
  await route(sales,'projects/'+pid)
  await sales.getByText('无法查看项目',{exact:true}).waitFor()
  const s=await state(sales)
  for(const table of ['opportunities','contacts','contracts','projects','entries','deliveries','documents','followups']){
    assert(!s[table].some(r=>r.customer_id===cid),table+' still visible')
  }
  console.log('PASS 8/8 撤回额外授权后销售无法打开相关项目直链，业务数据与附件均不可见')
}
async function main(){
  const health=await(await fetch(base+'/api/health')).json()
  assert(health.demo&&health.app==='nexus','Requires a disposable Nexus demo server')
  const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||undefined})
  try{
    const boss=await account(browser,'boss')
    const sales=await account(browser,'sales')
    const ops=await account(browser,'ops')
    await competitor(boss)
    const cid=await makeCustomer(boss,sales)
    const oid=await makeOpportunity(sales,cid)
    const pid=await makeContract(sales,boss,oid,1)
    await makeContract(sales,boss,oid,2)
    await ledger(ops,pid)
    await delivery(ops,pid,1)
    await delivery(ops,pid,2)
    await checkRoutes(ops)
    await revoke(boss,sales,cid,pid)
    assert.deepEqual(errors,[])
    console.log('PASS ALL · '+marker)
  }catch(err){
    if(current)console.error('Current page',current.url(),(await current.locator('body').innerText()).slice(-900))
    throw err
  }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1})
