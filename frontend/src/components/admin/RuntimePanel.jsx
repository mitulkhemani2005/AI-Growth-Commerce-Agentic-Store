import React, { useState } from 'react';
import { Cpu, RefreshCw, CheckCircle2, AlertCircle } from 'lucide-react';
import { useAdmin } from '../../context/AdminContext';
import { useStore } from '../../context/StoreContext';
import { api } from '../../api/client';
export default function RuntimePanel() {
  const { runtime, fetchTelemetry } = useAdmin();
  const { showToast } = useStore();
  const [retrying, setRetrying] = useState(false);
  const gpu = runtime?.gpu;
  const ready = runtime?.ai_ready ?? gpu?.gpu_resident;
  const device = gpu?.device === 'cpu' ? 'CPU' : 'GPU';
  const memory = device === 'CPU' ? gpu?.model_bytes : gpu?.vram_bytes;
  async function retry() {
    setRetrying(true);
    try { const result = await api.retryRuntime(); await fetchTelemetry(); showToast(result.success ? `Model verified on ${device}.` : result.runtime_error, result.success ? 'success' : 'error'); }
    catch (error) { showToast(error.message, 'error'); }
    finally { setRetrying(false); }
  }
  return (
    <section className="runtime-panel panel">
      <div className="panel-heading">
        <h2><Cpu size={18} />Local intelligence</h2>
        <span className={`status-pill ${ready ? 'success' : 'warning'}`}>{ready ? gpu.processor : 'Check runtime'}</span>
      </div>
      <div className="runtime-model">
        <span className="model-icon"><Cpu size={26} /></span>
        <div><strong>{gpu?.model || 'Connecting to Ollama…'}</strong><p>{runtime?.runtime_error}</p></div>
      </div>
      {device === 'GPU' && <div className="runtime-meter"><span style={{width:`${gpu?.gpu_percent || 0}%`}} /></div>}
      <dl>
        <div><dt>{device} model memory</dt><dd>{memory ? `${(memory / 1048576).toFixed(0)} MiB` : '—'}</dd></div>
        <div><dt>Agent fleet</dt><dd>{!runtime ? 'Connecting…' : runtime.background_agents_enabled ? 'Running' : 'Stopped'}</dd></div>
        <div><dt>Completed AI requests</dt><dd>{gpu?.inference?.completed ?? '—'}</dd></div>
        <div><dt>Inference</dt><dd>{gpu?.inference?.active ? 'Generating' : ready ? 'Ready for requests' : 'Unavailable'}</dd></div>
      </dl>
      {gpu?.inference?.last_error && <p className="inline-error">{gpu.inference.last_error}</p>}
      {runtime?.ai_enabled && !ready && (
        <button className="button button-dark" onClick={retry} disabled={retrying}>
          <RefreshCw size={15} />{retrying ? `Loading on ${device}…` : `Load model on ${device}`}
        </button>
      )}
      <p className="runtime-footnote">{ready ? <CheckCircle2 size={13} /> : <AlertCircle size={13} />}{device}-only inference</p>
    </section>
  );
}
