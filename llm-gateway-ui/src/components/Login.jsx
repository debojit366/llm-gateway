import { useState } from 'react';
import { ArrowRight, BarChart3, Eye, EyeOff, GitBranch, KeyRound, MessageSquare } from 'lucide-react';

export default function Login({ busy, googleSignIn, onLogin }) {
  const creating = window.location.pathname === '/create-account';
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [pending, setPending] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState(() => (
    new URLSearchParams(window.location.search).has('login_error')
      ? 'Google sign-in could not be completed. Try again.' : ''
  ));

  async function login(event) {
    event.preventDefault();
    setError('');
    setPending(true);
    try {
      if (creating && password !== confirmation) throw new Error('Passwords do not match.');
      const response = await fetch('/api/v1/auth/' + (creating ? 'accounts' : 'login'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      });
      const result = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(typeof result?.detail === 'string' ? result.detail : 'Could not continue. Check your username and password.');
      }
      const { name } = result || {};
      if (!name) throw new Error('The gateway returned an invalid sign-in response.');
      window.history.replaceState(null, '', '/');
      onLogin({ name });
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
        <h1 id="login-title">{creating ? 'Create an account' : 'Sign in'}</h1>
        <p className="login-description">{creating ? 'Choose a username and password for your workspace.' : 'Access your chat and usage analytics.'}</p>
        {busy ? <p role="status">Checking your session…</p> : <>
          {!creating && googleSignIn && <>
            <a className="login-google" href={googleSignIn}><span className="google-mark" aria-hidden="true">G</span> Continue with Google <ArrowRight size={17} /></a>
            <div className="login-divider">or sign in with your username</div>
          </>}
          <form className="login-form" onSubmit={login}>
            <label>Username<input required autoComplete="username" minLength={3} maxLength={32} pattern="[A-Za-z0-9_]+" spellCheck={false} autoCapitalize="none" value={username} onChange={(event) => setUsername(event.target.value)} /></label>
            {creating && <p className="field-hint">3–32 letters, numbers, or underscores.</p>}
            <div className="key-field">
              <label htmlFor="account-password">Password</label>
              <div className="key-input">
                <input id="account-password" type={showPassword ? 'text' : 'password'} required minLength={12} maxLength={128} autoComplete={creating ? 'new-password' : 'current-password'} spellCheck={false} autoCapitalize="none" value={password} onChange={(event) => setPassword(event.target.value)} />
                <button type="button" className="key-visibility" aria-label={showPassword ? 'Hide password' : 'Show password'} onClick={() => setShowPassword(!showPassword)}>{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button>
              </div>
              {creating && <p className="field-hint">Use at least 12 characters.</p>}
            </div>
            {creating && <label>Confirm password<input type={showPassword ? 'text' : 'password'} required autoComplete="new-password" maxLength={128} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} /></label>}
            {error && <p className="chat-error" role="alert">{error}</p>}
            <button type="submit" className="login-submit" disabled={pending}>{pending ? (creating ? 'Creating account…' : 'Signing in…') : (creating ? 'Create account' : 'Sign in')} <ArrowRight size={17} /></button>
          </form>
          <p className="account-switch">{creating ? 'Already have an account?' : 'New to the gateway?'} <a href={creating ? '/' : '/create-account'}>{creating ? 'Sign in' : 'Create an account'}</a></p>
        </>}
      </section>
    </main>
  );
}
