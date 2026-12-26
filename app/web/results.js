'use strict';
// Inputs and labels always use Moscow time, even if the browser is in a different zone.
const hour=3600000;
const moscow=ms=>new Date(ms+3*hour).toISOString().slice(0,16);
function stamp(ms,year=false){
  const value=moscow(ms);
  return value.slice(8,10)+'.'+value.slice(5,7)+(year?'.'+value.slice(0,4):'')+' '+value.slice(11);
}
let revision=0, snapshot, previousRange, period='24';
function invalidate(){
  revision++;
  snapshot=null;
  $('analysis').hidden=true;
  $('chartStatus').hidden=true;
  if($('revokeDialog').open) $('revokeDialog').close();
}
function updatePeople(){
  invalidate();
  const cat=state.categories.find(c=>c.id===+$('scope').value);
  $('who').replaceChildren(new Option('Все номинанты',''),...(cat?.candidates||[]).map(p=>new Option(p.name,p.id)));
}
function updateScope(){
  const cid=$('scope').value, pid=$('who').value;
  $('analytics').hidden=$('scoreHeading').hidden=!state.categories.length;
  $('scope').replaceChildren(...state.categories.map(c=>new Option(c.name,c.id)));
  if(state.categories.some(c=>c.id===+cid)) $('scope').value=cid;
  updatePeople();
  if([...$('who').options].some(o=>o.value===pid)) $('who').value=pid;
}
function setPeriod(value){
  period=value;
  for(const b of $('presets').querySelectorAll('button')) b.setAttribute('aria-pressed',b.dataset.period===value);
  if(!value) return;
  const now=Date.now(), end=(Math.floor(now/hour)+1)*hour;
  $('from').value=value==='today'?moscow(now).slice(0,10)+'T00:00':moscow(end-Number(value)*hour);
  $('to').value=moscow(end);
}
$('filters').oninput=e=>{
  invalidate();
  if(e.target.type==='datetime-local'){
    previousRange=null;
    setPeriod(null);
  }
};
$('scope').onchange=()=>{updatePeople(); requestChart();};
$('who').onchange=requestChart;
$('presets').onclick=e=>{
  const target=e.target.closest('button');
  if(!target) return;
  previousRange=null;
  setPeriod(target.dataset.period);
  requestChart();
};
function requestChart(){
  if($('filters').reportValidity()) showHours().catch(err=>notify(err.message));
}
function renderBars(report,start,stop){
  const available=Object.entries(report.hours).map(([time,count])=>[Date.parse(time),count]);
  const sparse=stop-start>744*hour;
  const counts=new Map(available);
  const times=sparse ? [...counts.keys()].sort((a,b)=>a-b) : [];
  if(!sparse) for(let t=Math.floor(start/hour)*hour;t<stop;t+=hour) times.push(t);
  const peak=available.reduce((best,entry)=>entry[1]>best[1] || (entry[1]===best[1] && entry[0]>best[0]) ? entry : best,[0,0]);
  const canZoom=times.length>1 || stop-start>hour;
  $('peak').hidden=!canZoom || !report.count;
  $('peak').textContent='Пик · '+stamp(peak[0])+' · '+number(peak[1]);
  $('peak').onclick=()=>zoom(peak[0]);
  $('matched').textContent=report.count?'Голосов за период · '+number(report.count):'В этот период голосов нет';
  $('barHelp').hidden=!report.count || !canZoom;
  $('widen').hidden=!previousRange;
  $('rollback').hidden=!report.count;
  $('bars').hidden=!report.count;
  $('bars').innerHTML=report.count?times.map(t=>{
    const label=moscow(t), count=counts.get(t)||0;
    const details=stamp(t,true)+' МСК · голосов '+number(count);
    const height=count?Math.max(4,126*count/peak[1]):2;
    const day=sparse || label.slice(11)==='00:00' || stop-start>24*hour;
    return '<button type="button" class="bar'+(t===peak[0]?' max':'')+'" data-time="'+t+'" '+
      (count && canZoom?'':'disabled ')+'title="'+details+'" aria-label="'+details+'">'+
      '<b>'+number(count)+'</b><i style="height:'+height+'px"></i><span>'+label.slice(11)+'</span>'+
      (day?'<small>'+label.slice(8,10)+'.'+label.slice(5,7)+'</small>':'<small></small>')+'</button>';
  }).join(''):'';
  $('unknown').textContent=(sparse && report.count?'Показаны только часы с голосами. ':'')+
    (report.unknown?'Без даты — '+number(report.unknown)+'. Эти голоса входят только в общие итоги.':'');
  $('unknown').hidden=!$('unknown').textContent;
  $('analysis').hidden=false;
  centerPeak();
}
function centerPeak(){
  const bar=$('bars').querySelector('.max');
  if(bar) $('bars').scrollLeft=bar.offsetLeft-($('bars').clientWidth-bar.offsetWidth)/2;
}
new ResizeObserver(centerPeak).observe($('bars'));
async function showHours(){
  invalidate();
  const version=revision;
  if(period) setPeriod(period);
  const query={category_id:+$('scope').value,candidate_id:+$('who').value||null,
    from:$('from').value+'+03:00',to:$('to').value+'+03:00'};
  const start=Date.parse(query.from), stop=Date.parse(query.to);
  $('chartStatus').hidden=false;
  if(!(start<stop)){
    $('chartStatus').textContent='Начало должно быть раньше окончания периода.';
    return;
  }
  $('chartStatus').textContent='Загружаем график…';
  try {
    const report=await api('hourly',query);
    if(version!==revision) return;
    $('chartStatus').hidden=true;
    snapshot={query,report,start,stop};
    renderBars(report,start,stop);
  } catch(err){
    if(version===revision) $('chartStatus').textContent=err.message;
  }
}
function zoom(time){
  if(!snapshot) return;
  previousRange={from:$('from').value,to:$('to').value,period};
  setPeriod(null);
  $('from').value=moscow(Math.max(snapshot.start,time));
  $('to').value=moscow(Math.min(snapshot.stop,time+hour));
  requestChart();
}
$('bars').onclick=e=>{
  const bar=e.target.closest('button');
  if(bar && !bar.disabled) zoom(+bar.dataset.time);
};
$('widen').onclick=()=>{
  if(!previousRange) return;
  $('from').value=previousRange.from;
  $('to').value=previousRange.to;
  setPeriod(previousRange.period);
  previousRange=null;
  requestChart();
};
setPeriod(period);
submit('filters',showHours);
$('rollback').onclick=()=>{
  if(!snapshot || !snapshot.report.count) return;
  const {start,stop,report}=snapshot;
  $('revokeTitle').textContent='Откат голосов · '+number(report.count);
  $('revokeScope').textContent=['scope','who'].map(id=>$(id).selectedOptions[0].text).join(' / ');
  $('revokePeriod').textContent=stamp(start,true)+' — '+stamp(stop,true)+' (МСК, конец не включён)';
  $('revokeDialog').showModal();
};
$('cancelRevoke').onclick=()=>$('revokeDialog').close();
submit('revokeForm',async()=>{
  if(!snapshot || !$('revokeDialog').open) return;
  const {query,report}=snapshot;
  invalidate();
  let result;
  try {
    result=await api('rollback',{...query,preview:report.preview});
  } catch(error){
    await refresh().catch(()=>{});
    throw error;
  }
  notify('Отозвано голосов · '+number(result.revoked));
  await refresh();
  await showHours().catch(()=>{});
});

function csvCell(value){
  // Treat user-entered labels as text in spreadsheet programs.
  const text=String(value);
  return '"'+(/^\s*[=+@-]/.test(text)?"'":'')+text.replaceAll('"','""')+'"';
}
$('export').onclick=action($('export'),async()=>{
  const data=await api('state');
  const rows=[['Номинация','Номинант','Голоса','Доля, %']];
  for(const cat of data.categories){
    for(const p of [...cat.candidates].sort((a,b)=>b.votes-a.votes)){
      const share=cat.total?(100*p.votes/cat.total).toFixed(2).replace('.',','):'0';
      rows.push([cat.name,p.name,p.votes,share]);
    }
  }
  if(rows.length===1) return notify('Для выгрузки добавьте номинантов');
  const csv=rows.map(row=>row.map(csvCell).join(';')).join('\r\n');
  const url=URL.createObjectURL(new Blob(['\uFEFF',csv],{type:'text/csv;charset=utf-8'}));
  const link=document.createElement('a');
  link.href=url;
  link.download='results-'+moscow(Date.now()).slice(0,10)+'.csv';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
});
