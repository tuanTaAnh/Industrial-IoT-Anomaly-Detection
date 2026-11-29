import React from 'react';
import { formatNumber, formatTime } from './utils/formatters.js';

/** Show sensor values or a simulated alert with its source reading ID. */
function LogRow({ event }) {
  const { type, payload } = event;
  const alert = type === 'alert';
  const reference = payload.sensor_event_id ?? payload.event_id;
  return (
    <tr className={alert ? 'alert-row' : undefined}>
      <td><time dateTime={payload.timestamp}>{formatTime(payload.timestamp)}</time></td>
      <td><span className="tag">{alert ? 'ALERT · Giả lập' : 'SENSOR'}</span></td>
      <td className="machine-id">{payload.machine_id}</td>
      <td>{formatNumber(payload.vibration_rms_mm_s)} mm/s</td>
      <td>{formatNumber(payload.motor_rpm)} RPM</td>
      <td>{formatNumber(payload.load_pct)}%</td>
      <td className="reference" title={reference}>{reference.slice(0, 8)}</td>
    </tr>
  );
}

/** Render the log and controls for the machine and event-type filters. */
export function EventLog({
  events, totalEvents, machines, machine, onMachineChange, eventType, onEventTypeChange,
}) {
  return (
    <section className="log-panel" aria-labelledby="log-heading">
      <div className="panel-heading">
        <div>
          <h2 id="log-heading">Nhật ký cảm biến</h2>
          <p>{events.length} / {totalEvents} sự kiện · Mới nhất trước</p>
        </div>
        <div className="filters">
          <label>
            Máy
            <select value={machine} onChange={(event) => onMachineChange(event.target.value)}>
              <option value="">Tất cả máy</option>
              {machines.map((id) => <option key={id} value={id}>{id}</option>)}
            </select>
          </label>
          <label>
            Loại sự kiện
            <select value={eventType} onChange={(event) => onEventTypeChange(event.target.value)}>
              <option value="">Tất cả sự kiện</option>
              <option value="sensor">Cảm biến</option>
              <option value="alert">Cảnh báo</option>
            </select>
          </label>
        </div>
      </div>
      <div className="table-wrapper" tabIndex={0} role="region" aria-label="Bảng nhật ký cảm biến">
        <table>
          <thead><tr>
            <th scope="col">Thời gian</th><th scope="col">Loại</th><th scope="col">Máy</th>
            <th scope="col">Độ rung</th><th scope="col">Tốc độ</th><th scope="col">Tải</th>
            <th scope="col">Mã mẫu</th>
          </tr></thead>
          <tbody>
            {events.length === 0 && (
              <tr><td className="empty" colSpan="7">
                {totalEvents === 0 ? 'Đang chờ dữ liệu cảm biến…' : 'Không có sự kiện khớp bộ lọc.'}
              </td></tr>
            )}
            {events.map((event) => <LogRow key={event.payload.event_id} event={event} />)}
          </tbody>
        </table>
      </div>
    </section>
  );
}
