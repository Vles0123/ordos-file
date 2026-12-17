/* Tested exclusively against the private throwaway workspace in run.py. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const base=process.env.NEXUS_INTAKE_TEST_ORIGIN
const proof=process.env.NEXUS_INTAKE_TEST_PROOF
assert(/^http:\/\/127\.0\.0\.1:[1-9]\d{4}$/.test(base) && /^[0-9a-f]{64}$/.test(proof),'Run tests/intake/run.py')
const folder=process.env.NEXUS_INTAKE_TEST_SCREENSHOTS==='1'?path.join(__dirname,'screenshots'):process.env.NEXUS_INTAKE_TEST_TMP
fs.mkdirSync(folder,{recursive:true})
;(async()=>{
 const response=await fetch(base+'/.intake-ownership',{redirect:'error'})
 assert(response.ok && await response.text()===proof,'Isolated demo required')
 const hc=await (await fetch(base+'/api/health')).json()
 assert.deepEqual([hc.demo,hc.app,hc.version],[true,'nexus','1.3.1'])
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true,args:['--disable-background-networking','--no-first-run']})
 let page
 try{
  const ctx=await browser.newContext({viewport:{width:1440,height:950},deviceScaleFactor:2,locale:'zh-CN',timezoneId:'Asia/Shanghai',serviceWorkers:'block'})
  const problems=[];let anonymous=true
  await ctx.route('**/*',r=>{
    const url=r.request().url(),ok=url.startsWith(base+'/')||url.startsWith('blob:'+base+'/')||url.startsWith('data:')
    if(!ok)return r.abort()
    return r.continue()
  })
  page=await ctx.newPage()
  page.on('pageerror',e=>problems.push(e.message))
  page.on('response',r=>{if(anonymous&&r.status()===401&&r.url()===base+'/api/state'){anonymous=false;return}if(r.status()>=400)problems.push([r.status(),r.url().replace(/\/[a-f0-9]{12,}/g,'/…')])})
  page.setDefaultTimeout(10500)
  const el=x=>page.locator(x).first(),btn=(v,n=page)=>n.getByRole('button',{name:v,exact:true}).first()
  const tx=(v,n=page)=>n.getByText(v,{exact:true}).first()
  const shot=async(n,width=1440,height=950)=>{
    await page.setViewportSize({width,height})
    await page.mouse.move(1,1)
    await page.evaluate(async()=>{await document.fonts.ready;await Promise.all([...document.images].map(i=>i.decode().catch(()=>{})));await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))})
    const stats=await page.evaluate(()=>Array.from(document.querySelectorAll('html,.it-grid,.it-content,.it-body,.it-decide,.it-source,.it-file,.it-cols,.it-bottom,.it-invoice,.it-review,.it-choices,.it-incoming,.it-contrast,.it-compose')).filter(e=>e.clientWidth&&(e.scrollWidth>e.clientWidth+1||e.matches('.it-body'))).map(e=>[e.className,e.clientWidth,e.scrollWidth,e.clientHeight,e.scrollHeight]))
    console.log(n,stats.flat().join(','));assert(stats.every(x=>x[1]+1>=x[2]))
    await page.screenshot({path:path.join(folder,n+'.png'),animations:'disabled',caret:'hide'})
  }
  await page.goto(base)
  await page.getByTitle('以老板身份进入').click()
  await el('.nx-home').waitFor(); anonymous=false
  await btn('收件助手').click()
  await el('.it-modal').waitFor()
  const invoice=async()=>{
    await el('.it-contrast').waitFor()
    await el('.it-source canvas').waitFor({state:'visible'})
    assert.equal(await el('.it-delta strong').textContent(),'¥1,620')
    assert.equal(await el('.it-decide select').inputValue(),'p-beimu')
    assert.equal(await el('.it-bind input').isChecked(),false)
    assert((await el('.it-decide .it-invoice').textContent()).includes('129,600'))
    await shot('invoice')
    await shot('invoice-small',1200,754)
    await shot('invoice-phone',390,844)
    await page.setViewportSize({width:1440,height:950})
    await btn('查看清单版本对比').click()
    await page.locator('.nx-file-drawer').waitFor()
    await el('.nx-file-drawer .nx-loading').waitFor({state:'hidden'})
    await tx('版本对比').waitFor()
    await page.keyboard.press('Escape')
    await el('.nx-file-drawer').waitFor({state:'hidden'})
    await el('.it-contrast').waitFor()
  }
  const photo=async()=>{
    await el('.it-photo img').waitFor({timeout:45000})
    assert(await el('.it-decide select').isDisabled())
    assert.equal(await el('.it-decide select').inputValue(),'p-beimu')
    await el('.it-event').waitFor()
    await shot('photo')
    await shot('photo-mobile',390,844)
    await page.setViewportSize({width:1440,height:950})
  }
  {
    await el('.it-compose').waitFor()
    await shot('start')
    await shot('start-mobile',375,775)
    await page.setViewportSize({width:1440,height:950})
    await tx('转发演示发票').click()
    await invoice()
    await el('.it-bind input').check()
    await btn('归档并补存附件').click()
    await btn('核验归档文件').waitFor()
    await btn('核验归档文件').click()
    await el('.nx-file-drawer').waitFor()
    await btn('业务凭证').click()
    await tx('V1 的业务凭证').waitFor()
    await btn('查看原件与转发说明').waitFor()
    await shot('origin')
    await page.keyboard.press('Escape')
    await btn('接收下一份').click()
    await tx('群内交付照').click()
    await photo()
    await btn('暂存',el('.it-bottom')).click()
    await btn('恢复待核对').click()
    await el('.it-append input').fill('北牧牧业，补第二批出库照片')
    // A slow save must not trigger a list refresh with the pre-save revision.
    let saving=false,readsWhileSaving=0
    const delay=async route=>{
      saving=true
      try{
        await new Promise(r=>setTimeout(r,190))
        const response=await route.fetch()
        await route.fulfill({response})
      }finally{saving=false}
    }
    const track=req=>{if(saving&&req.url().startsWith(base+'/api/intake?'))readsWhileSaving++}
    await page.route('**/api/intake/*/review',delay)
    page.on('request',track)
    await btn('补充').click()
    await tx('北牧牧业，补第二批出库照片').waitFor()
    await page.unroute('**/api/intake/*/review',delay)
    page.off('request',track)
    assert.equal(readsWhileSaving,0)
    assert.equal(await page.locator('.it-warning').count(),0)
    // A real subsequent change in a second client must still disable confirmation.
    const pending=await (await ctx.request.get(base+'/api/intake?status=pending&offset=0')).json()
    const original=await (await ctx.request.get(base+'/api/intake/'+pending.items[0].id)).json()
    const remote=await ctx.request.post(base+'/api/intake/'+original.id+'/review',{
      headers:{'X-Nexus':'1'},data:{action:'comment',caption:'另一会话补充的收件信息',revision:original.revision,evidence:original.evidence}})
    assert.equal(remote.status(),200)
    await page.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')))
    await tx('这份材料已更新，请重新核对。').waitFor()
    assert(await btn('确认归档').isDisabled())
    await btn('刷新',el('.it-warning')).click()
    await tx('另一会话补充的收件信息').waitFor()
    await btn('确认归档').click()
    await btn('核验归档文件').waitFor()
    await shot('archived')
    await btn('新收件',el('.it-index')).click()
    await tx('转发演示发票').click()
    await tx('同一项目已有相同文件').waitFor()
    await btn('确认归档').click()
    await page.getByText('已复用项目中相同的原件',{exact:false}).waitFor()
    await btn('新收件',el('.it-index')).click()
    await page.setViewportSize({width:375,height:812})
    await el('input[aria-label="选择收件原件"]').setInputFiles(path.join(__dirname,'../../web/public/intake/invoice.pdf'))
    await el('.it-form .control').fill('这是北牧牧业的发票')
    await btn('开始核对').click()
    await el('.it-contrast').waitFor()
    await btn('确认归档').click()
    await btn('核验归档文件').waitFor()
    await page.getByRole('button',{name:/全部收件/}).click()
    await el('.it-listing').waitFor()
    assert.equal(await page.locator('.it-listing').count(),4)
    await el('.it-listing').click()
    await btn('核验归档文件').waitFor()
  }
  assert.deepEqual(problems,[])
  console.log('PASS workbench / intake / nested file compare / preview / source / mobile','temporary data only')
 }catch(e){
    if(page){console.log((await page.locator('.it-modal').innerText({timeout:1000}).catch(()=>'' )).slice(-440));await page.screenshot({path:path.join(folder,'fault.png')})}
    console.error(String(e).slice(0,650));process.exitCode=1
 }finally{await browser.close()}
})()
