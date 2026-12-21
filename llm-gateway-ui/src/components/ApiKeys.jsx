import { useEffect, useState } from 'react';
import { Copy, KeyRound, Plus } from 'lucide-react';

const endpoint = '/api/v1/auth/api-key';

export default function ApiKeys() {
  const [active, setActive] = useState(null);
  const [newKey, setNewKey] = useState('');
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [pending, setPending] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetch(endpoint, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error('Could not load API key settings. Sign in again if your session expired.');
        return response.json();
      })
      .then((result) => { if (!controller.signal.aborted) setActive(result.active); })
      .catch((error) => { if (!controller.signal.aborted) setError(error.message); });
    return () => controller.abort();
  }, [attempt]);

  async function update(method) {
    setPending(true);
    setError('');
    try {
      const response = await fetch(endpoint, { method });
      const result = response.status === 204 ? null : await response.json().catch(() => null);
      if (!response.ok) {
        if (response.status === 409) setAttempt((value) => value + 1);
        throw new Error(result?.detail || 'Could not update your API key.');
      }
      setActive(method === 'POST');
      setNewKey(result?.key || '');
      setCopied(false);
      setConfirming(false);
    } catch (error) {
      setError(error.message);
    } finally {
      setPending(false);
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(newKey);
      setCopied(true);
    } catch {
      setError('Could not copy automatically. Select and copy the key.');
    }
  }

  return (
    <section className="api-settings">
      <h2>API access</h2>
      <p>Use your gateway key in scripts or apps. Send it in the <code>X-API-KEY</code> header.</p>
      <div className="chart-card api-key-card">
        <div className="chart-heading"><h3><KeyRound size={18} /> Gateway API key</h3></div>
        {error && <p className="chat-error" role="alert">{error}</p>}
        {active === null ? (
          error ? <button className="new-chat" onClick={() => { setError(''); setAttempt((value) => value + 1); }}>Retry</button>
            : <p role="status">Checking for an API key…</p>
        ) : active ? <>
          <p>Your account has an active API key.</p>
          {newKey && <div className="new-key">
            <label htmlFor="new-api-key">Copy this key now. It is shown only once.</label>
            <div>
              <input id="new-api-key" value={newKey} readOnly spellCheck={false} onFocus={(event) => event.target.select()} />
              <button type="button" className="new-chat" onClick={copy}><Copy size={16} /> {copied ? 'Copied' : 'Copy'}</button>
            </div>
          </div>}
          {confirming ? <div className="key-confirmation">
            <p>Apps using this key will lose access immediately.</p>
            <button className="new-chat" disabled={pending} onClick={() => update('DELETE')}>Confirm revocation</button>
            <button className="new-chat" disabled={pending} onClick={() => setConfirming(false)}>Cancel</button>
          </div> : <button className="new-chat revoke-key" onClick={() => setConfirming(true)}>Revoke key</button>}
        </> : <>
          <p>Create a key to make API requests from this account.</p>
          <button className="new-chat" disabled={pending} onClick={() => update('POST')}><Plus size={17} /> {pending ? 'Creating key…' : 'Create API key'}</button>
        </>}
      </div>
    </section>
  );
}
