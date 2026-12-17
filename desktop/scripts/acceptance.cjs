/* Optional integration test. Run against an isolated, local demo server only.
   Usage: node scripts/acceptance.cjs <desktop-binary> <server-python> <work-dir>
   Set PLAYWRIGHT_MODULE / CHROME_BIN to the local installation, if needed.
*/
const fs=require("node:fs"),path=require("node:path"),net=require("node:net");
const {once}=require("node:events"),{spawn,execFileSync}=require("node:child_process"),assert=require("node:assert/strict");
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||"playwright");
const [desk,python,work]=process.argv.slice(2).map(p=>path.resolve(p));
const base=fs.mkdtempSync(path.join(work,"nexus-e2e-"));
const serverDir=path.resolve(__dirname,"../..");
const sleep=n=>new Promise(r=>setTimeout(r,n));
const project="p-qinghe";
const folder=path.join(base,"青禾-工作资料");
let api,server,proc,browser,page,cookie,port;
const browserErrors=[];
async function stop(child){
 if(!child||child.exitCode!==null||child.signalCode!==null)return;
 child.kill("SIGTERM");
 await Promise.race([once(child,"exit"),sleep(3000).then(()=>{if(child.exitCode===null&&!child.signalCode)child.kill("SIGKILL");})]);
}
async function allocPort(){
 const s=net.createServer();
 s.listen(0,"127.0.0.1");await once(s,"listening");
 const n=s.address().port;s.close();await once(s,"close");return n;
}
async function startServer(){
 const h=fs.openSync(path.join(base,"server.log"),"a");
 server=spawn(python,["-B","-m","uvicorn","server.main:app","--host","127.0.0.1","--port",String(port)],{
  cwd:serverDir,env:{...Object.fromEntries(Object.entries(process.env).filter(([k])=>!k.startsWith("NEXUS_"))),NEXUS_DATA_DIR:path.join(base,"demo"),NEXUS_DEMO:"1",NEXUS_MAIL_MODE:"local",NEXUS_AI_ENABLED:"0",NEXUS_SECURE_COOKIES:"0"},
  stdio:["ignore",h,h]});
 fs.closeSync(h);
 for(let n=0;n<150;n++){
  if(server.exitCode!==null)throw new Error("server exit: "+server.exitCode);
  try{const resp=await fetch(api+"/health");if(resp.ok){const h=await resp.json();if(h.demo&&h.app==="nexus"&&h.version.startsWith("1.3."))return;}}catch(_){}
  await sleep(100);
 }
 throw new Error("server is not ready");
}
async function serverCall(route,data){
 const headers={"X-Nexus":"1"};
 if(cookie)headers.Cookie=cookie;
 if(data&&!(data instanceof FormData)){headers["Content-Type"]="application/json";data=JSON.stringify(data);}
 const response=await fetch(api+route,{method:data?"POST":"GET",headers,body:data});
 if(response.headers.has("set-cookie"))cookie=response.headers.get("set-cookie").split(";")[0];
 const result=await response.json();assert.ok(response.ok,route+": "+JSON.stringify(result.detail));return result;
}
async function startDesk(){
 proc=spawn(desk,["--no-open"],{cwd:base,env:{...process.env,NEXUS_DESK_13_HOME:path.join(base,"state")},stdio:["ignore","pipe","inherit"]});
 let buf="";
 for await(const chunk of proc.stdout){
  buf+=chunk;
  const match=buf.match(/http:\/\/127\.0\.0\.1:\d+\/#\w{64}/);
  if(match)return match[0];
 }
 throw new Error("desktop exit");
}
function capture(name){return page.screenshot({path:path.join(base,name+".png"),fullPage:true});}
async function waitFor(test,ms=40000){
 for(let i=0;i<ms/200;i++){
  const value=await test();
  if(value)return value;
  await sleep(200);
 }
 throw new Error("UI timeout; "+(await page.locator("body").innerText()).slice(-800));
}
async function versionCount(title){
 const s=await serverCall("/state");
 const docs=s.documents.filter(v=>v.name===title&&v.project_id===project);
 assert.equal(docs.length,1);
 return s.versions.filter(v=>v.document_id===docs[0].id).length;
}
async function main(){
 console.log("Fixtures:",base);
 fs.mkdirSync(path.join(folder,"交付"),{recursive:true});
 fs.mkdirSync(path.join(folder,"密码"));
 fs.writeFileSync(path.join(folder,"密码","明细.txt"),"skipped");
 fs.writeFileSync(path.join(folder,".hidden.md"),"skipped");
 fs.writeFileSync(path.join(folder,"~$交付说明.docx"),"skipped");
 fs.writeFileSync(path.join(folder,"空白.txt"),"");
 fs.writeFileSync(path.join(base,"outside.txt"),"outside");
 fs.symlinkSync(path.join(base,"outside.txt"),path.join(folder,"联接.txt"));
 const title="牧场回访记录.md";
 const f=path.join(folder,title);
 fs.writeFileSync(f,"# 青禾牧场回访\n这是虚构测试文件，首批 5 吨。");
 fs.writeFileSync(path.join(folder,"交付","到货清单.txt"),"模拟到货验收，一式两份。");
 fs.writeFileSync(path.join(folder,"抽检记录.csv"),"序号,批次,重量\n"+"12,20260616,225\n".repeat(155000));
 port=await allocPort();api="http://127.0.0.1:"+port+"/api";await startServer();
 await serverCall("/login",{username:"sales",password:"Sales@2026"});
 const link=await startDesk();
 browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_BIN||undefined,args:["--disable-background-networking","--disable-component-update","--disable-sync","--no-first-run"]});
 page=await browser.newPage({viewport:{width:990,height:708},locale:"zh-CN",colorScheme:"light"});
 await page.route("**/*",route=>{
  if(route.request().url().startsWith(new URL(link).origin+"/"))return route.continue();
  browserErrors.push("external request");return route.abort();
 });
 page.on("pageerror",e=>browserErrors.push(e.message));
 page.on("console",m=>{if(m.type()==="error"&&!m.text().includes("Failed to load resource"))browserErrors.push(m.text());});
 page.setDefaultTimeout(12000);
 await page.goto(link);
 await page.locator('body[data-ready="1"]').waitFor();
 assert.equal(new URL(page.url()).hash,"");
 assert.equal(await page.inputValue("#endpoint"),"http://127.0.0.1:18738");
 await capture("01-login");
 await page.fill("#endpoint",api.slice(0,-4));
 await page.fill("#username","sales");
 await page.fill("#password","Sales@2026");
 await page.click("#connect");await page.locator("#setup").waitFor();
 await capture("02-setup");
 await page.selectOption("#project",project);
 await page.fill("#path",folder);
 await page.selectOption("#speed","256");
 await page.click("#preview-btn");await page.locator("#review").waitFor();
 assert.match(await page.innerText("#scope-count"),/^3 个文件/);
 assert.match(await page.innerText("#scope-skip"),/^已跳过 5 项/);
 assert.equal(await page.isDisabled("#start"),true);
 const untouched=await serverCall("/state");
 assert.equal(untouched.documents.filter(d=>d.name===title).length,0);
 await page.click("#inspect");
 await page.locator("#scope-results .sample").first().waitFor();
 assert.equal(await page.locator("#scope-results .sample").count(),3);
 await page.fill("#scope-query","交付");
 await waitFor(async()=>await page.locator("#scope-results .sample").count()===1);
 await capture("03-scope");await page.click("#close-scope");
 await page.check("#confirm");await capture("03-review");
 await page.click("#start");await page.locator("#task").waitFor();
 console.log("Login / preview / explicit consent / skipped entries OK");
 await waitFor(async()=>(await page.locator("progress").count())>0 && (await page.locator("progress").first().evaluate(el=>el.value))>0);
 await capture("04-progress");
 await page.click("#pause");await page.locator("#resume").waitFor();
 assert.equal(await page.innerText("#phase"),"已暂停");await capture("05-paused");
 const spool=path.join(base,"demo/staging");
 const partial=fs.readdirSync(spool).find(name=>name.startsWith("sync-"));
 assert.ok(partial);
 const n=fs.statSync(path.join(spool,partial)).size;
 await sleep(1400);assert.equal(fs.statSync(path.join(spool,partial)).size,n);
 await page.click("#resume");
 await waitFor(async()=>await page.innerText("#synced")==="3");
 await capture("06-synced");
 assert.equal(await versionCount(title),1);
 console.log("Rate limit / pause-drain / resume / version 1 OK; interrupted after",n,"bytes");
 fs.writeFileSync(f+".tmp","# 青禾牧场回访\n第二次保存。");
 fs.renameSync(f+".tmp",f);
 await waitFor(async()=>await versionCount(title)===2);
 await waitFor(async()=>await page.innerText("#synced")==="3");
 const second=fs.readFileSync(f);
 fs.writeFileSync(f,second);await sleep(11300);
 assert.equal(await versionCount(title),2);
 console.log("Atomic save / identical bytes deduplication OK");
 const projectState=await serverCall("/state");
 const doc=projectState.documents.find(x=>x.name===title);
 const data=new FormData();
 data.append("file",new Blob(["另一位同事的版本"],{type:"text/markdown"}),title);
 data.append("document_id",doc.id);data.append("project_id",project);
 await serverCall("/files",data);
 fs.writeFileSync(f,"# 青禾牧场回访\n第三次保存，另有远端版本。");
 await waitFor(async()=>await page.locator(".file-label.conflict").count()===1);
 assert.equal(await versionCount(title),3);
 await capture("07-conflict");await page.getByText("处理冲突",{exact:true}).click();
 await page.click("#accept");await waitFor(async()=>await versionCount(title)===4);
 await waitFor(async()=>await page.innerText("#synced")==="3");
 console.log("Remote conflict / explicit version append OK");
 await stop(server);
 fs.writeFileSync(f,"# 青禾牧场回访\n断网期间再保存。");
 await waitFor(async()=>await page.isVisible("#fault"));
 await capture("08-offline");await startServer();
 await waitFor(async()=>await versionCount(title)===5);
 await waitFor(async()=>await page.innerText("#synced")==="3");
 console.log("Server outage and automatic recovery OK");
 fs.unlinkSync(f);
 await waitFor(async()=>await page.innerText("#synced")==="2");
 assert.equal(await versionCount(title),5);
 await page.setViewportSize({width:375,height:790});
 await capture("09-small");
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 await page.setViewportSize({width:990,height:708});
 await page.locator('[data-action="stop"]').click();
 await page.click("#accept");await page.locator("#setup").waitFor();
 const demoFolder=path.join(base,"示例工作目录");
 fs.cpSync(process.env.NEXUS_SAMPLE_DIR||path.resolve(__dirname,"../示例工作目录"),demoFolder,{recursive:true});
 const sample="青禾牧场到货计划.docx";
 await page.selectOption("#project",project);await page.fill("#path",demoFolder);
 await page.click("#preview-btn");await page.locator("#review").waitFor();
 assert.match(await page.innerText("#scope-count"),/^3 个文件/);
 await page.check("#confirm");await page.click("#start");
 await page.locator("#task").waitFor();
 await waitFor(async()=>await page.innerText("#synced")==="3");
 const initial=await serverCall("/state");
 const doc1=initial.documents.find(v=>v.name===sample&&v.project_id===project);
 assert.ok(doc1);
 const first=await serverCall("/versions/"+doc1.latest_version_id+"/content");
 assert.ok(first.text.includes("周三上午")&&first.summary.includes("周三上午"));
 execFileSync(python,["-B","-c",[
   "from zipfile import ZipFile,ZIP_DEFLATED",
   "from pathlib import Path",
   "import sys",
   "p=Path(sys.argv[1]);q=p.with_suffix('.tmp')",
   "with ZipFile(p) as src, ZipFile(q, 'w', ZIP_DEFLATED) as dst:",
   " for k in src.namelist():",
   "  raw=src.read(k)",
   "  if k=='word/document.xml':raw=raw.replace('周三上午'.encode(),'周三下午'.encode())",
   "  dst.writestr(k,raw)",
   "q.replace(p)"
 ].join("\n"),path.join(demoFolder,sample)]);
 await waitFor(async()=>await versionCount(sample)===2);
 const edited=await serverCall("/state");
 const doc2=edited.documents.find(v=>v.id===doc1.id);
 const secondVersion=await serverCall("/versions/"+doc2.latest_version_id+"/content");
 assert.ok(secondVersion.text.includes("周三下午")&&secondVersion.summary.includes("周三下午"));
 assert.ok((await serverCall("/versions/"+doc1.latest_version_id+"/content")).text.includes("周三上午"));
 await waitFor(async()=>await page.innerText("#synced")==="3");
 await capture("10-docx-V2");
 console.log("Packaged DOCX / CSV / TXT automatic collection and V1 + V2 extraction OK");
 await serverCall("/login",{username:"boss",password:"Boss@2026"});
 await serverCall("/archive",{entity:"projects",id:project,archived:true,reason:"本地集成测试归档"});
 fs.writeFileSync(path.join(demoFolder,"归档后不得上传.txt"),"mock");
 await waitFor(async()=>await page.innerText("#phase")==="已暂停");
 assert.match(await page.innerText("#fault"),/归档/);
 assert.equal((await serverCall("/state")).documents.some(v=>v.name==="归档后不得上传.txt"),false);
 await capture("11-archived");
 console.log("Project archive stops further transfers OK");
 await page.locator('[data-action="stop"]').click();
 await page.click("#accept");await page.locator("#setup").waitFor();
 await page.locator('[data-action="logout"]').click();await page.locator("#login").waitFor();
 await page.locator('#login [data-action="quit"]').click();await page.locator("#closed").waitFor();
 const records=fs.readdirSync(path.join(base,"state/index")).map(file=>fs.readFileSync(path.join(base,"state/index",file),"utf-8")).join();
 assert.equal(/青禾|Sales@2026|127\.0\.0\.1/.test(records),false);
 assert.deepEqual(browserErrors,[]);
 console.log("Delete-local-only / narrow layout / stop / logout / quit / index privacy OK");
 console.log("NEXUS_DESKTOP_13_E2E_PASS");
}
main().catch(async err=>{
 process.exitCode=1;
 if(page)await capture("failure").catch(()=>{});
 console.error(String(err).replace(/#[a-z0-9]{64}/g,"#[omitted]"));
}).finally(async()=>{if(browser)await browser.close();await stop(proc);await stop(server);});
