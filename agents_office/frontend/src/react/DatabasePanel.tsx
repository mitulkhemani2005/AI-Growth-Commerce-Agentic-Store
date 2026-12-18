import { useEffect, useRef, useState } from 'react';
import { officeFetch } from '../shared/officeApi';

type Snapshot = { engine: string; stock: Record<string, number>; products: number; holds: number };
export function DatabasePanel({onClose}: {onClose: () => void}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [data,setData] = useState<Snapshot>();
  const [failed,setFailed] = useState(false);
  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    const controller = new AbortController();
    officeFetch('/api/system/overview', {signal: controller.signal})
      .then(response => {
        if (!response.ok) throw new Error('Snapshot unavailable');
        return response.json();
      }).then(setData).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => { controller.abort(); node?.close(); };
  }, []);
  return <dialog ref={dialog} aria-label="Store database" onCancel={onClose}
    style={{background:'#171f22',color:'#edf6e6',border:'1px solid #495c4f',borderRadius:14,
      padding:24,margin:'auto',width:'min(92vw,440px)',lineHeight:1.6,pointerEvents:'auto'}}>
    <button onClick={onClose} style={{float:'right',cursor:'pointer',padding:'4px 12px'}}>Close</button>
    <h2>Store database</h2>
    {data ? <>
      <p style={{color:'#b7dba9'}}>{data.engine} · {data.products} products · {data.holds} active holds</p>
      <table style={{width:'100%',marginBlock:18,textAlign:'left'}}>
        <thead><tr><th>Category</th><th>Units</th></tr></thead>
        <tbody>{Object.entries(data.stock).map(([category,count]) =>
          <tr key={category}><td>{category}</td><td>{count.toLocaleString()}</td></tr>)}</tbody>
      </table>
      <a href="/system" style={{color:'#c6edae'}}>Explore the system and graphs ↗</a>
    </> : <p role="status">{failed ? 'Start the Nova backend to view store data.' : 'Loading inventory…'}</p>}
    <p style={{fontSize:13,opacity:.8,marginTop:18}}>Read-only snapshot. File uploads and arbitrary SQL are disabled.</p>
  </dialog>;
}
