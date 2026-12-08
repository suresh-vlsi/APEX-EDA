import { useEffect, useState } from "react";
const API = import.meta.env.VITE_APEX_API ?? "http://127.0.0.1:8766";
type Stage={id:string;label:string;status:string};
type Status={run:{id:number;status:string;duration:number};status:string;current_stage:string;stages:Stage[];metrics:Record<string,unknown>;artifacts:string[];log:string};
type Props={projectId:number|null;top:string;rtlSources:string[];busy:boolean;onStarted:(id:number)=>void};
async function call<T>(url:string,options?:RequestInit):Promise<T>{const r=await fetch(`${API}${url}`,{...options,headers:{"Content-Type":"application/json",...(options?.headers||{})}});if(!r.ok){const b=await r.json().catch(()=>({}));throw new Error(b.detail||r.statusText)}return r.json() as Promise<T>}
const stages=["Synthesis","Floorplan","Placement","Clock-tree synthesis","Global / detailed routing","Fill / finish","GDSII merge"];
export default function PhysicalDesign({projectId,top,rtlSources,busy,onStarted}:Props){
 const [sdc,setSdc]=useState("constraints/counter.sdc");const [runId,setRunId]=useState<number|null>(null);const [data,setData]=useState<Status|null>(null);const [error,setError]=useState("");const [launching,setLaunching]=useState(false);const [terminalRefreshed,setTerminalRefreshed]=useState(false);
 const start=async()=>{if(!projectId)return;setLaunching(true);setError("");try{const r=await call<{id:number}>(`/projects/${projectId}/physical-design`,{method:"POST",body:JSON.stringify({top,rtl_sources:rtlSources,sdc,image:"openroad/orfs:latest"})});setRunId(r.id);setData(null);setTerminalRefreshed(false);onStarted(r.id)}catch(e){setError(e instanceof Error?e.message:String(e))}finally{setLaunching(false)}};
 useEffect(()=>{if(!runId)return;let live=true;const poll=async()=>{try{const d=await call<Status>(`/runs/${runId}/physical-status`);if(live)setData(d)}catch(e){if(live)setError(e instanceof Error?e.message:String(e))}};void poll();const timer=window.setInterval(()=>void poll(),1500);return()=>{live=false;window.clearInterval(timer)}},[runId]);
 const terminal=data?.status==="success"||data?.status==="failed"||data?.status==="timeout";
 useEffect(()=>{if(runId&&terminal&&!terminalRefreshed){setTerminalRefreshed(true);onStarted(runId)}},[runId,terminal,terminalRefreshed,onStarted]);
 return <section className="physical-panel">
  <div className="physical-head"><div><small>PHYSICAL IMPLEMENTATION · SKY130HD</small><h2>OpenROAD Physical Design</h2><p>Docker-backed OpenROAD-flow-scripts · openroad/orfs:latest</p></div><span className={`pd-status ${data?.status||"idle"}`}>{data?.status?.toUpperCase()||"READY"}</span></div>
  <div className="pd-launch"><label>Design top<input value={top} readOnly /></label><label>SDC file<input value={sdc} onChange={e=>setSdc(e.target.value)} /></label><button className="primary" disabled={!projectId||launching||busy||(!terminal&&!!runId)} onClick={()=>void start()}>{launching?"Launching…":data&&!terminal?"OpenROAD running":"▶ Run OpenROAD"}</button></div>
  {error&&<div className="pd-error">{error}</div>}
  {data&&<>
   <div className="pd-progress"><div className="pd-progress-head"><b>Run #{runId} · {data.current_stage||"starting"}</b><span>{data.status}</span></div><div className="pd-stage-grid">{data.stages.map((s,i)=><div className={`pd-stage ${s.status}`} key={s.id}><i>{s.status==="completed"?"✓":s.status==="running"?"●":i+1}</i><span>{s.label}</span><small>{s.status}</small></div>)}</div></div>
   <div className="pd-metrics">{([
    ["Worst slack", data.metrics.worst_slack_ns, "ns"],
    ["Minimum period", data.metrics.min_period_ns, "ns"],
    ["Cell area", data.metrics.area_um2, "µm²"],
    ["Estimated power", data.metrics.estimated_power_w, "W"],
   ] as Array<[string, unknown, string]>).map(([label,value,unit])=><article key={label}><small>{label}</small><b>{value===null||value===undefined?"—":typeof value==="number"?value.toFixed(4):String(value)} <em>{unit}</em></b></article>)}</div>
   <div className="pd-artifacts"><b>Physical artifacts & reports</b>{["6_final.gds","6_final.def","6_final.odb","6_finish.rpt","5_route_drc.rpt","5_global_route.rpt","4_cts_final.rpt","synth_stat.txt","config.mk"].map(name=><div key={name}><span>{name}</span>{data.artifacts.includes(name)?<a href={`${API}/runs/${runId}/artifacts/${encodeURIComponent(name)}`} download>Download</a>:<small>Not generated</small>}</div>)}</div>
   {data.metrics.route_drc_report_empty===true&&<div className="pd-note pd-warning">The detailed-route DRC report is empty. This is not independent foundry-rule DRC signoff; run a separate signoff deck before claiming DRC clean.</div>}
   <div className="pd-log-head"><b>Live OpenROAD log</b><small>Refreshes every 1.5 seconds</small></div><pre className="pd-log">{data.log||"Waiting for OpenROAD output…"}</pre>
  </>}
  <div className="pd-note">The router's zero-violation report is not equivalent to independent foundry signoff DRC/LVS. Those checks remain separate verification steps.</div>
 </section>
}
