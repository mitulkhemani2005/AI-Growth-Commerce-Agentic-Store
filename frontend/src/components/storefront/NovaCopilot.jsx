import React, { useCallback, useState, useRef, useEffect } from 'react';
import { Send, X, Zap, RotateCcw } from 'lucide-react';

import { api, novaChatSessionKey } from '../../api/client';
import MessageText from '../shared/MessageText';
import { useStore } from '../../context/StoreContext';

const QUICK_CHIPS = [
  { label: 'Review checkout', prompt: 'Review my checkout' },
  { label: 'Find accessories', prompt: 'Recommend accessories that go with my cart' },
  { label: 'Lowest price', prompt: 'Which product is cheapest?' },
  { label: 'Find laptops', prompt: 'Show me laptops' },
  { label: 'Track my orders', prompt: 'What is the real-time shipping status of my orders?' }
];

export default function NovaCopilot({ isOpen, setIsOpen }) {
  const { currentUser, refreshCart, refreshOrders, setIsCartOpen, showToast } = useStore();
  const [welcome] = useState({
      role: 'assistant',
      content: `Hey **${currentUser.name.split(' ')[0]}**! I’m **Nova**, your shopping assistant.\n\nTry “show laptops”, “compare the first two”, then “add the second one to my bag”. You confirm purchases in your bag.`
    });
  const [messages, setMessages] = useState([welcome]);
  const [inputVal, setInputVal] = useState('');
  const [isTyping, setIsTyping] = useState(false);
  const scrollRef = useRef(null);
  const [loading, setLoading] = useState(false);
  const sessionId = useRef(null);
  const sessionKey = novaChatSessionKey(currentUser.id);
  const getSession = useCallback(() => {
    if (!sessionId.current) {
      sessionId.current = sessionStorage.getItem(sessionKey) || crypto.randomUUID();
      sessionStorage.setItem(sessionKey, sessionId.current);
    }
    return sessionId.current;
  }, [sessionKey]);
  useEffect(() => {
    if (!isOpen || currentUser.id === 'guest') return;
    let active = true;
    const id = getSession();
    setLoading(true);
    api.chatHistory(currentUser.id, false, id).then(({messages: saved}) => {
      if (active && sessionId.current === id) setMessages([welcome, ...saved]);
    }).catch(() => {
      if (active && sessionId.current === id) showToast('Could not load previous messages.', 'error');
    }).finally(() => {
      if (active && sessionId.current === id) setLoading(false);
    });
    return () => { active = false; };
  }, [currentUser.id, getSession, isOpen, showToast, welcome]);
  const reset = useCallback(() => {
    const id = sessionId.current;
    sessionId.current = null;
    if (sessionStorage.getItem(sessionKey) === id) sessionStorage.removeItem(sessionKey);
    setMessages([welcome]);
    setInputVal('');
    setLoading(false);
    setIsTyping(false);
    if (id) void api.chatHistory(currentUser.id, true, id).catch(() => {});
  }, [currentUser.id, sessionKey, welcome]);
  const close = useCallback(() => {
    reset();
    setIsOpen(false);
  }, [reset, setIsOpen]);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => {
    const escape = event => { if (event.key === 'Escape') close(); };
    if (isOpen) window.addEventListener('keydown', escape);
    return () => window.removeEventListener('keydown', escape);
  }, [isOpen, close]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, isTyping]);

  const handleSend = async (promptToSend = inputVal) => {
    const prompt = promptToSend.trim();
    if (!prompt || isTyping || loading) return;
    if (currentUser.id === 'guest') { showToast('Sign in to chat with Nova.', 'error'); return; }
    const id = getSession();
    const isCurrent = () => alive.current && sessionId.current === id;

    setInputVal('');
    const newMessages = [...messages, { role: 'user', content: prompt }];
    setMessages(newMessages);
    setIsTyping(true);

    try {
      const res = await api.chatWithNova(prompt, currentUser.id, id);

      if (isCurrent()) setMessages(prev => [
        ...prev,
        {
          role: 'assistant',
          content: res.response || res.message || 'I have processed your request.',
          toolCalls: res.tool_calls || []
        }
      ]);

      if (res.tool_calls?.some(tool => ['add_to_cart','remove_from_cart','apply_coupon','view_cart'].includes(tool.name))) {
        await refreshCart();
      }
      if (res.tool_calls?.some(tool => ['track_order','view_order_history'].includes(tool.name))) await refreshOrders();
      if (!isCurrent()) return;
      if (res.checkout_payload?.needs_razorpay_checkout) {
        if (res.checkout_payload.ap2) sessionStorage.setItem('novaAP2:' + currentUser.id,'1');
        setIsOpen(false);
        setIsCartOpen(true);
      }

    } catch (err) {
      if (isCurrent()) setMessages(prev => [
        ...prev,
        { role: 'assistant', content: `⚠️ **Error:** ${err.message}` }
      ]);
    } finally {
      if (isCurrent()) setIsTyping(false);
    }
  };

  return (
    <>
      {/* Floating Athletic Capsule Button */}
      {!isOpen && (
        <button
          className="floating-nova-capsule"
          onClick={() => setIsOpen(true)}
          title="Open Nova AI Copilot"
        >
          <Zap size={16} style={{ color: '#d4ff00' }} />
          <span style={{ fontWeight: 800, fontSize: '0.86rem', letterSpacing: '0.02em' }}>Ask Nova AI</span>
        </button>
      )}

      {/* Slide-Up Flyout Window */}
      {isOpen && (
        <div className="nova-flyout-window">
          {/* Header */}
          <div className="nova-window-header">
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Zap size={16} style={{ color: '#d4ff00' }} />
              <h4>Nova AI Copilot</h4>
            </div>
            <button aria-label="Clear Nova conversation" title="Clear conversation" onClick={reset} disabled={isTyping || loading}
              style={{marginLeft:'auto',marginRight:12,background:'transparent',border:0,color:'inherit',cursor:'pointer'}}>
              <RotateCcw size={16} />
            </button>
            <button aria-label="Close Nova"
              onClick={close}
              style={{ background: 'transparent', border: 'none', color: 'var(--text-primary)', cursor: 'pointer' }}
            >
              <X size={18} />
            </button>
          </div>

          {/* Chat Messages */}
          <div style={{ flex: 1, overflowY: 'auto', padding: '1.25rem', display: 'flex', flexDirection: 'column', gap: '0.85rem', background: 'var(--bg-surface)' }} ref={scrollRef}>
            {messages.map((msg, idx) => {
              const isAssistant = msg.role === 'assistant';
              return (
                <div
                  key={idx}
                  style={{
                    alignSelf: isAssistant ? 'flex-start' : 'flex-end',
                    maxWidth: '85%',
                    background: isAssistant ? 'var(--bg-glass-subtle)' : 'var(--bg-glass-subtle)',
                    color: isAssistant ? 'var(--text-primary)' : '#050811',
                    padding: '0.85rem 1.1rem',
                    borderRadius: isAssistant ? '14px 14px 14px 3px' : '14px 14px 3px 14px',
                    border: isAssistant ? '1px solid var(--border-glass)' : 'none',
                    fontSize: '0.84rem',
                    lineHeight: 1.55,
                    boxShadow: isAssistant ? 'none' : 'none'
                  }}
                >
                  <div><MessageText text={msg.content} /></div>

                  {msg.toolCalls && msg.toolCalls.length > 0 && (
                    <div style={{ marginTop: '0.6rem', display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                      {msg.toolCalls.map((t, tIdx) => (
                        <span
                          key={tIdx}
                          style={{
                            fontSize: '0.72rem',
                            background: 'rgba(16, 185, 129, 0.15)',
                            border: '1px solid rgba(16, 185, 129, 0.35)',
                            color: 'var(--neon-emerald)',
                            padding: '0.2rem 0.5rem',
                            borderRadius: '4px',
                            fontWeight: 700,
                            fontFamily: 'var(--font-mono)'
                          }}
                        >
                          ✓ {String(t.name || t.function_name || 'Updated').replaceAll('_', ' ')}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}

            {isTyping && (
              <div style={{
                alignSelf: 'flex-start',
                background: 'var(--bg-glass-subtle)',
                border: '1px solid var(--border-glass)',
                padding: '0.65rem 1rem',
                borderRadius: '14px 14px 14px 3px',
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
                fontSize: '0.78rem',
                color: 'var(--cyber-cyan)'
              }}>
                <span className="pulse-dot"></span>
                <span>Nova is checking your store…</span>
              </div>
            )}
          </div>

          {/* Quick Chip Suggestions */}
          <div style={{
            padding: '0.65rem 1rem',
            background: 'var(--bg-surface)',
            borderTop: '1px solid var(--border-subtle)',
            display: 'flex',
            gap: '0.4rem',
            overflowX: 'auto',
            scrollbarWidth: 'none'
          }}>
            {QUICK_CHIPS.map((chip, idx) => (
              <button
                key={idx}
                onClick={() => handleSend(chip.prompt)}
                disabled={isTyping || loading}
                style={{
                  whiteSpace: 'nowrap',
                  fontSize: '0.74rem',
                  padding: '0.35rem 0.85rem',
                  background: 'rgba(255, 255, 255, 0.05)',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: '9999px',
                  color: 'var(--text-secondary)',
                  fontWeight: 600,
                  cursor: 'pointer',
                  transition: 'all 0.18s ease'
                }}
              >
                {chip.label}
              </button>
            ))}
          </div>

          {/* Input Form */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSend();
            }}
            style={{ padding: '0.85rem 1rem', background: 'var(--bg-surface)', borderTop: '1px solid var(--border-subtle)', display: 'flex', gap: '0.6rem' }}
          >
            <input
              type="text"
              aria-label="Message Nova" disabled={loading || isTyping} placeholder="Ask about a product or your order…"
              value={inputVal}
              onChange={(e) => setInputVal(e.target.value)}
              style={{
                flex: 1,
                background: 'rgba(255, 255, 255, 0.06)',
                border: '1px solid var(--border-subtle)',
                borderRadius: '9999px',
                padding: '0.6rem 1.1rem',
                fontSize: '0.84rem',
                color: 'var(--text-bright)',
                outline: 'none'
              }}
            />
            <button
              type="submit"
              disabled={!inputVal.trim() || isTyping || loading}
              style={{
                background: 'var(--cyber-cyan)',
                color: '#050811',
                border: 'none',
                borderRadius: '50%',
                width: '38px',
                height: '38px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                cursor: 'pointer',
                boxShadow: '0 0 14px var(--cyber-cyan-glow)'
              }}
            >
              <Send size={15} />
            </button>
          </form>
        </div>
      )}
    </>
  );
}
