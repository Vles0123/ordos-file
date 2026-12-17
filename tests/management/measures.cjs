'use strict'
const assert=require('node:assert/strict'),path=require('node:path')
const web=path.resolve(__dirname,'../../web')
const {buildSync}=require(require.resolve('esbuild',{paths:[web]}))
const bundle=buildSync({entryPoints:[web+'/src/management/operating.ts'],bundle:true,format:'cjs',platform:'node',write:false})
const app={exports:{}}
Function('module','exports',bundle.outputFiles[0].text)(app,app.exports)
const {operating,ranges,evaluate,lastMonths,daysSince}=app.exports
const when='2026-12-17'
const base={archived:false,customer_id:'a',created_at:when+'T00:00:00+08:00',updated_at:when+'T00:00:00+08:00'}
const deal=(id,stage='lead',next_date='')=>({...base,id,stage,next_date,title:id})
const contract=(n,o,amount)=>({...base,id:'k'+n,status:'signed',opportunity_id:o,amount,signed_date:when,project_id:'p'+n})
const work=(n,o)=>({...base,id:'p'+n,status:'active',opportunity_id:o,contract_id:'k'+n,due_date:when})
const post=(id,n,kind,amount,date=when)=>({...base,id,project_id:'p'+n,kind,amount,date})
const log=(id,opportunity_id,next_date,day='2026-12-14')=>({...base,id,opportunity_id,next_date,user_id:'two',created_at:day+'T10:08:00+08:00'})
const batch=(id,pid,status,due_date)=>({...base,id,project_id:pid,status,due_date})
function fixture(){
 const boss={id:'one',name:'甲',role:'boss'}
 return {user:boss,users:[boss,{id:'two',name:'乙',role:'sales'}],
 customers:[{...base,id:'a',name:'合成企业',kind:'customer',owner_id:'one'}],
 opportunities:[deal('won','won'),deal('now','proposal','2026-12-16'),deal('lost','lost','2026-11-16')],
 contracts:[contract(1,'won',100.12),contract(2,'won',100)],
 projects:[work(1,'won'),work(2,'won')],entries:[],deliveries:[],followups:[],
 contacts:[],documents:[],versions:[]}
}
let passed=0
function test(name,fn){
 const s=fixture();const get=()=>operating(s,when)
 fn(s,get,()=>evaluate(get(),ranges(when,'rolling').now));console.log('PASS',++passed,name)
}
test('明确约定当天回访，仍保留今日提醒',(s,get)=>{
 s.opportunities[1].next_date=when
 s.followups.push(log('scheduled','now',when,when))
 assert.equal(get().reminders[0].status,'today')
 assert.equal(get().reminders[0].stale,false)
})
test('时段边界和闰日',()=>{
 assert.deepEqual(ranges(when,'rolling').now,{start:'2026-11-18',end:when})
 assert.deepEqual(ranges(when,'rolling').prior,{start:'2026-10-19',end:'2026-11-17'})
 assert.equal(ranges('2024-03-31','month').prior.end,'2024-02-29')
 assert.equal(ranges('2024-02-29','year').prior.end,'2023-02-28')
 assert.equal(ranges('2026-01-02','month').prior.end,'2025-12-02')
 assert.equal(ranges('2026-01-02','all').prior,undefined)
 assert.equal(daysSince('2024-02-28','2024-03-01'),2)
})
test('签两份合同仅一个商机赢单，失单在分母内',(s,get,result)=>{
 const r=result();assert.equal(r.turnover,200.12);assert.equal(r.conversion,100/3)
 assert.deepEqual(r.wins.map(o=>o.id),['won']);assert.equal(r.signed.length,2)
 assert.equal(get().reminders.length,1)
})
test('签约日与创建日互不代替，跨时区按北京时间归组',(s,get,result)=>{
 s.opportunities[0].created_at='2026-11-17T15:59:59Z'
 s.opportunities[1].created_at='2026-11-17T16:00:00Z'
 const r=result();assert.equal(r.deals.length,2);assert.equal(r.conversion,0);assert.equal(r.signed.length,2)
 assert.equal(get().segments.reduce((n,t)=>n+t.rows.length,0),3)
})
test('跨月回款减退款，逐项目汇总，超收不能抵扣另一项目',(s,get,result)=>{
 s.contracts[0].signed_date='2026-01-01'
 s.entries=[post('a',1,'payment',105.20),post('b',1,'refund',.18),post('c',2,'invoice',90),post('d',2,'payment',5.85)]
 const r=result();assert.equal(r.turnover,100);assert.equal(r.net,110.87);assert.equal(r.cash.length,3)
 assert.equal(get().unpaid,94.15);assert.equal(get().alerts.length,0)
})
test('归档上级、撤销票款、未来流水不计入指标',(s,get,result)=>{
 s.contracts[0].archived=true
 s.entries=[post('a',1,'payment',33),post('f',2,'payment',30,'2026-12-18'),{...post('b',2,'payment',10),archived:true}]
 assert.equal(result().net,0);assert.equal(get().unpaid,100)
 s.customers[0].archived=true
 const data=get();assert.equal(data.opportunities.length+data.projects.length+data.cash.length+data.signed.length+data.reminders.length,0)
 assert.equal(result().conversion,null)
})
test('同一项目异常合并，过期已发和归档批次排除，今天不算逾期',(s,get)=>{
 s.projects[0].status='paused';s.projects[0].due_date='2026-12-14'
 s.deliveries=[batch('bad','p1','failed','2026-12-15'),batch('ok','p2','sent','2026-12-13'),
   {...batch('old','p2','draft','2026-12-12'),archived:true},batch('today','p2','draft',when)]
 const d=get();assert.equal(d.alerts.length,1);assert.equal(d.pendingCount,2);assert.equal(d.activeCount,1)
 assert.deepEqual(d.alerts[0].reasons.map(x=>x.kind),['failed','paused','projectLate','deliveryLate'])
 assert.equal(d.projects[1].notice,'今天交付');assert.equal(d.projects[1].sent,1)
})
test('已完成项目不报计划超期，付款不足与交付分开',(s,get)=>{
 s.projects[1].status='completed';s.projects[1].due_date='2026-11-01'
 assert.equal(get().alerts.length,0);assert.equal(get().unpaid,200.12)
})
test('负责人和登记人分列，已签约和失单不报逾期',(s,get)=>{
 s.followups.push(log('past','now','2026-12-16'))
 const r=get().overdue[0];assert.equal(r.owner,'甲');assert.equal(r.lastBy,'乙');assert.equal(r.id,'o-now')
 assert.equal(get().overdue.length,1)
})
test('到期后已补跟进、未定新日期，不指为未跟进',(s,get)=>{
 s.followups.push(log('new','now','','2026-12-16'))
 assert.equal(get().overdue.length,0);assert.equal(get().reminders[0].stale,true)
 s.followups[0].archived=true;assert.equal(get().overdue.length,1)
})
test('客户级跟进只取末条，不销掉具体商机的跟进',(s,get)=>{
 s.followups=[log('c1','','2026-12-13','2026-12-11'),log('c2','',when,'2026-12-16')]
 assert.equal(get().overdue.length,1);assert.equal(get().reminders.length,2)
 assert.equal(get().reminders[1].status,'today')
 s.followups.push(log('c3','','',when));assert.equal(get().reminders.length,1)
})
test('无排期、今天、将来分开',(s,get)=>{
 s.opportunities.push(deal('a','lead',when),deal('b','contact','2026-12-25'),deal('c'))
 assert.deepEqual(get().reminders.map(r=>r.status),['overdue','today','unscheduled','later'])
})
test('跨年六个月保留空月和负净回款，汇总不改写源数据',(s,get)=>{
 const d='2027-01-02'
 s.entries=[post('a',1,'payment',50,'2026-08-01'),post('b',2,'refund',13,'2026-11-30')]
 const before=JSON.stringify(s),months=lastMonths(operating(s,d))
 assert.equal(months[0].start,'2026-08-01');assert.equal(months[5].end,d)
 assert.deepEqual(months.map(x=>x.net),[50,0,0,-13,0,0]);assert.equal(months[4].turnover,200.12)
 assert.equal(JSON.stringify(s),before)
})
test('非老板角色不能启动总览计算',(s,get)=>{
 s.user.role='ops';assert.throws(get,/老板/)
 s.user.role='sales';assert.throws(get,/老板/)
})
test('同批线索两段转化，直接商机与来源不明的存量不混入',(s,get,result)=>{
 s.opportunities.push(deal('early'),deal('direct','won'))
 s.lead_paths=[{id:'won',qualified_at:when},{id:'now',qualified_at:when},{id:'lost',qualified_at:''}]
 const r=result()
 assert.equal(r.leads.length,4)
 assert.equal(r.qualificationRate,50)
 assert.equal(r.qualifiedWinRate,50)
 assert.equal(r.qualifiedWins.length,1)
})
test('计划按项目逐分抵扣，排除未来、归档和取消，退款重算',(s,get)=>{
 s.contracts[0].amount=100000
 const term=(n,date,amount)=>({...base,id:'m'+n,title:'期'+n,project_id:'p1',due_date:date,amount,owner_id:'two'})
 s.payment_plans=[term(2,'2027-01-01',70000),term(1,'2026-12-15',30000),{...term(0,'2026-11-01',9000),cancelled:1}]
 s.entries=[post('p',1,'payment',20000,when),post('invoice',1,'invoice',50000,when),post('p2',2,'payment',20000,when),
   post('future',1,'payment',10000,'2026-12-19'),{...post('removed',1,'payment',10000,when),archived:true}]
 const w=()=>get().projects.find(t=>t.project.id==='p1')
 assert.equal(get().lateCash,10000);assert.equal(w().bill.outstanding,80000)
 assert.deepEqual(w().schedule.rows.map(x=>x.left),[10000,70000])
 assert.equal(w().reasons[0].owner,'乙')
 s.entries.push(post('p3',1,'payment',10000.02,when))
 assert.equal(get().lateCash,0);assert.equal(w().schedule.rows[1].applied,0.02)
 s.entries.push(post('r',1,'refund',0.03,when))
 assert.equal(get().lateCash,0.01)
 s.projects[0].status='completed';assert.equal(get().lateCash,0.01)
 s.projects[0].archived=true;assert.equal(get().lateCash,0)
})
test('执行人与客户负责人独立，新增沟通不能冲销未办任务',(s,get)=>{
 s.work_tasks=[{...base,id:'a1',status:'open',opportunity_id:'now',owner_id:'two',due_date:'2026-12-16',title:'核对附件'},
   {...base,id:'a2',status:'open',project_id:'p1',owner_id:'two',due_date:when,kind:'supplement',title:'补件'}]
 s.followups=[log('latest','now','',when)]
 assert.equal(get().overdue.length,1)
 assert.equal(get().overdue[0].owner,'乙')
 assert.equal(get().overdue[0].title,'核对附件')
 assert.equal(get().alerts[0].reasons[0].kind,'supplement')
 s.work_tasks[0].status='done';s.work_tasks[1].status='done'
 assert.equal(get().overdue.length,0);assert.equal(get().alerts.length,0)
})
test('指定提前支付的尾款不能冲销首期，余款按期分摊',(s,get)=>{
 s.contracts[0].amount=100
 s.payment_plans=[{...base,id:'a',project_id:'p1',due_date:'2026-12-01',amount:30},
    {...base,id:'b',project_id:'p1',due_date:'2027-01-01',amount:70}]
 s.entries=[{...post(1,1,'payment',25,when),plan_id:'b'},post(2,1,'payment',12,when),
    {...post(3,1,'refund',5,when),plan_id:'b'}]
 const schedule=get().projects.find(p=>p.project.id==='p1').schedule
 assert.equal(schedule.overdue,18)
 assert.deepEqual(schedule.rows.map(r=>[r.designated,r.automatic,r.left]),[[0,12,18],[20,0,50]])
})
console.log('PASS ALL · '+passed+' 组经营指标与异常判定')
