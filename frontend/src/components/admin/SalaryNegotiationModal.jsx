import React, { useCallback, useState } from 'react';
import { Briefcase, Send, Check } from 'lucide-react';
import { useAdmin } from '../../context/AdminContext';
import { useStore } from '../../context/StoreContext';
import { api } from '../../api/client';
import Modal from '../shared/Modal';

export default function SalaryNegotiationModal() {
  const { isNegotiateModalOpen, setIsNegotiateModalOpen, negotiatingAgent, salaries, loadAllAdminData } = useAdmin();
  const close = useCallback(() => setIsNegotiateModalOpen(false), [setIsNegotiateModalOpen]);
  if (!isNegotiateModalOpen || !negotiatingAgent) return null;

  return <SalaryForm key={negotiatingAgent.name} agent={negotiatingAgent}
    minimum={salaries.minimum_salary ?? 50} close={close} reload={loadAllAdminData} />;
}

function SalaryForm({ agent, minimum, close, reload }) {
  const { showToast } = useStore();
  const isCEO = agent.agent_key === 'ceo' || agent.name === 'CEO';
  const history = agent.negotiation_history ?? [];
  const [rate, setRate] = useState(agent.current_salary ?? minimum);
  const [rationale, setRationale] = useState('');
  const [offer, setOffer] = useState(() => history[0]?.awaiting_owner ? history[0] : null);
  const [busy, setBusy] = useState(false);

  const save = async (amount, offerId) => {
    setBusy(true);
    try {
      const result = await api.updateAgentSalary(agent.name, amount, offerId);
      showToast(`Saved ₹${result.new_salary.toFixed(2)} per 100 cycles for ${agent.name}.`, 'success');
      await reload();
      close();
    } catch (error) {
      showToast(error.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  const submit = async event => {
    event.preventDefault();
    if (busy) return;
    if (isCEO) {
      await save(Number(rate));
      return;
    }
    setBusy(true);
    try {
      const result = await api.negotiateAgentSalary(agent.name, Number(rate), rationale.trim());
      setOffer({ ...result, proposal: result.proposed_salary, agent_reply: result.agent_response, rationale });
      await reload();
    } catch (error) {
      showToast(error.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal isOpen onClose={close} title={isCEO ? 'Set CEO Salary' : `Negotiate Salary · ${agent.name}`}
      icon={Briefcase} maxWidth="680px">
      <form onSubmit={submit} style={{display: 'grid', gap: '1rem'}}>
        <div>
          <strong>{agent.role_title}</strong>
          <p>Current rate ₹{Number(agent.current_salary).toFixed(2)} per 100 cycles</p>
        </div>

        {!isCEO && offer && <div role="status" className="glass-panel" style={{padding: '1rem'}}>
          <p>Store Owner proposed ₹{Number(offer.proposal).toFixed(2)} per 100 cycles.</p>
          <p><strong>{agent.name}</strong> {offer.agent_reply}</p>
          <button type="button" className="action-btn primary" disabled={busy}
            onClick={() => save(offer.final_salary, offer.offer_id)}>
            <Check size={15} /> {offer.agreed ? 'Confirm agreed rate' : 'Accept counteroffer'} ₹{Number(offer.final_salary).toFixed(2)}
          </button>
        </div>}

        <label>
          {isCEO ? 'CEO rate (₹ per 100 cycles)' : 'Proposed rate (₹ per 100 cycles)'}
          <input className="form-input" type="number" min={minimum} step="0.01" required disabled={busy}
            value={rate} onChange={event => setRate(event.target.value)} />
        </label>
        {!isCEO && <label>
          Rationale (optional)
          <input className="form-input" type="text" maxLength={500} disabled={busy}
            value={rationale} onChange={event => setRationale(event.target.value)} />
        </label>}
        <button className="action-btn" disabled={busy}>
          {isCEO ? <Check size={15} /> : <Send size={15} />}
          {isCEO ? 'Save CEO salary' : 'Send salary proposal'}
        </button>

        {isCEO && history[0]?.message && <p>{history[0].message}</p>}
        {!isCEO && history.slice(0, 5).filter(entry => !offer || entry.offer_id !== offer.offer_id).map((entry, index) => (
          <p key={entry.offer_id ?? index}>
            <strong>{entry.agent_reply ? agent.name : entry.speaker}</strong> {entry.agent_reply || entry.message}
          </p>
        ))}
      </form>
    </Modal>
  );
}
