import type {Contract, Delivery, Entry, Opportunity, Project, Role} from '../types'

export const stageLabels: Record<Opportunity['stage'], string> = {
  lead: '初步线索',
  contact: '需求确认',
  proposal: '方案报价',
  negotiation: '合同洽谈',
  won: '已签约',
  lost: '已失单',
}
export const contractLabels: Record<Contract['status'], string> = {
  draft: '草稿',
  pending: '待审批',
  approved: '待签约',
  rejected: '已驳回',
  signed: '已签约',
}
export const projectLabels: Record<Project['status'], string> = {
  active: '进行中', completed: '已完成', paused: '已暂停',
}
export const entryLabels: Record<Entry['kind'], string> = {
  invoice: '开票', payment: '回款', refund: '退款',
}
export const deliveryLabels: Record<Delivery['status'], string> = {
  draft: '待发送', sent: '已发送', failed: '发送失败', sending: '发送中',
}
export const roleLabels: Record<Role,string> = {
  boss:'老板', ops:'综合管理', sales:'销售',
}
export type Tone = 'gray' | 'blue' | 'purple' | 'amber' | 'green' | 'red'
export const stageTone: Record<Opportunity['stage'],Tone> = {
  lead:'gray',contact:'blue',proposal:'purple',negotiation:'amber',won:'green',lost:'red',
}
export const contractTone: Record<Contract['status'],Tone> = {
  draft:'gray',pending:'amber',approved:'blue',rejected:'red',signed:'green',
}
export const entryTone: Record<Entry['kind'],Tone> = {
  invoice:'blue',payment:'green',refund:'amber',
}
export const projectTone: Record<Project['status'],Tone> = {
  active:'green',paused:'amber',completed:'blue',
}
export const deliveryTone: Record<Delivery['status'],Tone> = {
  draft:'amber',sent:'green',failed:'red',sending:'blue',
}

