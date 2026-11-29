import React from 'react';
import { formatNumber } from './utils/formatters.js';

/** Plot up to twelve recent readings from the machine shown on the card. */
function VibrationTrend({ readings, machine }) {
  if (readings.length === 0) return null;
  const max = Math.max(...readings, 1);
  return (
    <div className="trend" role="img" aria-label={`Độ rung gần đây của máy ${machine}, ${readings.length} mẫu`}>
      {readings.map((value, index) => (
        <span key={index} style={{ height: `${Math.max(3, value / max * 100)}%` }} />
      ))}
    </div>
  );
}

/** Summarize the live buffer and show recent vibration for one machine. */
export function MonitorSummary({ events, machineCount, machine }) {
  const sensors = events.filter(({ type }) => type === 'sensor');
  const recent = sensors
    .filter(({ payload }) => payload.machine_id === machine)
    .slice(0, 12)
    .map(({ payload }) => payload.vibration_rms_mm_s);
  const latest = recent[0];

  return (
    <section className="summary-grid" aria-label="Tóm tắt Monitor">
      <article className="metric metric--blue">
        <h2>Mẫu cảm biến</h2>
        <p className="metric-value">{formatNumber(sensors.length)}</p>
        <p className="metric-note">{formatNumber(machineCount)} máy trong log gần đây</p>
      </article>
      <article className="metric metric--teal">
        <h2>Độ rung mới nhất</h2>
        <p className="metric-value">{latest === undefined ? '—' : formatNumber(latest)} <span>mm/s</span></p>
        <p className="metric-note">{recent.length ? `Máy ${machine} · ${recent.length} mẫu gần đây` : 'Đang chờ số đo'}</p>
        <VibrationTrend readings={recent.reverse()} machine={machine} />
      </article>
      <article className="metric metric--red">
        <h2>Cảnh báo giả lập</h2>
        <p className="metric-value">{formatNumber(events.length - sensors.length)}</p>
        <p className="metric-note">Trong tối đa 100 sự kiện gần nhất</p>
      </article>
    </section>
  );
}
