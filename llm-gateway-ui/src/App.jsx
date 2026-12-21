import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { ArrowUp, ArrowUpRight, BarChart3, Braces, Check, Copy, GitBranch, KeyRound, Layers3, LogOut, MessageSquare, PenLine, Plus, Square, Workflow } from 'lucide-react';
import Login from './components/Login';
import ApiKeys from './components/ApiKeys';
import './App.css';

const AnalyticsDashboard = lazy(() => import('./components/AnalyticsDashboard'));

const prompts = [
  { title: 'Explain a concept', detail: 'Semantic caching in plain English', text: 'Explain semantic caching in plain English.', icon: Layers3 },
  { title: 'Draft an update', detail: 'Release notes for an API change', text: 'Draft a short release note for an API update.', icon: PenLine },
  { title: 'Write some code', detail: 'Group items by category in Python', text: 'Write a Python function that groups items by category.', icon: Braces },
  { title: 'Design a workflow', detail: 'Handle rate limits gracefully', text: 'Design a retry strategy for an API that returns HTTP 429.', icon: Workflow },
];

function ResponseBody({ content }) {
  const sections = content.split(/^[ \t]*```([^\r\n`]*)(?:\r?\n|$)/m);
  return sections.map((section, index) => {
    if (index % 4 === 1) {
      return <div key={index} className="code-block">
        {section.trim() && <div className="code-language">{section.trim()}</div>}
        <pre><code>{sections[index + 1]?.replace(/\r?\n$/, '')}</code></pre>
      </div>;
    }
    return index % 4 === 0 && section.trim() ? <div key={index}>{section.trim()}</div> : null;
  });
}

function ChatMessage({ message, generating }) {
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const assistant = message.role === 'assistant';
  const route = message.routing;

  async function copy() {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setCopyError(false);
    } catch {
      setCopyError(true);
    }
  }

  return (
    <article className={'message ' + message.role}>
      {assistant && <span className="message-avatar" aria-hidden="true"><GitBranch size={17} /></span>}
      <div className="message-content">
        <div className="message-label">{assistant ? message.model || 'Assistant' : 'You'}</div>
        <div className="message-body">{assistant ? <ResponseBody content={message.content} /> : message.content}</div>
        {assistant && !generating && <div className="message-actions">
          <button type="button" className="copy-button" onClick={copy} aria-label={copied ? 'Response copied' : 'Copy response'} title={copied ? 'Response copied' : 'Copy response'}>{copied ? <Check size={15} /> : <Copy size={15} />}</button>
          {copyError && <span role="status">Copy unavailable</span>}
          {route && <details className="route-details">
            <summary><GitBranch size={14} /> {route.fallback ? 'Fallback used' : route.mode === 'shadow' ? 'Shadow routing' : 'Model routing'}</summary>
            <dl>
              <div><dt>Selected</dt><dd>{route.selected_model}</dd></div>
              <div><dt>Served by</dt><dd>{route.served_model || message.model}</dd></div>
              {route.score != null && <div><dt>Score</dt><dd>{route.score.toFixed(3)}</dd></div>}
              {route.fallback && <div><dt>Fallback</dt><dd>HTTP {route.fallback}</dd></div>}
            </dl>
          </details>}
        </div>}
      </div>
    </article>
  );
}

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
        if (session.user) {
          if (window.location.pathname === '/create-account') window.history.replaceState(null, '', '/');
          setAccount(session.user);
        }
      } catch {
        // Keep the sign-in form available so the user can retry.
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
  const { name } = account;
  const [view, setView] = useState('chat');
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const end = useRef(null);
  const transcript = useRef(null);
  const composer = useRef(null);
  const activeRequest = useRef(null);
  const followStream = useRef(true);
  const [logoutError, setLogoutError] = useState('');

  async function logout() {
    try {
      const response = await fetch('/api/v1/auth/logout', { method: 'POST' });
      if (!response.ok) throw new Error();
    } catch {
      setLogoutError('Could not sign out. Try again.');
      return;
    }
    onLogout();
  }

  useEffect(() => {
    if (followStream.current) end.current?.scrollIntoView({ block: 'end' });
  }, [messages, pending, view]);

  useEffect(() => () => activeRequest.current?.abort(), []);

  async function send(text) {
    const content = text.trim();
    if (!content || activeRequest.current) return;
    const controller = new AbortController();
    activeRequest.current = controller;
    followStream.current = true;

    // Each request sends the conversation as message history.
    const history = [...messages, { role: 'user', content }];
    setMessages(history);
    setDraft('');
    setError('');
    setPending(true);
    let answer = '';
    let model = '';
    let routing = null;

    function receive(event) {
      const data = event.split('\n').filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5).trimStart()).join('\n');
      if (!data || data === '[DONE]') return data === '[DONE]';
      const chunk = JSON.parse(data);
      if (chunk.error) throw new Error(chunk.error.message || 'The gateway stream returned an error.');
      const delta = chunk.choices?.[0]?.delta?.content;
      if (delta) {
        answer += delta;
        setMessages([...history, { role: 'assistant', content: answer, model, routing }]);
      }
      return false;
    }

    try {
      const response = await fetch('/api/v1/chat/completions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ messages: history.map(({ role, content }) => ({ role, content })) }),
        signal: controller.signal,
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(typeof body?.detail === 'string' ? body.detail : 'Gateway returned HTTP ' + response.status);
      }
      if (!response.body) throw new Error('The gateway returned an empty response.');
      model = response.headers.get('X-Gateway-Model') || '';
      const routingHeader = response.headers.get('X-Gateway-Routing');
      if (routingHeader) routing = JSON.parse(routingHeader);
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
      if (!controller.signal.aborted) setError(err.message);
      if (!controller.signal.aborted || !answer) {
        setMessages(messages);
        setDraft((current) => current || content);
      }
    } finally {
      activeRequest.current = null;
      setPending(false);
    }
  }

  return (
    <div className="workspace">
      <aside className="rail">
        <div className="brand"><span className="brand-icon"><GitBranch size={21} /></span><span>LLM Gateway</span></div>
        <nav aria-label="Workspace">
          <button className={view === 'chat' ? 'selected' : ''} onClick={() => setView('chat')} aria-current={view === 'chat' ? 'page' : undefined}><MessageSquare size={18} /> <span>Chat</span></button>
          <button className={view === 'analytics' ? 'selected' : ''} onClick={() => setView('analytics')} aria-current={view === 'analytics' ? 'page' : undefined}><BarChart3 size={18} /> <span>Analytics</span></button>
          <button className={view === 'keys' ? 'selected' : ''} onClick={() => setView('keys')} aria-current={view === 'keys' ? 'page' : undefined}><KeyRound size={18} /> <span>API keys</span></button>
        </nav>
        <div className="account-menu">
          <span className="account-avatar" aria-hidden="true">{name.slice(0, 1).toUpperCase()}</span>
          <span className="account-name" title={name}>{name}</span>
          <button onClick={logout} aria-label="Sign out" title="Sign out"><LogOut size={17} /></button>
          {logoutError && <p className="chat-error" role="alert">{logoutError}</p>}
        </div>
      </aside>
      <main className="panel">
        <header className="topbar">
          <div><h1>{{ chat: 'Chat', analytics: 'Analytics', keys: 'API keys' }[view]}</h1></div>
          {view === 'chat' && <button className="new-chat" disabled={pending} onClick={() => { setMessages([]); setDraft(''); setError(''); composer.current?.focus(); }}><Plus size={17} /> New chat</button>}
        </header>
        {view === 'analytics' && <div className="analytics-scroll"><Suspense fallback={<p className="waiting analytics-loading" role="status">Loading analytics…</p>}><AnalyticsDashboard /></Suspense></div>}
        {view === 'keys' && <div className="analytics-scroll"><ApiKeys /></div>}
        {view === 'chat' && (
          <>
            <section className={'transcript' + (messages.length ? '' : ' empty-transcript')} aria-label="Conversation" aria-busy={pending} ref={transcript} onScroll={() => {
              const { scrollHeight, scrollTop, clientHeight } = transcript.current;
              followStream.current = scrollHeight - scrollTop - clientHeight < 96;
            }}>
              <div className="chat-width">
                {messages.length === 0 && <div className="welcome">
                  <span className="welcome-icon"><GitBranch size={28} /></span>
                  <h2>What are you working on?</h2>
                  <p>Ask a question or pick a prompt to get started.</p>
                  <div className="prompts">{prompts.map(({ title, detail, text, icon: Icon }) => <button key={title} onClick={() => { setDraft(text); composer.current?.focus(); }}>
                    <span className="prompt-icon"><Icon size={17} /></span>
                    <span className="prompt-text"><strong>{title}</strong><small>{detail}</small></span>
                    <ArrowUpRight className="prompt-arrow" size={16} />
                  </button>)}</div>
                </div>}
                {messages.map((message, index) => <ChatMessage key={index} message={message} generating={pending && index === messages.length - 1} />)}
                {pending && messages.at(-1)?.role === 'user' && <p className="waiting chat-waiting" role="status"><span /> Waiting for a response…</p>}
                <div ref={end} />
              </div>
            </section>
            <div className="composer-area">
              <div className="chat-width">
                {error && <p className="chat-error" role="alert">{error}</p>}
                <form className="composer" onSubmit={(event) => { event.preventDefault(); send(draft); }}>
                  <textarea ref={composer} aria-label="Message" rows={2} placeholder="Message the gateway…" value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => {
                    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                      event.preventDefault();
                      send(draft);
                    }
                  }} />
                  {pending
                    ? <button type="button" title="Stop response" aria-label="Stop response" onClick={() => activeRequest.current?.abort()}><Square size={15} fill="currentColor" /></button>
                    : <button type="submit" title="Send message" aria-label="Send message" disabled={!draft.trim()}><ArrowUp size={20} /></button>}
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
