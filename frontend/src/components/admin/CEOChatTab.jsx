import MessageText from '../shared/MessageText';
import React, { useState, useRef, useEffect } from 'react';
import { Crown, Send, Zap, RotateCcw, Wrench } from 'lucide-react';
import { api } from '../../api/client';
import { useStore } from '../../context/StoreContext';

const ADMIN_CHIPS = [
  {label:'Store briefing', prompt:'Summarize current store performance.'},
  {label:'Revenue', prompt:'What is current revenue and order volume?'},
  {label:'Treasury', prompt:'What is my treasury balance?'},
  {label:'Stock risks', prompt:'How many products are low on stock?'},
  {label:'Inventory planning', prompt:'Explain how to prioritize replenishment using current store metrics.'}
];

const INITIAL_MESSAGE = {
  role: 'assistant',
  content: 'Ask about revenue, order volume or inventory health. I can read store metrics and explain them. Use the Operations controls to confirm changes.',
  timestamp: new Date().toLocaleTimeString()
};

export default function CEOChatTab() {
  const { showToast } = useStore();

  const [messages, setMessages] = useState([INITIAL_MESSAGE]);
  const [inputVal, setInputVal] = useState('');
  const [isTyping, setIsTyping] = useState(false);
  const scrollRef = useRef(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, isTyping]);

  const [loading,setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    api.chatHistory().then(({messages: saved}) => {
      if (active) setMessages([INITIAL_MESSAGE, ...saved.map(m => ({...m,timestamp:new Date(m.at).toLocaleTimeString()}))]);
    }).catch(() => { if (active) showToast('Could not load owner messages.', 'error'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [showToast]);
  const handleClearChat = async () => {
    setLoading(true);
    try { await api.chatHistory(null,true); setMessages([INITIAL_MESSAGE]); }
    catch (error) { showToast(error.message,'error'); }
    finally { setLoading(false); }
  };

  const handleSend = async (promptToSend = inputVal) => {
    const prompt = promptToSend.trim();
    if (!prompt || isTyping || loading) return;

    setInputVal('');
    const userMsg = {
      role: 'user',
      content: prompt,
      timestamp: new Date().toLocaleTimeString()
    };
    const newMessages = [...messages, userMsg];
    setMessages(newMessages);
    setIsTyping(true);

    try {
      const history = messages.slice(1)
        .slice(-6)
        .map(m => ({ role: m.role, content: m.content }));

      const res = await api.adminChat(prompt, history);

      setMessages(prev => [
        ...prev,
        {
          role: 'assistant',
          content: res.response || res.message || 'The assistant returned no answer. Please try again.',
          toolCalls: res.tool_calls || res.tools_executed || [],
          timestamp: new Date().toLocaleTimeString()
        }
      ]);


    } catch (err) {
      setMessages(prev => [
        ...prev,
        {
          role: 'assistant',
          content: `⚠️ **Chat error** ${err.message}`,
          timestamp: new Date().toLocaleTimeString()
        }
      ]);
    } finally {
      setIsTyping(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem', height: 'calc(100vh - 180px)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
        <div>
          <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '1.4rem', fontWeight: 800, color: 'var(--text-primary)' }}>
            Owner briefing
          </h2>
          <p style={{ fontSize: '0.82rem', color: '#526854' }}>
            Read-only advice grounded in store data.
          </p>
        </div>

        <button
          className="action-btn"
          style={{ fontSize: '0.74rem' }}
          onClick={handleClearChat} disabled={loading || isTyping}
          title="Reset conversation"
        >
          <RotateCcw size={12} />
          <span>Clear conversation</span>
        </button>
      </div>

      <div className="glass-panel" style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        {/* Messages */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '1.5rem', display: 'flex', flexDirection: 'column', gap: '1.25rem' }} ref={scrollRef}>
          {messages.map((msg, idx) => {
            const isAgent = msg.role === 'assistant';
            return (
              <div key={idx} className={`chat-bubble ${isAgent ? 'copilot' : 'user'}`} style={{ maxWidth: '85%' }}>
                <div className={`bubble-avatar ${isAgent ? 'copilot' : 'user'}`}>
                  {isAgent ? <Crown size={15} style={{ color: '#f59e0b' }} /> : '👑'}
                </div>
                <div className="bubble-content" style={{color: '#263e30', overflowWrap: 'anywhere'}}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.35rem', gap: '1rem' }}>
                    <strong style={{ fontSize: '0.74rem', color: isAgent ? '#92733b' : '#7a6f50', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                      {isAgent ? 'CEO' : 'Store owner'}
                    </strong>
                    {msg.timestamp && (
                      <span style={{ fontSize: '0.68rem', color: '#64748b', fontFamily: 'monospace' }}>
                        {msg.timestamp}
                      </span>
                    )}
                  </div>

                  <div style={{ whiteSpace: 'pre-wrap', lineHeight: 1.6 }}>
                    <MessageText text={msg.content} />
                  </div>

                  {/* Tool execution badges */}
                  {Array.isArray(msg.toolCalls) && msg.toolCalls.length > 0 && (
                    <div style={{ marginTop: '0.75rem', paddingTop: '0.5rem', borderTop: '1px solid rgba(255, 255, 255, 0.08)', display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                      <span style={{ fontSize: '0.68rem', color: '#526854', textTransform: 'uppercase', letterSpacing: '0.03em' }}>
                        Data sources
                      </span>
                      {msg.toolCalls.map((tc, tIdx) => (
                        <div key={tIdx} style={{
                          fontSize: '0.72rem',
                          fontFamily: 'monospace',
                          background: 'rgba(16, 185, 129, 0.1)',
                          border: '1px solid rgba(16, 185, 129, 0.25)',
                          color: '#4a7042',
                          padding: '0.25rem 0.55rem',
                          borderRadius: '4px',
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px'
                        }}>
                          <Wrench size={11} />
                          <span>{typeof tc === 'string' ? tc : `${tc.tool || tc.name || 'Tool'} ✓`}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            );
          })}

          {isTyping && (
            <div className="chat-bubble copilot">
              <div className="bubble-avatar copilot">
                <Crown size={15} style={{ color: '#f59e0b' }} />
              </div>
              <div className="bubble-content" style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <span className="pulse-dot" style={{ width: '8px', height: '8px' }}></span>
                <span style={{ fontSize: '0.8rem', color: '#526854' }}>Checking store metrics…</span>
              </div>
            </div>
          )}
        </div>

        {/* Quick Suggestion Chips */}
        <div style={{ padding: '0.65rem 1.25rem', background: 'var(--bg-surface)', borderTop: '1px solid var(--border-subtle)', display: 'flex', gap: '0.5rem', overflowX: 'auto' }}>
          {ADMIN_CHIPS.map((chip, idx) => (
            <button
              key={idx}
              className="quick-chip-btn"
              onClick={() => handleSend(chip.prompt)}
              disabled={isTyping || loading}
            >
              <Zap size={11} />
              <span>{chip.label}</span>
            </button>
          ))}
        </div>

        {/* Input Bar */}
        <form
          className="copilot-input-row"
          onSubmit={(e) => {
            e.preventDefault();
            handleSend();
          }}
        >
          <input
            type="text"
            className="chat-text-input"
            aria-label="Message the CEO" disabled={loading || isTyping} placeholder="Ask about sales, orders or inventory…"
            value={inputVal}
            onChange={(e) => setInputVal(e.target.value)}
          />
          <button
            type="submit"
            className="chat-send-btn"
            disabled={!inputVal.trim() || isTyping || loading}
            title="Send message"
          >
            <Send size={16} />
          </button>
        </form>
      </div>
    </div>
  );
}

