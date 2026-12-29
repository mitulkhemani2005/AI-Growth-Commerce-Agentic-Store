import React from 'react';
import { Users, Check } from 'lucide-react';
import { useStore } from '../../context/StoreContext';
import Modal from '../shared/Modal';

export default function UserSwitchModal() {
  const { currentUser, profiles, switchUser, isUserModalOpen, setIsUserModalOpen } = useStore();

  return (
    <Modal
      isOpen={isUserModalOpen}
      onClose={() => setIsUserModalOpen(false)}
      title="Switch Active Customer Profile"
      icon={Users}
      maxWidth="440px"
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
        {profiles.map((user) => {
          const isActive = user.id === currentUser.id;
          return (
            <button
              type="button"
              aria-pressed={isActive}
              key={user.id}
              onClick={() => switchUser(user)}
              style={{
                display: 'flex',
                textAlign: 'left',
                width: '100%',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '0.85rem 1rem',
                borderRadius: '10px',
                background: isActive ? 'rgba(6, 182, 212, 0.15)' : 'rgba(255, 255, 255, 0.04)',
                border: `1px solid ${isActive ? 'var(--cyan-400)' : 'rgba(255, 255, 255, 0.08)'}`,
                cursor: 'pointer',
                transition: 'all 0.2s ease'
              }}
            >
              <span style={{ display: 'flex', alignItems: 'center', gap: '0.85rem' }}>
                <span style={{
                  width: '36px',
                  height: '36px',
                  borderRadius: '50%',
                  background: isActive ? 'linear-gradient(135deg, #06b6d4, #3b82f6)' : 'rgba(255, 255, 255, 0.1)',
                  color: 'var(--text-primary)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontWeight: 700,
                  fontSize: '0.85rem'
                }}>
                  {user.initials}
                </span>
                <span>
                  <span style={{ display: 'block', color: 'var(--text-primary)', fontSize: '0.9rem', fontWeight: 700 }}>
                    {user.name} {isActive && <span style={{ color: '#06b6d4', fontSize: '0.75rem' }}>(Active)</span>}
                  </span>
                  {user.email && <span style={{ fontSize: '0.75rem', color: '#94a3b8' }}>{user.email}</span>}
                </span>
              </span>

              {isActive && <Check size={18} style={{ color: '#06b6d4' }} />}
            </button>
          );
        })}
      </div>
    </Modal>
  );
}
