"use strict";
(() => {
 const $ = id => document.getElementById(id);
 const txt = (id,text) => { const el=$(id); if(el.textContent!==String(text)) el.textContent=text; };
 const hide = (id,hidden=true) => {$(id).hidden=hidden;};
 const tokenName = "nexus-local";
 let bearer = location.hash.slice(1);
 try {
   if (bearer) sessionStorage.setItem(tokenName,bearer);
   else bearer = sessionStorage.getItem(tokenName)||"";
 } catch (_) { /* The native view can run without persistent browser storage. */ }
 if (location.hash) history.replaceState(null,"","/");
 let state, preview, ending=false, busy=false, sequence=0, warningTimer, failures=0;
 let lastList="",lastProjects="",modalAction;
 const sizes = ["B","KiB","MiB","GiB","TiB"];
 function bytes(n) {
   let k=0;
   while(n>=1024&&k<sizes.length-1){n/=1024;k++;}
   return n.toLocaleString("zh-CN",{maximumFractionDigits:k?1:0})+" "+sizes[k];
 }
 const date = ms => new Date(ms).toLocaleTimeString("zh-CN",{hour12:false});
 const escapeLabel=s=>s.replace(/[\u202a-\u202e\u2066-\u2069]/g,"");
 function toast(text,problem=false) {
   txt("toast-text",text);
   $("toast").classList.toggle("problem",problem);
   hide("toast",false);
   clearTimeout(warningTimer);
   warningTimer=setTimeout(()=>hide("toast"),problem?9000:4000);
 }
 function icon(name){
   const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
   const use=document.createElementNS(svg.namespaceURI,"use");
   use.setAttribute("href","#i-"+name);svg.append(use);svg.setAttribute("aria-hidden","true");
   return svg;
 }
 function node(tag,cls,text) {
   const e=document.createElement(tag);
   if(cls)e.className=cls;
   if(text!==undefined)e.textContent=text;
   return e;
 }
 function closed(title,body) {
   ending=true;
   if($("modal").open)$("modal").close();
   if($("scope-dialog").open)$("scope-dialog").close();
   hide("desk");hide("login");hide("toast");hide("closed",false);
   if(title)txt("closed-title",title); if(body)txt("closed-body",body);
   try{sessionStorage.removeItem(tokenName);}catch(_){}
   bearer=""; $("password").value="";
 }
 async function api(action,data) {
   const write=data!==undefined;
   const headers={Authorization:"Bearer "+bearer};
   if(write)headers["Content-Type"]="application/json";
   const res=await fetch("/local/"+action,{method:write?"POST":"GET",headers,body:write?JSON.stringify(data):undefined,credentials:"omit",cache:"no-store",redirect:"error"});
   const body=await res.json();
   if(!res.ok){
     if(res.status===403)closed("需要重新打开助手",body.detail);
     throw new Error(body.detail||"请求未完成");
   }
   failures=0;
   return body;
 }
 function question(title,message,ok,action,danger=false) {
   txt("modal-title",title);txt("modal-body",message);txt("accept",ok);
   $("accept").classList.toggle("danger",danger);
   modalAction=action;$("modal").showModal();$("cancel").focus();
 }
 $("cancel").onclick=()=>$("modal").close();
 $("accept").onclick=()=>{const fn=modalAction;$("modal").close();fn?.();};
 $("dismiss").onclick=()=>hide("toast");
 let pageNumber=1,lookup=0,queryTimer;
 async function inspect(idx) {
   if(!preview)return;
   const current=++lookup;
   try {
     const page=await api("inspect",{token:preview.token,query:$("scope-query").value,page:idx});
     if(current!==lookup||!preview)return;
     pageNumber=page.page;
     const rows=$("scope-results");rows.replaceChildren();
     for(const file of page.files){
       const row=node("div","sample");
       row.append(icon("file"),node("span","",escapeLabel(file.path)),node("small","",bytes(file.size)));
       rows.append(row);
     }
     if(!page.count)rows.append(node("div","hint","未找到符合筛选条件的文件。"));
     rows.scrollTop=0;
     txt("page-text",page.count+" 个文件 · 第 "+page.page+" / "+page.pages+" 页");
     $("page-back").disabled=page.page<=1;
     $("page-next").disabled=page.page>=page.pages;
   } catch(err){
     $("scope-dialog").close();toast(err.message,true);
   }
 }
 $("inspect").onclick=()=>{
   if(!preview)return;
   const reasons=Object.entries(preview.skip_reasons||{}).map(([key,n])=>key+" "+n+" 项");
   if(preview.oversize)reasons.push("超限 "+preview.oversize+" 个");
   if(preview.unreadable)reasons.push("无法读取 "+preview.unreadable+" 项");
   txt("skip-reasons",reasons.length?"已排除 · "+reasons.join("，"):"当前没有跳过的条目。");
   $("scope-query").value="";$("scope-results").replaceChildren();
   $("scope-dialog").showModal();$("scope-query").focus();inspect(1);
 };
 $("close-scope").onclick=()=>$("scope-dialog").close();
 $("scope-query").oninput=()=>{clearTimeout(queryTimer);queryTimer=setTimeout(()=>inspect(1),180);};
 $("page-back").onclick=()=>inspect(pageNumber-1);
 $("page-next").onclick=()=>inspect(pageNumber+1);
 function clearPreview() {
   if($("scope-dialog").open)$("scope-dialog").close();
   $("scope-results").replaceChildren();$("scope-query").value="";
   clearTimeout(queryTimer);lookup++;
   preview=null;hide("confirmed-path");txt("confirmed-path","");hide("scope-intro",false);hide("review");
   $("confirm").checked=false;$("start").disabled=true;
   $("preview-btn").disabled=!$("project").value||!$("path").value.trim();
   $("samples").replaceChildren();
 }
 function skipText(p){
   let s="已跳过 "+p.skipped+" 项";
   if(p.oversize)s+=" · 超限 "+p.oversize+" 个";
   if(p.unreadable)s+=" · 无法读取 "+p.unreadable+" 项";
   return s;
 }
 function review(p) {
   preview=p;
   $("path").value=p.path;txt("confirmed-path",p.path);hide("confirmed-path",false);
   $("confirm").checked=false;$("start").disabled=true;
   hide("scope-intro");hide("review",false);$("formats").open=false;
   txt("scope-count",p.files+" 个文件 · "+bytes(p.size));
   txt("scope-skip",skipText(p)+(p.files>p.sample.length?" · 下方列出前 "+p.sample.length+" 个":""));
   const rows=$("samples");
   rows.replaceChildren();
   for(const f of p.sample){
     const row=node("div","sample"),label=node("span","",escapeLabel(f.path));
     label.title=label.textContent;
     row.append(icon("file"),label,node("small","",bytes(f.size)));rows.append(row);
   }
   if(p.files===0)rows.append(node("p","hint","暂无符合条件的文件，可以先开启，稍后在目录中保存文件。"));
   if(window.innerWidth<=670)$("review").scrollIntoView({block:"start"});
 }
 function setProjects(projects,force) {
   const serialized=JSON.stringify(projects);
   if(force||lastProjects!==serialized){
     lastProjects=serialized;
     const select=$("project"),prev=select.value;
     select.replaceChildren(new Option(projects.length?"选择接收文件的项目":"暂无可用项目",""));
     for(const p of projects){
       const option=new Option(escapeLabel(p.customer+" · "+p.title),p.id);
       option.title=option.text;
       select.add(option);
     }
     if(projects.some(p=>p.id===prev))select.value=prev;
     select.disabled=projects.length===0;hide("empty-projects",!!projects.length);
     clearPreview();
   }
 }
 const labels={waiting:"等待稳定",checking:"校验中",uploading:"归集中",retry:"等待重试",error:"失败",conflict:"版本冲突",synced:"已归集"};
 function listing(report){
   const serial=JSON.stringify([report.paused,report.listing]);
   if(lastList===serial)return;
   lastList=serial;
   const frag=document.createDocumentFragment();
   for(const f of report.listing){
     const row=node("div","file"),status=node("div","file-status");
     let kind="doc";
     if(/\.(xlsx?|csv|tsv|ods|et)$/i.test(f.path))kind="sheet";
     else if(/\.(heic|tiff?|png|jpe?g|bmp|gif|webp)$/i.test(f.path))kind="pic";
     else if(/\.(pdf|ofd)$/i.test(f.path))kind="pdf";
     const badge=node("div","file-icon "+kind);badge.append(icon("file"));
     const filename=node("b","",escapeLabel(f.path));filename.title=filename.textContent;
     status.append(filename);
     const detail=f.state==="synced"?"V"+f.version+" · "+date(f.updated):f.detail;
     status.append(node("small","",detail));
     if(f.state==="uploading"){
       const progress=node("progress");progress.max=f.size;progress.value=f.sent;
       progress.setAttribute("aria-label","传输进度");status.append(progress);
     }
     const label=f.state==="uploading"?Math.floor(100*f.sent/f.size)+"%":labels[f.state];
     row.append(badge,status,node("span","file-size",bytes(f.size)),node("span","file-label "+f.state,label));
     if(["conflict","error","retry"].includes(f.state)){
       const force=f.state==="conflict";
       const retry=node("button","text accent",force?"处理冲突":"重试");
       retry.disabled=report.paused;
       retry.onclick=()=>{
         if(force)question("将本机文件归为新版本？",escapeLabel(f.path)+"\n"+f.detail+"。请先在业务端核对，确认后会新增版本，已有版本都会保留。","确认新增",()=>command("retry",{id:f.id,force:true}));
         else command("retry",{id:f.id});
       };
       row.append(retry);
     }
     frag.append(row);
   }
   $("rows").replaceChildren(frag);
   hide("no-files",!!report.listing.length);
 }
 function running(r) {
   const active=!r.paused&&!r.error;
   $("phase").className="pill "+(active?"on":r.error?"warn":"");
   txt("phase",r.paused?"已暂停":r.error?"连接异常":"运行中");
   let hint;
   if(state.manual)hint="已在终端启动。点击「退出助手」或在终端按 Ctrl+C 可停止归集。";
   else if(state.native)hint="关闭窗口后继续归集，可从菜单栏的「脉络 1.3」重新打开。";
   else if(state.os==="windows")hint="关闭页面后继续归集，可从系统托盘重新打开。";
   else hint="请保留此页面。关闭后约 3 分钟自动退出，也可以立即退出助手。";
   if(r.paused)hint="已停止扫描和传输，继续时会重新核对文件。";
   txt("task-hint",hint);
   hide("pause",r.paused);hide("resume",!r.paused);
   hide("fault",!r.error);txt("fault",r.error);
   $("refresh").disabled=r.paused;
   txt("task-path",escapeLabel(r.folder));$("task-path").title=$("task-path").textContent;
   txt("task-project",escapeLabel(r.project.title));txt("task-customer",escapeLabel(r.project.customer));
   $("task-customer").title=$("task-customer").textContent;
   txt("synced",r.synced);txt("pending",r.pending);txt("issues",r.issues);
   $("issues").classList.toggle("attention",r.issues>0);
   txt("bytes",bytes(r.synced_size));
   if(document.activeElement!==$("rate"))$("rate").value=String(r.kbps);
   txt("last",r.last_scan?"最近检查 "+date(r.last_scan):"等待首次检查");
   txt("no-files",!r.last_scan?"等待首次检查":"等待工作目录中出现符合条件的文件");
   txt("skip",skipText(r.stats));txt("showing",r.stats.files>r.listing.length?"仅显示前 100 项，待处理优先":"共 "+r.stats.files+" 个文件");
   listing(r);
 }
 function render(next) {
   const old=state;
   state=next;
   hide("login",!!state.user);hide("desk",!state.user);
   if(!state.user){
     if(old?.user){
       $("username").value="";$("path").value="";$("project").value="";
       $("rows").replaceChildren(); $("project").replaceChildren();lastProjects="";lastList="";clearPreview();
       $("password").type="password"; $("reveal").replaceChildren(icon("eye"));
       $("reveal").setAttribute("aria-label","显示密码");$("reveal").setAttribute("aria-pressed","false");
     }
     return;
   }
   const signedIn=old?.user?.id===state.user.id;
   hide("demo",!state.demo);
   txt("user",state.user.name);txt("avatar",Array.from(state.user.name||"脉")[0]);
   txt("connected","已连接 · "+state.endpoint);$("connected").title=state.endpoint;
   hide("setup",!!state.report);hide("task",!state.report);
   if(state.report){
     if(!old?.report){window.scrollTo(0,0);clearPreview();lastList="";}
     running(state.report);
   } else {
     if(!signedIn||old?.report)window.scrollTo(0,0);
     hide("choose",!state.picker);
     txt("extensions","单个文件 ≤ "+state.max_file_mb+" MiB。支持 "+state.extensions.map(e=>e.slice(1).toUpperCase()).join("、")+"。");
     setProjects(state.projects,!signedIn||!!old?.report);
   }
 }
 async function command(action,data={}) {
   if(busy||ending)return;
   busy=true;sequence++;
   const control=document.querySelector('[data-action="'+action+'"]');
   const preserve=control?.disabled;
   if(control)control.disabled=true;
   if(action==="login"){$("connect").disabled=true;txt("connect","正在连接…");}
   if(action==="preview"||action==="start"){
     $("project").disabled=true;$("path").readOnly=true;$("choose").disabled=true;
   }
   try{
     const result=await api(action,data);
     if(action==="choose"){
       if(result.path){$("path").value=result.path;clearPreview();}
     } else if(action==="preview"){review(result);}
     else if(action==="quit"){closed();}
     else {
       if(action==="projects")clearPreview();
       render(result);
       const notice={stop:"归集已停止，项目和本地文件都已保留",refresh:"已请求立即检查",limit:"上传限速已更新",projects:"已刷新项目",retry:"已安排重新检查"};
       if(notice[action])toast(notice[action]);
     }
   }catch(error){
     if(!ending)toast(error instanceof TypeError?"无法连接到本机助手，请确认助手正在运行":error.message,true);
     if(action==="limit"&&state?.report)$("rate").value=state.report.kbps;
   }finally{
     if(control)control.disabled=!!preserve;
     if(action==="login"){$("connect").disabled=false;$("connect").replaceChildren("登录并设置归集",icon("next"));$("password").value="";}
     if(action==="preview"||action==="start"){
       $("project").disabled=!state?.projects.length;$("path").readOnly=false;$("choose").disabled=false;
       $("start").disabled=!preview||!$("confirm").checked;
     }
     busy=false;
   }
 }
 async function refresh(){
   if(ending||busy)return;
   const seq=++sequence;
   try{
     const result=await api("state");
     if(ending||busy||seq!==sequence)return;
     render(result);document.body.dataset.ready="1";
   }catch(err){
     if(ending||seq!==sequence)return;
     if(++failures>=3)closed("无法连接本机助手","请从菜单栏或系统托盘重新打开界面，或确认助手是否仍在运行。");
   }
 }
 $("endpoint").oninput=()=>{
   $("allow-lan").checked=false;
   const value=$("endpoint").value.trim();
   const show=/^http:\/\/(?!localhost(?:[:/]|$)|127\.|\[::1\])/i.test(value);
   hide("http-note",!show);
 };
 $("reveal").onclick=()=>{
   const show=$("password").type==="password";
   $("password").type=show?"text":"password";
   $("reveal").replaceChildren(icon(show?"eyeoff":"eye"));
   $("reveal").setAttribute("aria-label",show?"隐藏密码":"显示密码");
   $("reveal").setAttribute("aria-pressed",String(show));
 };
 $("login-form").onsubmit=(ev)=>{
   ev.preventDefault();
   command("login",{endpoint:$("endpoint").value.trim(),username:$("username").value,password:$("password").value,allow_lan:$("allow-lan").checked});
 };
 $("path").oninput=clearPreview;$("project").onchange=clearPreview;
 $("confirm").onchange=()=>{$("start").disabled=!preview||!$("confirm").checked;};
 $("rate").replaceChildren(...Array.from($("speed").options,o=>o.cloneNode(true)));
 $("rate").onchange=()=>command("limit",{kbps:Number($("rate").value)});
 document.addEventListener("click",ev=>{
   const btn=ev.target.closest("[data-action]");
   if(!btn||busy||ending)return;
   const action=btn.dataset.action;
   switch(action){
    case "quit":case "logout":case "stop":{
      const name=action==="quit"?"退出助手":action==="logout"?"退出登录":"停止归集";
      if(state?.report)question(name+"？","当前归集任务将停止。本机文件和已归集的版本都会保留，下次开启需要重新选择并确认目录。",name,()=>command(action),true);
      else command(action);
      return;
    }
    case "preview":
      command(action,{path:$("path").value,project_id:$("project").value});
      return;
    case "start":
      if(!preview||!$("confirm").checked)return;
      command(action,{path:preview.path,project_id:$("project").value,token:preview.token,confirmed:true,kbps:Number($("speed").value)});
      return;
    default:command(action);
   }
 });
 if(!bearer){closed("请从桌面助手打开","本机临时地址无效，请用桌面助手重新打开页面。");return;}
 refresh();
 setInterval(refresh,1500);
})();
