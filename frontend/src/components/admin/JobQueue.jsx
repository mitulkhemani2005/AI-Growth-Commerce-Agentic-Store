import React, { useState, useEffect } from 'react';
import { api } from '../../api/client';
import { useStore } from '../../context/StoreContext';

export default function JobQueue() {
  const [jobs,setJobs] = useState([]);
  const [offline,setOffline] = useState(false);
  const [busy,setBusy] = useState(null);
  const {showToast} = useStore();
  useEffect(() => {
    let active = true, timer;
    async function read() {
      try {
        if (!document.hidden) {
          const response = await api.getJobs();
          if (active) { setJobs(response.jobs); setOffline(false); }
        }
      } catch { if(active) setOffline(true); }
      finally { if(active) timer = setTimeout(read, 5000); }
    }
    read();
    return () => { active = false; clearTimeout(timer); };
  }, []);
  async function retry(job) {
    if (!window.confirm('Retry this ' + job.kind + ' job? Check its previous effects first.')) return;
    setBusy(job.id);
    try {
      await api.retryJob(job.id);
      setJobs(rows => rows.filter(row => row.id !== job.id));
      showToast('Job queued for another attempt.');
    } catch (error) { showToast(error.message, 'error'); }
    finally { setBusy(null); }
  }
  const failed = jobs.filter(job => job.state === 'dead');
  return <section className="panel queue-panel">
    <h2>Delivery queue</h2>
    <p role="status">{offline ? 'Queue unavailable. Showing the last snapshot.' :
      (jobs.length === 100 ? 'First 100 jobs · ' : '') + (jobs.length-failed.length) + ' queued or running · ' + failed.length + ' need review'}</p>
    {failed.map(job => <div key={job.id}>
      <span>{job.kind} · {job.attempts} attempts<br/><code>{job.id}</code></span>
      <button className="button button-quiet" disabled={!!busy} onClick={() => retry(job)}>Retry</button>
    </div>)}
  </section>;
}
