
const $=s=>document.querySelector(s), esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])), n=x=>typeof x==='number'?x.toLocaleString('zh-CN'):esc(x)
const paths={logo:'M12 2 2 7l10 5 10-5z M2 12l10 5 10-5 M2 17l10 5 10-5',add:'M12 5v14M5 12h14',search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',next:'m9 6 6 6-6 6',prev:'m15 6-6 6 6 6',close:'M6 6l12 12M6 18 18 6',grid:'M3 4h18v16H3z M3 10h18 M10 4v16',order:'M3 6h18v15H3zM7 6V3h10v3M9 12h6M12 9v6',truck:'M2 17V5h12v12H8M14 9h4l4 5v3h-2M7 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0M20 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0',info:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 11v6M12 7v.2',warn:'M12 3 2 21h20L12 3z M12 10v4M12 17v.1',bars:'M4 19v-5M10 19V5M16 19V9M22 19v-7',folder:'M2 5h8l2 3h10v12H2zM2 11h20',clock:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 6v6l4 2'}
const icon=k=>`<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`
let state={},data,summary,rows=[],weeks=[],byID,orders,ship,query='',week='',page=0,tab='全部',chosen='',openID='',focusWeek=0,group='暂停排柜',busy=false
const modal=$('#modal'),notice=$('#notice')
const api=async(path,body)=>{const r=await fetch('/api/'+path,{headers:{'X-SNC-Token':TOKEN,'Content-Type':'application/json'},method:body?'POST':'GET',body:body?JSON.stringify(body):undefined});const v=await r.json();if(!r.ok)throw Error(v.error);return v}
const notify=msg=>{notice.hidden=!msg;notice.textContent=msg||''}
function setup(d,r){
 data=d;summary=r;query=week=chosen=openID='';page=focusWeek=0;tab='全部';group='暂停排柜'
 if(!data['业务周表'])return
 const instructions=data['使用与计算说明']
 if(instructions){
  instructions[1][1]='点料号展开各指标，单击库存数字改计划，点 ⓘ 查看详情。先检查待核，再看缺口和暂停排柜。'
  for(const row of instructions)if(row[0]==='绿')row[1]='预计库存为正且位于上下限之间，含边界。'
  instructions.push(['逐周结转','展开料号后，按上周补后余额加本周原表净变动结转。Demand 已含在净变动里。蓝色增量仅改结转试算，清空恢复自动，顶部统计仍按计划。'],['调整计划','有原计划时输入调整后的总件数，空白时仅填新增量。应用后按周累计差额，缺值保持待核。刷新还原。'],
   ['提前收货','从下一列移入时，两周自动等量增减。单周撤销仅恢复该周，完整撤回请用全部还原。'],
   ['交期','核实自有库存、生产、检验和运输时间。收货周与装柜日分别核对。'])
 }
 editing=null;beginScenario()
 const grid=data['业务周表'];weeks=grid[0].slice(2)
 rows=data['复核总览'].slice(1).map(a=>({id:a[0],a,m:grid.slice(a[10]-1,a[10]+9).map(row=>row.slice(2))}))
 byID=new Map(rows.map(x=>[x.id,x]))
 orders=data['补单试算'].slice(1);ship=data['出货复核'].slice(1)
 const metrics=new Map()
 for(const r of data['指标明细'].slice(1)){
  if(!metrics.has(r[0]))metrics.set(r[0],[])
  metrics.get(r[0]).push(r)
 }
 for(const item of rows){
  item.metrics=metrics.get(item.id)||[]
  item.s=weeks.map((_,i)=>band(item,i))
  item.reason=item.a[2]===0?(item.m[0].some(Number.isFinite)?'有库存值，判断条件不足':'无有效预计库存'):''
 }
 initReview()
 const selected=location.hash.slice(1)
 if(selected&&byID.has(selected)){
  query=openID=selected
  requestAnimationFrame(()=>{
   const index=$('.firstAdvice')?.dataset.index
   if(openID===selected&&index)$('.cell[data-index="'+index+'"]')?.scrollIntoView({block:'nearest',inline:'center'})
  })
 }
 focusWeek=weeks.findIndex((w,i)=>w!=='Initial'&&rows[0].s[i]!=='wait');if(focusWeek<0)focusWeek=0
}
function band(x,i){let [s,l,h]=x.m.map(m=>m[i]);return x.m[8][i]==='库存待核'||![s,l,h].every(Number.isFinite)||l>h||l<0?'wait':s<=0?'red':s<l?'orange':s>h?'gray':'green'}
const txt={wait:'待核',green:'正常',red:'非正库存',orange:'低于下限',gray:'超上限'}
const tag=(b,t=txt[b])=>`<span class="badge ${b}">${esc(t)}</span>`
const numWeek=w=>String(w).replace(/^W:(\d+)\.(\d+)$/,'$2 W$1').replace(/^Initial$/,'初始值')
const source=()=>`<span class="filename">${esc(summary.source_name)}</span> · DE01 · ${rows.length} 个料号`
const brand=()=>`<div class="brand"><span class="mark">${icon('logo')}</span>SNC <span class="subbrand">Hansgrohe</span></div>`
const updateButton=()=>btn('update','检查更新','','blue updateButton')
const action=()=>`<div class="actions">${updateButton()}${btn('stock','BLG 金额','','blue')}<button data-act="more" class="round" aria-label="说明与记录">${icon('info')}</button><button class="primary" data-act="import">${icon('add')}导入周表</button></div>`
const topbar=()=>`<header><div class="wide line">${brand()}${action()}</div></header>`
const search=()=>`<label class="search">${icon('search')}<input type="search" aria-label="搜索料号" id="search" placeholder="搜索料号" value="${esc(query)}"></label>`
const period=()=>`<select aria-label="筛选周次" id="week"><option value="">全部周次</option>${weeks.filter(w=>(!shippingView&&!simpleView)||w!=='Initial').map(w=>`<option value="${esc(w)}" ${week===w?'selected':''}>${esc(numWeek(w))}</option>`).join('')}</select>`
const btn=(act,t,v='',c='')=>`<button class="${c}" data-act="${act}" data-val="${esc(v)}">${t}</button>`
const paging=(total,limit)=>`<div class="pager line"><span>共 ${n(total)} 条</span><div class="actions"><button data-act="page" data-val="-1" aria-label="上一页" ${page===0?'disabled':''}>${icon('prev')}</button>${page+1} / ${Math.max(1,Math.ceil(total/limit))}<button data-act="page" data-val="1" aria-label="下一页" ${(page+1)*limit>=total?'disabled':''}>${icon('next')}</button></div></div>`
const empty=()=>`<div class="empty">没有匹配的记录 ${btn('reset','清除筛选','','blue')}</div>`
function show(content,large=false){modal.className=large?'large':'';modal.innerHTML=`<button class="round close" data-act="close" aria-label="关闭">${icon('close')}</button>`+content;if(!modal.open)modal.showModal();modal.scrollTop=0}
function detail(id,i){
 const x=byID.get(id),w=weeks[i],o=orders.find(a=>a[0]===id&&a[1]===w),s=ship.find(a=>a[0]===id&&a[1]===w)
 const next=x.m[3][i+1]
 const moveNote=['red','orange'].includes(x.s[i])&&next>0&&weeks[i+1]!=='Initial'?`下一列有计划 ${n(next)} 件，核实工厂现货后可试算提前。 `:''
 const issue=x.s[i]==='wait'&&data['问题记录']?.find(r=>r[0]===id&&r[3]===w)
 const fields=['预计库存','最低库存','最高库存','计划收货','需求','在途','独立补单量','补后库存']
 return `<div class="line"><strong>${esc(numWeek(w))}</strong>${tag(x.s[i])}</div>${issue?`<p class="caution">原表 ${esc(issue[2])} · ${esc(issue[5])}</p>`:''}<div class="facts">${fields.map((t,j)=>`<div><small>${t}</small><b>${n(x.m[j][i])}</b></div>`).join('')}</div>
 <div class="advice">${icon('order')}<div><b>${esc(x.m[8][i])}${x.reserveActive&&x.reserve?' · 备库目标 '+n(x.reserve.target):''}</b><p>${o?`距${x.reserveActive?"备库目标":"下限"}还差 ${n(o[6])} 套 · ${o[8]?`建议补 ${n(o[9])} 套（${n(o[8])} 箱 × ${n(o[7])} 套） · ${esc(o[12])}`:x.a[7]?'暂无可用整箱方案':packReason(x)}`:esc(x.a[8])}</p></div></div>
 <div class="advice">${icon('truck')}<div><b>${esc(x.m[9][i])}</b><p>${moveNote}${s?esc(s[9])+' · '+(s[10]!=null?'上次计划 '+n(s[10]):'核对计划收货周与装柜日'):'初始值不参与出货判断'}</p></div></div>
 <small>按目标周独立试算，不能跨周相加。缺值不按零处理。</small>`
}
function table(headers,body){return `<div class="scroll"><table><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${body.map(r=>`<tr>${r.map(c=>`<td>${n(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`}
function render(){stage.innerHTML=variants[current]()}
function frame(view){if(!data)return `<header><div class="wide line">${brand()}${updateButton()}</div></header><main class="welcome"><div class="mark">${icon('logo')}</div><h1>SNC 库存复核</h1><p>选择一份 SNC 周表，查看补单和出货提醒。</p>${btn('import','导入周表','','primary')}${btn('stock','BLG 金额','','blue')}</main>`
 if(data['筛选清单']){const [h,...r]=data['筛选清单'];return topbar()+`<main class="wide"><h1>发货清单</h1><p>${esc(summary.source_name)} · 匹配 ${r.length} 条</p><div class="panel">${table(h,r.slice(page*40,page*40+40))}${paging(r.length,40)}</div></main>`}
 return view()}
const variants=[()=>frame(shippingView?shipping:simpleView?simpleOrders:matrix)]
const current=0,stage=$('#stage')

