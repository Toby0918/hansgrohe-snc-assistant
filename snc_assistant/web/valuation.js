
let snapshots=[],compareMonth='',periodMode='month',periodKey='',onlyMissing=false
async function valuation(){
 snapshots=await api('blg')
 if(!reserve)reserve=await api('reserve')
 if(!snapshots.length)return uploadStock()
 paintStock()
}
function uploadStock(){
 const use=reserve?.has_prices
 const pick=use?`<label>计价来源<select id="priceSource"><option value="reserve">备库表 · 单价/套</option><option value="other">另选价格表</option></select></label>
 <div id="reserveUnit"><p>${esc(reserve.file)} · 仅统计备库表里的型号，其他型号不计入数量及金额。</p>
 <small>按美元 / PCS 直接乘库存件数，不除以 100。</small></div>`:
 reserve?'<p>当前备库记录未保存单价，请在周表「备库对照」中重新导入一次含单价/套的表格。</p>':''
 show(`<h2>导入 BLG 库存</h2><p>按库存报告里的 BLG在库和在途计算，质检和冻结数量不计入。</p>
 <form id="stockForm">${fileInput('stock','寄售库存报告')}<label>报告取数日（库存对应哪一天）<input id="day" type="date" required></label><small id="dayHint">请选择报告实际日期，月份按这一天归类。</small>
 ${pick}<div id="otherPrice">${fileInput('price','价格表或含价格的装箱率表')}<small>${state.cartons?'留空沿用 '+esc(state.cartons.split(/[\\/]/).pop()):'需提供美元百件价或 USD/件。'}</small></div>
 <p>同日重新导入会更新该日金额，保留原始文件。</p><p id="message" role="status"></p>
 <button class="primary">计算库存金额</button></form>`)
 $('#stock').required=true
 const syncPrice=()=>{
  const active=$('#priceSource')?.value==='reserve'
  $('#otherPrice').hidden=active
  $('#price').required=!active&&!state.cartons
  if(use)$('#reserveUnit').hidden=!active
 }
 if(use)$('#priceSource').onchange=syncPrice
 syncPrice()
}
async function saveStock(){
 const field=k=>$('#'+k).value.trim()
 const button=$('#stockForm button.primary')
 button.disabled=true
 try{
  const useReserve=$('#priceSource')?.value==='reserve'
  const reply=await api('blg',{day:field('day'),stock:field('stock'),price:useReserve?'':field('price'),
   useReserve,reserveRevision:reserve?.revision})
  snapshots=await api('blg')
  const month=reply.day.slice(0,7)
  periodMode=snapshots.some(x=>x.month===month&&x.day>reply.day)?'day':'month'
  periodKey=periodMode==='day'?reply.day:month
  onlyMissing=false;compareMonth='';paintStock()
 }catch(err){$('#message').textContent=err.message}
 finally{button.disabled=false}
}
function paintStock(){
 const buckets=new Map()
 for(const snap of snapshots)if(!buckets.has(snap[periodMode]))buckets.set(snap[periodMode],snap)
 if(!buckets.has(periodKey))periodKey=buckets.keys().next().value
 const s=buckets.get(periodKey)
 if(compareMonth===s.month)compareMonth=''
 const usd=x=>Number(x).toLocaleString('en-US',{style:'currency',currency:'USD'})
 const card=(title,amount,qty)=>`<div><small>${title}</small><strong>${usd(amount)}</strong><small>${title.includes("已计价")?"总量":"计价"} ${n(qty)} 件</small></div>`
 const details=s.rows.filter(r=>!onlyMissing||r[5]==null)
 show(`<h2>BLG 库存金额</h2><div class="toolbar blgtools">
 <select id="periodMode" aria-label="汇总周期">${[['week','按周'],['month','按月'],['day','按日']].map(([k,t])=>`<option value="${k}" ${k===periodMode?'selected':''}>${t}</option>`).join('')}</select>
 <select id="periodKey" aria-label="选择周期">${[...buckets.keys()].map(k=>`<option ${k===periodKey?'selected':''}>${esc(k)}</option>`).join('')}</select>
 ${btn('stockImport','导入库存报告','','primary')}</div>
 <p>取数日 ${s.day} · ${s.reserve_price?'备库表内型号 · ':reserve?.has_prices?'历史价格表口径，按备库表重算请重新导入库存报告 · ':''}每期只取最后一份报告，不累加库存余额。${snapshots.length===1?'目前仅有一份快照。':''}</p>
 <div class="valuations">${card('在库 · 已计价',s.on_usd,s.on)}${card('在途 · 已计价',s.transit_usd,s.transit)}${card(s.missing?'已匹配金额 · 非完整总额':'库存总额',s.total,s.on+s.transit-s.omitted)}</div>
 ${comparison(s,buckets,usd)}<div class="line caution"><span>${s.rows.length} 个料号 · ${s.missing} 个料号未计价，共 ${n(s.omitted)} 件</span>${s.missing||s.original_status?btn('rates','补录单价',s.day):''}${btn('missing',onlyMissing?'查看全部':'只看缺价')}</div>
 <p>库存来自 ${esc(s.stock)}，价格来自 ${esc(s.price)}。${s.reserve_price?`按备库表「单价/套」直接计价（美元 / PCS），已排除表外 ${s.excluded} 个型号。`:'百件价除以 100，单件价直接使用。'}按完整精度汇总后保留两位小数。</p>
 ${table(['料号','BLG 在库','在途','合计件数','USD / 件','金额 USD','状态','原价与单元格'],details.map(r=>[...r.slice(0,4),r[4],r[5]===null?null:usd(r[5]),r[6],r[6]==='手工补价'?'手工录入 USD/件':s.price_sources?.[r[0]]?.join('、')||(s.price_sources?'无匹配':'旧报告，重新导入可查原价')]))}`,true)
}


function editPrices(day){
 const s=snapshots.find(x=>x.day===day)
 const lines=s.rows.filter(r=>r[5]===null||r[6]==='手工补价')
 show(`<h2>补录单价 · ${esc(day)}</h2><p>请填已确认的美元单件价。只更新本次报告，重新导入同日文件会重置补价。清空已补单价可撤回。</p>
 <form id="ratesForm" data-day="${esc(day)}"><div class="scroll"><table><thead><tr><th>料号</th><th>在库</th><th>在途</th><th>USD / 件</th></tr></thead><tbody>${lines.map(r=>`<tr><td>${esc(r[0])}</td><td>${n(r[1])}</td><td>${n(r[2])}</td><td><input aria-label="${esc(r[0])} 单价" data-code="${esc(r[0])}" inputmode="decimal" value="${esc(r[4]??'')}" placeholder="待确认"></td></tr>`).join('')}</tbody></table></div><p id="message" role="status"></p><div class="line">${btn('backStock','返回')}<button class="primary">保存并重算</button></div></form>`,true)
}
async function saveRates(form){
 const day=form.dataset.day,revision=snapshots.find(x=>x.day===day).revision
 const rates=Object.fromEntries([...form.querySelectorAll('[data-code]')].filter(x=>x.value.trim()!==x.defaultValue).map(x=>[x.dataset.code,x.value.trim()]))
 try{
  await api('blg-prices',{day,revision,rates})
  onlyMissing=false;await valuation()
 }catch(err){form.querySelector('#message').textContent=err.message}
}


function suggestDay(){
 const field=$('#day'),file=$('#stock').value.split(/[\\/]/).pop()
 if(!field.dataset.manual){
  const match=file.match(/(?:^|\D)(20\d{2})[-._年]?([01]?\d)[-._月]?([0-3]?\d)(?:日)?(?:\D|$)/)
  field.value=match?`${match[1]}-${match[2].padStart(2,'0')}-${match[3].padStart(2,'0')}`:''
 }
 dayHint()
}
function dayHint(){
 const d=$('#day').value
 $('#dayHint').textContent=d?`将归入 ${d.slice(0,7)} 月。${$('#day').dataset.manual?'':'日期来自文件名，请核对。'}${snapshots.some(s=>s.day===d)?'该日已有记录，重导会替换该日金额和补价。':''}`:'请选择报表实际日期。例如 11 月 30 日的库存应选当年 11 月 30 日。'
}
function comparison(s,buckets,usd){
 if(periodMode!=='month')return ''
 const months=[...buckets.keys()].filter(k=>k!==s.month)
 if(!months.length)return '<p class="compareNote">只有一个月的报告。导入另一个月的库存报告后，可以对比两个月的金额。</p>'
 const base=buckets.get(compareMonth)
 const picker=`<label class="monthPick">与哪个月对比<select id="compareMonth"><option value="">不对比</option>${months.map(k=>`<option ${k===compareMonth?'selected':''}>${esc(k)}</option>`).join('')}</select></label>`
 if(!base||base===s)return picker
 const values=[['在库','on_usd'],['在途','transit_usd'],['合计','total']].map(([name,k])=>{
  const a=Math.round(Number(s[k])*100),b=Math.round(Number(base[k])*100)
  return [name,usd(base[k]),usd(s[k]),usd((a-b)/100),b?((a-b)/b*100).toFixed(2)+'%':'基期为零']
 })
 return picker+`<p>所选月减对比月，均取期内最后一份报告。${!!base.reserve_price!==!!s.reserve_price?'注意，两期计价范围不同，备库表只统计表内型号。':''}${base.missing||s.missing?`仅比较已计价部分，对比月缺价 ${base.missing} 个料号，所选月缺价 ${s.missing} 个。`:''}</p>`+
 table(['金额 USD',base.day+' · 对比',s.day+' · 所选','差额','变化率'],values)
}

