'use strict'
// The launcher owns the port, the disposable demo database and the browser downloads.
const {chromium}=require('playwright')
const h=require('./harness.cjs')
const f=require('./files.cjs')
const filing=require('./filing.cjs')
const layout=require('./layout.cjs')
const integrity=require('./integrity.cjs')

async function main(){
 await h.ownership()
 const browser=await chromium.launch({
   executablePath:process.env.CHROME_PATH||undefined,headless:true,downloadsPath:h.tmp
 })
 try {
   const {p,state}=await h.account(browser,'boss')
   const sample=await f.fixture(state)
   await f.application(p,state,sample)
   await f.searchAndFiles(p,sample)
   await f.duplicate(p,sample)
   await filing.authorized(p,sample)
   await f.permissions(browser,sample)
   await f.graph(p,sample)
   const uploaded=await f.versionsAndShare(browser,p)
   await f.archive(p,uploaded)
   await layout.card(p,sample)
   await layout.mobile(browser,sample)
   h.active(p)
   await integrity.audit(p)
   await integrity.backups(browser,p,uploaded)
   await require("./history.cjs")(browser)
   h.assert.equal(h.groups.length,22)
   await h.finish(browser)
 }catch(error){await h.failure();throw error}
 finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1})
