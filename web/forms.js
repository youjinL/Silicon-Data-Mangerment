"use strict";
let submitForm;
function form(title,body,save,handler,wide=false){
 modal.className=wide?"wide":"";
 modal.innerHTML=`<form id="editor"><header class="dialoghead"><h2 id="dialogtitle">${esc(title)}</h2><span class="spacer"></span>${ib("close","Close dialog","close")}</header><div class="dialogbody">${body}</div><footer class="dialogfoot"><span class="formerror" role="alert"></span>${btn("close",save?"Cancel":"Close","")}${save?`<button type="submit" class="primary">${esc(save)}</button>`:""}</footer></form>`;
 modal.setAttribute("aria-labelledby","dialogtitle");submitForm=handler;
 if(!modal.open)modal.showModal();
}
document.addEventListener("submit",async e=>{
 if(e.target.id!=="editor")return;
 e.preventDefault();
 if(!submitForm)return;
 const b=e.target.querySelector("button[type=submit]");
 b.disabled=true;const original=b.textContent;b.textContent="Saving…";
 try{await submitForm(Object.fromEntries(new FormData(e.target)));modal.close();}
 catch(err){modal.querySelector(".formerror").textContent=err.message;}
 finally{b.disabled=false;b.textContent=original;}
});
function planFields(d={},actual=false){
 return `<div class="twocol">${milestones.slice(0,actual?3:4).map((k,i)=>field((actual?"actual_":"plan_")+k,labels[i],d[(actual?"actual_":"plan_")+k],"date")).join("")}</div>`;
}
function editDates(id){
 const w=wafers.find(v=>v.id===id);
 form(`Milestones · ${w.lot_name} / ${w.name}`,`<h3>Planned dates</h3><br>${planFields(w.dates)}<h3>Actual dates</h3><br>${planFields(w.dates,true)}${meta("First collection (UTC)",w.collected?.slice(0,16).replace("T"," "))}`,"Save milestones",async d=>{
  await api("dates",{id,dates:d});await refresh();toast("Milestones saved.");
 });
}
function addWafers(){
 form("Add wafers",`${field("lot","Lot ID",lot,"text",true)}${selectField("mode","Wafer naming",[["range","Numbered range"],["single","Single wafer ID"]],"range")}<div id="rangefields" class="twocol">${field("first","First number","0","number")}${field("last","Last number","9","number")}</div><div id="singlefield" hidden>${field("single","Wafer ID")}</div><h3>Planned dates</h3><br>${planFields()}`,"Create wafers",async d=>{
  let names=[d.single];
  if(d.mode==="range"){
   const a=Number(d.first),b=Number(d.last);
   if(!d.first||!d.last||!Number.isSafeInteger(a)||!Number.isSafeInteger(b)||a<0||b<a||b-a>=1000)throw Error("Enter a range of 1 to 1,000 nonnegative wafer numbers.");
   names=Array.from({length:b-a+1},(_,i)=>"#"+(a+i));
  }
  await api("wafers",{stage:stage.id,lot:d.lot,names,dates:d});
  if(d.plan_manufacture)start=d.plan_manufacture;
  lot="";state="";query="";await refresh();toast(`${names.length} wafer${names.length===1?"":"s"} created.`);
 });
 modal.querySelector("[name=mode]").onchange=e=>{const range=e.target.value==="range";$("#rangefields").style.display=range?"grid":"none";$("#singlefield").hidden=range;};
}
function importFile(){
 if(!wafers.length){toast("Add a wafer before importing its TXT.");return;}
 form("Import raw data",`${selectField("wafer","Wafer",wafers.map(w=>[w.id,w.lot_name+" / "+w.name]),wafer?.id||wafers[0].id)}<label class="field">Raw TXT<input type="file" name="file" accept=".txt,text/plain" required></label>${field("tester","Tester","default")}${field("program","Test program","default")}${field("probe","Probe card","default")}`,"Import TXT",async d=>{
  const {file,...meta}=d;
  if(!file.size||file.size>100*1024**2)throw Error("Choose a nonempty TXT file up to 100 MiB.");
  const r=await api("import?"+new URLSearchParams({...meta,filename:file.name}),file,true);
  go(stage.id,d.wafer,r.id);await refresh();toast("Raw data collected.");
 });
}
function manage(){
 const stages=tree.stages.filter(v=>v.project===project.id);
 form("Project settings",`${field("name","Project name",project.name,"text",true)}<h3>Testing stages</h3><div id="stageorder">${stages.map(s=>`<div class="stageedit" data-stage="${s.id}">${icon("layers")}<input aria-label="Stage name" value="${esc(s.name)}" maxlength="160" required>${ib("up","Move stage up","prev")}${ib("down","Move stage down","next")}</div>`).join("")}</div><br>${btn("append-stage","Add stage","add")}`,"Save changes",async d=>{
  const list=[...modal.querySelectorAll(".stageedit")].map(row=>({id:Number(row.dataset.stage),name:row.querySelector("input").value}));
  await api("settings",{id:project.id,name:d.name,stages:list});await refresh();toast("Project settings saved.");
 });
}
async function mapping(){
 const sources=(await api("sources?project="+project.id)).filter(r=>r.stage_name!==stage.name);
 if(!sources.length){toast("Collect a record in another stage to link a source.");return;}
 const kinds=["Package","Stack","Die","Unit"].map(x=>[x,x]);
 const roots=graph.nodes.filter(n=>n.record===record.id);
 const def=stage.name==="KGP"?"Package":stage.name==="KGS"?"Stack":"Unit";
 const recommended=sources.find(v=>v.stage_name===({KGP:"KGS",KGS:"KGD"})[stage.name])||sources[0];
 form("Link source",`<h3>${esc(stage.name)} / ${esc(wafer.lot_name)} / ${esc(wafer.name)}</h3><br><div class="twocol">${selectField("kind","Entity type",kinds,def)}<label class="field">Entity ID<input name="label" list="rootlabels" maxlength="160" required value="${esc(roots.find(n=>n.id===+selectedEntity)?.label||"")}"><datalist id="rootlabels">${roots.map(n=>`<option value="${esc(n.label)}">`).join("")}</datalist></label></div>${selectField("source_record","Source test record",sources.map(r=>[r.id,`${r.stage_name} / ${r.lot_name} / ${r.wafer_name} · Run ${r.id} · ${r.filename}`]),recommended.id)}<div class="twocol">${selectField("source_kind","Source type",kinds,def==="Package"?"Stack":"Die")}<label class="field">Source ID<input name="source_label" list="sourcelabels" maxlength="160" required><datalist id="sourcelabels"></datalist></label></div>`,"Save relationship",async d=>{
  await api("link",{record:record.id,...d});await refresh();toast("Source linked.");
 });
 const sourceSelect=modal.querySelector("[name=source_record]");
 async function populate(){const id=sourceSelect.value;const g=await api("trace?id="+id);if(modal.open&&sourceSelect.value===id)$("#sourcelabels").innerHTML=g.nodes.filter(n=>n.record===+id).map(n=>`<option value="${esc(n.label)}">`).join("");}
 sourceSelect.onchange=()=>populate().catch(e=>toast(e.message));await populate();
}
async function measurements(id,offset=0){
 const g=await api(`group?id=${id}&offset=${offset}`);
 const keys=[...new Set(g.rows.flatMap(row=>Object.keys(row)))];
 form(g.name,`<div class="scroll">${keys.length?`<table class="table"><thead><tr>${keys.map(k=>`<th>${esc(k)}</th>`).join("")}</tr></thead><tbody>${g.rows.map(row=>`<tr>${keys.map(k=>`<td>${esc(typeof row[k]==="object"?JSON.stringify(row[k]):row[k])}</td>`).join("")}</tr>`).join("")}</tbody></table>`:empty("No measurement rows.")}</div><div class="panel-foot">${g.count?offset+1:0}–${Math.min(g.count,offset+100)} of ${g.count}<span class="spacer"></span>${offset?ib("group","Previous rows","prev",`data-id="${id}" data-offset="${offset-100}"`):""}${offset+100<g.count?ib("group","Next rows","next",`data-id="${id}" data-offset="${offset+100}"`):""}</div>`,"",null,true);
}
document.addEventListener("click",async e=>{
 const b=e.target.closest("[data-act]");if(!b)return;
 const a=b.dataset.act,id=Number(b.dataset.id);
 try{
  if(a==="nav"){document.body.classList.toggle("navopen");return;}
  if(a==="close"){modal.close();return;}
  if(a==="toggle-project"){collapsed.has(id)?collapsed.delete(id):collapsed.add(id);rail();return;}
  if(a==="stage"||a==="back"){document.body.classList.remove("navopen");go(a==="stage"?id:stage.id);return;}
  if(a==="wafer"){go(stage.id,id);return;}
  if(a==="lot-toggle"){hiddenLots.has(id)?hiddenLots.delete(id):hiddenLots.add(id);grid();return;}
  if(a==="prev"||a==="next"||a==="today"){if(!days){days=21;$("#days").value="21";start=$("#range").dataset.first||today;}start=a==="today"?dayAdd(today,-Math.floor(days/2)):dayAdd(start,(a==="next"?1:-1)*days);grid();return;}
  if(a==="range"){form("Date window",field("from","Start date",start,"date",true),"Apply",async d=>{if(!days){days=21;$("#days").value="21";}start=d.from;grid();});return;}
  if(a==="new-project"){form("New project",field("name","Project name","","text",true),"Create project",async d=>{
   const p=await api("projects",d);const t=await api("tree");go(t.stages.find(s=>s.project===p.id).id);await refresh();document.body.classList.remove("navopen");toast("Project created.");
  });return;}
  if(a==="manage"){manage();return;}
  if(a==="append-stage"){
   $("#stageorder").insertAdjacentHTML("beforeend",`<div class="stageedit" data-stage="0">${icon("layers")}<input aria-label="New stage name" maxlength="160" required>${ib("up","Move stage up","prev")}${ib("down","Move stage down","next")}${ib("discard-stage","Discard new stage","close")}</div>`);$("#stageorder").lastElementChild.querySelector("input").focus();return;
  }
  if(["up","down","discard-stage"].includes(a)){
   const row=b.closest(".stageedit");
   if(a==="discard-stage")row.remove();
   if(a==="up"&&row.previousElementSibling)row.parentElement.insertBefore(row,row.previousElementSibling);
   if(a==="down"&&row.nextElementSibling)row.parentElement.insertBefore(row.nextElementSibling,row);return;
  }
  if(a==="new-wafer"){addWafers();return;}
  if(a==="dates"){editDates(id);return;}
  if(a==="import"){importFile();return;}
  if(a==="link"){await mapping();return;}
  if(a==="unlink"){form("Remove relationship",`<p>Remove this source link from the trace?</p>`,"Remove link",async()=>{await api("unlink",{id});await refresh();});return;}
  if(a==="group"){await measurements(id,Number(b.dataset.offset||0));return;}
  if(a==="retry"){await api("retry",{record:record.id});await refresh();toast("Parser started.");return;}
 }catch(err){toast(err.message);}
});
document.addEventListener("change",e=>{
 if(e.target.id==="lot"){lot=e.target.value;grid();}
 if(e.target.id==="state"){state=e.target.value;grid();}
 if(e.target.id==="days"){days=+e.target.value;grid();}
 if(e.target.id==="record")go(stage.id,wafer.id,e.target.value);
 if(e.target.id==="entity"){selectedEntity=e.target.value;showTrace();}
});
document.addEventListener("input",e=>{if(e.target.id==="search"){query=e.target.value;grid();}});
window.addEventListener("hashchange",()=>refresh().catch(e=>toast(e.message)));
refresh().catch(e=>{$("#workspace").textContent=e.message;});
