import React from 'react';
import { ExplanationDetails } from './ExplanationDetails.jsx';
import { IncidentEvidence } from './IncidentEvidence.jsx';
import { ticketHref } from './ticketRoutes.js';
import { formatMeasurement, formatTime } from './utils/formatters.js';

const STATUS_LABELS = {
  pending: 'LLM explanation in progress',
  ready: 'Explanation ready',
  failed: 'Explanation unavailable',
};

/** Show the current explanation status for a simulated ticket. */
function TicketStatus({ result, announce = false }) {
  const status = result?.status ?? 'pending';
  return (
    <span className={`ticket-state ticket-state--${status}`} role={announce ? 'status' : undefined}>
      {STATUS_LABELS[status]}
    </span>
  );
}

/** Display the original sensor reading and any explanation received for it. */
function TicketDetails({ alert, result }) {
  return (
    <>
      <header className="page-heading">
        <a className="ticket-back" href="#tickets">‹ All tickets</a>
        <h1>Ticket · {alert.machine_id}</h1>
        <p>{alert.fault_label || 'Unclassified'} · Simulated alert at {formatTime(alert.timestamp)}</p>
      </header>
      <section className="log-panel ticket-panel" aria-label="Ticket details">
        <div className="ticket-panel-heading">
          <h2>Readings at detection</h2>
          <TicketStatus result={result} announce />
        </div>
        <dl className="ticket-readings">
          <div><dt>Vibration</dt><dd>{formatMeasurement(alert.vibration_rms_mm_s, ' mm/s')}</dd></div>
          <div><dt>Motor speed</dt><dd>{formatMeasurement(alert.motor_rpm, ' RPM')}</dd></div>
          <div><dt>Load</dt><dd>{formatMeasurement(alert.load_pct, '%')}</dd></div>
          <div><dt>Sample ID</dt><dd className="reference" title={alert.sensor_event_id}>
            {alert.sensor_event_id?.slice(0, 8) ?? '—'}
          </dd></div>
        </dl>
        {result?.status === 'ready' && (
          <div className="ticket-explanation">
            <div className="ticket-explanation-toolbar"><IncidentEvidence key={alert.event_id} incidentId={alert.event_id} /></div>
            <ExplanationDetails result={result} />
          </div>
        )}
      </section>
    </>
  );
}

/** Show recent tickets or the ticket selected in the URL. */
export function TicketPage({ tickets, explanations, selected, detailRequested }) {
  if (selected) return <TicketDetails alert={selected.alert} result={explanations.get(selected.alert.event_id)} />;

  return (
    <>
      <header className="page-heading">
        <h1>Tickets</h1>
        <p>Alerts recorded in this monitoring session.</p>
      </header>
      <section className="log-panel ticket-panel" aria-label="Ticket list">
        {detailRequested && <p className="ticket-empty">This ticket is unavailable in the current session.</p>}
        {tickets.length === 0 ? <p className="ticket-empty">No alerts yet.</p> : (
          <ul className="ticket-list">
            {tickets.map(({ alert, unread }) => (
              <li key={alert.event_id}>
                <a href={ticketHref(alert.event_id)}>
                  <div>
                    <strong>{alert.machine_id}</strong>
                    <span className="ticket-list-time">{alert.fault_label || 'Unclassified'}</span>
                    <span className="ticket-list-time">{formatTime(alert.timestamp)}</span>
                    {unread && <span className="ticket-new">New</span>}
                  </div>
                  <TicketStatus result={explanations.get(alert.event_id)} />
                </a>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
