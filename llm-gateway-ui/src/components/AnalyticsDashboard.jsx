import { useEffect, useState } from 'react';
import { Activity, Banknote, Cpu, Database, RefreshCw, Zap } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

const ranges = [['today', 'Today'], ['7days', '7 days'], ['30days', '30 days'], ['all', 'All time']];
const number = new Intl.NumberFormat();
const currency = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 8 });

export default function AnalyticsDashboard({ baseUrl, apiKey }) {
  const [range, setRange] = useState('today');
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState(null);
  const data = result?.range === range ? result.data : null;
  const error = result?.range === range && result.attempt === attempt ? result.error : '';
  const loading = !data && !error;

  useEffect(() => {
    const controller = new AbortController();
    let timer;

    async function refresh() {
      try {
        const response = await fetch(baseUrl + '/api/v1/analytics/dashboard?range_param=' + range, {
          headers: apiKey ? { 'X-API-Key': apiKey } : {},
          credentials: apiKey ? 'omit' : 'same-origin',
          signal: controller.signal,
        });
        if (!response.ok) throw new Error('Could not load analytics (HTTP ' + response.status + ').');
        const data = await response.json();
        if (!controller.signal.aborted) setResult({ range, attempt, data, error: '' });
      } catch (error) {
        if (!controller.signal.aborted) {
          setResult((current) => ({ range, attempt, data: current?.range === range ? current.data : null, error: error.message }));
        }
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, 10000);
      }
    }

    refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [range, attempt, baseUrl, apiKey]);

  const summary = data?.summary || {};
  const metrics = [
    { label: 'Cached prompts', value: number.format(summary.total_cached_prompts ?? 0), icon: Database },
    { label: 'Tokens saved', value: number.format(summary.total_tokens_saved ?? 0), icon: Zap },
    { label: 'Cache hit rate', value: number.format(summary.cache_hit_rate_percentage ?? 0) + '%', icon: Activity },
    { label: 'Cost saved', value: currency.format(summary.total_usd_saved ?? 0), icon: Banknote },
  ];
  const trends = data?.daily_trends;
  const chartData = trends?.labels.map((name, index) => ({
    name,
    Hits: trends.hits[index] || 0,
    Misses: trends.misses[index] || 0,
  })) || [];
  const models = (data?.top_models || data?.model_distribution || []).filter((item) => item.requests > 0);
  const largest = Math.max(1, ...models.map((item) => item.requests));
  const hasActivity = chartData.some((point) => point.Hits || point.Misses);

  return (
    <section className="analytics">
      <div className="analytics-heading">
        <div>
          <h2>Usage overview</h2>
          <p>Monitor cache performance and model traffic.</p>
        </div>
        <div className="analytics-controls">
          <div className="range-control" role="group" aria-label="Date range">
            {ranges.map(([value, label]) => <button key={value} type="button" aria-pressed={range === value} onClick={() => setRange(value)}>{label}</button>)}
          </div>
          <button className="refresh-button" type="button" onClick={() => setAttempt(attempt + 1)} aria-label="Refresh analytics" title="Refresh analytics"><RefreshCw size={17} /></button>
        </div>
      </div>

      {error && <div className="analytics-error" role="alert">{error} <button onClick={() => setAttempt(attempt + 1)}>Retry</button></div>}
      {loading && <p className="sr-only" role="status">Loading analytics</p>}
      {(loading || data) && <>
        <dl className="metric-grid" aria-busy={loading}>
          {metrics.map(({ label, value, icon: Icon }) => (
            <div className="metric-card" key={label}>
              <dt><span className="metric-icon"><Icon size={18} /></span>{label}</dt>
              <dd>{loading ? '—' : value}</dd>
            </div>
          ))}
        </dl>
        <div className="analytics-grid">
          <section className="chart-card" aria-labelledby="activity-title">
            <div className="chart-heading"><div><h3 id="activity-title">Cache activity</h3><p>Daily hits and misses over the last seven days</p></div></div>
            {hasActivity ? <>
              <div className="chart-legend"><span>Hits</span><span>Misses</span></div>
              <div className="analytics-chart">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                    <defs>
                      <linearGradient id="analyticsHits" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#6b4cff" stopOpacity={.24} /><stop offset="100%" stopColor="#6b4cff" stopOpacity={0} /></linearGradient>
                    </defs>
                    <CartesianGrid stroke="#ece9f4" vertical={false} />
                    <XAxis dataKey="name" axisLine={false} tickLine={false} tick={{ fill: '#635f76', fontSize: 12 }} />
                    <YAxis width={30} allowDecimals={false} axisLine={false} tickLine={false} tick={{ fill: '#635f76', fontSize: 12 }} />
                    <Tooltip contentStyle={{ borderColor: '#e1dceb', borderRadius: 12 }} />
                    <Area type="monotone" dataKey="Hits" stroke="#6949eb" strokeWidth={2.5} fill="url(#analyticsHits)" isAnimationActive={false} />
                    <Area type="monotone" dataKey="Misses" stroke="#0c8c83" strokeWidth={2.5} fill="none" isAnimationActive={false} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </> : <div className="chart-empty"><Activity size={23} /><span>{loading ? 'Loading activity…' : 'No cache activity in this range'}</span></div>}
          </section>

          <section className="chart-card" aria-labelledby="models-title">
            <div className="chart-heading"><div><h3 id="models-title">Model usage</h3><p>Requests by serving model</p></div></div>
            {models.length ? <ul className="model-list">
              {models.map((item) => <li key={item.model}>
                <div><span>{item.model}</span><strong>{number.format(item.requests)}</strong></div>
                <div className="model-bar" aria-hidden="true"><span style={{ width: (item.requests / largest * 100) + '%' }} /></div>
              </li>)}
            </ul> : <div className="chart-empty"><Cpu size={23} /><span>{loading ? 'Loading models…' : 'No model requests in this range'}</span></div>}
          </section>
        </div>
      </>}
    </section>
  );
}
