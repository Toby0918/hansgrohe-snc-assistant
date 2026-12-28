
let snapshots=[],periodMode='week',periodKey='',onlyMissing=false
async function valuation(){
 snapshots=await api('blg')
 if(!snapshots.length)return uploadStock()
 paintStock()
}
function uploadStock(){
 const today=new Date()
 const day=[today.getFullYear(),String(today.getMonth()+1).padStart(2,'0'),String(today.getDate()).padStart(2,'0')].join('-')
 show(`<h2>导入 BLG 库存</h2><p>按库存报告里的 BLG在库和在途计算，质检和冻结数量不计入。</p>
 <form id="stockForm">${fileInput('stock','寄售库存报告')}<label>报告取数日<input id="day" type="date" required value="${day}"></label>
 ${fileInput('price','价格表或含价格的装箱率表')}<small>${state.cartons?'留空沿用 '+esc(state.cartons.split(/[\\/]/).pop()):'需提供美元百件价或 USD/件。'}</small>
 <p>同日重新导入会更新该日金额，保留原始文件。</p><p id="message" role="status"></p>
 <button class="primary">计算库存金额</button></form>`)
 $('#stock').required=true;$('#price').required=!state.cartons
}
async function saveStock(){
 const field=k=>$('#'+k).value.trim()
 const button=$('#stockForm button.primary')
 button.disabled=true
 try{
  const reply=await api('blg',{day:field('day'),stock:field('stock'),price:field('price')})
  periodKey='';onlyMissing=false;await valuation()
 }catch(err){$('#message').textContent=err.message}
 finally{button.disabled=false}
}
function paintStock(){
 const buckets=new Map()
 for(const snap of snapshots)if(!buckets.has(snap[periodMode]))buckets.set(snap[periodMode],snap)
 if(!buckets.has(periodKey))periodKey=buckets.keys().next().value
 const s=buckets.get(periodKey)
 const usd=x=>Number(x).toLocaleString('en-US',{style:'currency',currency:'USD'})
 const card=(title,amount,qty)=>`<div><small>${title}</small><strong>${usd(amount)}</strong><small>${title.includes("已计价")?"总量":"计价"} ${n(qty)} 件</small></div>`
 const details=s.rows.filter(r=>!onlyMissing||r[5]==null)
 show(`<h2>BLG 库存金额</h2><div class="toolbar blgtools">
 <select id="periodMode" aria-label="汇总周期">${[['week','按周'],['month','按月'],['day','按日']].map(([k,t])=>`<option value="${k}" ${k===periodMode?'selected':''}>${t}</option>`).join('')}</select>
 <select id="periodKey" aria-label="选择周期">${[...buckets.keys()].map(k=>`<option ${k===periodKey?'selected':''}>${esc(k)}</option>`).join('')}</select>
 ${btn('stockImport','导入库存报告','','primary')}</div>
 <p>取数日 ${s.day} · 每期只取最后一份报告，不累加库存余额。${snapshots.length===1?'目前仅有一份快照。':''}</p>
 <div class="valuations">${card('在库 · 已计价',s.on_usd,s.on)}${card('在途 · 已计价',s.transit_usd,s.transit)}${card(s.missing?'已匹配金额 · 非完整总额':'库存总额',s.total,s.on+s.transit-s.omitted)}</div>
 <div class="line caution"><span>${s.rows.length} 个料号 · ${s.missing} 个料号未计价，共 ${n(s.omitted)} 件</span>${s.missing||s.original_status?btn('rates','补录单价',s.day):''}${btn('missing',onlyMissing?'查看全部':'只看缺价')}</div>
 <p>库存来自 ${esc(s.stock)}，价格来自 ${esc(s.price)}。美元百件价除以 100，按未舍入单价计算后汇总。</p>
 ${table(['料号','BLG 在库','在途','合计件数','USD / 件','金额 USD','状态'],details.map(r=>[...r.slice(0,4),r[4]===null?null:Number(Number(r[4]).toPrecision(10)).toString(),r[5]===null?null:usd(r[5]),r[6]]))}`,true)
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

