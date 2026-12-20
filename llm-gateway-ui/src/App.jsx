import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { ArrowUp, BarChart3, Command, LogOut, MessageSquare, Plus } from 'lucide-react';
import Login from './components/Login';
import './App.css';

const AnalyticsDashboard = lazy(() => import('./components/AnalyticsDashboard'));

const prompts = [
  'Explain semantic caching in plain English.',
  'Draft a short release note for an API update.',
  'Write a Python function that groups items by category.',
];

export default function App() {
  const [account, setAccount] = useState(null);
  const [googleSignIn, setGoogleSignIn] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    async function restoreSession() {
      try {
        const response = await fetch('/api/v1/auth/session', { signal: controller.signal });
        if (!response.ok) return;
        const session = await response.json();
        setGoogleSignIn(session.google_sign_in);
        if (session.user) setAccount({ name: session.user.name, endpoint: '', apiKey: '' });
      } catch {
        // API-key sign-in can still connect to a separately hosted gateway.
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    restoreSession();
    return () => controller.abort();
  }, []);

  if (!account) return <Login busy={loading} googleSignIn={googleSignIn} onLogin={setAccount} />;
  return <Workspace account={account} onLogout={() => setAccount(null)} />;
}

function Workspace({ account, onLogout }) {
  const { name, endpoint, apiKey } = account;
  const [view, setView] = useState('chat');
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const end = useRef(null);
  const [logoutError, setLogoutError] = useState('');

  async function logout() {
    if (!apiKey) {
      try {
        const response = await fetch('/api/v1/auth/logout', { method: 'POST' });
        if (!response.ok) throw new Error();
      } catch {
        setLogoutError('Could not sign out. Try again.');
        return;
      }
    }
    onLogout();
  }

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' });
  }, [messages, pending, view]);

  async function send(text) {
    const content = text.trim();
    if (!content || pending) return;

    // Each request sends the conversation as message history.
    const history = [...messages, { role: 'user', content }];
    setMessages(history);
    setDraft('');
    setError('');
    setPending(true);
    let answer = '';

    function receive(event) {
      const data = event.split('\n').filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5).trimStart()).join('\n');
      if (!data || data === '[DONE]') return data === '[DONE]';
      const chunk = JSON.parse(data);
      if (chunk.error) throw new Error(chunk.error.message || 'The gateway stream returned an error.');
      const delta = chunk.choices?.[0]?.delta?.content;
      if (delta) {
        answer += delta;
        setMessages([...history, { role: 'assistant', content: answer }]);
      }
      return false;
    }

    try {
      const response = await fetch(endpoint + '/api/v1/chat/completions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...(apiKey && { 'X-API-KEY': apiKey }) },
        credentials: apiKey ? 'omit' : 'same-origin',
        body: JSON.stringify({ messages: history }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(typeof body?.detail === 'string' ? body.detail : 'Gateway returned HTTP ' + response.status);
      }
      if (!response.body) throw new Error('The gateway returned an empty response.');
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = '';
      let complete = false;
      try {
        while (!complete) {
          const { value, done } = await reader.read();
          if (done) break;
          // A transport chunk can end mid-event. Keep the tail for the next read.
          buffer += value;
          const events = buffer.split(/\r?\n\r?\n/);
          buffer = events.pop();
          for (const event of events) {
            if (receive(event)) {
              complete = true;
              break;
            }
          }
        }
        if (!complete && buffer.trim()) complete = receive(buffer);
        if (!complete) throw new Error('The stream ended before the gateway finished.');
        if (!answer) throw new Error('The model returned no text. Try another prompt.');
      } finally {
        await reader.cancel().catch(() => {});
        reader.releaseLock();
      }
    } catch (err) {
      setError(err.message);
      // Restore the conversation and keep the failed prompt ready to resend.
      setMessages(messages);
      setDraft(content);
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="workspace">
      <aside className="rail">
        <div className="brand"><span className="brand-icon"><Command size={19} /></span><span>LLM Gateway</span></div>
        <nav aria-label="Workspace">
          <button className={view === 'chat' ? 'selected' : ''} onClick={() => setView('chat')} aria-current={view === 'chat' ? 'page' : undefined}><MessageSquare size={18} /> Chat</button>
          <button className={view === 'analytics' ? 'selected' : ''} onClick={() => setView('analytics')} aria-current={view === 'analytics' ? 'page' : undefined}><BarChart3 size={18} /> Analytics</button>
        </nav>
        <div className="account-menu">
          <span title={name}>{name}</span>
          <button onClick={logout}><LogOut size={17} /> Sign out</button>
          {logoutError && <p className="chat-error" role="alert">{logoutError}</p>}
        </div>
      </aside>
      <main className="panel">
        <header className="topbar">
          <div><h1>{view === 'chat' ? 'Chat' : 'Analytics'}</h1>{view === 'chat' && <p>NVIDIA Nemotron 3.5 Lightning</p>}</div>
          {view === 'chat' && <button className="new-chat" disabled={pending} onClick={() => { setMessages([]); setDraft(''); setError(''); }}><Plus size={17} /> New chat</button>}
        </header>
        {view === 'analytics' ? <div className="analytics-scroll"><Suspense fallback={<p className="waiting analytics-loading" role="status">Loading analytics?</p>}><AnalyticsDashboard baseUrl={endpoint} apiKey={apiKey.trim()} /></Suspense></div> : (
          <>
            <section className="transcript" aria-label="Conversation" aria-busy={pending}>
              <div className="chat-width">
                {messages.length === 0 && <div className="welcome">
                  <span className="welcome-icon"><MessageSquare size={26} /></span>
                  <h2>What are you working on?</h2>
                  <p>Send a message to start a conversation.</p>
                  <div className="prompts">{prompts.map((prompt) => <button key={prompt} onClick={() => send(prompt)}>{prompt}<ArrowUp size={15} /></button>)}</div>
                </div>}
                {messages.map((message, index) => <article key={index} className={'message ' + message.role}>
                  <div className="message-label">{message.role === 'user' ? 'You' : 'Nemotron'}</div>
                  <div className="message-body">{message.content}</div>
                </article>)}
                {pending && messages.at(-1)?.role === 'user' && <p className="waiting" role="status">Waiting for a response…</p>}
                <div ref={end} />
              </div>
            </section>
            <div className="composer-area">
              <div className="chat-width">
                {error && <p className="chat-error" role="alert">{error}</p>}
                <form className="composer" onSubmit={(event) => { event.preventDefault(); send(draft); }}>
                  <textarea aria-label="Message" rows={2} placeholder="Message Nemotron…" value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => {
                    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                      event.preventDefault();
                      send(draft);
                    }
                  }} />
                  <button type="submit" aria-label="Send message" disabled={pending || !draft.trim()}><ArrowUp size={20} /></button>
                </form>
                <p className="hint">Enter to send · Shift + Enter for a new line</p>
              </div>
            </div>
          </>
        )}
      </main>
    </div>
  );
}
