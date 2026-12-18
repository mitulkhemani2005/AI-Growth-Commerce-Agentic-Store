import React, { useEffect, useState } from 'react';
import { ArrowLeft, ArrowRight, ArrowUpRight, Box, Check, Layers3, RefreshCw, ShieldCheck } from 'lucide-react';
import { api } from './api/client';
import SystemScene from './SystemScene';
import './system.css';

const steps = [
  ['Storefront', 'Customer experience', 'The React storefront shows live products and stock. Customers search by category or budget, manage a bag, and review their order before confirming checkout.', 'Search, add an item, or ask Copilot', 'A customer-scoped bag and a quoted total'],
  ['FastAPI', 'Request & policy checks', 'The API validates the request, identifies the customer or owner, checks permissions and routes the action to the right service. Owner tools and customer orders have separate access rules.', 'A request from the store or Operations', 'A validated query or authorized action'],
  ['Qwen 3', 'Local intelligence', 'Qwen 3 0.6B runs on Ollama. The coordinator handles catalog filters directly, validates model-selected lookups and sends payment decisions back to the customer. A bounded queue prioritizes interactive requests.', 'A filtered question and scoped context', 'A grounded lookup, answer, or confirmation'],
  ['Storage', 'Orders & inventory', 'The store records customers, inventory, checkout intents and orders in a transactional database. A checkout holds eligible stock for 15 minutes. Monetary amounts are recorded in paise.', 'A validated cart and available quantities', 'A durable quote, hold and order record'],
  ['Checkout', 'Payment verification', 'Demo checkout simulates a payment. In gateway mode, the server checks the signature, amount, currency and capture status. A verified payment updates the order, stock and treasury together.', 'A customer confirmation and payment reference', 'An order receipt and a queued event'],
  ['Agent fleet', 'Store operations', 'Seven specialists handle pricing, replenishment, order progress, dispatch, financial checks, reviews and coordination. Run or pause agents in Operations. The optional Office visualizes their activity.', 'Store events, owner actions and schedules', 'Audited decisions and updated store records'],
];
const roles = {
  dispatcher:'Coordinates dispatch and tracking.',
  price_manager:'Adjusts prices within the store’s price floor.',
  inventory_manager:'Monitors stock and requests replenishment.',
  order_manager:'Checks legal order transitions.',
  finance_manager:'Checks sales, refunds and treasury totals.',
  review_manager:'Summarizes feedback and signals quality issues.',
  ceo:'Coordinates specialist work and reports to the owner.',
  buyer_agents:'Simulates shoppers in the local demo.'
};

const flows = [
  ['Product search', [[0,'A shopper enters a category and budget.'],[1,'The API validates the prompt and resolves the customer.'],[2,'Known filters go straight to inventory. Qwen can request one approved lookup for other questions.'],[3,'The catalog supplies actual stock and prices.'],[0,'Copilot presents matching items or asks for clarification.']]],
  ['Checkout', [[0,'The customer reviews the bag, delivery address and total.'],[1,'The server signs the quote. For AP2, your browser signs separate checkout and payment approvals. The server verifies both and binds the transaction to a Razorpay order.'],[3,'The store saves the quote and holds items for up to 15 minutes.'],[4,'The customer pays in Razorpay or the demo. The server verifies the payment against the quote. A dismissed gateway window can be resumed from the bag.'],[3,'Order, stock, treasury and the payment event commit together.'],[5,'The worker routes the event to the specialists.']]],
  ['Refund', [[0,'The customer requests a refund from order history.'],[1,'The server checks ownership, dispatch status and the 24-hour window.'],[4,'A pending refund waits for confirmation. An uncertain response needs review.'],[3,'A completed refund restores inventory and updates the ledger.'],[5,'Finance checks sales and refunds against the local treasury.']]]
];

function Workflow({onSelect, holds, worker}) {
  const [flow,setFlow] = useState(1);
  const [stage,setStage] = useState(0);
  const stages = flows[flow][1];
  const [, explanation] = stages[stage];
  const go = (next, index) => {
    setFlow(next); setStage(index);
    onSelect(flows[next][1][index][0]);
  };
  return <section className="sys-flow">
    <div className="sys-heading"><div><span className="sys-kicker">GUIDED WALKTHROUGH</span>
      <h2>Follow a request</h2></div>
      <div className="sys-period">{flows.map(([name],i)=><button key={name} aria-pressed={i===flow} onClick={()=>go(i,0)}>{name}</button>)}</div>
    </div>
    <div className="flow-track">{stages.map(([id],i)=><button key={i} aria-pressed={stage===i} onClick={()=>go(flow,i)}>
      <span>{i+1}</span>{steps[id][0]}</button>)}</div>
    <div className="flow-info"><p aria-live="polite">{explanation}</p>
      <button className="button button-dark" onClick={()=>go(flow,(stage+1)%stages.length)}>{stage===stages.length-1?'Restart':'Next step'} <ArrowRight size={15}/></button></div>
    <small>Illustrated flow · {worker} worker · {holds} active stock holds</small>
  </section>;
}

function OrdersChart({rows}) {
  const [hover,setHover] = useState(null);
  const peak=Math.max(1,...rows.map(r=>r.count));
  const points=rows.map((r,i)=>[i*600/(rows.length-1),146-r.count*136/peak]);
  const line=points.map(([x,y])=>x+','+y).join(' ');
  const label=day=>new Date(day+'T00:00:00Z').toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
  const item=rows[hover];
  return <div className="sys-series">
    <div className="sys-chart-caption" aria-live="polite">{item?label(item.date)+' · '+item.count+' orders':'Peak daily volume · '+Math.max(...rows.map(r=>r.count))}</div>
    <svg viewBox="-6 0 612 156" role="img" aria-label="Daily orders by creation date">
      <defs><linearGradient id="order-fill" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#79ac64" stopOpacity=".36"/><stop offset="100%" stopColor="#79ac64" stopOpacity=".02"/></linearGradient></defs>
      {[10,44,78,112,146].map(y=><path key={y} d={'M0 '+y+'h600'} stroke="#e3ebe1" strokeDasharray="3 4"/>)}
      <polygon points={'0,146 '+line+' 600,146'} fill="url(#order-fill)"/>
      <polyline points={line} fill="none" stroke="#47783e" strokeWidth="3" strokeLinejoin="round" />
      {points.map(([x,y],i)=><g key={i} onMouseEnter={()=>setHover(i)} onMouseLeave={()=>setHover(null)} onFocus={()=>setHover(i)} onBlur={()=>setHover(null)} tabIndex="0" aria-label={label(rows[i].date)+', '+rows[i].count+' orders'}><circle cx={x} cy={y} r={i===hover?6:3.6} fill="#fff" stroke="#47783e" strokeWidth="2.5"/><rect x={x-9} width="18" height="152" fill="transparent"/></g>)}
    </svg><div className="sys-axis">{[0,Math.floor(rows.length/2),rows.length-1].map(i=><span key={i}>{label(rows[i].date)}</span>)}</div>
    <details><summary>Daily values</summary>{rows.map(r=><div className="sys-axis" key={r.date}><span>{label(r.date)}</span><span>{r.count} orders</span></div>)}</details>
  </div>;
}

export default function SystemView({navigate}) {
  const [data,setData]=useState(null), [failure,setFailure]=useState(false);
  const [days,setDays]=useState(7), [selected,setSelected]=useState(0), [reload,setReload]=useState(0);
  const [title,heading,description,input,output] = steps[selected];
  useEffect(()=>{
    let alive=true, busy=false;
    const refresh=async()=>{
      if(busy||document.hidden)return;
      busy=true;
      try {const result=await api.systemOverview(days); if(alive){setData(result);setFailure(false);}}
      catch {if(alive)setFailure(true);}
      finally {busy=false;}
    };
    refresh();
    const timer=setInterval(refresh,15000);
    document.addEventListener('visibilitychange',refresh);
    return ()=>{alive=false;clearInterval(timer);document.removeEventListener('visibilitychange',refresh);};
  },[days,reload]);
  const stock = Object.entries(data?.stock||{}).sort((a,b)=>b[1]-a[1]);
  const agents=(data?.agents||[]).filter(a=>a.id!=='buyer_agents');
  const qty=stock.reduce((n,[,value])=>n+value,0);
  return <main className="sys-page">
    <div className="sys-title"><div><span className="sys-kicker"><Layers3 size={15}/> PROJECT EXPLORER</span><h1>How Nova works<span>.</span></h1><p>Follow a request from the storefront to the agents that run the store.</p></div>
      <button className="sys-sync" onClick={()=>setReload(x=>x+1)}><RefreshCw size={14}/>{failure?'Retry sync':data?'Updated '+new Date(data.timestamp).toLocaleTimeString():'Connecting…'}</button>
    </div>
    {failure&&<div role="alert" className="sys-warning">{data?'Showing the last successful snapshot.':'Live metrics unavailable. You can still explore the architecture.'}</div>}
    <section className="sys-explorer">
      <SystemScene steps={steps} selected={selected} onSelect={setSelected}/>
      <article className="sys-detail" aria-live="polite">
        <div className="sys-step"><Box size={18}/> COMPONENT 0{selected+1} / 06</div>
        <h2>{title}</h2><h3>{heading}</h3><p>{description}</p>
        <dl><dt>Input</dt><dd>{input}</dd><dt>Output</dt><dd>{output}</dd></dl>
        <div className="sys-switch"><button aria-label="Previous component" onClick={()=>setSelected((selected+5)%6)}><ArrowLeft size={16}/></button>
          <div>{steps.map(([name],i)=><button aria-label={'Inspect '+name} key={name} aria-pressed={selected===i} onClick={()=>setSelected(i)}/>)}</div>
          <button onClick={()=>setSelected((selected+1)%6)}>Next <ArrowRight size={16}/></button></div>
      </article>
    </section>
    <section className="sys-facts" aria-label="Runtime summary">
      {[['Language model',data?.model],['Model placement',data?data.gpu?data.gpu_percent+'% GPU':data.ai_enabled?'Awaiting GPU':'AI disabled':null],['Storage',data?.engine],['Checkout',data?data.payment_mode==='demo'?'Demo · no charge':'Razorpay':null],['Specialists',data?agents.length+' · '+(data.running?'Running':'Manual'):null]].map(([k,v])=><div key={k}><small>{k}</small><strong>{v||'—'}</strong></div>)}
    </section>
    {data && <Workflow onSelect={setSelected} holds={data.holds} worker={data.worker}/>}
    <div className="sys-heading"><div><span className="sys-kicker">STORE DATA</span><h2>Commerce activity</h2></div><div className="sys-period">{[7,30].map(n=><button key={n} aria-pressed={days===n} onClick={()=>setDays(n)}>{n} days</button>)}</div></div>
    {data?<><div className="sys-charts">
      <article><h3>Orders placed</h3><strong>{data.orders.reduce((n,r)=>n+r.count,0).toLocaleString('en-IN')}</strong><small> in {data.orders.length} days · UTC{data.payment_mode==='demo'?' · Includes demo shoppers':''}</small><OrdersChart rows={data.orders}/></article>
      <article><h3>Inventory by category</h3><strong>{qty.toLocaleString('en-IN')}</strong><small> units across {data.products} products · Current stock</small>
        <div className="sys-bars">{stock.map(([category,n])=><div key={category}><span>{category}</span><div><i style={{width:(n/Math.max(1,stock[0][1]))*100+'%'}}/></div><b>{n.toLocaleString('en-IN')}</b></div>)}</div>
      </article>
    </div>
    <section className="sys-states"><h3>Order status <small>All recorded orders</small></h3>
      {Object.keys(data.statuses).length ? <>
        <div className="state-bar" aria-hidden="true">{Object.entries(data.statuses).map(([label,n],i)=><span key={label} style={{flex:n,background:'var(--segment-'+i%7+')'}} />)}</div>
        <div className="state-key">{Object.entries(data.statuses).map(([label,n],i)=><span key={label}><i style={{background:'var(--segment-'+i%7+')'}}/>{label} <b>{n.toLocaleString('en-IN')}</b></span>)}</div>
      </>:<p>No recorded orders yet.</p>}
    </section>
    <section className="sys-policy"><div><span className="sys-kicker"><ShieldCheck size={16}/> MODEL CONTROLS</span><h2>Guardrails & orchestration</h2><p>Nova remembers the ordered results of a search and checks live inventory for follow-ups. CEO reports use a separate history. Qwen can request a scoped read. The server checks its arguments and the customer confirms purchases in the bag.</p></div>
      <div>{[['Completed model calls',data.inference.completed],['Failed model calls',data.inference.failed],['Last queue wait',data.inference.last_queue_ms+' ms'],['Waiting for the GPU',data.inference.waiting],['Blocked requests and tools',(data.guardrails.blocked||0)+(data.guardrails.rejected_tools||0)],['Confirmation prompts',data.guardrails.confirmations||0],['Verified tool requests',data.guardrails.allowed_tools||0],['Model fallbacks',data.guardrails.fallbacks||0]].map(([k,v])=><div key={k}><span><Check size={14}/>{k}</span><b>{v}</b></div>)}<small>API process counters since startup</small></div>
    </section>
    <div className="sys-heading"><div><span className="sys-kicker">AGENT ORCHESTRATION</span><h2>Meet the specialists</h2></div><button className="button button-dark" onClick={()=>navigate('admin')}>Operations <ArrowUpRight size={15}/></button></div>
    <div className="sys-roster">{agents.map(a=><article key={a.id}><div><h3>{a.name}</h3><span>{!a.enabled?'Paused':data.running?a.status==='EXECUTING'?'Working':a.status==='ERROR'?'Error':'Scheduled':'Manual'}</span></div><p>{roles[a.id]||'Coordinates store activity.'}</p><small>{a.cycles} cycles · Every {a.interval}s</small></article>)}</div></>:<p className="sys-warning">{failure?'Connect the backend to load charts.':'Loading store activity…'}</p>}
  </main>;
}
