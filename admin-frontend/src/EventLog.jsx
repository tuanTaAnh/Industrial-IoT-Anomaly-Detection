import React, { useState } from 'react';
import { ExplanationDetails } from './ExplanationDetails.jsx';
import { formatMeasurement, formatTime } from './utils/formatters.js';

/** Show sensor values or a simulated alert with its source reading ID. */
function LogRow({ event, result }) {
  const [expanded, setExpanded] = useState(false);
  const { type, payload } = event;
  const alert = type === 'alert';
  const reference = payload.sensor_event_id ?? payload.event_id;
  return (
    <>
    <tr className={alert ? 'alert-row' : undefined}>
      <td><time dateTime={payload.timestamp}>{formatTime(payload.timestamp)}</time></td>
      <td>
        <span className="tag">{alert ? 'ALERT · Simulated' : 'SENSOR'}</span>
        {alert && <span className="explanation-state">{payload.fault_label || 'Unclassified'}</span>}
        {alert && result?.status === 'ready' && (
          <button className="explanation-toggle" type="button" aria-expanded={expanded}
            aria-controls={`explanation-${payload.event_id}`} onClick={() => setExpanded(!expanded)}>
            {expanded ? 'Hide explanation' : 'View explanation'}
          </button>
        )}
        {alert && result?.status !== 'ready' && (
          <span className="explanation-state">
            {result?.status === 'failed' ? 'Explanation unavailable' : 'Awaiting explanation'}
          </span>
        )}
      </td>
      <td className="machine-id">{payload.machine_id}</td>
      <td>{formatMeasurement(payload.vibration_rms_mm_s, ' mm/s')}</td>
      <td>{formatMeasurement(payload.motor_rpm, ' RPM')}</td>
      <td>{formatMeasurement(payload.load_pct, '%')}</td>
      <td className="reference" title={reference}>{reference.slice(0, 8)}</td>
    </tr>
    {alert && result?.status === 'ready' && (
      <tr hidden={!expanded} id={`explanation-${payload.event_id}`}>
        <td className="explanation-cell" colSpan={7}><ExplanationDetails result={result} /></td>
      </tr>
    )}
    </>
  );
}

/** Render the log and controls for the machine and event-type filters. */
export function EventLog({
  events, explanations, totalEvents, machines, machine, onMachineChange, eventType, onEventTypeChange,
}) {
  return (
    <section className="log-panel" aria-labelledby="log-heading">
      <div className="panel-heading">
        <div>
          <h2 id="log-heading">Sensor event log</h2>
          <p>{events.length} / {totalEvents} {totalEvents === 1 ? 'event' : 'events'} · Newest first</p>
        </div>
        <div className="filters">
          <label>
            Machine
            <select value={machine} onChange={(event) => onMachineChange(event.target.value)}>
              <option value="">All machines</option>
              {machines.map((id) => <option key={id} value={id}>{id}</option>)}
            </select>
          </label>
          <label>
            Event type
            <select value={eventType} onChange={(event) => onEventTypeChange(event.target.value)}>
              <option value="">All events</option>
              <option value="sensor">Sensor reading</option>
              <option value="alert">Alert</option>
            </select>
          </label>
        </div>
      </div>
      <div className="table-wrapper" tabIndex={0} role="region" aria-label="Sensor event table">
        <table>
          <thead><tr>
            <th scope="col">Time</th><th scope="col">Type</th><th scope="col">Machine</th>
            <th scope="col">Vibration</th><th scope="col">Motor speed</th><th scope="col">Load</th>
            <th scope="col">Sample ID</th>
          </tr></thead>
          <tbody>
            {events.length === 0 && (
              <tr><td className="empty" colSpan="7">
                {totalEvents === 0 ? 'Waiting for sensor readings…' : 'No events match the filters.'}
              </td></tr>
            )}
            {events.map((event) => (
              <LogRow key={event.payload.event_id} event={event} result={explanations.get(event.payload.event_id)} />
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
