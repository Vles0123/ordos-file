import type {State} from '../types'
export const names:Record<string,string>={
  name:'企业名称',visited_on:'调研日期',issue:'技术难题',needs:'实际需求',equipment:'主要设备',scope:'经营范围',
  energy:'年用电量',tags:'企业标签',industry:'所属行业',address:'企业地址',contact:'联系人',position:'职务',phone:'联系电话',funding:'融资需求'
}
export function customerValues(s:State,cid:string):Record<string,string>{
  const c=s.customers.find(x=>x.id===cid)
  return c?{...s.profiles?.[cid]?.values,name:c.name,address:c.address,phone:c.phone,industry:c.industry}:{}
}
export const tagsOf=(text:string)=>[...new Set((text||'').split(/[\n,，、;；/|＃#]+/).map(x=>x.trim()).filter(Boolean))]
