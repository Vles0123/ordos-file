import {useEffect, useMemo, useState} from 'react'
import type {AppProps} from '../types'
import {UploadForm} from './Attachments'
import {ContractAction, ContractForm, ProjectForm} from './ContractForms'
import {Contracts} from './Contracts'
import {Customers} from './Customers'
import {Deliveries} from './Deliveries'
import {Entries} from './Entries'
import {DeliveryForm, EntryForm, SendForm} from './LedgerForms'
import {formFor, formVisible, indexState, type Biz, type Edit, type EditProps} from './model'
import {Opportunities} from './Opportunities'
import {AccessForm, ArchiveForm, ContactForm, CustomerForm, FollowupForm, OpportunityForm} from './PeopleForms'
import {Projects} from './Projects'
import './business.css'

function Editor({p,form,close}:EditProps) {
  const args={p,close}
  switch(form.type) {
    case 'customer':return <CustomerForm {...args} {...form}/>
    case 'access':return <AccessForm {...args} {...form}/>
    case 'contact':return <ContactForm {...args} {...form}/>
    case 'opportunity':return <OpportunityForm {...args} {...form}/>
    case 'followup':return <FollowupForm {...args} {...form}/>
    case 'contract':return <ContractForm {...args} {...form}/>
    case 'submit':
    case 'review':
    case 'sign':return <ContractAction {...args} {...form}/>
    case 'project':return <ProjectForm {...args} {...form}/>
    case 'entry':return <EntryForm {...args} {...form}/>
    case 'delivery':return <DeliveryForm {...args} {...form}/>
    case 'send':return <SendForm {...args} {...form}/>
    case 'archive':return <ArchiveForm {...args} {...form}/>
    case 'upload':return <UploadForm {...args} {...form}/>
  }
}
const pages={customers:Customers,opportunities:Opportunities,contracts:Contracts,projects:Projects,entries:Entries,deliveries:Deliveries}

function BusinessRoute(props:AppProps) {
  const ix=useMemo(()=>indexState(props.state),[props.state])
  const [form,edit]=useState<Edit|null>(()=>{
    const initial=formFor(props)
    if(!initial)return null
    if('contract' in initial&&initial.contract&&(!ix.contractOpen(initial.contract)||ix.opportunity(initial.contract.opportunity_id)?.stage==='lost'))return null
    if('projectId' in initial&&initial.projectId&&!ix.projectOpen(initial.projectId))return null
    if('opportunityId' in initial&&initial.opportunityId&&!ix.opportunityOpen(initial.opportunityId))return null
    return initial
  })
  const allowed=form&&formVisible(form,props.state,ix)
  useEffect(()=>{
    if(form&&!allowed){
      edit(null)
      props.toast('访问范围已调整，编辑窗口已关闭','info')
    }
  },[form,allowed,props.toast])
  const close=()=>{
    edit(null)
    if(props.action)props.go(props.page,props.id)
  }
  const p:Biz={...props,ix,edit,done(message,to){
    props.toast(message)
    if(to){edit(null);props.go(...to)}
    else close()
  }}
  const Page=pages[props.page as keyof typeof pages]
  if(!Page)return null
  return <div className="biz">
    <Page p={p}/>
    {allowed&&form&&<Editor p={p} form={form} close={close}/>}
  </div>
}

export default function Business(props:AppProps) {
  return <BusinessRoute key={[props.state.user.id,props.page,props.id,props.action].join('/')} {...props}/>
}
