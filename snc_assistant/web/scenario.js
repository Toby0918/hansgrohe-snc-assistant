
// Changes are signed adjustments to planned receipts. Never mutate imported rows.
let edits=new Map(), original, inspecting=null
function beginScenario(){
 edits.clear();overrides.clear()
 original=structuredClone(data)
 inspecting=null
}
function simulatedBand(stock,low,high){
 return stock<=0?'red':stock<low?'orange':stock>high?'gray':'green'
}
function dispatchText(b,plan){
 if(b==='wait')return '库存待核，勿据此放行'
 if(b==='gray')return plan>0?'暂停排柜，复核计划':'超限，勿排货'
 if(b==='red'||b==='orange')return plan>0?'核自有库存，评估增发':'核库存及计划，评估补发'
 return !Number.isFinite(plan)?'计划待核':plan?'按计划复核':'区间内，无计划量'
}
const adjusted=v=>Math.round(v*1e6)/1e6
// Customer bands and dispatch actions always use the original SNC limits.
function orderTarget(x,i){
 return x.reserveActive?x.reserve?.target:x.m[1][i]
}
function needsOrder(x,i){
 if(!x.reserveActive)return ['red','orange'].includes(x.s[i])
 const target=orderTarget(x,i)
 return weeks[i]!=='Initial'&&Number.isFinite(target)&&Number.isFinite(x.m[0][i])&&x.m[0][i]<target
}
function reserveOrders(plan){
 if(!plan)return
 orders=[]
 for(const x of rows){
  x.reserveActive=true
  x.reserve=Object.hasOwn(plan.items,x.id)?plan.items[x.id]:null
  const r=x.reserve
  const raw=original['复核总览'].find(a=>a[0]===x.id)
  x.a=raw.slice()
  const conflict=r?.pack&&raw[7]&&r.pack!==raw[7]
  x.a[7]=conflict?null:r?(r.pack||raw[7]):null
  x.a[8]=!r?'未列入备库':conflict?'箱规冲突':r.pack?'备库表':raw[7]?'装箱率表':'缺每箱套数'
  x.a[9]=!r?'':conflict?'备库表 '+r.pack+' 套，装箱率表 '+raw[7]+' 套':r.pack?plan.sheet+' · '+(r.pack_cell||('第 '+r.row+' 行')):raw[9]||'备库表无有效值'
  const [stock,,high,receipts,,,amount,balance,status]=x.m
  for(let i=0;i<weeks.length;i++){
   amount[i]=balance[i]=null
   status[i]=!r?'未列入备库，不提示补单':weeks[i]==='Initial'?'初始值不试算':
    !Number.isFinite(r.target)?'备库目标待核':!Number.isFinite(stock[i])?'库存待核':'达到备库目标'
   if(!needsOrder(x,i))continue
   const gap=r.target-stock[i],size=x.a[7]
   const boxes=size?Math.ceil(gap/size):null
   const qty=boxes?boxes*size:null
   const after=qty?adjusted(stock[i]+qty):null
   amount[i]=qty;balance[i]=after
   const risk=qty?stock.findIndex((v,j)=>j>=i&&Number.isFinite(v)&&Number.isFinite(high[j])&&v+qty>high[j]):-1
   const follow=risk>=0?numWeek(weeks[risk])+' 超客户上限，核对出货':x.s.slice(i).includes('wait')?'客户水位或库存待核':'表内未见超限'
   status[i]=qty?'低于备库目标':x.a[8]
   orders.push([x.id,weeks[i],status[i],stock[i],r.target,high[i],gap,size,boxes,qty,after,receipts[i],qty?follow:'核实每箱套数',x.a[9]])
  }
 }
 const headings=original['补单试算'][0].slice()
 headings[4]='最小备库数量';headings[5]='客户上限'
 data['补单试算']=[headings,...orders]
}
function recalc(){
 const prior=original['业务周表'], updated=new Map()
 let simulatedOrders=[]
 for(const x of rows){
  const changes=edits.get(x.id)
  const offset=x.a[10]-1
  x.m=prior.slice(offset,offset+10).map(r=>r.slice(2))
  x.s=weeks.map((_,i)=>band(x,i))
  if(!changes)continue
  const [stock,low,high,plan,,,increment,after,trial,action]=x.m
  let carry=0
  for(let i=0;i<weeks.length;i++){
   if(weeks[i]==='Initial')continue
   const delta=changes.get(i)||0
   carry+=delta
   if(delta)plan[i]=Number.isFinite(plan[i])?plan[i]+delta:`新增 ${delta}`
   if(x.s[i]==='wait')continue
   stock[i]=adjusted(stock[i]+carry)
   x.s[i]=simulatedBand(stock[i],low[i],high[i])
  }
  for(let i=0;i<weeks.length;i++){
   if(weeks[i]==='Initial'||x.s[i]==='wait')continue
   const b=x.s[i],size=x.a[7],gap=adjusted(Math.max(0,low[i]-stock[i]))
   const currentPlan=Number.isFinite(plan[i])?plan[i]:changes.get(i)
   action[i]=dispatchText(b,currentPlan)
   increment[i]=after[i]=null
   trial[i]=b==='gray'?'超上限，勿补':'未低于下限'
   const label={green:'区间内',red:stock[i]===0?'零库存':'负库存',orange:'低于下限',gray:'超过上限'}[b]
   updated.set(x.id+'|'+weeks[i],[action[i],plan[i],stock[i],label])
   if(!['red','orange'].includes(b))continue
   let boxes=null,follow=''
   if(!gap)trial[i]='零库存，核目标'
   else if(!size)trial[i]=x.a[8]
   else{
    const count=Math.ceil(gap/size), value=adjusted(stock[i]+count*size)
    if(value>high[i])trial[i]=`${count} 箱超限，转人工`
    else{
     boxes=count;increment[i]=count*size;after[i]=value
     const next=stock.findIndex((v,k)=>k>i&&x.s[k]!=='wait'&&v+increment[i]>high[k])
     const missing=x.s.slice(i+1).includes('wait')
     follow=next>=0?weeks[next]+' 超限':missing?'后续有缺值':'表内未见超限'
     trial[i]=next>=0?'后续超限，转人工':missing?'后续缺值，转人工':'整箱试算'
    }
   }
   simulatedOrders.push([x.id,weeks[i],trial[i],stock[i],low[i],high[i],gap,size,boxes,increment[i],after[i],plan[i],follow,x.a[9]])
  }
 }
 orders=original['补单试算'].slice(1).filter(r=>!edits.has(r[0])).concat(simulatedOrders)
 ship=original['出货复核'].slice(1).map(r=>{
  const v=updated.get(r[0]+'|'+r[1])
  if(!v)return r
  const copy=r.slice()
  ;[copy[2],copy[3],copy[5],copy[8]]=v
  copy[9]='模拟 · 见查看调整'
  return copy
 })
 const hold=r=>r[2].startsWith('暂停排柜')
 ship.sort((a,b)=>Number(hold(b))-Number(hold(a)))
 summary={...summary,hold_count:ship.filter(hold).length}
 data['补单试算']=[original['补单试算'][0],...orders]
 const headers=original['出货复核'][0].slice()
 if(edits.size)headers[3]='计划收货（含模拟）'
 data['出货复核']=[headers,...ship]
 if(typeof reserve!=='undefined')reserveOrders(reserve)
}
function inspect(id,i){
 inspecting={id,i}
 const x=byID.get(id),base=x.a[10]-1
 const old=original['业务周表'][base+3][i+2],known=Number.isFinite(old)
 const originalStock=original['业务周表'][base][i+2]
 const change=edits.get(id)?.get(i)||0
 const valid=weeks[i]!=='Initial'&&x.s[i]!=='wait'
 const available=planCell(x,i).ok
 const next=x.m[3][i+1]
 const canMove=available&&next>0&&['orange','red'].includes(x.s[i])&&weeks[i+1]!=='Initial'&&x.s[i+1]!=='wait'&&Number.isInteger(next)
 const rolling=roll(x)[i]
 const box=available?`<div class="sim"><label for="quantity">${known?'调整后计划收货（件）':'新增计划收货（件）'}</label>
 <small>原计划 ${n(old)} · 原预计库存 ${n(originalStock)}${known?'':' · 原计划空白，仅模拟增量'}</small>
 <div class="line"><input id="quantity" type="number" min="0" step="1" max="999999999" value="${known?old+change:change}">${btn('apply','应用试算','','primary')}</div>
 <div id="live" aria-live="polite"></div><div class="quick">
 ${x.m[6][i]?btn('suggest',`加 ${n(x.m[6][i])} 件`):''}${known&&old?btn('zero','暂停本周'):''}
 ${canMove?`<label>从 ${esc(numWeek(weeks[i+1]))} 提前（最多 ${n(next)} 件）<input type="number" id="transfer" required min="1" max="${next}" step="1" value="${next}"></label>`+btn('move','提前至本周'):''}${change?btn('undo','撤销本周'):''}</div>
 <small>按原周列向后结转。调拨须先核实工厂现货与交期。仅本页模拟，不写入 SNC。</small></div>`:valid?'<p>原计划缺失、重复或数值异常，核对指标明细后再调整。</p>':''
 show(`<h2>${esc(id)} · ${esc(numWeek(weeks[i]))}</h2>${box}<div id="facts">${rolling?`<p><b>逐周结转</b>　${esc(rolling.formula)}</p><h3>单周独立复核</h3>`:""}${detail(id,i)}${trace(x,i)}</div>`)
 if(available)live()
}
function live(){
 const {id,i}=inspecting,x=byID.get(id),old=original['业务周表'][x.a[10]+2][i+2]
 const q=$('#quantity'),v=q.valueAsNumber
 if(!q.value||!q.validity.valid||!Number.isSafeInteger(v)){
  $('#live').textContent='请输入非负整数件数';return null
 }
 const delta=v-(Number.isFinite(old)?old:0)
 const value=adjusted(x.m[0][i]+delta-(edits.get(id)?.get(i)||0))
 const b=simulatedBand(value,x.m[1][i],x.m[2][i])
 const size=x.a[7],target=orderTarget(x,i)
 const gap=Number.isFinite(target)?Math.max(0,target-value):0
 const count=size?Math.ceil(gap/size):0
 const risk=gap?` · 尚缺 ${n(gap)} 件`+(size?(!x.reserveActive&&value+count*size>x.m[2][i]?' · 整箱超限':` · 建议补 ${n(count*size)} 套（${count} 箱）`):' · '+esc(packReason(x))):''
 $('#live').innerHTML=`${tag(b)} 预计 ${n(value)} 件${x.reserveActive?(Number.isFinite(target)?' · 备库目标 '+n(target):' · '+(x.reserve?'目标待核':'未列入备库')):''}${risk}<small>${esc(dispatchText(b,Number.isFinite(old)||v?v:null))}${size&&delta%size?' · 非整箱调整，请核实':''}</small>`
 return delta
}
function changePlan(act){
 const {id,i}=inspecting,x=byID.get(id),q=$('#quantity')
 if(act==='suggest'||act==='zero'){
  q.value=act==='zero'?0:Number(q.value)+x.m[6][i];live();return
 }
 const m=new Map(edits.get(id))
 const set=(index,value)=>value?m.set(index,value):m.delete(index)
 if(act==='move'){
  const shift=$('#transfer'),units=shift.valueAsNumber
  if(!shift.reportValidity()||!Number.isSafeInteger(units)||units<1)return
  set(i,(m.get(i)||0)+units);set(i+1,(m.get(i+1)||0)-units)
 }else{
  const delta=act==='undo'?0:live()
  if(delta===null)return
  set(i,delta)
 }
 if(m.size)edits.set(id,m);else edits.delete(id)
 updateGrid();inspect(id,i)
}
function updateGrid(){
 const scroll=$('.matrix'),left=scroll?.scrollLeft||0,top=scroll?.scrollTop||0
 recalc();render();$('.matrix')?.scrollTo(left,top)
}
function banner(){
 const count=[...edits.values()].reduce((a,m)=>a+m.size,0)
 return (count||overrides.size)?`<div class="simbar line"><span>模拟中 · 计划调整 ${count} 处 · 手填试算 ${overrides.size} 处，刷新后恢复原值</span>${btn('diff','查看调整')}${btn('clear','全部还原')}</div>`:''
}
function diff(){
 let list=[]
 for(const [id,m] of edits){
  const x=byID.get(id)
  for(const [i,v] of m)list.push([id,weeks[i],original['业务周表'][x.a[10]+2][i+2],v,x.m[3][i],x.m[0][i],x.m[9][i]])
 }
 for(const x of rows)if([...overrides.keys()].some(k=>k.startsWith(x.id+'|'))){
  roll(x).forEach((r,i)=>{if(r?.manual)list.push([x.id,weeks[i],'结转试算',r.qty,'未改计划',r.after,r.action])})
 }
 show('<h2>本页试算调整</h2>'+table(['料号','周次','原计划','增减','调整后计划','预计库存','出货提醒'],list),true)
}



let editing=null
function planCell(x,i){
 const raw=original['业务周表'][x.a[10]+2][i+2]
 const plans=x.metrics.filter(r=>r[2]==='Planned Receipts')
 const blank=plans.length===1&&[null,''].includes(plans[0][i+5])
 const ok=weeks[i]!=='Initial'&&x.s[i]!=='wait'&&(Number.isSafeInteger(raw)||blank)
 return {ok,blank,base:blank?0:raw}
}
function slot(x,i,plan=false){
 const id=esc(x.id),state=x.s[i],{ok}=planCell(x,i)
 const value=x.m[plan?3:0][i],changed=edits.get(x.id)?.has(i)
 const hint=ok?'编辑计划收货':'查看来源和明细'
 const attrs=`data-val="${id}" data-index="${i}"`
 return `<td><div class="slot"><button class="${plan?'planCell':'cell'} ${state} ${changed?'changed':''}" data-act="${ok?'edit':'inspect'}" ${attrs} title="${hint} · ${txt[state]} · ${esc(x.m[9][i])}">${n(value)}</button>${ok?`<button class="explain" data-act="inspect" ${attrs} aria-label="${id} ${esc(weeks[i])} 详情" title="查看详情与提前收货">${icon('info')}</button>`:''}</div></td>`
}
function startEdit(el){
 const id=el.dataset.val,i=+el.dataset.index,x=byID.get(id)
 const {ok,blank,base}=planCell(x,i)
 if(!ok)return inspect(id,i)
 const before=edits.get(id)?.get(i)||0
 const input=document.createElement('input')
 input.id='inlineQty';input.inputMode='numeric';input.autocomplete='off'
 input.setAttribute('aria-label',blank?'新增计划收货件数':'计划收货总件数')
 input.value=base+before
 editing={x,i,base,blank,before,input,el}
 el.hidden=true;el.before(input)
 input.addEventListener('input',previewEdit)
 input.addEventListener('keydown',e=>{
  if(['Escape','Enter','Tab'].includes(e.key)){
   e.preventDefault()
   const step=e.shiftKey?-1:1
   if(!finishEdit(e.key!=='Escape'))return
   const cells=[...document.querySelectorAll('.cell[data-act=edit]')].filter(b=>b.dataset.val===id)
   const at=cells.findIndex(b=>+b.dataset.index===i)
   if(at>=0&&e.key==='Tab'&&cells[at+step])startEdit(cells[at+step])
   else if(at>=0)cells[at].focus({preventScroll:true})
  }
 })
 input.focus({preventScroll:true});input.select();previewEdit()
}
function previewEdit(){
 const {x,i,base,blank,before,input}=editing
 const box=$('#quickEdit')
 box.hidden=false
 const title=`<b>${esc(x.id)} · ${esc(numWeek(weeks[i]))}</b> ${blank?'新增计划':'计划总量'}（件）`
 if(!/^\d{1,9}$/.test(input.value)){
  input.className='red';box.innerHTML=title+'　请输入 0 至 999999999 的整数，Esc 取消';return null
 }
 const v=Number(input.value),delta=v-base
 const value=adjusted(x.m[0][i]+delta-before),lo=x.m[1][i],hi=x.m[2][i]
 const b=simulatedBand(value,lo,hi)
 input.className=b
 box.innerHTML=`${title}　预计 ${n(x.m[0][i])} → <b>${n(value)}</b>　范围 ${n(lo)} – ${n(hi)}　${tag(b)} ${esc(dispatchText(b,blank&&!v?null:v))}　<small>Enter 确认 · Tab 下一周 · Esc 取消</small>`
 return delta
}
function finishEdit(save){
 if(!editing)return true
 if(editing.trial)return finishTrial(save)
 const {x,i,input,el,before}=editing
 const delta=save?previewEdit():before
 if(delta===null){input.focus();return false}
 input.remove();el.hidden=false;editing=null;$('#quickEdit').hidden=true
 if(delta!==before){
  const m=new Map(edits.get(x.id))
  if(delta)m.set(i,delta);else m.delete(i)
  if(m.size)edits.set(x.id,m);else edits.delete(x.id)
  updateGrid()
 }
 return true
}
function trace(x,i){

 const count=x.m[0].filter(Number.isFinite).length
 const tableRows=x.metrics.map(r=>[r[2],r[5+i]??'空白',r[4]])
 return `<details class="trace" ${x.s[i]==='wait'?'open':''}><summary>原表指标与行号 · ${tableRows.length} 项</summary><p>原表共 ${weeks.length} 列，预计库存有值 ${count} 列。以下保留原始格式。</p>${table(['原始指标','本列原值','来源行'],tableRows)}</details>`
}


// Projected Stock is the closing balance. Its week-to-week movement already nets demand.
const overrides=new Map()
function roll(x,explain=true){
 const [stock,customerLow,high,plan,demand,transit]=x.m
 const low=x.reserveActive?weeks.map(()=>x.reserve?.target):customerLow
 const size=x.a[7]
 let carry=0,prev=null
 return weeks.map((week,i)=>{
  if(week==='Initial'||!Number.isFinite(low[i])||!Number.isFinite(stock[i])||(!x.reserveActive&&x.s[i]==='wait')){
   prev=null
   return null
  }
  const key=x.id+'|'+week
  const need=demand[i],arrival=transit[i]
  let net=adjusted(stock[i]+carry)
  let formula=explain&&`预计 ${n(stock[i])} + 前期试算 ${n(carry)} = ${n(net)}（原预计库存已含当周净变化）`
  if(prev!==null&&Number.isFinite(need)){
   const inbound=Number.isFinite(arrival)?arrival:0
   const other=adjusted(stock[i]-stock[i-1]+need-inbound)
   net=adjusted(prev+inbound+other-need)
   if(explain)formula=`上周补后 ${n(prev)}${inbound?' + 在途 '+n(inbound):''}${other?' + 其他净变动 ('+n(other)+')':''} − 需求 ${n(need)} = ${n(net)}`
  }
  const gap=Math.max(0,low[i]-net)
  const suggested=gap?(size?Math.ceil(gap/size)*size:null):0
  const over=!x.reserveActive&&suggested>0&&adjusted(net+suggested)>high[i]
  const auto=over?null:suggested
  const manual=overrides.has(key)
  const qty=manual?overrides.get(key):auto
  const after=adjusted(net+(qty??0))
  const band=simulatedBand(after,low[i],x.reserveActive?Infinity:high[i])
  const action=qty===null?(over?'整箱超限，待核':'箱规待核'):band==='gray'?'超限，暂停':band!=='green'?'仍需复核':manual?(size&&qty%size?'手填 · 非整箱':'手填试算'):qty?'整箱试算':'无需新增'
  carry=adjusted(carry+(qty??0))
  prev=after
  return {gap,over,suggested,key,net,qty,after,band,manual,action,formula:explain&&formula+(qty===null?'，未追加':`；加 ${n(qty)} = ${n(after)}`)}
 })
}
function expanded(x,cols){
 const trial=roll(x)
 const advice=r=>{
  if(r.manual)return r.action+' · '+n(r.qty)+' 套'
  if(r.over)return '整箱会超上限，请核对'
  if(r.qty===null)return packReason(x)
  if(!r.gap)return r.band==='gray'?'超上限，暂停':r.band==='red'?'核实补货目标':'不用补'
  return '建议补 '+n(r.qty)+' 套（'+n(r.qty/x.a[7])+' 箱）'
 }
 const line=(label,cell)=>`<tr class="extra"><td>${label}</td>${cols.map(cell).join('')}</tr>`
 let html=['客户最低库存','客户最高库存','计划收货','需求','在途'].map((t,j)=>line(t,i=>j===2?slot(x,i,true):`<td>${n(x.m[j+1][i])}</td>`)).join('')
 const field=(t,fn)=>line(t,i=>trial[i]?fn(trial[i],i):'<td>—</td>')
 if(x.reserveActive){
  html+=line('最小备库数量',()=>`<td>${x.reserve?n(x.reserve.target):'未列入'}</td>`)
  if(!Number.isFinite(x.reserve?.target))return html+line('出货复核 · 计划',i=>`<td>${esc(x.m[9][i])}</td>`)
 }
 html+=field('扣需求后 · 补前',r=>`<td title="${esc(r.formula)}">${n(r.net)}</td>`)
 html+=field(x.reserveActive?'距备库目标':'距离下限',r=>`<td>${r.gap?'还差 '+n(r.gap)+' 套':'已达目标'}</td>`)
 html+=field('补单建议',(r,i)=>`<td class="suggestion" data-index="${i}" data-val="${esc(x.id)}"><b>${esc(advice(r))}</b><small>${r.gap?(r.over?'整箱需 '+n(r.suggested)+' 套':x.a[7]?'每箱 '+n(x.a[7])+' 套':'至少需补 '+n(r.gap)+' 套'):''}</small></td>`)
 html+=field('试补套数 · 可改',(r,i)=>`<td class="increment"><button class="${r.manual?'custom':''}" data-act="trial" data-index="${i}" data-val="${esc(x.id)}" title="单击改套数，留空恢复自动">${r.qty===null?'填数量':n(r.qty)}</button></td>`)
 html+=field('补后库存 · 结转',r=>`<td><span class="rolling ${r.band}" title="${esc(r.formula)}">${r.qty===null?"未试补 · ":""}${n(r.after)}</span></td>`)

 return html+line('出货复核 · 计划',i=>`<td>${n(x.m[9][i])}</td>`)
}
function editTrial(el){
 const x=byID.get(el.dataset.val),i=+el.dataset.index,r=roll(x)[i]
 const input=document.createElement('input')
 input.id='trialQty';input.inputMode='numeric';input.value=r.qty??''
 input.setAttribute('aria-label','试补套数，留空恢复自动')
 input.placeholder='自动'
 editing={trial:true,x,i,input,el,r}
 el.hidden=true;el.before(input)
 input.addEventListener('input',previewTrial)
 input.addEventListener('keydown',e=>{
  if(['Escape','Tab','Enter'].includes(e.key)){
   e.preventDefault()
   if(!finishEdit(e.key!=='Escape'))return
   if(e.key==='Tab'){
    const next=document.querySelector('[data-act=trial][data-index="'+(i+(e.shiftKey?-1:1))+'"]')
    if(next)editTrial(next)
   }
  }
 })
 input.focus({preventScroll:true});input.select();previewTrial()
}
function previewTrial(){
 const {x,i,input,r}=editing,box=$('#quickEdit')
 box.hidden=false
 if(!/^\d{0,9}$/.test(input.value)){
  box.textContent='请填非负整数，或留空恢复自动';return false
 }
 if(!input.value){box.textContent='确认后恢复自动整箱试算';return true}
 const after=adjusted(r.net+Number(input.value))
 const b=simulatedBand(after,x.m[1][i],x.m[2][i])
 input.className=b
 box.innerHTML=`${esc(x.id)} · ${esc(numWeek(weeks[i]))}　扣需求后 ${n(r.net)} + 增量 ${n(+input.value)} = 补后 ${n(after)} ${tag(b)}　<small>仅结转试算行 · 留空恢复自动 · Esc 取消</small>`
 return true
}
function finishTrial(save){
 const {input,el,r}=editing
 if(save&&!previewTrial()){input.focus();return false}
 const changed=save&&input.value!==String(r.qty??'')
 if(changed){
  if(input.value)overrides.set(r.key,+input.value)
  else overrides.delete(r.key)
 }
 editing=null;input.remove();el.hidden=false;$('#quickEdit').hidden=true
 if(changed)updateGrid()
 return true
}

