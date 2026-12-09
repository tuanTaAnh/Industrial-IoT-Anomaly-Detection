import React, { Fragment, useEffect, useState } from 'react';
import './benchmark.css';

const dateFormat = new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeStyle: 'short' });
const promptLabel = (source) => source === 'production' ? 'Production prompt' : 'Workbook baseline';
const latencyLabel = (ms) => Number.isFinite(ms) ? `${(ms / 1000).toFixed(2)} s` : '—';

function useBenchmarkData(url, refresh) {
  const [state, setState] = useState({ data: null, error: '' });

  useEffect(() => {
    const controller = new AbortController();
    fetch(url, { signal: controller.signal, cache: 'no-store' })
      .then(async (response) => {
        if (!response.ok) {
          const body = await response.json().catch(() => null);
          throw new Error(body?.detail || 'Could not load benchmark results.');
        }
        return response.json();
      })
      .then((data) => setState({ data, error: '' }))
      .catch((error) => {
        if (!controller.signal.aborted) setState({ data: null, error: error.message });
      });
    return () => controller.abort();
  }, [url, refresh]);

  return state;
}

function GeneratedExplanation({ result }) {
  return (
    <dl>
      <dt>Observed readings</dt><dd>{result.observed_condition}</dd>
      <dt>Possible causes</dt>
      <dd>{result.possible_causes.length ? (
        <ul>{result.possible_causes.map(({ text, evidence_id }, index) => (
          <li key={index}>{text} <span className="reference">[{evidence_id}]</span></li>
        ))}</ul>
      ) : 'None proposed.'}</dd>
      <dt>Recommended checks</dt>
      <dd><ul>{result.next_steps.map(({ text, evidence_id }, index) => (
        <li key={index}>{text} <span className="reference">[{evidence_id}]</span></li>
      ))}</ul></dd>
      <dt>Missing information</dt><dd>{result.missing_information}</dd>
    </dl>
  );
}

function CaseDetails({ item }) {
  return (
    <div className="benchmark-case-details" id={`benchmark-case-${item.case_id}`}>
      <section>
        <h3>Generated explanation</h3>
        {item.parsed && <GeneratedExplanation result={item.parsed} />}
        {item.error && <p>{item.error}</p>}
        {!item.raw_output && !item.error && <p>No response recorded for this case.</p>}
        {item.raw_output && (
          <details open={!item.parsed}>
            <summary>Raw output</summary>
            <pre>{item.raw_output}</pre>
          </details>
        )}
      </section>
      <section>
        <h3>Gold reference</h3>
        {Object.keys(item.reference).length ? (
          <dl>{Object.entries(item.reference).map(([label, value]) => (
            <Fragment key={label}><dt>{label}</dt><dd>{value}</dd></Fragment>
          ))}</dl>
        ) : <p>No reference available for this case.</p>}
      </section>
    </div>
  );
}

function CaseStatus({ item }) {
  const pending = item.status === 'not_run';
  const tone = pending ? 'pending' : item.schema_pass ? 'ready' : 'failed';
  const label = pending ? 'Awaiting result' : item.schema_pass ? 'Schema passed' : item.status.replaceAll('_', ' ');
  return <span className={`ticket-state ticket-state--${tone}`}>{label}</span>;
}

function RunResults({ runId, refresh }) {
  const { data: run, error } = useBenchmarkData(`/api/benchmarks/${encodeURIComponent(runId)}`, refresh);
  const [expanded, setExpanded] = useState(null);
  const [family, setFamily] = useState('');
  if (error) return <p role="alert">{error}</p>;
  if (!run) return <p role="status">Loading test cases…</p>;

  const passed = run.cases.filter((item) => item.schema_pass).length;
  const families = [...new Set(run.cases.map((item) => item.family).filter(Boolean))];
  const visible = family ? run.cases.filter((item) => item.family === family) : run.cases;
  return (
    <section className="log-panel benchmark-results" aria-label="Benchmark test cases">
      <div className="panel-heading">
        <div>
          <h2>Test cases</h2>
          <p>{run.model} · {passed}/{run.case_count} passed schema validation</p>
        </div>
        {families.length > 1 && (
          <div className="filters">
            <label>
              Case family
              <select value={family} onChange={(event) => {
                setFamily(event.target.value);
                setExpanded(null);
              }}>
                <option value="">All families</option>
                {families.map((name) => <option value={name} key={name}>{name}</option>)}
              </select>
            </label>
          </div>
        )}
      </div>
      <div className="table-wrapper">
        <table>
          <thead><tr>{['Case', 'Focus', 'Split / family', 'Technical status', 'Latency'].map((label) => (
            <th key={label} scope="col">{label}</th>
          ))}</tr></thead>
          <tbody>{visible.map((item) => (
            <Fragment key={item.case_id}>
              <tr>
                <td>
                  <button type="button" className="benchmark-case-toggle"
                    aria-expanded={expanded === item.case_id}
                    aria-controls={expanded === item.case_id ? `benchmark-case-${item.case_id}` : undefined}
                    onClick={() => setExpanded(expanded === item.case_id ? null : item.case_id)}>
                    {item.case_id}
                  </button>
                </td>
                <td>{item.focus || '—'}</td>
                <td className="benchmark-family">{[item.split, item.family].filter(Boolean).join(' / ') || '—'}</td>
                <td><CaseStatus item={item} /></td>
                <td>{latencyLabel(item.latency_ms)}</td>
              </tr>
              {expanded === item.case_id && <tr><td className="explanation-cell" colSpan={5}><CaseDetails item={item} /></td></tr>}
            </Fragment>
          ))}</tbody>
        </table>
      </div>
    </section>
  );
}

export function BenchmarkPage() {
  const [refresh, setRefresh] = useState(0);
  const { data, error } = useBenchmarkData('/api/benchmarks', refresh);
  const [selected, setSelected] = useState(null);
  const runs = data?.runs ?? [];
  const active = runs.find((run) => run.id === selected) ?? runs[0];
  return (
    <>
      <header className="page-heading monitor-heading">
        <div><h1>Benchmark</h1><p>Review saved LLM explanations against the Gold reference for each case.</p></div>
        <div className="filters benchmark-controls">
          {runs.length > 0 && (
            <label>
              Benchmark run
              <select value={active.id} onChange={(event) => setSelected(event.target.value)}>
                {runs.map((run) => (
                  <option value={run.id} key={run.id}>
                    {promptLabel(run.prompt_source)} · {dateFormat.format(new Date(run.started_at))}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button type="button" className="stream-toggle" onClick={() => setRefresh(refresh + 1)}>Refresh runs</button>
        </div>
      </header>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">Loading benchmark runs…</p>}
      {data && !active && <p>No saved benchmark runs are available.</p>}
      {active && <RunResults key={active.id} runId={active.id} refresh={refresh} />}
    </>
  );
}
