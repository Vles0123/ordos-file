'use strict'
const {assert,active,button,main,modal,drawer,snap,passed,account,nav,close,fileId}=require('./harness.cjs')
const {answer,checkComparison}=require('./files.cjs')

async function logo(dialog) {
 const mark=dialog.locator('.nx-r-logo img')
 await mark.waitFor({state:'attached'})
 const image=await mark.evaluate(async img=>{
   await img.decode()
   const frame=img.parentElement
   const names=frame.getAnimations({subtree:true}).map(a=>a.animationName)
   return {width:img.naturalWidth,height:img.naturalHeight,names}
 })
 assert(image.width>0&&image.height>0&&image.names.length>=1,'Dissolve logo is missing')
 await dialog.locator('.nx-reveal-content').waitFor({state:'visible'})
 await dialog.locator('.nx-r-logo').waitFor({state:'hidden'})
 await dialog.locator('.nx-message').evaluate(el=>Promise.all(el.getAnimations().map(a=>a.finished)).then(()=>null))
}
async function openCard(p,theme,animated=false) {
 active(p)
 const toggle=button(p,'打开导航')
 if(await toggle.isVisible()&&!await p.locator('.nx-mobile-open').count())await toggle.click()
 await p.locator('.nx-side .nx-lab-btn').click()
 const dialog=p.getByRole('dialog',{name:'工作卡片演示'})
 await dialog.waitFor()
 if(animated)await logo(dialog)
 const tab=button(dialog,theme)
 await tab.click()
 assert.equal(await tab.getAttribute('aria-pressed'),'true')
 assert((await dialog.innerText()).includes(theme==='飞书卡片'?'卡片为本地演示':'企业微信卡片仅供预览'))
 assert((await dialog.locator('.nx-r-file').innerText()).includes('第二批交付清单.pdf'))
 assert((await dialog.locator('.nx-r-file').innerText()).includes('V3'))
 assert((await dialog.locator('.nx-r-proof').innerText()).includes('V2'))
 return dialog
}
async function card(p,sample) {
 for(const [theme,shot] of [['飞书卡片','14-lark'],['企业微信卡片','15-wx']]){
   const animated=theme==='飞书卡片'
   if(animated)await p.emulateMedia({reducedMotion:'no-preference'})
   const dialog=await openCard(p,theme,animated)
   if(animated){
     const original=await dialog.elementHandle()
     await button(dialog,'重播').click()
     await original.waitForElementState('hidden')
     await logo(dialog)
     await original.dispose()
   }
   await snap(p,shot)
   if(animated)await p.emulateMedia({reducedMotion:'reduce'})
   await button(dialog,'对比 V2 和 V3').click()
   await dialog.waitFor({state:'detached'})
   await checkComparison(p,sample.v2,sample.v3)
   await close(p)
 }
 const card=await openCard(p,'飞书卡片')
 await button(card,'发件凭证').click()
 await main(p).locator('.biz-evidence').waitFor()
 assert.equal(new URL(p.url()).hash,'#/deliveries/'+sample.delivery.id)
 passed('双工作卡片','飞书图标加载、溶解动画和重播正常。飞书与企业微信两种原型均可从卡片进入留档 V2 与最新 V3 的正文对比，发件凭证可打开对应的第二批交付。')
}
async function checkWidth(p,name) {
 const size=await p.evaluate(async()=>{
   await document.fonts.ready
   await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))
   const root=document.documentElement
   const width=root.clientWidth
   const list=[...document.querySelectorAll('main.nx-main,header.nx-bar,.nx-dialog,.nx-reveal,.nx-reveal-content,.nx-message,.nx-file-drawer')]
   const overflow=list.flatMap(el=>{
     const r=el.getBoundingClientRect()
     if(!r.width)return []
     if(r.left< -1||r.right>width+1||el.scrollWidth>el.clientWidth+1)
       return [{el:el.className,left:r.left,right:r.right,actual:el.clientWidth,required:el.scrollWidth}]
     return []
   })
   return {width,body:document.body.scrollWidth,page:root.scrollWidth,overflow}
 })
 assert.deepEqual(size,{width:375,body:375,page:375,overflow:[]},'375px viewport: '+name+' '+JSON.stringify(size))
}
async function mobile(browser,sample) {
 const {p}=await account(browser,'boss',true)
 try {
   await checkWidth(p,'首页')
   await snap(p,'16-mobile-home')
   const box=await answer(p,'去年第二批')
   await checkWidth(p,'搜索结果')
   await snap(p,'17-mobile-search')
   await button(box,'查看留档 V2').click()
   await fileId(p,sample.v2.id)
   await drawer(p).getByLabel('原件第 1 页').waitFor()
   await checkWidth(p,'PDF')
   await snap(p,'18-mobile-pdf')
   await close(p)
   await button(box,'与 V3 对比').click()
   await checkComparison(p,sample.v2,sample.v3)
   await checkWidth(p,'版本对比')
   await snap(p,'19-mobile-diff')
   await close(p)
   for(const label of ['文件库','内部传阅','归档箱','审计日志','设置与备份','关系图谱']){
     await nav(p,label)
     await checkWidth(p,label)
     if(label==='文件库'){
       await button(main(p),'上传文件').click()
       await modal(p).waitFor()
       await checkWidth(p,'上传文件')
       await snap(p,'20-mobile-upload')
       await close(p)
     }
   }
   const card=await openCard(p,'企业微信卡片')
   await checkWidth(p,'工作卡片')
   await snap(p,'21-mobile-card')
   await button(card,'对比 V2 和 V3').click()
   await checkComparison(p,sample.v2,sample.v3)
   await checkWidth(p,'卡片对比')
   await close(p)
   passed('375 像素窄屏','在 375 × 812 触控视口下检查首页、搜索、PDF、差异、文件库、上传、传阅、归档、审计、设置、图谱和卡片，页面与主弹层均无横向溢出，卡片版号仍可对比。')
 }catch(e){
   await snap(p,'mobile-failure')
   throw e
 }finally{await p.context().close()}
}
module.exports={card,mobile}
