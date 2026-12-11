"use strict";
const $=id=>document.getElementById(id);
let data={},active="short";
const colors=["#193e33","#628b74","#a4b95d","#ad794e","#667baf","#a3768b","#9fa6a0","#577e8e"];
const scenarios={
 stable_supply:"Firm generation-led: moderate demand growth, more nuclear capacity and less reliance on variable renewable generation than in the other scenarios.",
 flexibly_forward:"Flexible electrification: growing wind and offshore wind, industrial electrification and hydrogen production; the proxy does not optimise flexible loads.",
 power_to_data:"Data centre-led demand: rapid expansion of digital infrastructure, rising industrial electricity demand and wind and solar deployment.",
 highway_h2:"Hydrogen-led electrification: accelerated clean hydrogen and power-to-X investment, with high electricity demand and renewable capacity growth."
};
const empty=(id,msg)=>{const e=$(id);if(window.Plotly&&e._fullLayout)Plotly.purge(e);e.textContent=msg;};
const line=(r,k,x,name,color,dash="solid")=>({x:r.map(v=>v[x]),y:r.map(v=>v[k]),type:"scatter",mode:"lines",name,line:{color,width:2.5,dash},connectgaps:false});
function range(r,x,lo,hi,name){return [
 {...line(r,lo,x,"Lower","#8cb69b"),line:{width:0},showlegend:false,hoverinfo:"skip"},
 {...line(r,hi,x,name,"#8cb69b"),line:{width:0},fill:"tonexty",fillcolor:"rgba(98,139,116,.19)",hoverinfo:"skip"}
];}
function draw(id,traces,unit,extra={}){
 if(!window.Plotly){empty(id,"Chart library unavailable; try refreshing.");return;}
 Plotly.react($(id),traces,{
  margin:{l:65,r:18,t:25,b:95},height:id==="short-chart"?440:375,
  paper_bgcolor:"#fff",plot_bgcolor:"#fff",font:{color:"#243c32",family:"system-ui",size:12},
  yaxis:{title:{text:unit},gridcolor:"#e5ebe5",zerolinecolor:"#bdc8bc"},
  xaxis:{gridcolor:"#e5ebe5"},legend:{orientation:"h",y:-.23,x:0},hovermode:"x unified",...extra
 },{responsive:true,displaylogo:false});
}
function short(){
 const d=data.wp2,s=data.status;
 if(!d?.forecast?.length || String(s?.wp2||"").startsWith("Disabled")){
  empty("short-chart","No fitted forecast has been published.");
  $("short-note").textContent=s?.wp2||"Waiting for the first successful WP2 update.";return;
 }
 const r=d.forecast,start=Date.parse(r[0].timestamp_utc),end=start+168*3600000;
 const actual=d.history||[];
 const traces=[line(actual,"price_eur_mwh","timestamp_utc","Observed price",colors[0]),
  ...range(r,"timestamp_utc","p05","p95","EGARCH P05–P95"),
  line(r,"sarimax","timestamp_utc","SARIMAX forecast",colors[3],"dash")];
 const iso=t=>new Date(t).toISOString();
 draw("short-chart",traces,"€/MWh",{
  xaxis:{type:"date",range:[iso(start-168*3600000),iso(end)],gridcolor:"#e5ebe5",title:{text:"Time (UTC)"}},
  shapes:[{type:"line",xref:"x",yref:"paper",x0:iso(start),x1:iso(start),y0:0,y1:1,line:{dash:"dot",color:"#637c6c",width:1.5}}],
  annotations:[{xref:"x",yref:"paper",x:iso(start),y:1,text:"Forecast begins",showarrow:false,xanchor:"left",yanchor:"bottom",font:{size:11,color:"#52685b"}}]
 });
 const stale=Date.now()-start>2*3600000;
 $("short-note").textContent="Forecast origin: "+d.forecast_origin_utc+" · Issued: "+d.issued_at_utc+
  (stale?" · Latest available forecast is stale; dates are anchored to the last observed hour, not shifted to today.":"")+
  (!actual.length?" · Historical observations will appear after the next successful update.":"")+
  (s?.wp2==="Updated"?"":" · Check latest update status.");
}
function long(){
 const d=data.wp3,p=data.wp3_market_proxy,s=$("scenario").value;
 $("scenario-desc").textContent=scenarios[s];
 if(!d?.annual?.length){["price-chart","fuel-chart","demand-chart","production-chart"].forEach(id=>empty(id,"WP3 not available."));return;}
 $("long-note").textContent="Finland · "+d.paths_per_scenario.toLocaleString()+" structural paths per scenario · Weather analogues "+d.weather_years.join(", ")+" · "+d.price_basis+".";
 const r=d.annual.filter(v=>v.scenario===s).sort((a,b)=>a.year-b.year);
 draw("demand-chart",[...range(r,"year","demand_total_twh_p05","demand_total_twh_p95","P05–P95"),line(r,"demand_total_twh_p50","year","Demand P50",colors[0])],"TWh/year");
 const f=d.monthly_fuels||[];
 if($("fuel-field").value==="carbon"){
  draw("fuel-chart",[...range(f,"month_utc","carbon_eur_tco2_p05","carbon_eur_tco2_p95","P05–P95"),line(f,"carbon_eur_tco2_p50","month_utc","EU ETS carbon P50",colors[0])],"€/tCO₂");
 }else{
  const labels={gas:"Natural gas",coal:"Coal",oil:"Light fuel oil",biomass:"Biomass",nuclear_fuel:"Nuclear fuel"};
  draw("fuel-chart",Object.entries(labels).map(([k,v],i)=>line(f,k+"_eur_mwh_th_p50","month_utc",v,colors[i])),"€/MWh thermal");
 }
 if(p?.wp3_issued_at_utc===d.issued_at_utc && p.annual?.length){
  const m=p.annual.filter(v=>v.scenario===s).sort((a,b)=>a.year-b.year);
  draw("price-chart",[...range(m,"year","price_low","price_high","Five-weather-year range"),line(m,"price","year","Weather-mean price",colors[0],"dash")],"€/MWh electricity");
  const peak=m.reduce((a,b)=>a.shortage_hours_pct>b.shortage_hours_pct?a:b);
  $("scarcity").textContent="Scarcity exposure: maximum "+peak.shortage_hours_pct.toFixed(1)+"% of hours with unmet demand ("+peak.year+"), averaged over five weather years. Assumed scarcity penalty included.";
  const tech={onshore_wind:"Onshore wind",offshore_wind:"Offshore wind",solar:"Solar",hydro:"Hydropower",nuclear:"Nuclear",biomass_chp:"Biomass CHP",gas_chp:"Gas CHP",other_thermal:"Other thermal"};
  const traces=Object.entries(tech).map(([k,v],i)=>({...line(m,k,"year",v,colors[i]),stackgroup:"one",line:{width:1,color:colors[i]}}));
  draw("production-chart",traces,"TWh/year");
  const last=m[m.length-1],domestic=Object.keys(tech).reduce((a,k)=>a+last[k],0);
  $("balance").textContent=last.year+" balance: "+domestic.toFixed(1)+" TWh domestic production + "+last.imports.toFixed(1)+" TWh assumed imports + "+last.unserved_twh.toFixed(1)+" TWh unmet demand = "+last.demand_twh.toFixed(1)+" TWh demand (rounded).";
 }else{
  empty("price-chart","Matching WP3 market proxy not yet available.");empty("production-chart","Matching WP3 market proxy not yet available.");
 }
 $("limitations").replaceChildren(...[...d.limitations.filter(t=>!t.includes("belong to WP4")),...(p?.assumptions||[])].map(t=>{const el=document.createElement("li");el.textContent=t;return el;}));
 $("sources").replaceChildren(...Object.entries(d.sources).map(([id,v])=>{
  const e=document.createElement("p"),a=document.createElement("a");a.textContent=id+" · "+v.title;
  try{const u=new URL(v.url);if(["https:","http:"].includes(u.protocol))a.href=u.href;}catch{}
  a.target="_blank";a.rel="noopener noreferrer";e.append(a,document.createTextNode(" — "+v.use));return e;
 }));
}
function render(){if(active==="short")short();else long();}
async function refresh(){
 const out=await Promise.all(["wp2","wp3","wp3_market_proxy","status"].map(async k=>{
  try{const r=await fetch("data/"+k+".json?ts="+Date.now(),{cache:"no-store"});if(!r.ok)throw Error(r.status);return [k,await r.json()];}catch{return [k,null];}
 }));
 data=Object.fromEntries(out);const s=data.status;
 $("status").textContent=s?"Last update check: "+s.checked_at_utc+" · Short-term forecast: "+s.wp2:"Long-term scenarios ready · Short-term forecast awaits its first successful workflow";
 render();
}
document.querySelectorAll("nav button").forEach(b=>b.onclick=()=>{
 active=b.dataset.tab;document.querySelectorAll("nav button").forEach(x=>x.setAttribute("aria-selected",String(x===b)));
 document.querySelectorAll("main>section").forEach(x=>x.hidden=x.id!==active);render();
});
["scenario","fuel-field"].forEach(id=>$(id).onchange=render);
$("refresh").onclick=refresh;refresh();setInterval(refresh,5*60*1000);
