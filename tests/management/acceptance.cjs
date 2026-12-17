/* UI acceptance using a one-use proof and throwaway local demo service. Run via run.py only. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const base=process.env.NEXUS_RESEARCH_TEST_ORIGIN
const proof=process.env.NEXUS_RESEARCH_TEST_PROOF
assert(/^http:\/\/127\.0\.0\.1:[1-9]\d{4}$/.test(base)&&/^[a-f0-9]{64}$/.test(proof))
const folder=process.env.NEXUS_RESEARCH_TEST_SCREENSHOTS==='1'?path.join(__dirname,'screenshots'):process.env.NEXUS_RESEARCH_TEST_TMP
fs.mkdirSync(folder,{recursive:true})
;(async()=>{
  const check=await fetch(base+'/.research-ownership',{redirect:'error'})
  assert(check.ok&&await check.text()===proof)
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true,args:['--disable-background-networking','--no-first-run']})
  const errors=[]
  const ctx=await browser.newContext({viewport:{width:1440,height:940},locale:'zh-CN',timezoneId:'Asia/Shanghai',reducedMotion:'reduce'})
  await ctx.route('**/*',r=>{
    const url=new URL(r.request().url())
    if(['http:','https:'].includes(url.protocol)&&url.origin!==base){
      errors.push('Cross-origin request');return r.abort()
    }
    return r.continue()
  })
  const p=await ctx.newPage()
  p.on('pageerror',e=>errors.push(e.message))
  p.on('response',r=>{if(r.status()>=400&&r.status()!==401)errors.push(r.status()+' '+r.url().slice(base.length))})
  p.setDefaultTimeout(9000)
  const btn=(name,scope=p)=>scope.getByRole('button',{name,exact:true})
  const dashboard=p.locator('.mg-hub')
  const drawer=p.locator('.mg-drawer')
  const wait=async()=>{await dashboard.waitFor();await p.evaluate(async()=>{await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))})}
  const escape=async()=>{await p.keyboard.press('Escape');await drawer.waitFor({state:'hidden'})}
  const checkWidth=async(tag)=>{
    const over=await p.evaluate(()=>[document.documentElement.scrollWidth-innerWidth,...[...document.querySelectorAll('.mg-hub,.mg-track,.mg-current,.mg-kpi,.mg-drawer,.mg-drawer .nx-dialog-content,.mg-phone,.mg-follow-filter')].map(v=>v.scrollWidth-v.clientWidth)])
    assert(Math.max(...over)<=1,'Overflow: '+tag+' '+over)
  }
  const snap=async(name)=>{if(process.env.NEXUS_RESEARCH_TEST_SCREENSHOTS==='1'){
    await p.mouse.move(0,0)
    await p.screenshot({path:path.join(folder,name+'.png'),animations:'disabled',caret:'hide'})
  }}
  const layout=async(w,h)=>{await p.setViewportSize({width:w,height:h});await wait();await p.evaluate(()=>window.scrollTo(0,0));await checkWidth(w);await snap('boss-'+w)}
  const content=async selector=>(await p.locator(selector).innerText()).replace(/\s|\u00a0|,/g,'')
  const click=async sel=>{await p.locator(sel).first().click();await drawer.waitFor()}
  const open=async()=>{await p.goto(base+'/#/home');await wait()}
  const metric=k=>'.mg-hub [data-metric="'+k+'"]'
  try{
    await p.goto(base)
    await p.getByTitle('以老板身份进入').click()
    await wait()
    const state=await (await ctx.request.get(base+'/api/state')).json()
    assert(state.config.demo&&state.user.role==='boss')
    assert.equal(await p.locator('.mg-kpi').count(),4)
    const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date())
    const recent=new Date(Date.parse(today)-29*86400000).toISOString().slice(0,10)
    const belongs=date=>date>=recent&&date<=today
    const deals=state.opportunities.filter(x=>!x.archived&&belongs(x.created_at.slice(0,10)))
    const wins=deals.filter(x=>x.stage==='won')
    const signed=state.contracts.filter(x=>!x.archived&&x.status==='signed'&&belongs(x.signed_date))
    const cash=state.entries.filter(x=>!x.archived&&x.kind!=='invoice'&&belongs(x.date))
    const sum=rows=>rows.reduce((n,x)=>n+Math.round(x.amount*100)*(x.kind==='refund'?-1:1),0)/100
    const amt=value=>value.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})
    assert.equal(await content(metric('created')+' strong'),deals.length+'个')
    assert.equal(await content(metric('conversion')+' strong'),(100*wins.length/deals.length).toFixed(1)+'%')
    for(const [k,rows] of [['created',deals],['conversion',deals],['signed',signed],['cash',cash]]){
      await click(metric(k))
      assert.equal(await drawer.locator('.mg-detail-line').count(),rows.length)
      if(['signed','cash'].includes(k))assert((await drawer.innerText()).includes(amt(sum(rows))))
      if(k==='cash')await snap('cash')
      await escape()
    }
    assert.equal(await p.locator('.mg-line.is-risk').count(),1)
    assert((await p.locator('.mg-line.is-risk').innerText()).includes('青禾'))
    const reminderText=await p.locator('.mg-follows').innerText()
    assert(reminderText.includes('李娜')&&reminderText.includes('栖山')&&reminderText.includes('汇泽'))
    console.log('PASS 1 · root login and four reconciled operating metrics')
    await p.reload();await wait()
    for(const [w,h] of [[320,740],[390,844],[700,870],[768,935],[910,865],[1024,900],[1280,800],[1440,936]])await layout(w,h)
    for(const choice of ['本月','今年','全部','近30天']){
      await btn(choice,dashboard).click()
      assert.equal(await btn(choice,dashboard).getAttribute('aria-pressed'),'true')
      assert.equal(await p.locator('.mg-follows').innerText(),reminderText)
      if(choice==='全部')assert.equal(await content(metric('created')+' strong'),state.opportunities.length+'个')
      if(choice==='本月'&&today==='2026-12-17'){
        assert.equal(await content(metric('signed')+' strong'),'0元')
        await click(metric('signed'))
        assert((await drawer.innerText()).includes('暂无相关记录'))
        await escape()
      }
    }
    await btn('统计口径').click();assert((await drawer.innerText()).includes('自然日'));await escape()
    console.log('PASS 2 · eight viewports, filters, unfiltered current risks and date rules')
    await p.locator('.mg-track').first().locator('button.mg-alert').click()
    assert.equal(await p.locator('.mg-line.mg-project').count(),1)
    await click('.mg-line.is-risk')
    assert((await drawer.innerText()).includes('交付逾期 1 天'))
    await snap('project')
    await btn('业务时间轴',drawer).click();await p.waitForURL('**/#/timeline/p-qinghe')
    await open()
    for(const sel of ['.mg-project-facts button:nth-child(1)','.mg-project-facts button:nth-child(2)','.mg-project-facts button:nth-child(3)','.mg-notices button:first-child','.mg-notices button:last-child','.mg-card-head .mg-more']){
      await click(sel);assert((await drawer.locator('.mg-detail-line').count())>0)
      if(sel.includes('child(3)')){
        const outstanding=state.projects.map(pr=>{
          const contract=state.contracts.find(c=>c.id===pr.contract_id)
          return Math.max(0,contract.amount-sum(state.entries.filter(e=>e.project_id===pr.id&&!e.archived&&e.kind!=='invoice'&&e.date<=today)))
        }).reduce((n,k)=>n+k,0)
        assert((await drawer.innerText()).includes(amt(outstanding)))
        const filter=drawer.getByLabel('按客户负责人筛选')
        const initial=await drawer.locator('.mg-detail-line').count()
        await filter.selectOption({index:1})
        assert((await drawer.locator('.mg-detail-line').count())<initial)
        await btn('清除筛选',drawer).click()
        assert.equal(await drawer.locator('.mg-detail-line').count(),initial)
      }
      await escape()
    }
    console.log('PASS 3 · exception, project history, contracts, delivery, balance, owner filter and reset')
    for(const [label,n] of [['逾期 2',2],['今天 1',1],['待排期 0',0],['最近',5]]) {
      await btn(label,dashboard).click();assert.equal(await p.locator('.mg-person').count(),n)
    }
    await click('[data-reminder="o-o-qishan"]')
    assert((await drawer.innerText()).includes('暂无新增跟进记录'))
    await snap('follow')
    await btn('查看商机',drawer).click();await p.waitForURL('**/#/opportunities/o-qishan')
    await open()
    assert.equal(await p.locator('button.mg-month').count(),6)
    await p.reload();await wait()
    await p.locator('.mg-history').scrollIntoViewIfNeeded()
    await snap('history')
    await click('button.mg-month:nth-last-child(2)')
    assert((await drawer.innerText()).includes('签约'))
    await escape()
    for(let i=0;i<4;i++){
      await p.locator('.mg-stages button').nth(i).click()
      await drawer.waitFor()
      await escape()
    }
    await p.setViewportSize({width:390,height:844});await wait()
    await click('.mg-phone button:nth-child(2)');await checkWidth('phone reminder')
    await escape()
    console.log('PASS 4 · reminder evidence, route to opportunity, chart points and mobile priority')
    // Record a new note without moving the old plan. Expect no false missed follow-up.
    const o=state.opportunities.find(x=>x.id==='o-qishan')
    const newLog=await ctx.request.post(base+'/api/followups',{headers:{'X-Nexus':'1'},
      data:{customer_id:o.customer_id,opportunity_id:o.id,body:'验收专用跟进记录。未约新时间。',next_date:''}})
    assert.equal(newLog.status(),200)
    // Re-read the API. A same-fragment navigation on an already open SPA will not reload.
    await p.reload();await wait()
    await btn('逾期 1',dashboard).click();assert(!(await p.locator('.mg-follows').innerText()).includes('栖山'))
    await btn('待排期 1',dashboard).click()
    await click('[data-reminder="o-o-qishan"]')
    const proofText=await drawer.innerText()
    assert(proofText.includes('验收专用跟进记录')&&proofText.includes('尚未更新'))
    await escape()
    console.log('PASS 5 · real change via isolated CRM, overdue warning resolves')
    const backup=await ctx.request.post(base+'/api/backups',{headers:{'X-Nexus':'1'},data:{passphrase:'ephemeral test snapshot'}})
    assert.equal(backup.status(),200)
    const key=(await backup.json()).id
    await p.goto(base+'/#/settings')
    const nas=p.locator('.nx-nas')
    await nas.waitFor()
    assert((await nas.innerText()).includes('不连接实际 NAS'))
    await btn('转存到 NAS',nas).click()
    assert((await p.getByRole('dialog').innerText()).includes(key.slice(0,8)))
    await btn('取消',p.getByRole('dialog')).click()
    assert.equal((await (await ctx.request.get(base+'/api/nas/status')).json()).job,null)
    await btn('转存到 NAS',nas).click()
    await btn('确认转存',p.getByRole('dialog')).click()
    await p.locator('.nx-nas[data-phase="done"]').waitFor()
    assert((await nas.innerText()).includes('回读校验一致'))
    assert(/SHA-256 · [0-9a-f]{64}/.test(await nas.innerText()))
    await nas.scrollIntoViewIfNeeded()
    await checkWidth('NAS mobile')
    await p.setViewportSize({width:1320,height:820})
    await nas.scrollIntoViewIfNeeded()
    await snap('nas')
    await btn('重新核对',nas).click()
    await btn('确认转存',p.getByRole('dialog')).click()
    await nas.getByText('已有副本与本机一致，未重复写入。').waitFor()
    console.log('PASS 6 · NAS settings, explicit user confirmation, verification, duplicate handling')
    for(const role of ['综合管理','销售']){
      const c=await browser.newContext({viewport:{width:1366,height:870},locale:'zh-CN',reducedMotion:'reduce'})
      const a=await c.newPage()
      a.on('pageerror',e=>errors.push(e.message))
      a.on('request',r=>{const x=new URL(r.url());if(x.pathname.startsWith('/api/nas/')||x.pathname.includes('BossHome-')||x.origin!==base&&/^http/.test(x.protocol))errors.push('unexpected role request')})
      await a.goto(base+'/#/home')
      await a.getByTitle('以'+role+'身份进入').click()
      await a.locator('.nx-metrics').waitFor()
      assert.equal(await a.locator('.mg-hub').count(),0)
      assert.deepEqual((await a.locator('.nx-metric-top').allTextContents()),['客户总数','在办项目','待回款金额','待交付'])
      assert.equal(await a.locator('.nx-home-tabs button').count(),4)
      assert.equal(await a.locator('.nx-home-drop').count(),1)
      if(process.env.NEXUS_RESEARCH_TEST_SCREENSHOTS==='1')await a.screenshot({path:path.join(folder,role+'.png')})
      await a.goto(base+'/#/settings')
      await a.getByRole('heading',{name:'设置与备份',exact:true}).first().waitFor()
      assert.equal(await a.locator('.nx-nas,.nx-backups').count(),0)
      await c.close()
    }
    assert.deepEqual(errors,[])
    console.log('PASS 7 · prior employee views, no executive chunk, no external calls or script errors')
  }catch(e){
    console.error('Stopped at',new URL(p.url()).hash,errors)
    await snap('failure')
    throw e
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)})
