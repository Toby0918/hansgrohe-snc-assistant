
let sheetName='',sheetPage=0,sheetFilter='',loading=false
const generated=()=>`<h2>导入周表</h2><p>自动统计文件中的不同料号，同时生成补单和出货提醒。</p>
<form id="run"><label>数据来源<select id="kind"><option value="local">已有 SNC 周表</option><option value="browser">从 SNC 自动导出</option></select></label>
<div id="local">${fileInput('source','Detail / Grid 原始周表')}</div>
<div id="online" hidden>${btn('browser','打开 SNC 窗口','','blue')}<p>登录并查询全部目标料号，展开指标后返回此页。</p></div>

${fileInput('runReserve','备库计划（含装箱率，首次选择即可）')}
<small>${reserve?'已记住 '+esc(reserve.file)+'，留空沿用。':'首次请选择备库表。新安装不会自带业务数据。'}</small>
<details><summary>装箱率、历史周表和核对日期（可选）</summary>
${fileInput('cartons','装箱率表（核对箱规）')}
<small>这里选择周表要用的装箱率表。只在 BLG 导入价格表不会更新周表箱规。</small>
${fileInput('previous','上一份周表')}
<label>核对日期<input type="date" id="date"></label></details>
<p>${state.cartons?'沿用箱规 · '+esc(state.cartons.split(/[\\/]/).pop()):'整箱建议使用备库表中的每箱套数。'}</p>
<p id="message" role="status"></p><button id="go" class="primary">开始复核</button></form>`
function fileInput(id,t){return `<label>${t}<span class="file"><input id="${id}" placeholder="选择文件或粘贴完整路径">${btn('browse','选择',id)}</span></label>`}
function sync(){
 const local=$('#kind').value==='local'
 $('#local').hidden=!local;$('#online').hidden=local
 $('#source').required=local;$('#go').textContent=local?'开始复核':'导出并复核'
 $('#go').disabled=busy
 $('#message').textContent=''
}
let reserve=null
function reserveUpload(){
 show(`<h2>导入备库表</h2><p>按型号对照周表。读取最小备库数量、装箱率和单价/套（如有），BLG 可直接沿用，公式取文件保存时的值。导入后本机记住这份备库表，后续周表沿用，换表会清空手填试补。</p>
 <form id="reserveForm">${fileInput('reserveFile','备库计划 · Excel')}<p id="message" role="status"></p>
 <button class="primary">核对型号</button></form>`)
 $('#reserveFile').required=true
}
async function reservePanel(){
 if(!reserve){
  try{reserve=await api('reserve')}catch(e){notify(e.message);return}
  if(!reserve)return reserveUpload()
 }
 const ids=Object.keys(reserve.items),matched=ids.filter(k=>byID.has(k)).length
 show(`<h2>备库对照 · 试算</h2><p>${esc(reserve.file)} · ${esc(reserve.sheet)} · ${btn('newReserve','更换备库表','','blue')}</p>
 <p>${reserve.has_prices?'BLG 可复用单价/套（美元 / PCS） · '+Object.values(reserve.items).filter(r=>r.price).length+' 个有效单价':'未读取单价/套，若旧版已导入过，请重新选择一次含单价的备库表。'}</p>
 <p>匹配 ${matched} 个 · 周表未列入备库 ${rows.length-matched} 个 · 备库表独有 ${ids.length-matched} 个</p>
 <div class="toolbar"><select id="reserveWeek" aria-label="备库周次"><option value="">首个低于目标的周次</option>${weeks.map((w,i)=>w==='Initial'?'':`<option value="${i}" ${w===week?'selected':''}>${esc(numWeek(w))}</option>`).join('')}</select>
 <select id="reserveKind" aria-label="备库筛选"><option>全部</option><option>低于目标</option><option>未列入备库</option><option>备库表独有</option><option>目标含小数</option><option>待核</option></select></div>
 <p>按当前计划的预计库存与原始目标比较，按缺口向上取整箱。缺值不算零，装箱率冲突不试算。补单仅看本表列出的型号，出货仍按客户水位。</p>
 <div id="reserveRows"></div>`,true)
 reserveTable()
}
function reserveTable(){
 const selected=$('#reserveWeek').value,kind=$('#reserveKind').value
 const ids=new Set([...Object.keys(reserve.items),...byID.keys()])
 const results=[]
 for(const id of ids){
  const x=byID.get(id),r=Object.hasOwn(reserve.items,id)?reserve.items[id]:null
  const target=r?.target,pack=r?.pack
  const valid=Number.isFinite(target)
  const indices=x?weeks.map((_,i)=>i).filter(i=>weeks[i]!=='Initial'&&(selected===''||i===+selected)&&Number.isFinite(x.m[0][i])):[]
  const i=indices.find(j=>x.m[0][j]<target)??indices[0]
  const stock=x?.m[0][i]
  const gap=valid&&Number.isFinite(stock)?Math.max(0,target-stock):null
  const conflict=pack&&x?.a[7]&&pack!==x.a[7]
  const boxes=gap&&pack&&!conflict?Math.ceil(gap/pack):null
  const qty=boxes?boxes*pack:null
  const over=qty&&Number.isFinite(x.m[2][i])&&stock+qty>x.m[2][i]
  const status=!r?'未列入备库':!x?'备库表独有':!valid?'目标待核':gap===null?'库存待核':
   conflict?'箱规冲突待核':!pack?'装箱率待核':over?'整箱超上限待核':gap?'低于目标':selected===''?'有效周均达标':'已达标'
  if(kind!=='全部'&&!(kind==='低于目标'?gap>0:kind==='目标含小数'?valid&&!Number.isInteger(target):kind==='待核'?status.includes('待核'):kind===status))continue
  results.push([id,status,i==null?null:numWeek(weeks[i]),stock,valid?n(target):null,gap,pack,boxes,qty,qty?stock+qty:null,r?.row])
 }
 results.sort((a,b)=>Number(b[5]>0)-Number(a[5]>0))
 $('#reserveRows').innerHTML=`<p>共 ${results.length} 个型号 · 目标按套显示，最多显示三位小数，计算使用原值。</p>`+
 table(['型号','状态','周次','预计库存','备库目标','缺口','套 / 箱','箱数','整箱试补','试补后','来源行'],results)
}
function showSheet(name){
 if(!data[name])return
 sheetName=name
 const [headers,...all]=data[name],filtered=sheetFilter?all.filter(r=>r.some(v=>String(v??'').includes(sheetFilter))):all
 show(`<h2>${esc(name)}${edits.size?(['补单试算','出货复核'].includes(name)?' · 模拟':' · 原始记录'):''}</h2><div class="line tools"><input id="filter" type="search" placeholder="搜索所有列" value="${esc(sheetFilter)}"><small>共 ${n(filtered.length)} 条</small></div>${table(headers,filtered.slice(sheetPage*60,sheetPage*60+60))}<div class="line sheetnav">${sheetPage?btn('sheetPage','上一页','-1'):''}${(sheetPage+1)*60<filtered.length?btn('sheetPage','下一页','1'):''}</div>`,true)
}
function more(){
 const names=['补单试算','出货复核',...(reserve?[]:['复核总览']),'指标明细','变化记录','问题记录','处理记录','使用与计算说明'].filter(t=>data[t])
 show(`<h2>数据与说明</h2><p>首次一起选周表和备库计划，以后只换周表。备库表已有每箱套数时，无需再传装箱率表。请先检查「核对箱规」。</p><p>补单清单逐周结转。周表选中一周后，后四周用于参考。悬停看建议，全屏按 Esc 退出。导出 Excel 包含当前筛选的全部页。</p><p>超上限且当周有计划收货才提示暂停排柜。在途数量已计入预计库存。</p><p>${esc(summary.source_name)} · 仅统计文件内数据</p><div class="menulist">${names.map(t=>btn('sheet',t+icon('next'),t)).join('')}${btn('folder','打开本次原件目录'+icon('folder'))}</div>`)
}
function repaint(){render()}
function reset(){clearChoices();page=0;tab='全部';query=week=openID=''}
document.addEventListener('click',async e=>{
 const el=e.target.closest('[data-act]')
 if(editing&&e.target!==editing.input){
  if(!finishEdit(el?.dataset.act!=='clear'))return
 }
 if(!el)return
 e.preventDefault()
 const {act,val,index}=el.dataset
 try{
 switch(act){
 case 'excel':await exportVisible();return
 case 'largeGrid':largeGrid=!largeGrid;break
 case 'allHigh':clearChoices();tab='全部';selectedBands.add('gray');showFilters=true;page=0;break
 case 'actionFilter':case 'bandFilter':{
  const picks=act==='actionFilter'?selectedActions:selectedBands
  if(!val)picks.clear()
  else if(picks.has(val))picks.delete(val)
  else picks.add(val)
  page=0;break
 }
 case 'filters':if(showFilters||selectedActions.size||selectedBands.size){clearChoices();showFilters=false}else showFilters=true
 page=0;break
 case 'simpleOrders':reset();returnList=null;shippingView=showFilters=false;simpleView=true;break
 case 'orderWeek':reset();returnList=null;simpleView=shippingView=showFilters=false;query=openID=val;week=weeks[+index];break
 case 'shipping':simpleView=false;resumeShipping();return
 case 'matrixView':simpleView=shippingView=false;showFilters=!!(selectedActions.size||selectedBands.size);tab='全部';openID='';page=0;break
 case 'locate':locateWeek(val,+index);return
 case 'trial':{
  const target=el.isConnected?el:document.querySelector('[data-act=trial][data-index="'+index+'"]')
  if(target)editTrial(target)
  return
 }
 case 'edit':{
  const target=el.isConnected?el:[...document.querySelectorAll('[data-act=edit]')].find(b=>b.dataset.val===val&&b.dataset.index===index&&b.classList.contains(el.classList[0]))
  if(target)startEdit(target)
  return
 }
 case 'shortage':openID=val;render();document.querySelectorAll('.cell').forEach(b=>{if(b.dataset.val===val&&b.dataset.index===index)b.scrollIntoView({block:'center',inline:'center'})});inspect(val,+index);return
 case 'inspect':inspect(val,+index);return
 case 'apply':case 'suggest':case 'move':case 'zero':case 'undo':changePlan(act);return
 case 'clear':edits.clear();overrides.clear();updateGrid();return
 case 'diff':diff();return
 case 'rates':editPrices(val);return
 case 'backStock':paintStock();return
 case 'stock':await valuation();return
 case 'stockImport':uploadStock();return
 case 'reserve':reservePanel();return
 case 'newReserve':reserveUpload();return
 case 'packs':showPacks();return
 case 'missing':onlyMissing=!onlyMissing;paintStock();return
 case 'tab':clearChoices();tab=val;week='';page=0;break
 case 'expand':{let left=$('.matrix').scrollLeft,top=$('.matrix').scrollTop;openID=openID===val?'':val;render();$('.matrix').scrollTo(left,top);return}
 case 'page':page+=Number(val);window.scrollTo(0,0);break
 case 'reset':reset();break
 case 'import':show(generated());sync();return
 case 'more':more();return
 case 'sheet':sheetFilter='';sheetPage=0;showSheet(val);return
 case 'sheetPage':sheetPage+=Number(val);showSheet(sheetName);return
 case 'close':modal.close();return
 case 'update':return checkUpdate()
 case 'installUpdate':return installUpdate()
 case 'folder':await api('open-folder',{});return
 case 'browser':await api('browser',{});await refresh();return
 case 'browse':{const v=await api('choose-file',{});if(v.path&&$('#'+val)){$('#'+val).value=v.path;if(val==='stock')suggestDay()}return}
 }
 repaint()
 }catch(err){if(modal.open&&$('#message'))$('#message').textContent=err.message;else notify(err.message)}
})
document.addEventListener('input',e=>{
 const t=e.target;if(t.id==='stock'){suggestDay();return}if(t.id==='day'){t.dataset.manual='yes';dayHint();return}if(t.id==='quantity'){live();return}if(!['filter','search'].includes(t.id))return
 const pos=t.selectionStart
 if(t.id==='search'){if(!finishEdit(true))return;query=t.value;page=0;repaint()}
 else{sheetFilter=t.value;sheetPage=0;showSheet(sheetName)}
 const a=$('#'+t.id);a.focus({preventScroll:true});a.setSelectionRange(pos,pos)
})
document.addEventListener('change',e=>{
 if(['mode','kind'].includes(e.target.id))sync()
 if(e.target.id==='week'){week=e.target.value;if(week==='Initial'){clearChoices();showFilters=false}page=0;render()}
 if(['reserveWeek','reserveKind'].includes(e.target.id)){reserveTable();return}
 if(e.target.id==='compareMonth'){compareMonth=e.target.value;paintStock()}
 if(e.target.id==='periodMode'){periodMode=e.target.value;periodKey='';paintStock()}
 if(e.target.id==='periodKey'){periodKey=e.target.value;paintStock()}
})
document.addEventListener('submit',async e=>{
 e.preventDefault()
 if(e.target.id==='reserveForm'){
  try{
   const result=await api('reserve',{file:$('#reserveFile').value.trim()})
   if(e.target.isConnected){reserve=result;overrides.clear();recalc();render();if(simpleView)modal.close();else reservePanel()}
  }catch(err){if(e.target.isConnected)$('#message').textContent=err.message}
  return
 }
 if(e.target.id==='ratesForm'){await saveRates(e.target);return}
 if(e.target.id==='stockForm'){await saveStock();return}
 const val=id=>$('#'+id).value.trim()
 const body={mode:'detail',source:val('kind')==='local'?val('source'):'',previous:val('previous'),check_date:val('date')}
 if(val('runReserve'))body.reserve_file=val('runReserve')
 if(val('cartons'))body.cartons=val('cartons')
 try{await api('run',body);if(location.hash)history.replaceState(null,'',location.pathname+location.search);modal.close();notify('正在处理…');await refresh()}catch(err){$('#message').textContent=err.message}
})
modal.addEventListener('click',e=>{if(!updating&&e.target===modal&&e.target.closest('dialog')&&!modal.matches(':hover'))modal.close()})
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&largeGrid&&!modal.open&&!editing){largeGrid=false;render()}
 if(e.target.id==='quantity'&&e.key==='Enter'){e.preventDefault();changePlan('apply')}
})
async function refresh(){
 if(loading||updating)return
 loading=true
 try{
 const last=state;state=await api('state');busy=state.busy
 if($('#go'))$('#go').disabled=busy
 if(busy||state.stage==='error'){notify(state.message);if($('#message'))$('#message').textContent=state.message}
 else if(last.busy||last.stage!==state.stage){notify('');if($('#message'))$('#message').textContent=state.stage==='ready'?state.message:''}
 if(state.result&&summary?.run_id!==state.result.run_id){
 const d=await api('review')
 const targets=await api('reserve')
 reserve=targets
 setup(d,state.result);reserveOrders(reserve);repaint()
 if(summary.product_count===1)notify('文件只含一个料号，请确认 SNC 查询范围。')
 }
 }catch(err){notify('无法读取复核结果。'+err.message)}
 finally{loading=false}
}



let release=null,updating=false
const releasesURL='https://github.com/Toby0918/hansgrohe-snc-assistant/releases'
const releaseLink=()=>`<a href="${releasesURL}" target="_blank" rel="noopener noreferrer">查看 GitHub 发布页 ↗</a>`
async function checkUpdate(){
 if(updating)return
 show('<h2>检查更新</h2><p id="updateStatus" role="status">正在连接 GitHub…</p>')
 const status=$('#updateStatus')
 try{
  const r=await api('update-check',{})
  if(!modal.open||!status.isConnected)return
  release=r
  const action=r.available&&r.installable?
   `<p>更新后自动重启。保留本机周表和 BLG 记录，临时试算将清空。请先关闭其他助手窗口。</p>${btn('installUpdate','更新并重启 · '+(r.size/1048576).toFixed(1)+' MB','','primary')}`:
   r.available?'<p>请在 Windows 完整版中用 Start.cmd 启动后安装更新。</p>':''
  show(`<h2>${r.available?'发现新版 '+esc(r.latest):'已是最新版本'}</h2><p>当前版本 v${esc(r.current)} · GitHub 最新发布 ${esc(r.latest)}</p>${action}<p>${releaseLink()}</p>`)
 }catch(e){
  if(modal.open&&status.isConnected)show(`<h2>无法检查更新</h2><p>${esc(e.message)}</p>${btn('update','重试','','primary')} ${releaseLink()}`)
 }
}
modal.addEventListener('cancel',e=>{if(updating)e.preventDefault()})
async function installUpdate(){
 if(updating||!release?.available)return
 updating=true
 show('<h2>正在更新</h2><p id="progress" role="status">正在下载安装包并校验，请保持启动窗口打开。</p>')
 modal.querySelector('.close').disabled=true
 try{
  await api('update-install',{tag:release.latest,digest:release.digest})
 }catch(e){
  updating=false
  show(`<h2>更新未完成</h2><p>${esc(e.message)}</p>${btn('update','重新检查','','primary')} ${releaseLink()}`)
  return
 }
 $('#progress').textContent='校验通过，正在重启助手…'
 for(let i=0;i<60;i++){
  await new Promise(resolve=>setTimeout(resolve,750))
  try{
   const res=await fetch('/api/state',{headers:{'X-SNC-Token':TOKEN},signal:AbortSignal.timeout(2000)})
   if(res.status===403){location.reload();return}
  }catch{}
 }
 updating=false
 show('<h2>未能确认重启</h2><p>请退出助手并重新打开原来的 Start.cmd。若无法启动，可在安装目录运行 Start.cmd --rollback 回到初始版本。</p>')
}

render();refresh();setInterval(refresh,1800)
