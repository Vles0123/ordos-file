import {useMemo,useState,type ReactNode} from 'react'
import {
  ArrowDownRight,ArrowUpRight,ChartNoAxesCombined,Check,ChevronRight,CircleHelp,FileSignature,
  HandCoins,ListChecks,UsersRound
} from 'lucide-react'
import type {Desk} from '../App'
import Home from '../Home'
import {today} from '../core'
import {Avatar,Badge,money} from '../ui'
import {evaluate,lastMonths,operating,periods,ranges,
  type Period,type Portfolio,type Result,type Work} from './operating'
import {Details,type Focus} from './Details'
import {compact,rate,yuan,dateLabel,windowText,urgencyLabel} from './format'
import './management.css'

export default function BossHome(p:Desk){
  if(p.state.user.role!=='boss')return <Home {...p}/>
  return <Home {...p} management={<Overview p={p}/>}/>
}

const number=(value:number)=>value.toLocaleString('zh-CN',{maximumFractionDigits:2})
type Pick=(key:Focus)=>void

function change(now:number|null,then:number|null,unit:string){
  if(now===null||then===null)return <span>无可比数据</span>
  const gap=Number((now-then).toFixed(unit==='pp'?1:2))
  if(!gap)return <span>持平</span>
  const value=unit==='pp'?number(Math.abs(gap))+' 个百分点':unit==='元'?yuan(Math.abs(gap)):number(Math.abs(gap))+unit
  const Icon=gap>0?ArrowUpRight:ArrowDownRight
  return <span className={'mg-change '+(gap>0?'mg-up':'mg-down')}><Icon size={14} aria-hidden="true"/>{gap>0?'+':'−'}{value}</span>
}

function Metrics({rows,prev,label,select}:{rows:Result;prev?:Result;label:string;select:Pick}){
  const metrics=[
    {key:'created',title:'新增线索与商机',icon:UsersRound,value:rows.deals.length,prior:prev?.deals.length,
      meta:'含 '+rows.leads.length+' 条来源线索',unit:'个',tone:'blue'},
    {key:'conversion',title:'综合签约率',icon:ChartNoAxesCombined,value:rows.conversion,prior:prev?.conversion,
      meta:rows.deals.length?rows.wins.length+' / '+rows.deals.length+' 已签约':'本期未新建商机',unit:'pp',tone:'purple'},
    {key:'signed',title:'签约金额',icon:FileSignature,value:rows.turnover,prior:prev?.turnover,
      meta:rows.signed.length+' 份合同',unit:'元',tone:'purple'},
    {key:'cash',title:'净回款',icon:HandCoins,value:rows.net,prior:prev?.net,
      meta:rows.cash.length+' 笔流水',unit:'元',tone:'green'}
  ] as const
  return <div className="mg-kpis">{metrics.map(m=>{
    const Icon=m.icon
    const [value,unit]=m.unit==='元'?compact(m.value):m.unit==='pp'?[m.value===null?'—':m.value.toFixed(1),m.value===null?'':'%']:[number(m.value),'个']
    return <button key={m.key} data-metric={m.key} className="panel nx-metric mg-kpi" onClick={()=>select({kind:m.key})}
      title={m.title+' · '+(m.unit==='元'?money(m.value):value+unit)+' · 查看明细'}>
      <span className="mg-kpi-label"><span className={'mg-icon nx-'+m.tone}><Icon size={17}/></span>{m.title}<ArrowUpRight size={16}/></span>
      <span className="mg-value"><strong>{value}{unit&&<small>{unit}</small>}</strong><span>{m.meta}</span></span>
      <span className="mg-delta">{prev?<>较{label} {change(m.value,m.prior??null,m.unit)}</>:
        m.key==='created'?'按商机创建日期':m.key==='conversion'?'按商机计一次':m.key==='signed'?'按合同签约日期':'到账扣除退款'}</span>
    </button>
  })}</div>
}

function Overview({p}:{p:Desk}){
  const [period,choose]=useState<Period>('rolling')
  const [focus,setFocus]=useState<Focus>()
  const at=today()
  const data=useMemo(()=>operating(p.state,at),[p.state,at])
  const span=ranges(at,period)
  const rows=evaluate(data,span.now),prev=span.prior?evaluate(data,span.prior):undefined
  const months=useMemo(()=>lastMonths(data),[data])
  return <div className="mg-hub">
    <div className="mg-head">
      <div><h1>经营总览</h1><div className="mg-muted" title={span.prior?'对照时段 '+windowText(span.prior):undefined}>
        {windowText(span.now)}{span.prior&&<span className="mg-baseline">对比 {windowText(span.prior)}</span>}</div></div>
      <div className="mg-select">
        <div role="group" className="mg-period" aria-label="经营统计时段">
          {(Object.keys(periods) as Period[]).map(k=><button key={k} aria-pressed={period===k} onClick={()=>choose(k)}>{periods[k]}</button>)}
        </div>
        <button className="mg-about" aria-label="统计口径" title="统计口径" onClick={()=>setFocus({kind:'rules'})}><CircleHelp size={18}/></button>
      </div>
    </div>
    <Metrics rows={rows} prev={prev} label={span.label} select={setFocus}/>
    {!!rows.leads.length&&<button className="mg-conversion" onClick={()=>setFocus({kind:'cohort'})}>
      <span>本期线索 <b>{rows.leads.length}</b></span>
      <span>转为商机 <b>{rows.qualified.length} · {rate(rows.qualificationRate)}</b></span>
      <span>其中签约 <b>{rows.qualifiedWins.length} · {rate(rows.qualifiedWinRate)}</b></span><ChevronRight size={15}/>
    </button>}
    {!!data.conflicts.length&&<button className="mg-warning" onClick={()=>p.go('entries')}>
      {data.conflicts.length} 条历史单号重复，原账金额仍计入统计。前往核对 <ChevronRight size={15}/></button>}
    <div className="mg-current">
      <h2>当前进展</h2><time dateTime={at}>截至 {at.slice(5,7)} 月 {at.slice(8)} 日</time>
      <div className="mg-notices">
        <button onClick={()=>setFocus({kind:'approvals'})}><ListChecks size={16}/>{data.approvals.length} 份待审批<ChevronRight size={14}/></button>
        <button onClick={()=>setFocus({kind:'signing'})}><FileSignature size={15}/>{data.signing.length} 份待签约<ChevronRight size={14}/></button>
      </div>
    </div>
    {(data.alerts.length>0||data.overdue.length>0)&&<div className="mg-phone panel" aria-label="优先关注">
      {data.alerts.slice(0,1).map(w=><button key={w.project.id} onClick={()=>setFocus({kind:'project',id:w.project.id})}>
        <span className="nx-ell"><b>{w.reasons[0]?.owner||w.owner}</b> · {w.project.title}</span><span>{w.notice}</span><ChevronRight size={13}/></button>)}
      {data.overdue.slice(0,1).map(r=><button key={r.id} onClick={()=>setFocus({kind:'reminder',id:r.id})}>
        <span className="nx-ell"><b>{r.owner}</b> · {r.title}</span><span>跟进{urgencyLabel(r,data.asOf)}</span><ChevronRight size={13}/></button>)}
    </div>}
    <div className="mg-pair">
      <Projects data={data} select={setFocus}/>
      <Reminders data={data} select={setFocus}/>
    </div>
    <div className="mg-pair mg-history">
      <Trend months={months} select={setFocus}/>
      <Stages data={data} select={setFocus}/>
    </div>
    {focus&&<Details p={p} focus={focus} data={data} period={span} rows={rows} prev={prev} select={setFocus} close={()=>setFocus(undefined)}/>}
  </div>
}

function Projects({data,select}:{data:Portfolio;select:Pick}){
  const [only,restrict]=useState(false)
  const showing=only?data.alerts:data.projects.filter(w=>w.project.status!=='completed'||w.reasons.length)
  return <section className="mg-track panel" aria-label="项目进度">
    <div className="mg-card-head"><h3>项目进度</h3>
      <button className={'mg-alert '+(data.alerts.length?'warn':'')} aria-pressed={only} disabled={!only&&!data.alerts.length}
        onClick={()=>restrict(!only)}>{only?'显示全部':data.alerts.length+' 个异常'}</button>
      <button className="mg-more" onClick={()=>select({kind:'projects'})}>全部 {data.projects.length} 个<ChevronRight size={14}/></button>
    </div>
    <div className="mg-project-facts">
      <button onClick={()=>select({kind:'active'})}>在办 <b>{data.activeCount}</b> 个</button>
      <button onClick={()=>select({kind:'deliveries'})}>待交付 <b>{data.pendingCount}</b> 批</button>
      <button title={'待回款 '+money(data.unpaid)} onClick={()=>select({kind:'unpaid'})}>待回款 <b>{yuan(data.unpaid)}</b></button>
    </div>
    {data.lateCash>0&&<button className="mg-warning" onClick={()=>select({kind:'lateCash'})}>其中逾期 {money(data.lateCash)} · 查看到期分期 <ChevronRight size={15}/></button>}
    <div className="mg-projects">
      <div className="mg-line mg-line-head" aria-hidden="true"><span>项目 / 负责人</span><span>已发批次</span><span>待回款</span><span>当前节点</span></div>
      {showing.slice(0,5).map(w=><ProjectLine key={w.project.id} w={w} select={select}/>)}
      {!showing.length&&<NoItems>{only?'当前没有异常项目':data.projects.length?'暂无未完成项目':'暂无已签约项目'}</NoItems>}
    </div>
    {showing.length>3&&<button className={'mg-tail'+(showing.length<=5?' mg-more-mobile':'')} onClick={()=>select({kind:only?'alerts':'projects'})}>{only?'查看全部异常项目':'查看全部项目'}<ChevronRight size={14}/></button>}
  </section>
}
function ProjectLine({w,select}:{w:Work;select:Pick}){
  const {project,bill,sent,batches,reasons}=w
  return <button className={'mg-line mg-project '+(reasons.length?'is-risk':'')} data-project={project.id}
    title={project.title+' · '+(reasons[0]?.owner||w.owner)+' · '+w.notice+' · '+money(bill.outstanding)} onClick={()=>select({kind:'project',id:project.id})}>
    <span className="mg-cell"><b className="nx-ell">{project.title}</b><small className="nx-ell">{w.reasons[0]?.owner||w.owner} · {w.customer}</small></span>
    <span className="mg-meter">{batches.length?<><span>{sent} / {batches.length}</span><i><i style={{width:(sent/batches.length*100)+'%'}}/></i></>:<span>未建批次</span>}</span>
    <span className="mg-sum">{bill.outstanding<0?'超收 '+yuan(-bill.outstanding):bill.outstanding===0?'已收齐':yuan(bill.outstanding)}</span>
    <span className="mg-step"><Badge tone={reasons.length?'red':w.priority===3?'amber':w.pending.length?'blue':w.sent?'green':'gray'}>{w.notice}</Badge>
      {reasons.length>1&&<small>另 {reasons.length-1} 项</small>}</span>
  </button>
}
function NoItems({children}:{children:ReactNode}){return <div className="mg-quiet"><Check size={19}/>{children}</div>}

function Reminders({data,select}:{data:Portfolio;select:Pick}){
  const [filter,set]=useState<'near'|'late'|'today'|'plan'>('near')
  const missed=data.overdue
  const todayRows=data.reminders.filter(r=>r.status==='today')
  const unscheduled=data.reminders.filter(r=>r.status==='unscheduled')
  const options=[
    {key:'near',label:'最近',rows:data.reminders},
    {key:'late',label:'逾期',rows:missed},
    {key:'today',label:'今天',rows:todayRows},
    {key:'plan',label:'待排期',rows:unscheduled}
  ] as const
  const rows=options.find(o=>o.key===filter)!.rows
  return <section className="mg-track panel" aria-label="跟进提醒">
    <div className="mg-card-head"><h3>跟进提醒</h3>
      <span className={'mg-alert '+(missed.length?'warn':'')}>{missed.length?new Set(missed.map(r=>r.ownerId)).size+' 人 · '+missed.length+' 项逾期':'无逾期'}</span>
      <button className="mg-more" onClick={()=>select({kind:'follow'})}>全部 {data.reminders.length} 项<ChevronRight size={14}/></button>
    </div>
    <div className="mg-follow-filter" role="group" aria-label="按跟进状态筛选">
      {options.map(o=><button key={o.key} aria-pressed={o.key===filter} onClick={()=>set(o.key)}>{o.label}{o.key!=='near'&&' '+o.rows.length}</button>)}
    </div>
    <div className="mg-follows">
      <div className="mg-follow mg-line-head"><span>负责人</span><span>任务 / 最近记录</span><span>计划</span></div>
      {rows.slice(0,5).map(r=><button key={r.id} data-reminder={r.id} className="mg-follow mg-person" onClick={()=>select({kind:'reminder',id:r.id})}
        title={r.title+(r.task?' · 执行人 ':' · 客户负责人 ')+r.owner+' · '+(r.last?r.lastDay+' '+r.lastBy+' 记录':'暂无记录')}>
        <span className="mg-name"><Avatar name={r.owner} size={26}/><b className="nx-ell">{r.owner}</b></span>
        <span className="mg-cell"><b className="nx-ell">{r.title}</b><small className="nx-ell">{r.task?
          '已指派 · '+data.ix.customerName(r.customerId):r.last?dateLabel(r.lastDay,data.asOf)+' · '+r.lastBy+' 记录':'暂无跟进记录'}</small></span>
        <span className="mg-step"><Badge tone={r.status==='overdue'?'red':r.status==='today'?'amber':'gray'}>{urgencyLabel(r,data.asOf)}</Badge>
          {r.status==='overdue'&&<small>原定 {dateLabel(r.due,data.asOf)}</small>}</span>
      </button>)}
      {!rows.length&&<NoItems>{filter==='late'?'暂无逾期跟进':filter==='today'?'今天没有待跟进事项':filter==='plan'?'没有待排期事项':'暂无需要跟进的记录'}</NoItems>}
    </div>
    {rows.length>3&&<button className={'mg-tail'+(rows.length<=5?' mg-more-mobile':'')} onClick={()=>select({kind:'follow',filter})}>查看全部 {rows.length} 项<ChevronRight size={14}/></button>}
  </section>
}

function Trend({months,select}:{months:ReturnType<typeof lastMonths>;select:Pick}){
  const sums=months.flatMap(m=>[m.turnover,m.net])
  const floor=Math.min(0,...sums),width=Math.max(0,...sums)-floor||1
  const pos=(n:number)=>((n-floor)*100/width)+'%'
  const bar=(n:number)=><span className="mg-bar"><i style={{left:pos(Math.min(0,n)),width:Math.abs(n)*100/width+'%'}}/></span>
  return <section className="mg-track panel" aria-label="近六个月签约和净回款">
    <div className="mg-card-head"><h3>签约与回款</h3><span className="mg-muted">近 6 个月 · 当月截至今天</span></div>
    <div className="mg-chart">
      <div className="mg-month mg-line-head"><span>月份</span><span/><span><i className="mg-legend"/>签约金额</span><span><i className="mg-legend alt"/>净回款</span></div>
      {months.map(m=><button key={m.start} data-month={m.start.slice(0,7)} className="mg-month" title={m.start.slice(0,7)+' · 签约 '+money(m.turnover)+' · 净回款 '+money(m.net)}
        onClick={()=>select({kind:'month',id:m.start})}>
        <span>{m.start.slice(0,4)!==months[5].start.slice(0,4)?m.start.slice(2,4)+'年':''}{Number(m.start.slice(5,7))}月</span>
        <span className="mg-bars"><span style={{left:pos(0)}}/>{bar(m.turnover)}{bar(m.net)}</span>
        <span>{yuan(m.turnover)}</span><span>{yuan(m.net)}</span>
      </button>)}
    </div>
  </section>
}
function Stages({data,select}:{data:Portfolio;select:Pick}){
  const count=data.opportunities.length
  return <section className="mg-track panel" aria-label="当前商机分布">
    <div className="mg-card-head"><h3>商机分布</h3><span className="mg-muted">当前全部 {count} 个</span>
      <button className="mg-more" onClick={()=>select({kind:'stages'})}>查看明细<ChevronRight size={14}/></button></div>
    <div className="mg-stages">
      <div className="mg-stage-bar" aria-hidden="true">{data.segments.map(t=><span key={t.key} className={'mg-color-'+t.key} style={{width:(count?t.rows.length*100/count:0)+'%'}}/>)}</div>
      {data.segments.map(t=><button key={t.key} onClick={()=>select({kind:'segment',id:t.key})}>
        <span><i className={'mg-legend mg-color-'+t.key}/>{t.label}</span>
        <b>{t.rows.length} 个</b><span>{count?rate(t.rows.length*100/count):'—'}</span><ChevronRight size={14}/>
      </button>)}
    </div>
  </section>
}
