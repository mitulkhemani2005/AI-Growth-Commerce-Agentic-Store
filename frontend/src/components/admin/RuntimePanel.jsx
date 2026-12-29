import React, { useState } from 'react';
import { Cpu, RefreshCw } from 'lucide-react';
import { useAdmin } from '../../context/AdminContext';
import { useStore } from '../../context/StoreContext';
import { api } from '../../api/client';
export default function RuntimePanel() {
  const { runtime, fetchTelemetry, publicDemo } = useAdmin();
  const { showToast } = useStore();
  const [retrying, setRetrying] = useState(false);
  const gpu = runtime?.gpu;
  const ready = runtime?.ai_ready;

  async function retry() {
    setRetrying(true);
    try {
      const result = await api.retryRuntime();
      await fetchTelemetry();
      if (result.success) {
        showToast(`Model ready (${result.gpu.processor}).`, 'success');
      } else {
        showToast(result.runtime_error || 'Could not load the local model.', 'error');
      }
    } catch (error) {
      showToast(error.message, 'error');
    } finally {
      setRetrying(false);
    }
  }

  return (
    <section className="runtime-panel panel">
      <div className="panel-heading">
        <h2><Cpu size={18} aria-hidden="true" />Local intelligence</h2>
        <span role="status" className={`status-pill ${ready ? 'success' : 'neutral'}`}>
          {retrying ? 'Loading model…' : gpu?.processor ?? 'Connecting…'}
        </span>
      </div>
      <div className="runtime-model">
        <span className="model-icon" aria-hidden="true"><Cpu size={26} /></span>
        <div>
          <strong translate="no">{gpu?.model || 'Ollama model'}</strong>
          {runtime?.runtime_error && <p>{runtime.runtime_error}</p>}
          {ready && gpu.vram_bytes === 0 && <p>Responses may take longer on CPU.</p>}
        </div>
      </div>
      {ready && (
        <div className="runtime-meter" role="meter" aria-label="Model memory on GPU"
          aria-valuemin={0} aria-valuemax={100} aria-valuenow={gpu.gpu_percent}>
          <span style={{ width: `${gpu.gpu_percent}%` }} />
        </div>
      )}
      <dl>
        <div><dt>GPU model memory</dt><dd>{ready ? `${(gpu.vram_bytes / 1048576).toFixed(0)} MiB` : '—'}</dd></div>
        <div><dt>Agent fleet</dt><dd>{!runtime ? 'Connecting…' : runtime.background_agents_enabled ? 'Running' : 'Stopped'}</dd></div>
        <div><dt>Completed AI requests</dt><dd>{gpu?.inference?.completed ?? '—'}</dd></div>
        <div><dt>Inference</dt><dd>{gpu?.inference?.active ? 'Generating' : ready ? 'Ready for requests' : '—'}</dd></div>
      </dl>
      {gpu?.inference?.last_error && <p className="inline-error">{gpu.inference.last_error}</p>}
      {!publicDemo && runtime?.ai_enabled && !ready && (
        <button type="button" className="button button-dark" onClick={retry} disabled={retrying}>
          <RefreshCw size={15} aria-hidden="true" />{retrying ? 'Loading model…' : 'Retry model load'}
        </button>
      )}
    </section>
  );
}
