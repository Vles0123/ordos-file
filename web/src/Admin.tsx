import {useState,useEffect,useCallback,type FormEvent} from 'react'
import { ArchiveRestore, ArrowUpFromLine, BadgeCheck, Blocks, Check, ChevronRight, CircleCheck, CloudOff, Cpu,
 Database, Download, FileLock2, FolderSync, HardDrive, Info, KeyRound, Laptop, LockKeyhole, LogOut, MailCheck, RefreshCcw,
 ScrollText, Server, ShieldCheck, Sparkles, UploadCloud, UsersRound, WandSparkles } from 'lucide-react'
import {request,download} from './api'
import type {Desk} from './App'
import {Avatar,Badge,Button,Empty,Field,Modal,PageTitle,Spinner,errMsg,fullTime,sizeText} from './ui'
import {Copy,Picker,RowHead} from './FileBits'
import {roleLabels} from './business/labels'
import NasArchive from './management/NasArchive'
import AuditPage from './Audit'
import './records.css'
import './admin.css'
type Backup={id:string;name:string;size:number;created_at:string;head:string;verified?:boolean;sha256?:string}
type Check={ok:boolean;objects:number;bytes:number;count:number;head:string;created_at:string}
type Tool={mode:'create'|'import'|'check'|'restore';record?:Backup}
function BackupForm({p,tool,close,refresh}:{p:Desk;tool:Tool;close:()=>void;refresh:()=>Promise<void>}){
  const [key,setKey]=useState(''),[repeat,setRepeat]=useState(''),[confirm,setConfirm]=useState(''),[busy,setBusy]=useState(false)
  const [error,setError]=useState(''),[file,setFile]=useState<File>(),[tested,setTested]=useState<Check>()
  const [saved,setSaved]=useState(''),[restored,setRestored]=useState<{safety_complete:boolean}>()
  const {mode,record}=tool,restore=mode==='restore',create=mode==='create',verify=mode==='check'
  async function submit(e:FormEvent){
    e.preventDefault();if(busy)return
    setError('')
    if(key.trim().length<8){setError('备份口令至少需要 8 个字符。');return}
    if(create&&key!==repeat){setError('两次输入的口令不一致。');return}
    if(restore&&confirm!=='恢复'){setError('请准确输入“恢复”');return}
    setBusy(true)
    try{
      if(mode==='import'){
        if(!file)throw new Error('请选择 .nxb 格式的加密备份')
        const form=new FormData();form.set('passphrase',key);form.set('file',file)
        const reply=await request<{id:string}>('/backups/import',form)
        setSaved(reply.id)
      }else if(verify){
        setTested(await request<Check>('/backups/'+record!.id+'/check',{passphrase:key}))
      }else if(restore){
        const reply=await request<{safety_complete:boolean}>('/backups/'+record!.id+'/restore',{passphrase:key,confirm})
        setRestored(reply)
      }else{
        const reply=await request<{id:string}>('/backups',{passphrase:key})
        setSaved(reply.id)
      }
      setKey('');setRepeat('');setConfirm('')
      if(!restore){await refresh().catch(()=>{});await p.refresh().catch(()=>{})}
    }catch(e){setError(errMsg(e))}finally{setBusy(false)}
  }
  const finish=()=>{if(restored)location.replace('/');else if(!busy)close()}
  const labels={create:'创建加密备份',import:'导入备份',restore:'恢复工作区',check:'隔离校验'}
  return <Modal title={labels[mode]} subtitle={record?.name} width={550} onClose={finish} footer={restored?
    <Button variant="primary" onClick={finish}>重新登录</Button>:saved||tested?<><Button onClick={finish}>完成</Button>
      {saved&&<Button icon={Download} variant="primary" onClick={()=>download('/api/backups/'+saved+'/download')}>下载加密包</Button>}</>:<>
      <Button disabled={busy} onClick={finish}>取消</Button>
      <Button loading={busy} disabled={restore&&confirm!=='恢复'} type="submit" form="nx-backup" variant={restore?'danger':'primary'}>{busy?'正在处理':labels[mode]}</Button></>}>
    {tested?<div className="nx-stack">
      <div className="nx-note success" role="status"><CircleCheck size={18}/>隔离恢复校验通过。当前业务数据未被覆盖。</div>
      <div className="nx-line-detail"><span>快照时间</span><b>{fullTime(tested.created_at)}</b></div>
      <div className="nx-line-detail"><span>审计事件</span><b>{tested.count} 条</b></div>
      <div className="nx-line-detail"><span>文件与邮件实体</span><b>{tested.objects} 个 · {sizeText(tested.bytes)}</b></div>
      <div><div className="nx-small">审计末尾摘要</div><div className="nx-hash">{tested.head}</div></div>
    </div>:restored?<div className="nx-stack">
      <div className="nx-note success" role="status"><BadgeCheck size={17}/>工作区已恢复。当前账号密码保留，所有会话需要重新登录。</div>
      <p>{restored.safety_complete?'恢复前的数据已另存为安全备份，使用刚才的恢复口令解密。':'原有数据存在异常，恢复前留存的副本可能不完整。'}</p></div>:
      saved?<div className="nx-stack"><div className="nx-note success" role="status"><Check size={17}/>{create?'加密备份已保存。':'备份已通过校验并导入，当前工作区未被覆盖。'}</div>
        <p>建议把下载的密文和备份口令分开保管，并在另一台设备上做一次隔离校验。</p></div>:
    <form id="nx-backup" className="nx-stack" onSubmit={submit}>
      {restore?<div className="nx-note warn"><Info size={17}/><div><strong>会覆盖当前业务资料，并使所有会话失效。</strong> 系统先校验所选文件，再以相同口令备份当前工作区。登录密码不会从旧备份恢复。</div></div>:
      <div className="nx-note"><ShieldCheck size={17}/>{create?'将业务、原件、留档邮件和审计记录打包加密。账号密码和会话不随包转移。丢失口令后无法解密。':verify?'把快照解密到临时目录，核对数据库、审计链、原件和留档邮件，完成后清理临时内容。':'导入只将通过校验的加密包加入列表。恢复需要单独确认。'}</div>}
      {mode==='import'&&<Picker icon={UploadCloud} disabled={busy} pick={files=>setFile(files[0])} headline={file?file.name:'选择 .nxb 加密备份'} detail={file?sizeText(file.size):'请选用同一环境类型的备份'}/>}
      <Field required label={create?'设置备份口令':'备份口令'}><input className="control" autoComplete="new-password" type="password" minLength={8} maxLength={256} required value={key} disabled={busy} placeholder={create?'至少 8 个字符，建议使用独立的长口令':'请输入创建备份时的口令'} onChange={e=>setKey(e.target.value)}/></Field>
      {create&&<Field required label="再次输入口令"><input className="control" type="password" autoComplete="new-password" required disabled={busy} maxLength={256} value={repeat} onChange={e=>setRepeat(e.target.value)}/></Field>}
      {restore&&<Field required label="输入“恢复”以确认覆盖"><input className="control" autoComplete="off" required disabled={busy} value={confirm} onChange={e=>setConfirm(e.target.value)}/></Field>}
      {busy&&<p className="nx-small">处理时间随数据量变化。请保持页面打开。</p>}
      {error&&<div role="alert" className="nx-error">{error}</div>}
    </form>}
  </Modal>
}
function BackupPanel({p}:{p:Desk}){
  const [items,setItems]=useState<Backup[]>(),[error,setError]=useState(''),[tool,setTool]=useState<Tool>()
  const refresh=useCallback(async()=>{
    setError('')
    try{const reply=await request<{items:Backup[]}>('/backups');setItems(reply.items)}
    catch(e){setError(errMsg(e))}
  },[])
  useEffect(()=>{void refresh()},[refresh])
  return <section className="panel nx-backups">
    <RowHead title="加密备份与恢复">
      <div className="nx-wrap"><Button size="sm" icon={ArrowUpFromLine} onClick={()=>setTool({mode:'import'})}>导入加密包</Button>
      <Button size="sm" icon={FileLock2} variant="primary" onClick={()=>setTool({mode:'create'})}>创建加密备份</Button></div>
    </RowHead>
    <div className="nx-backup-notice"><div className="nx-note"><Info size={16}/>备份默认留在本服务。请把加密包另存到获准使用的异地设备，并单独保管口令。当前没有自动上传云盘。</div></div>
    <NasArchive trial={p.state.config.nas_trial===true} supported={p.state.config.nas_api===true} items={items}/>
    {error?<div className="nx-error nx-between">{error}<Button size="sm" onClick={refresh}>重试</Button></div>:!items?<div className="nx-loading"><Spinner/></div>:!items.length?
      <Empty icon={HardDrive} title="尚无备份" description="创建第一个加密快照后，可以先做隔离恢复校验。"/>:
      items.map(rec=><div className="nx-backup-row" key={rec.id}>
        <div className="nx-tile nx-purple"><Database size={18}/></div>
        <div className="nx-grow"><b>{rec.name}</b>
          <div className="nx-small">{fullTime(rec.created_at)} · {sizeText(rec.size)} · 摘要 {rec.head.slice(0,12)}…</div>
          {rec.verified===false&&<Badge tone="amber">原数据异常 · 仅留存</Badge>}
        </div>
        <div className="nx-wrap">
          <Button size="sm" variant="ghost" icon={Download} onClick={()=>download('/api/backups/'+rec.id+'/download')}>下载</Button>
          <Button size="sm" icon={ShieldCheck} onClick={()=>setTool({mode:'check',record:rec})}>隔离校验</Button>
          <Button size="sm" icon={ArchiveRestore} disabled={rec.verified===false} onClick={()=>setTool({mode:'restore',record:rec})}>恢复</Button>
        </div>
      </div>)}
    {tool&&<BackupForm p={p} tool={tool} refresh={refresh} close={()=>setTool(undefined)}/>}
  </section>
}
function Password({p,close}:{p:Desk;close:()=>void}){
  const [old,setOld]=useState(''),[next,setNext]=useState(''),[again,setAgain]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('')
  async function submit(e:FormEvent){
    e.preventDefault()
    if(next!==again){setError('两次输入的新密码不一致');return}
    setError('');setBusy(true)
    try{await p.post('/password',{current_password:old,new_password:next});p.toast('已更新密码，其他会话已失效');close()}catch(e){setError(errMsg(e));setBusy(false)}
  }
  return <Modal title="修改登录密码" subtitle="当前设备保留登录，其他会话将失效。" onClose={()=>!busy&&close()} footer={<><Button disabled={busy} onClick={close}>取消</Button><Button type="submit" form="nx-pass" variant="primary" loading={busy}>更新密码</Button></>}>
    <form className="nx-stack" id="nx-pass" onSubmit={submit}>
      {p.state.config.demo&&<div className="nx-note warn"><Info size={16}/>你正在更改演示账号的密码。之后快捷登录将不可用，需要使用新密码登录。</div>}
      <Field required label="当前密码"><input className="control" autoComplete="current-password" type="password" required value={old} onChange={e=>setOld(e.target.value)}/></Field>
      <Field required label="新密码"><input className="control" autoComplete="new-password" type="password" minLength={10} maxLength={256} required value={next} placeholder="至少 10 个字符" onChange={e=>setNext(e.target.value)}/></Field>
      <Field required label="确认新密码"><input className="control" autoComplete="new-password" type="password" required value={again} onChange={e=>setAgain(e.target.value)}/></Field>
      {error&&<div role="alert" className="nx-error">{error}</div>}
    </form>
  </Modal>
}
function Settings(p:Desk){
  const s=p.state,c=s.config,me=s.user
  const [show,setShow]=useState(false)
  const roles={boss:'查看全部业务，审批合同、授权客户、核验审计与恢复备份。',ops:'维护客户、跟进、签约、票款和交付。合同审批及客户授权由老板处理。',sales:'访问本人负责或获授权的客户，可跟进、提审、签约和传阅。项目执行与票款交付只读。'}
  return <><PageTitle title="设置与备份" subtitle="账号权限、服务运行方式和数据恢复。"/>
    <div className="nx-stack">
      <div className="nx-two nx-admin-overview">
        <section className="panel nx-admin-card">
          <h2><UsersRound size={19}/>账号与权限</h2>
          <div className="nx-row"><Avatar name={me.name} size={42}/><div className="nx-grow"><b>{me.name}　</b><Badge tone="purple">{roleLabels[me.role]}</Badge><div className="nx-small">{me.username}</div></div>
            <Button icon={LogOut} size="sm" onClick={p.logout}>退出登录</Button>
          </div>
          <p>{roles[me.role]}</p>
          <div className="nx-wrap"><Button icon={KeyRound} size="sm" onClick={()=>setShow(true)}>修改密码</Button>
            {me.role==='boss'&&<Button size="sm" icon={ScrollText} onClick={()=>p.go('audit')}>审计日志</Button>}</div>
        </section>
        <section className="panel nx-admin-card">
          <h2><Server size={19}/>服务信息</h2>
          <div className="nx-line-detail"><span>数据环境</span><Badge dot tone={c.demo?'purple':'green'}>{c.demo?'虚构样例 · 演示版':'独立工作区'}</Badge></div>
          <div className="nx-line-detail"><span>单文件上限</span><b>{sizeText(c.max_file_mb*1024*1024)}</b></div>
          <div className="nx-line-detail"><span>交付方式</span><b>{c.mail_mode==='local'?'本地模拟，不向外发送':'SMTP 邮件'}</b></div>
          <div className="nx-line-detail"><span>抄送留档</span><b>{c.cc_email}</b></div>
        </section>
      </div>
      {me.role==='boss'&&<BackupPanel p={p}/>}
      <div className="nx-two nx-admin-overview">
        <section className="panel nx-admin-card">
          <h2><Cpu size={19}/>文档理解</h2>
          <div className="nx-row"><Badge tone={c.ai_enabled?'green':'gray'} dot>{c.ai_enabled?'已启用本地模型队列':'使用本地文本提取'}</Badge><Badge>不调用公有云模型</Badge></div>
          <p>PDF、DOCX、XLSX、PPTX 和常见纯文本可提取正文。{c.ai_enabled?'新增文件在后台排队处理。若本机模型未返回可用结果，搜索会显示原文摘录。':'需要本机模型时，由管理员在服务端显式开启。'}</p>
          <button className="nx-link" onClick={()=>p.go('files')}>查看文件库 <ChevronRight size={14}/></button>
        </section>
        <section className="panel nx-admin-card">
          <h2><FolderSync size={19}/>连接桌面助手</h2>
          <p>在助手里填写服务地址并登录。先预览已授权目录，再确认归集到指定项目。</p>
          <div className="nx-between"><code>{location.origin}</code><Copy value={location.origin} label="复制地址"/></div>
          <p>本机地址只能在本机使用。跨设备请由管理员配置企业内网 HTTPS 地址。</p>
        </section>
      </div>
      <div className="nx-small">脉络 Nexus · 1.3　记录时间按北京时间显示。</div>
    </div>
    {show&&<Password p={p} close={()=>setShow(false)}/>}
  </>
}
export default function Admin(p:Desk){return p.page==='audit'?<AuditPage {...p} key={p.id}/>:<Settings {...p}/>}

