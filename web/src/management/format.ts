import {daysSince,type Window,type Reminder} from './operating'
const number=(value:number)=>value.toLocaleString('zh-CN',{maximumFractionDigits:2})
export function compact(value:number){
  const scale=Math.abs(value)>=100_000_000?100_000_000:Math.abs(value)>=10_000?10_000:1
  return [number(value/scale),scale===1?'元':scale===10_000?'万':'亿'] as const
}
export const yuan=(value:number)=>compact(value).join('')
export const rate=(n:number|null)=>n===null?'—':n.toFixed(1)+'%'
const md=(date:string)=>date.slice(5).replace('-','/')
export const windowText=(w:Window)=>w.start?w.start.replaceAll('-','.').slice(0,10)+' – '+(w.start.slice(0,4)===w.end.slice(0,4)?w.end.slice(5):w.end).replaceAll('-','.'):'截至 '+w.end.replaceAll('-','.')
export const dateLabel=(v:string,at:string)=>v?v.slice(0,4)===at.slice(0,4)?md(v):v.replaceAll('-','/'):'未排期'
export function urgencyLabel(r:Reminder,at:string){
  return r.status==='overdue'?'逾期 '+daysSince(r.due,at)+' 天':r.status==='today'?'今天跟进':
    r.status==='unscheduled'?'待排期':dateLabel(r.due,at)+' 跟进'
}
