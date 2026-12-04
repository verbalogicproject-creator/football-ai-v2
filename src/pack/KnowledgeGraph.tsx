import { useState } from "react";
import { ReactFlow, Background, Controls, MarkerType, Position } from "@xyflow/react";

export interface Relationship {
  source: string;
  target: string;
  relation: string;
  ref: string;
  field: string;
}
export interface Knowledge {
  nodes: Record<string, string>;
  edges: Relationship[];
}
export interface Claim {text: string; refs: string[]}
export interface Trace {question: string; claims: Claim[]}

function traceGraph(trace: Trace): Knowledge {
  const graph: Knowledge = {nodes: {answer: trace.question}, edges: []};
  trace.claims.forEach((claim, index) => {
    if (!claim.refs.length) return;
    const id = "claim:" + index;
    graph.nodes[id] = claim.text;
    graph.edges.push({source: "answer", target: id, relation: "claim", ref: claim.refs[0], field: ""});
    for (const ref of claim.refs) {
      graph.nodes[ref] = ref;
      graph.edges.push({source: id, target: ref, relation: "supported by", ref, field: ""});
    }
  });
  return graph;
}

export default function KnowledgeGraph({knowledge, trace, inspect}: {
  knowledge: Knowledge; trace?: Trace; inspect: (ref: string, field: string) => void;
}) {
  const [showTrace, setShowTrace] = useState(!!trace);
  const graph = showTrace && trace ? traceGraph(trace) : knowledge;
  const [focus, setFocus] = useState(trace ? "answer" : "club:Arsenal");
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(0);
  const selected = focus in graph.nodes ? focus : Object.keys(graph.nodes)[0];
  const all = graph.edges.filter(e => e.source === selected);
  const filtered = all.filter(e => !filter || filter === e.relation);
  const start = Math.min(page, Math.max(0, Math.ceil(filtered.length / 5) - 1)) * 5;
  const edges = filtered.slice(start, start + 5);
  const targets = [...new Set(edges.map(e => e.target))];
  const move = (id: string) => {setFocus(id); setFilter(""); setPage(0);};
  return <section>
    <h2>Explore relationships</h2>
    {trace && <div>
      <button aria-pressed={!showTrace} onClick={() => {setShowTrace(false); move("club:Arsenal");}}>Club graph</button>
      <button aria-pressed={showTrace} onClick={() => {setShowTrace(true); move("answer");}}>Answer evidence</button>
    </div>}
    <label>Start from
      <select value={selected} onChange={e => move(e.target.value)}>
        {Object.entries(graph.nodes).map(([k,v]) => <option key={k} value={k}>{v}</option>)}
      </select>
    </label>
    {all.length > 1 && <label>Relationship
      <select value={filter} onChange={e => {setFilter(e.target.value); setPage(0);}}>
        <option value="">All relationships</option>
        {[...new Set(all.map(e => e.relation))].map(r => <option key={r}>{r}</option>)}
      </select>
    </label>}
    <div className="graph">
      <ReactFlow key={[selected,filter,start].join("/")} fitView fitViewOptions={{padding:0.08}}
        nodesDraggable={false} nodesConnectable={false}
        nodes={[selected,...targets].map((id,i) => ({id, position:{x:i?365:0,y:i?(i-1)*87:(targets.length-1)*43},
          sourcePosition:Position.Right, targetPosition:Position.Left, className:i ? "kg-neighbour" : "kg-focus", data:{label:graph.nodes[id]}}))}
        edges={edges.map((e,i) => ({...e,id:String(i),label:e.relation,markerEnd:{type:MarkerType.ArrowClosed}}))}
        onNodeClick={(_,n) => {const edge=edges.find(e=>e.target===n.id); if(edge && !graph.edges.some(e=>e.source===n.id)) inspect(edge.ref,edge.field); else move(n.id);}}
        onEdgeClick={(_,edge)=>{const e=edges[Number(edge.id)]; inspect(e.ref,e.field);}}>
        <Background/><Controls/>
      </ReactFlow>
    </div>
    {edges.map((e,i)=><div className="kg-link" key={i}>
      <button onClick={()=>inspect(e.ref,e.field)}>{e.relation} · {graph.nodes[e.target]}</button>
      {graph.edges.some(link=>link.source===e.target) && <button aria-label={"Follow "+graph.nodes[e.target]} onClick={()=>move(e.target)}>Follow</button>}
    </div>)}
    {filtered.length>5 && <div><button disabled={!start} onClick={()=>setPage(start/5-1)}>Previous</button>
      <span>{start+1}–{Math.min(start+5,filtered.length)} of {filtered.length}</span>
      <button disabled={start+5>=filtered.length} onClick={()=>setPage(start/5+1)}>Next</button></div>}
  </section>;
}
