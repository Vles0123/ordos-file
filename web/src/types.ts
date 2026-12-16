export type Role='boss'|'ops'|'sales'
export type User={id:string; username:string; name:string; role:Role}
export type Base={id:string; created_at:string; updated_at:string; archived:boolean}
export type Customer=Base & {
 name:string;kind:'customer'|'competitor';owner_id:string;grant_ids:string[]
 industry:string;phone:string;address:string;notes:string;preference:string;recent_deal:string
}
export type Contact=Base & {customer_id:string;name:string;phone:string;position:string;email:string;notes:string}
export type Opportunity=Base & {
 customer_id:string;title:string;stage:'lead'|'contact'|'proposal'|'negotiation'|'won'|'lost'
 amount:number;next_date:string;notes:string
}
export type Followup=Base & {customer_id:string;opportunity_id:string;body:string;next_date:string;version_ids:string[];user_id:string}
export type Contract=Base & {
 customer_id:string;opportunity_id:string; title:string;number:string;amount:number;version_id:string;notes:string
 status:'draft'|'pending'|'approved'|'rejected'|'signed'
 reviewer_id:string;review_comment:string;reviewed_at:string;signed_date:string;project_id:string
}
export type Project=Base & {
 customer_id:string;opportunity_id:string;contract_id:string; title:string;notes:string;due_date:string;status:'active'|'completed'|'paused'
}
export type Entry=Base & {customer_id:string;project_id:string;kind:'invoice'|'payment'|'refund';amount:number;date:string;number:string;note:string;version_ids:string[]}
export type Delivery=Base & {
 customer_id:string;project_id:string;title:string;to_email:string;cc_email:string;version_ids:string[];body:string;due_date:string
 status:'draft'|'sent'|'failed'|'sending';sent_at:string;user_id:string;message_id:string;mode:string;error:string
}
export type Doc=Base & {name:string;customer_id:string;opportunity_id:string;project_id:string;owner_id:string;latest_version_id:string}
export type Version={id:string;document_id:string;version:number;name:string;size:number;sha256:string;mime:string;note:string;user_id:string;created_at:string;summary:string;engine:string;keywords:string[]}
export type Share={id:string;version_id:string;sender_id:string;user_id:string;message:string;created_at:string;read_at:string}
export type Audit={id:string;created_at:string;user_id:string;action:string;entity:string;entity_id:string;detail:string;hash:string;prev_hash:string}
export type State={
 user:User;users:User[]; customers:Customer[];contacts:Contact[];opportunities:Opportunity[];followups:Followup[]
 contracts:Contract[];projects:Project[];entries:Entry[];deliveries:Delivery[];documents:Doc[];versions:Version[];shares:Share[]
 audit:Audit[];config:{demo:boolean;max_file_mb:number;mail_mode:string;cc_email:string;ai_enabled:boolean}
}
export type Page='home'|'customers'|'opportunities'|'contracts'|'projects'|'entries'|'deliveries'|'files'|'search'|'graph'|'shares'|'audit'|'settings'|'archive'
export type Target={customer_id?:string;opportunity_id?:string;project_id?:string;document_id?:string;note?:string}
export type UploadResult={id:string;version_id:string;sha256:string;version:number}
export type AppProps={
 state:State; page:Page; id:string; action:string; go:(page:Page,id?:string,action?:string)=>void
 toast:(text:string,kind?:'ok'|'error'|'info')=>void
 refresh:()=>Promise<void>
 post:<T={id:string}>(url:string,data?:any,silent?:boolean)=>Promise<T>
 upload:(file:File,target:Target,onProgress?:(n:number)=>void)=>Promise<UploadResult>
 openFile:(versionId:string,mode?:'preview'|'diff'|'verify'|'share'|'projects',compareVersionId?:string)=>void
}
