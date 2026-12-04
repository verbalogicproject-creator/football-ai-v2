import {useEffect, useState} from "react";
import type {Trace, Claim} from "./KnowledgeGraph";

export default function FanChat({project, inspect, explore}: {project:string; inspect:(ref:string)=>void; explore:(t:Trace)=>void}) {
  const [clubs,setClubs]=useState<{id:string;name:string}[]>([]);
  const [club,setClub]=useState("liverpool");
  const [question,setQuestion]=useState("How are we feeling about our next match?");
  const [thread,setThread]=useState("");
  const [turns,setTurns]=useState<{trace:Trace; mode:string}[]>([]);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const api="/api/projects/"+encodeURIComponent(project)+"/fans";
  useEffect(()=>{
    const abort=new AbortController();
    fetch(api,{signal:abort.signal}).then(async r=>{if(!r.ok) throw Error("Could not load clubs"); setClubs(await r.json());})
      .catch(e=>{if(!abort.signal.aborted)setError(String(e));});
    return ()=>abort.abort();
  },[api]);
  async function replay(){
    setBusy(true); setError("");
    try{
      const res=await fetch(api+"/"+encodeURIComponent(club)+"/latest-conversation");
      const data=await res.json();
      if(!res.ok) throw Error(data.detail);
      if(!data.conversation_id){setError("No saved conversation for this club yet.");return;}
      setThread(data.conversation_id);
      setTurns(data.turns.map((turn:{question:string; facts:Claim[]; mode:string})=>({
        trace:{question:turn.question,claims:turn.facts},
        mode:turn.mode==="gpt-6-luna" ? "Luna · medium" : turn.mode==="offline" ? "Offline fan" : "Saved reply"
      })));
      setQuestion("");
    }catch(e){setError(String(e));}finally{setBusy(false);}
  }
  async function ask(){
    setBusy(true); setError("");
    try{
      const res=await fetch(api+"/chat",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({club_id:club,message:question,conversation_id:thread||null})});
      const data=await res.json(); if(!res.ok) throw Error(data.detail);
      setThread(data.conversation_id);
      const mode=data.mode === "gpt-6-luna" ? "Luna · medium" : "Offline fan";
      const facts:Claim[]=data.facts;
      setTurns(current=>[...current,{trace:{question,claims:facts.length ? facts : [{text:data.response,refs:[]}]},mode}]);
      setQuestion("");
    }catch(e){setError(String(e));}finally{setBusy(false);}
  }
  return <section><h2>Talk to a fan</h2>
    <form onSubmit={e=>{e.preventDefault();void ask();}}>
      <label>Club<select disabled={busy} value={club} onChange={e=>{setClub(e.target.value);setThread("");setTurns([]);}}>
        {clubs.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
      </select></label><label>Ask the fan<input disabled={busy} value={question} required onChange={e=>setQuestion(e.target.value)}/></label>
      <button disabled={busy||!clubs.length}>Ask fan</button>
      <button type="button" disabled={busy||!clubs.length} onClick={()=>void replay()}>Replay last conversation</button>
    </form>{error&&<p role="alert">{error}</p>}
    {turns.map(({trace,mode},i)=><article key={i} aria-live="polite"><h3>{trace.question}</h3><small>{mode}</small>{trace.claims.map((c,i)=><div key={i}><p>{c.text}</p>
      {c.refs.map(r=><button key={r} onClick={()=>inspect(r)}>{r}</button>)}</div>)}
      {trace.claims.some(c=>c.refs.length>0)&&<button onClick={()=>explore(trace)}>Explore fan evidence</button>}</article>)}
  </section>;
}
