"use strict";
const $ = s => document.querySelector(s);
const esc = val => String(val ?? "").replace(/[<>&"']/g, c => ({"<":"&lt;",">":"&gt;","&":"&amp;",'"':"&quot;","'":"&#39;"}[c]));
const paths = {
 chip:'<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/><rect x="9" y="9" width="6" height="6" rx="1"/>',
 layers:'<path d="m3 8 9-5 9 5-9 5zM3 12l9 5 9-5M3 16l9 5 9-5"/>',
 folder:'<path d="M3 6h6l2 2h10v11H3z"/>', next:'<path d="m9 6 6 6-6 6"/>',prev:'<path d="m15 6-6 6 6 6"/>',down:'<path d="m6 9 6 6 6-6"/>',
 add:'<path d="M12 5v14M5 12h14"/>', timeline:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 8h5m-3 4h6m-2 4h5"/>', wafer:'<path d="M8 21a10 10 0 1 1 8 0z"/><path d="M7 8h10M6 12h12M9 6v11m5-11v11"/>', edit:'<path d="m4 16 12-12 4 4-12 12-5 1zM14 6l4 4"/>',
 upload:'<path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5"/>',download:'<path d="M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4"/>',search:'<circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/>',settings:'<path d="M3 6h8m4 0h6M3 12h2m4 0h12M3 18h10m4 0h4"/><circle cx="13" cy="6" r="2"/><circle cx="7" cy="12" r="2"/><circle cx="15" cy="18" r="2"/>',server:'<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="14" width="18" height="6" rx="2"/><path d="M7 7h1m-1 10h1"/>',close:'<path d="m6 6 12 12M18 6 6 18"/>', calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v5m10-5v5M3 11h18"/>',menu:'<path d="M3 6h18M3 12h18M3 18h18"/>',trace:'<rect x="3" y="9" width="5" height="5"/><path d="M8 12h5V5h3m-3 7v7h3"/><rect x="16" y="3" width="5" height="4"/><rect x="16" y="17" width="5" height="4"/>',table:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18m-12 0v11"/>'
};
const icon = name => !name ? "" : `<svg aria-hidden="true" class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${paths[name]||""}</svg>`;
const states = ["Awaiting manufacture","Awaiting test","Awaiting collection","Data collected"];
const levels = {KGD:"Die level",KGS:"Stacking level",KGP:"Package level"};
const milestones = ["manufacture","start","finish","collect"];
const labels = ["Manufacture complete","Test start","Test complete","Data collection"];
const dayMs = 86400000;
const today = new Date(Date.now()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,10);
const dayAdd = (iso,n) => new Date(Date.parse(iso)+n*dayMs).toISOString().slice(0,10);
const pretty = (iso, opts={month:"short",day:"numeric",year:"numeric"}) => new Date(iso.slice(0,10)+"T12:00:00Z").toLocaleDateString("en-US",{...opts,timeZone:"UTC"});
const datespan = (start,end) => Math.round((Date.parse(end)-Date.parse(start))/dayMs);
const pill = i => `<span class="pill s${i}"><i class="dot"></i>${states[i]}</span>`;
const btn = (action,title,glyph,cls="button",args="") => `<button type="button" class="${cls}" data-act="${action}" ${args}>${icon(glyph)}${esc(title)}</button>`;
const ib = (action,title,glyph,args="") => `<button type="button" class="iconbtn" title="${esc(title)}" aria-label="${esc(title)}" data-act="${action}" ${args}>${icon(glyph)}</button>`;
const opts = (pairs,val) => pairs.map(([v,l])=>`<option value="${esc(v)}" ${String(v)===String(val)?"selected":""}>${esc(l)}</option>`).join("");
const field = (name,title,value="",type="text",required=false) => `<label class="field">${esc(title)}<input name="${name}" type="${type}" value="${esc(value)}" ${required?"required":""} ${type==="text"?'maxlength="160"':""}></label>`;
const selectField = (name,title,pairs,val) => `<label class="field">${esc(title)}<select name="${name}">${opts(pairs,val)}</select></label>`;
const empty = msg=>`<p class="empty">${esc(msg)}</p>`;
async function api(path,data,raw=false){
 const response=await fetch("/api/"+path,data===undefined?{}:{method:"POST",headers:{"Content-Type":raw?"application/octet-stream":"application/json"},body:raw?data:JSON.stringify(data)});
 const result=await response.json();
 if(!response.ok) throw Error(result.error||"Request failed.");
 return result;
}
let tree,project,stage,wafers=[],wafer,records=[],record,graph,groups=[],selectedEntity="",generation=0;
let query="",lot="",state="",start=dayAdd(today,-11),days=21;
const collapsed=new Set(), hiddenLots=new Set();
const modal=$("#modal");
let timer;
function toast(msg){$("#toast").textContent=msg;$("#toast").className="show";clearTimeout(timer);timer=setTimeout(()=>$("#toast").className="",4200);}
function go(sid,wid="",rid=""){location.hash=`${sid}/${wid}/${rid}`;}
async function refresh(){
 const version=++generation;
 const nextTree=await api("tree");
 if(version!==generation)return;
 tree=nextTree;
 const [sid,wid,rid]=location.hash.slice(1).split("/").map(Number);
 const nextStage=tree.stages.find(x=>x.id===sid)||tree.stages[0];
 if(stage?.id!==nextStage?.id){query="";lot="";state="";hiddenLots.clear();start=dayAdd(today,-11);}
 stage=nextStage;
 project=tree.projects.find(x=>x.id===stage?.project);
 const data=stage?await api("stage?id="+stage.id):[];
 if(version!==generation)return;
 wafers=data;wafer=wafers.find(x=>x.id===wid);
 if(wafer){
  const list=await api("wafer?id="+wafer.id);
  if(version!==generation)return;
  records=list;record=records.find(r=>r.id===rid)||records[0];selectedEntity="";
  [groups,graph]=record?await Promise.all([api("groups?id="+record.id),api("trace?id="+record.id)]):[[],null];
  if(version!==generation)return;
 }else{record=null;}
 rail();header();
 if(!stage){$("#workspace").innerHTML=`<div class="title"><h1>Projects</h1>${btn("new-project","New project","add","primary")}</div>${empty("Create a project to plan its wafers.")}`;return;}
 if(wafer)detail();else schedule();
}
function rail(){
 $("#rail").innerHTML=`<div class="brand">${icon("chip")}<div><b>Silicon</b><small>Data Manager</small></div><span class="spacer"></span>${ib("nav","Close navigation","close").replace('class="iconbtn"','class="iconbtn navmobile"')}</div><div class="rail-label">Project explorer ${ib("new-project","New project","add")}</div>${tree.projects.map(p=>`<button class="rail-proj" data-act="toggle-project" data-id="${p.id}" aria-expanded="${!collapsed.has(p.id)}">${icon(collapsed.has(p.id)?"next":"down")}${icon("folder")}<b>${esc(p.name)}</b>${p.demo?'<span class="demo">Demo</span>':""}</button>${collapsed.has(p.id)?"":tree.stages.filter(s=>s.project===p.id).map(s=>`<button class="stage ${s.id===stage?.id?"active":""}" data-act="stage" data-id="${s.id}">${icon("layers")}<span>${esc(s.name)}</span><small>${levels[s.name]||""}</small></button>`).join("")}`).join("")}<div class="rail-foot">${icon("server")} Local workspace <span class="spacer"></span>${project?ib("manage","Project settings","settings"):""}</div>`;
}
function header(){
 $("#top").innerHTML=`${ib("nav","Open navigation","menu").replace("iconbtn","iconbtn navmobile")}${icon("folder")}<span>${esc(project?.name||"Projects")}</span>${stage?icon("next")+`<button data-act="back" class="textlink">${esc(stage.name)}</button>`:""}${wafer?icon("next")+`<strong>${esc(wafer.name)}</strong>`:""}<span class="spacer"></span><span class="online">Local server</span>`;
 document.title=`${wafer?.name||stage?.name||"Projects"} · Silicon Data Manager`;
}
function filtered(){return wafers.filter(w=>(!lot||lot===w.lot_name)&&(state===""||w.status===Number(state))&&(`${w.name} ${w.lot_name}`).toLowerCase().includes(query.toLowerCase()));}
function schedule(){
 const lots=[...new Set(wafers.map(w=>w.lot_name))];
 $("#workspace").innerHTML=`<div class="title"><div><h1>${esc(stage.name)} overview</h1><p class="under">${esc(levels[stage.name]?levels[stage.name]+" testing":"Testing stage")} &nbsp; / &nbsp; ${lots.length} lots &nbsp; / &nbsp; ${wafers.length} wafers</p></div><div class="actions">${ib("manage","Project and stage settings","settings")}${btn("import","Import TXT","upload")}${btn("new-wafer","Add wafers","add","primary")}</div></div><div class="stats">${states.map((name,i)=>`<div class="stat s${i}"><div class="stat-name"><i class="dot"></i>${name}</div><b>${wafers.filter(w=>w.status===i).length}</b></div>`).join("")}</div><section class="panel"><div class="panel-head"><div class="section-title">${icon("timeline")}<h2>Wafer schedule</h2></div><span class="spacer"></span>${ib("prev","Earlier dates","prev")}<button class="iconbtn" data-act="range" title="Choose date window">${icon("calendar")} <span id="range"></span></button>${ib("next","Later dates","next")}${btn("today","Today","")}</div><div class="tools"><label class="search">${icon("search")}<input id="search" aria-label="Search wafers" placeholder="Search wafers" value="${esc(query)}"></label><select id="lot" aria-label="Filter by lot">${opts([["","All lots"],...lots.map(l=>[l,l])],lot)}</select><select id="state" aria-label="Filter by status">${opts([["","All statuses"],...states.map((s,i)=>[i,s])],state)}</select><span class="spacer"></span><select id="days" aria-label="Schedule window">${opts([[14,"2 weeks"],[21,"3 weeks"],[42,"6 weeks"],[0,"Full plan"]],days)}</select></div><div class="scroll" id="grid"></div><div class="panel-foot"><span id="count"></span><span class="spacer"></span><span class="legend"><i class="key planned"></i>Planned</span><span class="legend"><i class="key"></i>Actual</span></div></section>`;
 grid();
}
function grid(){
 const found=filtered();
 const extent=found.flatMap(w=>[...Object.values(w.dates),w.collected?.slice(0,10)]).filter(Boolean).sort();
 const first=days?start:(extent[0]||today);
 const duration=days||Math.max(1,datespan(first,extent.at(-1)||first)+1);
 const step=Math.ceil(duration/42);
 const columns=Math.ceil(duration/step);
 const length=columns*step;
 const end=dayAdd(first,length-1);
 const axis=Array.from({length:columns},(_,i)=>dayAdd(first,i*step));
 $("#range").dataset.first=first;
 $("#range").textContent=pretty(first,{month:"short",day:"numeric"})+" – "+pretty(end);
 $("#count").textContent=`${found.length} of ${wafers.length} wafers`;
 let html=`<div class="cal" style="--days:${columns}"><div class="fixed calhead" style="grid-row:span 2">Lot / Wafer</div>`;
 for(let i=0;i<columns;){let n=i+1;while(n<columns&&axis[n].slice(0,7)===axis[i].slice(0,7))n++;html+=`<div class="month" style="grid-column:span ${n-i}">${pretty(axis[i],{month:"long",year:"numeric"})}</div>`;i=n;}
 html+=axis.map(d=>`<div class="day ${d===today?"today":""}"><small>${pretty(d,{weekday:"narrow"})}</small>${+d.slice(-2)}</div>`).join("");
 for(const l of [...new Set(found.map(w=>w.lot_name))]){
  const members=found.filter(w=>w.lot_name===l),lid=members[0].lot;
  html+=`<button class="fixed lotline" style="border-top:0;border-left:0" data-act="lot-toggle" data-id="${lid}">${icon(hiddenLots.has(lid)?"next":"down")}${esc(l)} <small>${members.length} wafers</small></button><div class="lotfill" style="grid-column:span ${columns}"></div>`;
  if(hiddenLots.has(lid))continue;
  for(const w of members){
   const plan=milestones.map(k=>w.dates["plan_"+k]).filter(Boolean);
   const actual=milestones.slice(0,3).map(k=>w.dates["actual_"+k]).concat(w.collected?.slice(0,10)).filter(Boolean).sort();
   function bar(d,cls){if(!d.length)return "";let a=Math.max(0,datespan(first,d[0])),b=Math.min(length,datespan(first,d.at(-1))+1);return b>a?`<i class="bar ${cls}" style="left:${100*a/length}%;width:${100*(b-a)/length}%"></i>`:"";}
   const now=datespan(first,today);
   const marks=milestones.map((k,i)=>{
    const day=w.dates["plan_"+k];
    const pos=day?datespan(first,day):-1;
    return pos>=0&&pos<length?`<i class="mark" style="left:${100*(pos+.5)/length}%" title="${labels[i]}: ${esc(day)}"></i>`:"";
   }).join("");
   html+=`<div class="fixed waferline"><button class="waferlink" data-act="wafer" data-id="${w.id}">${icon("wafer")}${esc(w.name)}</button>${pill(w.status)}</div><button class="track s${w.status}" style="grid-column:span ${columns}" data-act="dates" data-id="${w.id}" aria-label="Edit ${esc(l)} ${esc(w.name)} dates" title="Edit milestones · ${esc(w.name)}">${now>=0&&now<length?`<i class="todayline" style="left:${100*(now+.5)/length}%"></i>`:""}${bar(plan,"")}${bar(actual,"actual")}${marks}</button>`;
  }
 }
 $("#grid").innerHTML=html+"</div>"+(found.length?"":empty(wafers.length?"No matching wafers.":"Add wafers to schedule this stage."));
}
function meta(k,v){return `<div class="meta"><span>${esc(k)}</span><strong>${esc(v||"—")}</strong></div>`;}
function detail(){
 const r=record,w=wafer;
 $("#workspace").innerHTML=`<div class="title"><div><div class="row"><h1>Wafer ${esc(w.name)}</h1>${pill(w.status)}</div><p class="under">${esc(stage.name)} &nbsp; / &nbsp; Lot ${esc(w.lot_name)}</p></div><div class="actions">${btn("dates","Edit milestones","calendar","button",`data-id="${w.id}"`)}${btn("import","Import TXT","upload","primary")}</div></div><section class="panel"><div class="panel-head"><h2>Test record</h2><span class="spacer"></span>${r?`<select id="record" aria-label="Test record">${opts(records.map((v,i)=>[v.id,`Run ${records.length-i} · ${v.filename}`]),r.id)}</select><a class="button" href="/api/raw?id=${r.id}">${icon("download")}Raw TXT</a>`:""}</div>${r?`<div class="metadata">${meta("Tester",r.tester)}${meta("Test program",r.program)}${meta("Probe card",r.probe)}${meta("Collected (UTC)",r.collected.slice(0,16).replace("T"," "))}${meta("Parser",r.parser)}</div>`:empty("No test records collected.")}</section><div class="details"><section class="panel"><div class="panel-head"><div class="section-title">${icon("table")}<h2>Measurement groups</h2></div><span class="spacer"></span>${project.demo?'<small class="muted">Demo project</small>':""}</div>${groups.length?`<table class="table"><thead><tr><th>Test group</th><th>Measurements</th><th>Results</th><th></th></tr></thead><tbody>${groups.map(g=>`<tr><td><button class="textlink" data-act="group" data-id="${g.id}">${esc(g.name)}</button></td><td>${g.count}</td><td>${Object.entries(g.outcomes).map(([name,count])=>esc(name)+" "+count).join(" / ")||"&mdash;"}</td><td>${ib("group","Open measurements","next",`data-id="${g.id}"`)}</td></tr>`).join("")}</tbody></table>`:empty(r?(r.error||`Parser ${r.parser.toLowerCase()} · No measurement groups.`):"Measurements appear after parsing.")}${r&&r.parser!=="Parsed"?`<div class="panel-pad">${btn("retry","Run parser","layers")}</div>`:""}</section><section class="panel"><div class="panel-head"><div class="section-title">${icon("trace")}<h2>Traceability</h2></div><span class="spacer"></span>${r?ib("link","Add source relationship","add"):""}</div><div id="trace"></div></section></div>`;
 showTrace();
}
function showTrace(){
 if(!record){$("#trace").innerHTML=empty("Collect a record to link its sources.");return;}
 const roots=graph.roots.map(id=>graph.nodes.find(n=>n.id===id));
 const chosen=selectedEntity?roots.filter(n=>n.id===+selectedEntity):roots;
 const node=(n,edge=null)=>`<div class="node"><div class="row"><b>${esc(n.kind)} ${esc(n.label)}</b>${edge&&graph.roots.includes(edge.child)?ib("unlink","Remove relationship","close",`data-id="${edge.id}"`):""}</div><small>${esc(n.stage_name)} / ${esc(n.lot_name)} / ${esc(n.wafer_name)} · Run ${n.record}</small>${graph.links.filter(e=>e.child===n.id).map(e=>node(graph.nodes.find(v=>v.id===e.source),e)).join("")}</div>`;
 $("#trace").innerHTML=`<div class="tools"><select id="entity" aria-label="Trace export scope">${opts([["","Entire record"],...roots.map(n=>[n.id,n.kind+" "+n.label])],selectedEntity)}</select><span class="spacer"></span><a class="button" href="/api/export?id=${record.id}&entity=${selectedEntity}">${icon("download")}Export ZIP</a></div><div class="lineage">${chosen.length?chosen.map(n=>node(n)).join(""):empty("No source relationships recorded.")}${graph.downstream.filter(e=>!selectedEntity||e.source===+selectedEntity).map(e=>`<div class="node"><small>Used by ${esc(e.unit.stage_name)} / ${esc(e.unit.lot_name)} / ${esc(e.unit.wafer_name)}</small><b>${esc(e.unit.kind)} ${esc(e.unit.label)}</b></div>`).join("")}</div>`;
}
