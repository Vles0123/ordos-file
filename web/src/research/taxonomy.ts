import type {State} from '../types'

// Suggestions are view defaults. Only an explicit label or a business reference is treated as evidence.
export function inferredLine(title:string){
  const rules:[RegExp,string][]=[
    [/招标|投标|标书|标讯|招投标/,'招投标'],[/专利|知识产权|商标/,'知识产权'],
    [/申报|扶持政策|项目申请/,'项目申报'],[/成果转化|科研|技术转让|技术对接/,'成果转化'],
    [/咨询|能效诊断|可研|技术报告/,'技术咨询'],[/融资|授信|贷款/,'融资对接'],
    [/销售|供货|采购|装运|羊草|牧草|冬储|补库|草捆|饲草/,'产品销售'],
    [/调研|走访|调查表/,'企业调研']]
  return rules.find(([test])=>test.test(title))?.[1]||'其他'
}
export function markingIndex(s:State){
  const byVersion=new Map((s.classifications||[]).filter(x=>x.version_id).map(x=>[x.version_id,x]))
  const byProject=new Map((s.classifications||[]).filter(x=>x.project_id).map(x=>[x.project_id,x]))
  const visits=new Map((s.surveys||[]).map(v=>[v.version_id,v]))
  const projectLines=new Map(s.projects.map(x=>[x.id,byProject.get(x.id)?.line||inferredLine(x.title)]))
  return {byVersion,byProject,visits,projectLines}
}
export type Facet={date:string;dates:string[];line:string;material:string;manual:boolean;inherited:boolean;projects:string[]}
