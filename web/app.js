"use strict";
const $ = id => document.getElementById(id);
const text = (id, value) => { $(id).textContent = value; };
const controls = ["day","shift","budget","radius","buffer"];
const modes = [...document.querySelectorAll("[data-mode]")];
let mode = "replay", current, stations, selected = 0, zoom = 1, generation = 0;

function node(tag, value, parent) {
  const el = document.createElement(tag);
  if (value != null) el.textContent = value;
  if (parent) parent.append(el);
  return el;
}
function options(id, start, end, step, format) {
  for (let x=start; x<=end; x+=step) $(id).add(new Option(format(x),x));
}
options("day",23,30,1,x=>new Date(Date.UTC(2025,8,x)).toLocaleDateString("en-GB",{weekday:"short",day:"numeric",month:"short",timeZone:"UTC"}));
options("budget",10,120,10,x=>x+" bikes");
options("radius",250,4000,250,x=>x<1000 ? x+" m" : x/1000+" km");
options("buffer",1,12,1,x=>x+(x===1?" bike":" bikes"));
function reset() {
  mode="replay";
  controls.forEach((key,i)=>{ $(key).value=[24,"am",100,750,6][i]; });
  load();
}
function policy() {
  return new URLSearchParams({mode,...Object.fromEntries(controls.map(k=>[k,$(k).value]))});
}
const formatTime = ts => new Date(ts*1000).toLocaleString("en-GB",{timeZone:"Europe/Oslo",dateStyle:"medium",timeStyle:"short"});
async function load() {
  const id=++generation;
  current=null; selected=0; zoom=1;
  modes.forEach(b=>b.setAttribute("aria-pressed",String(mode===b.dataset.mode)));
  $("day").disabled=$("shift").disabled=mode==="live";
  $("notice").hidden=false; $("desk").hidden=true;
  text("notice",mode==="live"?"Checking the operator’s station feed…":"Calculating transfers…");
  text("summary",mode==="live"?"Current bike and dock availability from Oslo City Bike.":"Peak-hour station flows from September 2025.");
  try {
    const res=await fetch("/api/plan?"+policy(),{signal:AbortSignal.timeout(18000)});
    const data=await res.json();
    if(id!==generation) return;
    if(!res.ok) throw new Error(typeof data.detail==="string"?data.detail:"Please check the planning limits.");
    current=data;
    stations=new Map(data.stations.map(s=>[s.id,s]));
    $("notice").hidden=true;
    $("desk").hidden=false;
    render(data);
  } catch(err) {
    if(id!==generation) return;
    $("desk").hidden=true; $("notice").hidden=false;
    text("notice",err.name==="Error"?err.message:"Cannot load the plan. Try again.");
    const retry=node("button","Retry",$("notice"));
    retry.className="minor"; retry.onclick=load;
  }
}

function render(p) {
  text("summary",{
    replay:"Observed arrivals minus departures. Explore a redistribution plan for this shift.",
    forecast:"Estimated net flows using only earlier trips. Compare the forecast with Replay.",
    live:"Operator snapshot · "+formatTime(p.updated)+" Oslo time · Select Live feed to refresh."
  }[mode]);
  const gain=p.units-p.baseline.units;
  text("units",p.units+" bikes");
  text("compare",gain ? "+"+gain+" vs nearest first" : "Same count as nearest first");
  text("coverage",p.need? (100*p.units/p.need).toFixed(1)+"%":"No gap");
  text("remaining",p.units+" of "+p.need+" bikes allocated");
  text("work",(p.work/1000).toFixed(2)+" bike-km");
  text("stations",p.stations.length);
  text("scope",mode==="live"?p.excluded+" reports excluded":mode==="forecast"?"Training cohort":"With recorded trips");
  text("lanes",p.moves.length+" routes");
  text("routes","");
  p.moves.sort((a,b)=>b[2]-a[2] || a[3]-b[3]);
  p.moves.forEach(([a,b,n,d],k)=>{
    const btn=node("button",null,$("routes"));
    btn.className="route";
    const origin=node("span",stations.get(a).name,btn);
    node("small","→ "+stations.get(b).name,origin);
    node("small",d+" m",node("span",n+(n===1?" bike":" bikes"),btn));
    btn.onclick=()=>{selected=k; zoom=1; draw();};
  });
  if(!p.moves.length) {
    const why = !p.available ? "No station has spare bikes above this buffer. Review the reserve policy before lowering it." :
      !p.need ? "No station falls below the buffer." : "No nearby surplus. Try a longer distance limit.";
    node("p",why,$("routes"));
    const ranked=p.stations.filter(s=>s.balance<0).sort((a,b)=>a.balance-b.balance).slice(0,5);
    for(const s of ranked) {
      const row=node("div",null,$("routes"));row.className="route";
      node("span",s.name,row);node("span",-s.balance+" short",row);
    }
  }
  $("review").disabled=!p.moves.length;
  text("demand",mode==="live"?"Only recently reporting, open stations qualify. The target is half the usable bike and dock capacity, with a buffer on either side.":mode==="replay"?
    "Changes within ±"+p.params.buffer+" bikes are ignored. Larger gains can offset larger losses. Flows do not establish physical stock.":
    "The selected model estimates each station’s net change from prior shifts. These estimates are not stock counts.");
  const alt=p.suggestion;
  text("allocation",!p.available?"No eligible source stations. A longer radius cannot create supply.":alt?"Moving the "+(alt.radius!==p.params.radius?"distance limit to "+alt.radius+" m":"bike limit to "+alt.budget)+" covers "+(alt.units-p.units)+" more bikes. Total work rises to "+(alt.work/1000).toFixed(2)+" bike-km.":
    "The tested change found no additional moves within the available limits. "+(p.need-p.units)+" bikes remain unallocated.");
  $("apply").hidden=!alt;
  $("apply").onclick=()=>{ $("budget").value=alt.budget; $("radius").value=alt.radius; load(); };
  draw();
}

function svg(tag,attrs) {
  const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
  for(const [k,v] of Object.entries(attrs)) el.setAttribute(k,String(v));
  $("map").append(el);
  return el;
}
function draw() {
  const p=current, chosen=p.moves[selected];
  [...$("routes").querySelectorAll("button")].forEach((b,i)=>b.setAttribute("aria-pressed",String(i===selected)));
  $("inspector").hidden=!chosen;
  text("inspector",""); text("map","");
  const focus=new Set(p.moves.flatMap(m=>m.slice(0,2)));
  const cloud=p.stations.filter(s=>!focus.size||focus.has(s.id));
  const limits=k=>[Math.min(...cloud.map(s=>s[k])),Math.max(...cloud.map(s=>s[k]))];
  const [west,east]=limits("lon"), [south,north]=limits("lat");
  const scale=Math.min(640/(Math.max(east-west,.015)*.501),280/Math.max(north-south,.008))*zoom;
  const center=k=>chosen&&zoom>1?(stations.get(chosen[0])[k]+stations.get(chosen[1])[k])/2:
    (k==="lat"?(north+south)/2:(east+west)/2);
  const x=s=>380+(s.lon-center("lon"))*.501*scale;
  const y=s=>180-(s.lat-center("lat"))*scale;
  const tint=s=>s.balance>0?"#79efbf":s.balance<0?"#ff9975":"#82a4aa";
  for(const s of p.stations) {
    svg("circle",{cx:x(s),cy:y(s),r:s.balance?Math.min(10,4+Math.sqrt(Math.abs(s.balance))):2.8,
      fill:tint(s),opacity:s.balance ? .62 : .5}).append(document.createElementNS("http://www.w3.org/2000/svg","title"));
    $("map").lastChild.firstChild.textContent=s.name+" · "+s.flow;
  }
  for(const [i,[a,b,n]] of p.moves.entries()){
    const u=stations.get(a),v=stations.get(b);
    const d="M"+x(u)+" "+y(u)+" Q"+((x(u)+x(v))/2+(y(v)-y(u))*.24)+" "+((y(u)+y(v))/2-(x(v)-x(u))*.24)+" "+x(v)+" "+y(v);
    svg("path",{d,stroke:i===selected?"white":"#9aeed8","stroke-width":i===selected?4:1.4+Math.sqrt(n)*.42,
      fill:"none",opacity:i===selected?1:.8});
    for (const s of [u,v]) svg("circle",{cx:x(s),cy:y(s),r:5,fill:tint(s),stroke:"#0e3033","stroke-width":1.4});
  }
  if(!chosen) return;
  chosen.slice(0,2).forEach((id,i)=>{
    const s=stations.get(id);
    svg("circle",{cx:x(s),cy:y(s),r:9,stroke:"white","stroke-width":2,fill:tint(s)});
    const right=x(s)>410, sign=y(s)<y(stations.get(chosen[1-i]))?-1:1;
    svg("text",{x:x(s)+(right?-12:12),y:y(s)+sign*18+5,"text-anchor":right?"end":"start"}).textContent=s.name;
    const info=node("div",null,$("inspector"));
    node("b",(i?"To · ":"From · ")+s.name,info);
    const detail=mode==="live"?s.counts[0]+" bikes, "+s.counts[1]+" empty docks":mode==="replay"?
      s.counts[0]+" departures, "+s.counts[1]+" arrivals":"Predicted change "+s.flow;
    node("p",detail+" · "+Math.abs(s.balance)+(i?" needed":" available")+" after buffer",info);
    if(!i) node("span",chosen[2]+" bikes → "+chosen[3]+" m",$("inspector"));
  });
}

function openDialog(title) {
  text("title",title); text("body","");
  if(!$("drawer").open) $("drawer").showModal();
  $("drawer").scrollTop=0;
}
function paragraph(value) { node("p",value,$("body")); }
function table(headers,rows) {
  const t=node("table",null,$("body"));
  const tr=node("tr",null,node("thead",null,t));
  headers.forEach(h=>node("th",h,tr));
  const body=node("tbody",null,t);
  for(const row of rows) {
    const r=node("tr",null,body);
    row.forEach(value=>node("td",value,r));
  }
}
$("evaluate").onclick=async()=>{
  openDialog("Forecast evaluation");
  paragraph("Loading rolling forecasts…");
  try{
    const res=await fetch("/api/evaluation");
    if(!res.ok) throw new Error();
    const ev=await res.json();
    if($("title").textContent!=="Forecast evaluation") return;
    text("body","");
    paragraph("Lower is better. Errors are absolute differences in net bikes per station per shift. Days 1–15 establish the station cohort. Days 16–22 select the model. Days 23–30 measure its error on unseen shifts.");
    for (const k of ["am","pm"]) {
      const x=ev[k];
      node("b",(k==="am"?"Morning":"Evening")+" · "+x.model,$("body"));
      table(["Candidate","Validation","Test"],Object.keys(x.test).map(m=>[m,x.validation[m],x.test[m]]));
    }
    paragraph(ev.quality.accepted.toLocaleString("en-US")+" trips · "+ev.stations+" stations · "+ev.am.held_out+" held-out station windows per shift. Predictions use only days before the forecast, including prior test days as they become available.");
  }catch{ text("body","Unable to retrieve evaluation. Please retry."); }
};
$("method").onclick=()=>{
  openDialog("How StockRelay works");
  node("b","What would you move after a busy shift?",$("body"));
  paragraph("Replay counts actual returns and departures in Oslo local time. A station with 17 arrivals and 7 departures gained 10 bikes. A six-bike buffer leaves four for the planner to propose moving.");
  paragraph("Forecast uses historical data to estimate net flows. Live feed uses only recently reported, rentable and returnable Oslo stations. It targets 50% occupancy with the selected buffer. Historical net changes cannot establish actual inventory.");
  paragraph("The solver maximizes bikes moved, then minimizes bike-metres. Lines connect measured coordinates. Distance is straight-line, not a driving route. The limit applies to all bikes combined.");
  paragraph("Select a route to inspect both stations. Review a CSV before handing it to an operator. No vehicles are dispatched and no inventory is changed.");
  const a=node("a","Read the data contract and limitations ↗",$("body"));
  a.href="https://github.com/HasnainChavhan/stockrelay#data-and-limits";
};
$("trace").onclick=()=>{
  openDialog("Decision log");
  paragraph("The planner tried the shortest routes first, optimized the whole network and checked whether changing a binding limit could improve coverage.");
  table(["Strategy","Limit","Radius","Bikes","Bike-km"],current.trace.map(t=>[t.tool,t.budget,t.radius+" m",t.units,(t.work/1000).toFixed(2)]));
  paragraph("Each solution is checked independently for total bikes, source limits, destination limits and distance. Only the minimum-cost plan at your selected limits is eligible for export.");
  const a=node("a","Inspect the JSON proposal ↗",$("body")); a.href="/api/plan?"+policy();a.target="_blank";a.rel="noopener";
};
$("review").onclick=()=>{
  const p=current;
  openDialog("Review proposal");
  paragraph((p.updated?"Feed observed "+formatTime(p.updated):"September "+p.params.day+", 2025 · "+p.params.shift.toUpperCase())+" · "+p.params.mode+" · "+p.units+" bikes. Verify physical stock, dock space and road access before use.");
  table(["From","To","Bikes","Metres"],p.moves.map(([a,b,n,d])=>[stations.get(a).name,stations.get(b).name,n,d]));
  const label=node("label",null,$("body"));
  const confirm=node("input",null,label);confirm.type="checkbox";
  label.append(" I reviewed this proposal. Exporting does not dispatch vehicles.");
  const btn=node("button","Download proposal CSV",$("body"));btn.className="primary";btn.disabled=true;
  const status=node("p","",$("body"));status.setAttribute("role","status");
  confirm.onchange=()=>{btn.disabled=!confirm.checked;};
  btn.onclick=async()=>{
    btn.disabled=true;confirm.disabled=true;
    try {
      const params=new URLSearchParams({...p.params,reviewed:"yes",plan_id:p.id});
      const res=await fetch("/api/manifest.csv?"+params);
      if(!res.ok) { status.textContent=(await res.json()).detail;return; }
      const url=URL.createObjectURL(await res.blob());
      const link=node("a");link.href=url;link.download="stockrelay-"+p.id+".csv";link.click();
      setTimeout(()=>URL.revokeObjectURL(url),10000);
      status.textContent="CSV prepared. No dispatch request was sent.";
    }catch{status.textContent="Export failed. Please try again.";}
    finally{btn.disabled=false;confirm.disabled=false;}
  };
};
$("close").onclick=()=>$("drawer").close();
modes.forEach(b=>b.onclick=()=>{mode=b.dataset.mode;load();});
controls.forEach(k=>$(k).onchange=load);
$("reset").onclick=reset;
$("fit").onclick=()=>{zoom=1;draw();};
$("in").onclick=()=>{zoom=Math.min(6,zoom*1.5);draw();};
$("out").onclick=()=>{zoom=Math.max(.25,zoom/1.5);draw();};
reset();

$("advisor").onclick=async()=>{
  const p=current;
  openDialog("Minimum radius search");
  paragraph("Testing feasible transfers for "+p.params.budget+" bikes…");
  try{
    const res=await fetch("/api/advice?"+policy(),{signal:AbortSignal.timeout(18000)});
    const data=await res.json();
    if($("title").textContent!=="Minimum radius search") return;
    text("body","");
    if(!res.ok) return paragraph("Advisor temporarily unavailable. Retry in a moment.");
    if(data.plan_id!==p.id) return paragraph("The station snapshot changed. Refresh before comparing plans.");
    if(data.status==="insufficient") return paragraph("The goal is "+data.goal+" bikes. Only "+data.supply+" are available and "+data.need+" are needed. No distance change alone can meet this goal.");
    node("b",data.radius ? data.radius+" m is the shortest feasible limit for "+data.goal+" bikes." :
      "No feasible plan for "+data.goal+" bikes within 4 km.",$("body"));
    paragraph((data.neighbors?"The agent estimated a starting radius from "+data.neighbors+" similar historical shifts. ":"The agent started at the midpoint. ")+"It then verified capacity with minimum-cost flow, searching in 250 m steps. Your current radius is "+p.params.radius+" m.");
    table(["Probe","Radius","Bikes","Bike-km"],data.probes.map((t,i)=>[i+1,t.radius+" m",t.units,(t.work/1000).toFixed(2)]));
    paragraph("Only the starting guess is learned. Each row uses the current station constraints. No settings change until you apply a proposal.");
    if(data.radius && data.radius!==p.params.radius) {
      const btn=node("button","Preview "+data.radius+" m plan",$("body"));btn.className="primary";
      btn.onclick=()=>{$("drawer").close();$("radius").value=data.radius;load();};
    }
  }catch{ text("body","Search unavailable. Refresh and try again."); }
};
