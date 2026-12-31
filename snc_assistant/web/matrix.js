
function matrix(){
 const counts=[rows.length,orders.length,summary.hold_count,rows.filter(x=>x.a[2]===0).length]
 const labels=['全部','补单','暂停排柜','待核']
 const heads=['料号总数','单周缺口','暂停排柜','无法判断的料号']
 const partial=rows.filter(x=>x.a[2]===0&&x.m[0].some(Number.isFinite)).length
 const subs=['按文件去重','未计入前期试补','已有计划且超上限',`有库存值 ${partial} · 无库存值 ${counts[3]-partial}`]
 const stat=counts.map((v,j)=>`<button class="stat k${j} ${tab===labels[j]?'selected':''}" data-act="tab" data-val="${labels[j]}"><span class="line">${heads[j]}<i>${icon(['logo','order','truck','warn'][j])}</i></span><strong>${n(v)}</strong><small>${subs[j]}</small></button>`).join('')
 const cols=weeks.map((w,i)=>i).filter(i=>week?weeks[i]===week:weeks[i]!=='Initial')
 const visible=week&&week!=='Initial'?cols.concat(weeks.map((_,i)=>i).slice(cols[0]+1,cols[0]+5)):cols
 const eligible=(x,i)=>tab==='全部'||(tab==='补单'&&weeks[i]!=='Initial'&&needsOrder(x,i))||(tab==='暂停排柜'&&x.s[i]==='gray'&&x.m[9][i].startsWith('暂停排柜'))||(tab==='待核'&&x.a[2]===0)
 const candidates=rows.filter(x=>x.id.includes(query))
 const active=selectedActions.size+selectedBands.size
 const list=candidates.filter(x=>cols.some(i=>eligible(x,i)&&matchesStatus(x,i)))
 const extra=tab==='暂停排柜'&&week&&week!=='Initial'?candidates.filter(x=>x.s[cols[0]]==='gray'&&!eligible(x,cols[0])&&matchesStatus(x,cols[0])):[]
 const hint=week&&week!=='Initial'?`<div class="weekHint">按 ${esc(numWeek(week))} 筛选 · 右侧展示后 ${visible.length-1} 周预计库存${tab==='暂停排柜'?` · 当周需暂停 ${list.length} 个，另有 ${extra.length} 个超上限但无正数计划收货 ${extra.length?btn('allHigh','查看当周全部超限','','blue'):''}`:''}</div>`:''
 const exportGrid=()=>[['料号','每箱套数',...visible.map(i=>numWeek(weeks[i])+' 预计库存'),...visible.map(i=>numWeek(weeks[i])+' 出货复核')],...list.map(x=>[x.id,x.a[7],...visible.map(i=>x.m[0][i]),...visible.map(i=>x.m[9][i])])]
 const filters=(showFilters||active)?filterStrip(candidates.flatMap(x=>cols.filter(i=>eligible(x,i)&&weeks[i]!=='Initial').map(i=>[x,i]))):''
 page=Math.min(page,Math.max(0,Math.ceil(list.length/24)-1))
 let head=`<th>料号 · 预计库存</th>`+visible.map(i=>`<th class="${returnList?.target===i?'targetWeek':''}">${esc(numWeek(weeks[i]))}</th>`).join('')
 let body=list.slice(page*24,page*24+24).map(x=>`<tr><td>${btn('expand',icon('next')+esc(x.id),x.id,x.id===openID?'expanded':'')}${firstAdvice(x,cols,eligible)}${tab==='待核'?`<small class="why">${x.reason}</small>`:''}</td>${visible.map(i=>slot(x,i)).join('')}</tr>`+(x.id===openID?expanded(x,visible):'')).join('')
 return topbar()+`<main class="wide overview"><div class="line heading"><div><h1>库存总览</h1><p>${source()}</p>${rows[0]?.reserveActive?`<p>补单按 ${esc(reserve.file)} · 已匹配 ${rows.filter(x=>x.reserve).length} 个型号 · 出货及主表颜色按客户水位</p>`:'<p>未导入备库表，当前按客户下限试算。请点「备库对照」导入。</p>'}</div>${typeof reservePanel==='function'?btn('reserve','备库对照','','blue'):''}${btn('simpleOrders','补单清单')}${btn('shipping',returnList?'返回筛选结果':'出货复核','','primary')}</div>${banner()}<section class="stats">${stat}</section>
 <section class="panel ${largeGrid?'largeGrid':''}"><div class="toolbar line"><h2>${tab==='全部'?'库存周表':tab+' · 周表'}</h2>${excelButton(tab+'周表',exportGrid)}${btn('largeGrid',largeGrid?'退出全屏':'全屏')}${btn('packs',packSummary())}${search()}${period()}${week==='Initial'?'':btn('filters',active?'取消筛选 ('+active+')':showFilters?'收起筛选':'状态筛选')}</div>${hint}${filters}
 <div class="legend">${['green','orange','red','gray','wait'].map(s=>`<span><i class="${s}"></i>${txt[s]}</span>`).join('')}<span>悬停看补单建议 · 点数字改计划 · 点料号展开</span></div>${openID?`<p class="rollnote">展开行按周结转，已扣需求。按${rows[0]?.reserveActive?"最小备库数量":"下限"}试算，蓝色试补套数可改，清空恢复自动。顶部缺口和出货提醒只按计划计算。</p>`:''}<div id="quickEdit"  aria-live="polite" hidden></div>
 ${list.length?`<div class="scroll matrix"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`:empty()}${paging(list.length,24)}</section></main>`
}


let simpleView=true,shippingView=false,returnList=null,showFilters=false
const selectedActions=new Set(),selectedBands=new Set()
const labelsByAction=new Map([
 ['暂停排柜，复核计划','暂停排柜'],['超限，勿排货','超限勿排货'],
 ['核库存及计划，评估补发','评估补发'],['核自有库存，评估增发','评估增发'],
 ['按计划复核','按计划复核'],['区间内，无计划量','无计划量'],
 ['计划待核','计划待核'],['库存待核，勿据此放行','库存待核']
])
function clearChoices(){
 selectedActions.clear();selectedBands.clear()
}
function initReview(){
 clearChoices();returnList=null;shippingView=showFilters=false
 const [view,target]=location.hash.slice(1).split('/')
 simpleView=view!=='shipping'&&!byID.has(view)
 if(view==='shipping'){
  shippingView=true
  if(weeks.includes(target)&&target!=='Initial')week=target
 }
}
function matchesStatus(x,i){
 return (!selectedActions.size||selectedActions.has(x.m[9][i]))&&
        (!selectedBands.size||selectedBands.has(x.s[i]))
}
function filterStrip(base){
 const actions=new Map(),bands=new Map()
 const add=(m,k)=>m.set(k,(m.get(k)||0)+1)
 for(const [x,i] of base){
  if(!selectedBands.size||selectedBands.has(x.s[i]))add(actions,x.m[9][i])
  if(!selectedActions.size||selectedActions.has(x.m[9][i]))add(bands,x.s[i])
 }
 const choices=(name,type,items,counts,picked)=>{
  const chip=([key,label])=>{
   const on=key?picked.has(key):!picked.size
   const total=key?counts.get(key)||0:[...counts.values()].reduce((a,b)=>a+b,0)
   return `<button class="choice" data-act="${type}" data-val="${esc(key)}" aria-pressed="${on}" title="${esc(key&&type==='actionFilter'?key:label)}">${type==='bandFilter'&&key?`<i class="${key}"></i>`:''}${esc(label)} <small>${n(total)}</small></button>`
  }
  return `<div role="group" aria-label="${name}" class="choiceRow"><b>${name}</b><div>${chip(['','全部'])}${items.map(chip).join('')}</div></div>`
 }
 return `<div class="filters">${choices('复核动作','actionFilter',[...labelsByAction].filter(([k])=>k!=='区间内，无计划量'||actions.has(k)||selectedActions.has(k)),actions,selectedActions)}
 ${choices('库存状态','bandFilter',['red','orange','gray','green','wait'].map(k=>[k,txt[k]]),bands,selectedBands)}
 <div class="filterHelp">同一行可多选，两行同时生效。数字按料号和周次统计。${btn('reset','清空筛选','','blue')}</div></div>`
}
function shipping(){
 const indices=new Map(weeks.map((w,i)=>[w,i]))
 const base=ship.filter(r=>(!week||week===r[1])&&r[0].includes(query)).map(r=>[byID.get(r[0]),indices.get(r[1])])
 const list=base.filter(([x,i])=>matchesStatus(x,i))
 page=Math.min(page,Math.max(0,Math.ceil(list.length/16)-1))
 const body=list.slice(page*16,page*16+16).map(([x,i])=>{
  const plan=x.m[3][i]
  return `<button class="task" data-act="locate" data-val="${esc(x.id)}" data-index="${i}" title="打开该料号的周表">
   <span><b>${esc(x.id)}</b><small>${esc(numWeek(weeks[i]))}</small></span>
   <span>${tag(x.s[i],esc(x.m[9][i]))}<small>${txt[x.s[i]]}</small></span>
   <span>${n(x.m[0][i])}<small>预计库存</small></span>
   <span>${n(x.m[1][i])} – ${n(x.m[2][i])}<small>库存下限 – 上限</small></span>
   <span>${plan==null||plan==='—'?'待核':n(plan)}<small>计划收货</small></span>${icon('next')}</button>`
 }).join('')
 return topbar()+`<main class="wide overview"><div class="line heading"><div><h1>出货复核</h1><p id="matchCount">共 ${n(list.length)} 条 · ${n(new Set(list.map(([x])=>x.id)).size)} 个料号</p></div>${btn('simpleOrders','补单清单')}${btn('matrixView',icon('grid')+' 切换到周表','','primary')}${btn('sheet','全部明细','出货复核')}</div>${banner()}
 <section class="panel dispatch"><div class="toolbar line">${excelButton('出货复核',()=>[['料号','周次','出货复核','预计库存','客户下限','客户上限','计划收货','在途'],...list.map(([x,i])=>[x.id,numWeek(weeks[i]),x.m[9][i],x.m[0][i],x.m[1][i],x.m[2][i],x.m[3][i],x.m[5][i]])])}${search()}${period()}</div>${filterStrip(base)}<div class="tasklist">${body||empty()}</div>${paging(list.length,16)}</section></main>`
}
function locateWeek(id,i){
 returnList={target:i,query,week,page,actions:[...selectedActions],bands:[...selectedBands],y:window.scrollY}
 clearChoices();shippingView=showFilters=false;page=0;query=openID=id;week='';tab='全部'
 render()
 const cell=$(`.cell[data-index="${i}"]`)
 if(cell){
  cell.closest('th,td').classList.add('located')
  $('.matrix').scrollLeft=Math.max(0,cell.offsetLeft-210)
  cell.scrollIntoView({block:'center',inline:'center'})
 }
}
function resumeShipping(){
 if(returnList){
  const saved=returnList
  clearChoices()
  saved.actions.forEach(k=>selectedActions.add(k))
  saved.bands.forEach(k=>selectedBands.add(k))
  query=saved.query;week=saved.week;page=saved.page;returnList=null
  shippingView=true;render();window.scrollTo(0,saved.y)
  return
 }
 if(week==='Initial')week=''
 if(tab==='补单'&&!rows[0]?.reserveActive&&!selectedBands.size){selectedBands.add('red');selectedBands.add('orange')}
 if(tab==='暂停排柜')selectedActions.add('暂停排柜，复核计划')
 if(tab==='待核')selectedBands.add('wait')
 shippingView=true;page=0;render()
}


function packSummary(){
 const scope=rows.filter(x=>!x.reserveActive||x.reserve),matched=scope.filter(x=>x.a[7]>0).length
 return `箱规匹配 ${matched} / ${scope.length}`
}
function packReason(x){
 if(x.reserveActive)return x.a[8]==='箱规冲突'?x.a[9]:x.a[8]
 const note=data['处理记录']?.find(row=>row[0]==='箱规来源')?.[1]
 if(note?.startsWith('未提供'))return '未导入装箱率表'
 return {'缺箱规':'未找到对应料号','箱规冲突':'每箱数量有冲突','箱规无效':'未读到有效每箱套数，请重选备库表'}[x.a[8]]||'请确认每箱套数'
}
function showPacks(){
 const source=data['处理记录']?.find(row=>row[0]==='箱规来源')?.[1]
 const name=rows[0]?.reserveActive?reserve.file:source?.split(' / SHA256')[0].split(/[\\/]/).pop()
 const absent=rows[0]?.reserveActive?Object.keys(reserve.items).filter(id=>!byID.has(id)):[]
 const records=rows.filter(x=>!x.reserveActive||x.reserve).sort((a,b)=>Number(!!a.a[7])-Number(!!b.a[7]))
 show(`<h2>${packSummary()}</h2><p>${name?'本次来源 · '+esc(name):'本次周表的箱规匹配结果'}。未匹配的料号排在前面，仍然显示距离下限的缺口。</p>
 ${absent.length?'<p>备库表有但周表未找到 · '+absent.map(esc).join('、')+'</p>':''}
 <p>按完整料号匹配，保留前导零。请核对装箱率表的料号、每箱套数和重复记录。有冲突时请核对两份表，修正后重新导入。已保存的表会自动沿用。</p>
 ${table(['料号','套 / 箱','匹配情况','工作表与单元格'],records.map(x=>[x.id,x.a[7],x.a[7]?x.a[8]:packReason(x),x.a[9]||'—']))}`,true)
}
function firstAdvice(x,cols,eligible){
 const i=cols.find(k=>weeks[k]!=='Initial'&&eligible(x,k)&&matchesStatus(x,k)&&needsOrder(x,k))
 if(i===undefined)return ''
 const gap=orderTarget(x,i)-x.m[0][i],size=x.a[7]
 if(x.reserveActive){
  const r=roll(x,false)[i]
  const message=r?.manual?'手填 '+n(r.qty)+' 套':r?.qty===null?'缺 '+n(r.gap)+' 套 · 核箱规':r?.qty?'建议补 '+n(r.qty)+' 套':'前期试补已覆盖'
  return `<button class="firstAdvice" data-act="shortage" data-val="${esc(x.id)}" data-index="${i}">${esc(numWeek(weeks[i]))} · ${message}</button>`
 }
 const qty=size?Math.ceil(gap/size)*size:null
 const tip=gap<=0?'核实目标':!size?`缺 ${n(gap)} 套 · 核箱规`:!x.reserveActive&&x.m[0][i]+qty>x.m[2][i]?`缺 ${n(gap)} 套 · 整箱超限`:`建议补 ${n(qty)} 套`
 return `<button class="firstAdvice" data-act="shortage" data-val="${esc(x.id)}" data-index="${i}" title="查看单周缺口与后续风险">${esc(numWeek(weeks[i]))} · ${tip}</button>`
}


function simpleOrders(){
 const matched=rows.filter(x=>x.reserve)
 const list=[],pending=[]
 for(const x of matched){
  if(!String(x.id).toLowerCase().includes(query.trim().toLowerCase()))continue
  const trial=roll(x,false)
  trial.forEach((r,i)=>{
   if(weeks[i]==='Initial'||(week&&weeks[i]!==week))return
   if(!r||r.qty===null){
    const reason=!Number.isFinite(x.reserve.target)?'缺备库目标':!r?'缺预计库存':`缺口 ${n(r.gap)} 套，${x.a[8]==='箱规冲突'?esc(x.a[9]):'未确认每箱套数'}`
    pending.push([x,i,reason])
   }else if(r.qty>0||r.manual)list.push([x,i,r])
  })
 }
 list.sort((a,b)=>a[1]-b[1]||String(a[0].id).localeCompare(String(b[0].id)))
 const exportOrders=()=>[['料号','补货周','建议补单（套）','每箱套数','最低备库','预计库存','前期试补','补前','缺口','补后','说明'],
  ...list.map(([x,i,r])=>[x.id,numWeek(weeks[i]),r.qty,x.a[7],x.reserve.target,x.m[0][i],adjusted(r.net-x.m[0][i]),r.net,adjusted(r.gap),r.after,r.manual?'手填':'整箱建议']),
  ...pending.map(([x,i,reason])=>[x.id,numWeek(weeks[i]),null,x.a[7],x.reserve.target,x.m[0][i],null,null,null,null,reason])]
 const limit=20
 page=Math.min(page,Math.max(0,Math.ceil(list.length/limit)-1))
 const jump=(x,i)=>`<button class="blue" data-act="orderWeek" data-val="${esc(x.id)}" data-index="${i}">查看周表</button>`
 const items=list.slice(page*limit,page*limit+limit).map(([x,i,r])=>{
  const stock=x.m[0][i],carry=adjusted(r.net-stock),size=x.a[7]
  return `<details class="orderItem"><summary class="orderGrid" data-val="${esc(x.id)}" data-index="${i}"><strong>${esc(x.id)}</strong><span>${esc(numWeek(weeks[i]))}</span><b>${r.manual?'手填 ':''}${n(r.qty)} 套</b>${icon('next')}</summary>
  <div class="orderMath"><strong>怎么算的</strong>
  <p>预计库存 ${n(stock)} 套（已扣需求）＋ 前期累计试补 ${n(carry)} 套 ＝ 补前 ${n(r.net)} 套</p>
  <p>最低备库 ${n(x.reserve.target)} 套，${r.gap?'还差 '+n(r.gap)+' 套':'已达标'}。${size&&r.gap?`每箱 ${n(size)} 套，向上取整为 ${n(r.suggested/size)} 箱，建议补 ${n(r.suggested)} 套。`:r.gap?'每箱套数待确认。':''}</p>
  <p>补后库存 ${n(r.net)} ＋ ${n(r.qty)} ＝ <strong>${n(r.after)} 套</strong>${r.manual&&r.after<x.reserve.target?'，手填后仍低于目标':''}</p>${jump(x,i)}</div></details>`
 }).join('')
 const review=pending.length?`<details class="orderPending"><summary>待核 ${n(pending.length)} 条 · 展开查看原因</summary><div style="max-height:340px;overflow:auto">${pending.map(([x,i,reason])=>`<div class="line">${esc(x.id)} · ${esc(numWeek(weeks[i]))} · ${reason}${jump(x,i)}</div>`).join('')}</div></details>`:''
 const message=!reserve?'本机尚未导入备库表。首次请选择含最小备库数量和单箱数量的文件，以后只需换周表。':!matched.length?'备库表与周表没有匹配的料号，请检查文件。':query||week?'筛选范围内没有补单建议':pending.length?'可计算的周次暂无补单，请检查待核项。':'暂无需要补单的料号'
 return topbar()+`<main class="wide overview orderMain"><div class="line heading"><div><h1>补单清单</h1><p>${reserve?`${esc(reserve.file)} · 匹配 ${n(matched.length)} / ${n(Object.keys(reserve.items).length)} 个备库料号 · 箱规有效 ${n(matched.filter(x=>x.a[7]).length)} 个`:'按最小备库数量计算补单'}</p></div>${btn('newReserve',reserve?'更换备库表':'选择备库表','',matched.length?'blue':'primary')}${btn('matrixView','库存周表')}${btn('shipping','出货复核')}</div>${banner()}
 <section class="panel">${matched.length?`<div class="toolbar line"><h2>${n(new Set(list.map(([x])=>x.id)).size)} 个料号 · ${n(list.length)} 条</h2>${excelButton('补单清单',exportOrders)}${btn('packs','核对箱规')}${search()}${period()}</div>`:''}
 ${items?`<div class="orderGrid orderLabels"><span>料号</span><span>补货周</span><span>建议补单</span></div>${items}${paging(list.length,limit)}`:`<p class="orderEmpty">${message}</p>`}${review}</section></main>`
}

let downloadRows,largeGrid=false
function excelButton(name,build){
 downloadRows={name,build}
 return btn('excel','导出 Excel','','blue')
}
async function exportVisible(){
 const {name,build}=downloadRows
 const rows=build()
 if(rows.length<2){notify('没有可导出的结果，请调整筛选。');return}
 const response=await fetch('/api/export',{method:'POST',headers:{'X-SNC-Token':TOKEN,'Content-Type':'application/json'},body:JSON.stringify({rows})})
 if(!response.ok)throw Error((await response.json()).error)
 const link=document.createElement('a')
 link.href=URL.createObjectURL(await response.blob())
 link.download=name+(week?'_'+numWeek(week):'')+(edits.size||overrides.size?'_试算':'')+'.xlsx'
 link.click()
 setTimeout(()=>URL.revokeObjectURL(link.href),30000)
 notify(`已生成 ${n(rows.length-1)} 条记录，包含筛选后的所有页。`)
}
function hoverDetails(el){
 const x=byID?.get(el.dataset.val),i=Number(el.dataset.index)
 if(!x||!weeks[i]||weeks[i]==='Initial')return
 const r=roll(x,false)[i],stock=x.m[0][i],pack=x.a[7]
 const msg=!r?(x.reserveActive&&!x.reserve?'未列入备库计划':!Number.isFinite(stock)?'缺预计库存':'缺库存目标或判断条件'):
 r.qty===null?(r.over?'整箱超上限，需复核':packReason(x)):r.manual?'手填 '+n(r.qty)+' 套':r.qty?'建议补 '+n(r.qty)+' 套 · '+n(r.qty/pack)+' 箱':'无需新增'
 const tip=document.createElement('div')
 tip.id='weekTip'
 tip.innerHTML=`<small>${esc(x.id)}　${esc(numWeek(weeks[i]))}</small><strong>${esc(msg)}</strong>
  <div>预计库存 ${n(stock)}　计划收货 ${n(x.m[3][i])}　在途 ${n(x.m[5][i])}</div>
  ${r?`<div>${x.reserveActive?'最低备库':'客户下限'} ${n(orderTarget(x,i))}　每箱 ${n(pack)} 套</div>
  <div>前期试补 ${n(adjusted(r.net-stock))}　缺口 ${n(adjusted(r.gap))}　补后 ${n(r.after)}</div>`:''}
  <small>出货 · ${esc(x.m[9][i])}</small>`
 document.body.append(tip)
 const rect=el.getBoundingClientRect()
 tip.style.left=Math.max(6,Math.min(rect.left,innerWidth-tip.offsetWidth-8))+'px'
 tip.style.top=(rect.bottom+tip.offsetHeight+10<innerHeight?rect.bottom+6:Math.max(6,rect.top-tip.offsetHeight-6))+'px'
}
function hideWeekTip(){$('#weekTip')?.remove()}
for(const event of ['pointerover','focusin'])document.addEventListener(event,e=>{
 const el=e.target.closest('.firstAdvice,.cell,.orderItem summary,.suggestion')
 if(!el||e.pointerType==='touch'||editing||modal.open)return
 hideWeekTip();hoverDetails(el)
})
for(const event of ['pointerout','focusout','pointerdown','scroll','keydown'])document.addEventListener(event,hideWeekTip,true)
