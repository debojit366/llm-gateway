import { useState } from 'react';
import { ArrowRight, BarChart3, Eye, EyeOff, GitBranch, KeyRound, MessageSquare } from 'lucide-react';

export default function Login({ busy, googleSignIn, onLogin }) {
  const [apiKey, setApiKey] = useState('');
  const [gateway, setGateway] = useState(window.location.origin);
  const [pending, setPending] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [error, setError] = useState(() => (
    new URLSearchParams(window.location.search).has('login_error')
      ? 'Google sign-in could not be completed. Try again.' : ''
  ));

  async function login(event) {
    event.preventDefault();
    setError('');
    setPending(true);
    try {
      const url = new URL(gateway.trim());
      if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
        throw new Error('Enter an HTTP or HTTPS gateway URL.');
      }
      const endpoint = url.href.replace(/\/+$/, '');
      const key = apiKey.trim();
      if (!key) throw new Error('Enter your gateway API key.');
      const response = await fetch(`${endpoint}/api/v1/auth/key`, {
        credentials: 'omit',
        redirect: 'error',
        headers: { 'X-API-KEY': key },
      });
      if (response.status === 401 || response.status === 403) throw new Error('This gateway API key is invalid or inactive.');
      if (response.status === 429) throw new Error('Too many requests. Try again in a minute.');
      if (!response.ok) throw new Error('Could not sign in to the gateway. Check the URL and try again.');
      const { name } = await response.json();
      if (!name) throw new Error('The gateway returned an invalid sign-in response.');
      window.history.replaceState(null, '', window.location.pathname);
      onLogin({ endpoint, apiKey: key, name });
    } catch (err) {
      setError(err instanceof TypeError ? 'Could not reach the gateway. Check the URL and try again.' : err.message);
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="login-page">
      <aside className="login-overview" aria-label="About LLM Gateway">
        <div className="brand"><span className="brand-icon"><GitBranch size={21} /></span> LLM Gateway</div>
        <div className="login-overview-content">
          <h2>One workspace for AI chat and usage.</h2>
          <div className="login-features">
            <div><MessageSquare size={17} /> Chat with routed models</div>
            <div><BarChart3 size={17} /> Track usage and cache performance</div>
          </div>
        </div>
      </aside>
      <section className="login-card" aria-labelledby="login-title">
        <div className="login-form-icon"><KeyRound size={21} /></div>
        <h1 id="login-title">Sign in</h1>
        <p className="login-description">Choose how you’d like to access your workspace.</p>
        {busy ? <p role="status">Checking your session…</p> : <>
          {googleSignIn && <>
            <a className="login-google" href={googleSignIn}><span className="google-mark" aria-hidden="true">G</span> Continue with Google <ArrowRight size={17} /></a>
            <div className="login-divider">or use a gateway API key</div>
          </>}
          <form className="login-form" onSubmit={login}>
            <div className="key-field">
              <label htmlFor="gateway-api-key">Gateway API key</label>
              <div className="key-input">
                <input id="gateway-api-key" type={showKey ? 'text' : 'password'} required autoComplete="off" spellCheck={false} autoCapitalize="none" placeholder="gw_…" value={apiKey} onChange={(event) => setApiKey(event.target.value)} />
                <button type="button" className="key-visibility" aria-label={showKey ? 'Hide API key' : 'Show API key'} onClick={() => setShowKey(!showKey)}>{showKey ? <EyeOff size={17} /> : <Eye size={17} />}</button>
              </div>
            </div>
            <details>
              <summary>Use a different gateway URL</summary>
              <label>Gateway URL<input type="url" required value={gateway} onChange={(event) => setGateway(event.target.value)} /></label>
            </details>
            {error && <p className="chat-error" role="alert">{error}</p>}
            <button type="submit" className="login-submit" disabled={pending}>{pending ? 'Signing in…' : 'Sign in with API key'} <ArrowRight size={17} /></button>
          </form>
        </>}
      </section>
    </main>
  );
}
