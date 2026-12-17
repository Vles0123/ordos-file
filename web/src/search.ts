import type {FileRecord,FileIndex} from './core'
import {today} from './core'
import {shortDate} from './ui'
import type {Version,Page,State} from './types'
type Filter={month:string;line:string;material:string;year:string;customer:string;project:string;opportunity:string;status:string;archive:boolean}
export type Hit={r:FileRecord;v:Version;snippet?:string;score:number}
type Related={type:string;label:string;page:Page;id:string;sub?:string}
export function parseQuery(raw:string){
  const year=Number(today().slice(0,4))
  const wantsSent=/发给|发的|发送|寄出|寄给|发出|哪一?版|实发|收件人|抄送|凭证|已发|交付给|邮件|发了/.test(raw)
  const words=raw.toLowerCase().trim().replaceAll('去年',' '+(year-1)+' ').replaceAll('上年',' '+(year-1)+' ').replaceAll('前年',' '+(year-2)+' ')
    .replaceAll('今年',' '+year+' ').replaceAll('本年',' '+year+' ')
    .replace(/(20\d{2})年/g,' $1 ')
    .replace(/第([1-9])批/g,(_,n)=>'第'+('零一二三四五六七八九'[Number(n)])+'批')
    .replace(/(第[一二三四五六七八九十百0-9]+批)/g,' $1 ')
    .replace(/请帮我|帮我|查一下|找一下|查找|搜索|请问|到底|哪一个版本|哪个版本|哪一?版(?:本)?|哪一?份|是哪个|发给了?|发出去的?|发出的?|寄给了?|发送了?|发了|交付给|实发|已发|发的|凭证|当时|这份|给客户|收件人|抄送|邮件|的文件|[是的了吗呢？。，、！？?！!]|发\s*$/g,' ')
    .split(/\s+/).map(x=>x.trim()).filter(Boolean)
  return {words:[...new Set(words)].slice(0,9),wantsSent,year:words.find(w=>/^20[0-9]{2}$/.test(w))}
}
export const defaultFilter:Filter={month:'',line:'',material:'',year:'',customer:'',project:'',opportunity:'',status:'',archive:false}
export type BodyHits=Record<string,Map<string,string>>
export function queryIndex(map:FileIndex,search:ReturnType<typeof parseQuery>,f:Filter,body:BodyHits) {
  const matches:Hit[]=[]
  const related=f.project?map.ix.project(f.project)?.opportunity_id:undefined
  for(const r of map.records){
    const {doc,versions,sent}=r
    if(!f.archive&&(doc.archived||r.customer?.archived))continue
    if(f.customer&&doc.customer_id!==f.customer||f.year&&!r.years.includes(f.year)||f.project&&!r.projectIds.includes(f.project)&&!(related&&!r.projectIds.length&&r.opportunityIds.includes(related))||f.opportunity&&!r.opportunityIds.includes(f.opportunity))continue
    if(f.status==='multiple'&&versions.length<2||f.status==='sent'&&!sent.length||f.status==='changed'&&!sent.some(x=>x.version.id!==r.latest.id))continue
    if(search.wantsSent&&!sent.length)continue
    let best:Hit|undefined
    const context=r.context.toLowerCase()
    for(const v of versions){
      const facet=r.facets.get(v.id)
      // An invoice on one version does not make the next revision a deliverable of that project.
      if(f.project&&r.projectIds.includes(f.project)&&!facet?.projects.includes(f.project)
        &&r.versions.some(other=>r.facets.get(other.id)?.projects.includes(f.project)))continue
      if(f.line&&facet?.line!==f.line||f.material&&facet?.material!==f.material)continue
      if((f.month||f.year)&&!facet?.dates.some(d=>(!f.year||d.slice(0,4)===f.year)&&(!f.month||d.slice(5,7)===f.month)))continue
      const out=sent.filter(x=>x.version.id===v.id)
      if(search.wantsSent&&!out.length)continue
      const deliveries=map.deliveries(v.id)
      const names=[doc.name,v.name,'v'+v.version].join(' ').toLowerCase()
      const details=[facet?.line,facet?.material,facet?.date,v.note,v.summary,...v.keywords,v.sha256,shortDate(v.created_at),map.ix.userName(v.user_id),...deliveries.flatMap(d=>[d.title,d.to_email,d.cc_email,shortDate(d.sent_at),d.body]),
        ...map.entries(v.id).flatMap(e=>[e.number,e.note,e.date]),...map.followups(v.id).map(x=>x.body),
        ...map.reviews(v.id).flatMap(a=>[a.outcome==='returned'?'退回补件':'验收通过',a.date,a.contact,a.note,map.ix.userName(a.user_id)]),
        ...map.taskProofs(v.id).flatMap(t=>[t.title,t.note,map.ix.userName(t.closed_by)])].join(' ').toLowerCase()
      let score=v.id===r.latest.id?1:0,snippet=''
      const ok=search.words.every(w=>{
        const excerpt=body[w]?.get(v.id)
        if(/^20\d{2}$/.test(w)&&out.some(a=>shortDate(a.item.sent_at).startsWith(w))){score+=24;return true}
        if(names.includes(w)){score+=12;return true}
        if(details.includes(w)){score+=5;if(excerpt&&!v.summary?.includes(w))snippet=excerpt;return true}
        if(context.includes(w)){score+=4;return true}
        if(excerpt){score+=4;snippet=excerpt;return true}
        return false
      })
      if(!ok)continue
      const year=f.year||search.year
      if(year&&(out.some(s=>shortDate(s.item.sent_at).startsWith(year))||shortDate(v.created_at).startsWith(year)))score+=9
      if(search.wantsSent&&year&&!out.some(s=>shortDate(s.item.sent_at).startsWith(year)))continue
      if(search.words.length&&out.length)score+=2
      if(!best||best.score<score)best={r,v,snippet,score}
    }
    if(best)matches.push(best)
  }
  return matches.sort((a,b)=>b.score-a.score||b.v.created_at.localeCompare(a.v.created_at))
}
export function related(s:State,words:string[]):Related[]{
  if(!words.length)return []
  const hits:Related[]=[]
  function push(row:Related,extra=''){
    const all=[row.label,row.sub,extra].join(' ').toLowerCase()
    if(words.every(q=>all.includes(q)))hits.push(row)
  }
  for(const c of s.customers.filter(x=>!x.archived))push({type:c.kind==='competitor'?'竞争对手':'客户',label:c.name,page:'customers',id:c.id,sub:c.industry},[c.phone,c.preference,c.notes,c.recent_deal,...Object.values(s.profiles?.[c.id]?.values||{})].join(' '))
  for(const c of s.contacts.filter(x=>!x.archived))push({type:'联系人',label:c.name,page:'customers',id:c.customer_id,sub:c.position},[c.phone,c.email].join(' '))
  for(const c of s.projects.filter(x=>!x.archived))push({type:'项目',label:c.title,page:'projects',id:c.id,sub:c.due_date},c.notes)
  for(const c of s.opportunities.filter(x=>!x.archived))push({type:'商机',label:c.title,page:'opportunities',id:c.id,sub:c.next_date},c.notes)
  for(const c of s.contracts.filter(x=>!x.archived))push({type:'合同',label:c.title,page:'contracts',id:c.id,sub:c.number},c.signed_date)
  return hits
}
