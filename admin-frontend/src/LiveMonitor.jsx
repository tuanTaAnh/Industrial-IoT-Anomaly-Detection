import React, { useState } from 'react';
import { EventLog } from './EventLog.jsx';
import { MonitorSummary } from './MonitorSummary.jsx';
import { useLiveStream } from './useLiveStream.js';

const STATUS_LABEL = {
  connecting: 'Đang kết nối',
  connected: 'Đã kết nối',
  reconnecting: 'Đang kết nối lại',
};

/** Render the live workspace and filter its retained events locally. */
export function LiveMonitor() {
  const { status, events } = useLiveStream();
  const [machine, setMachine] = useState('');
  const [eventType, setEventType] = useState('');
  const machines = [...new Set(events.map(({ payload }) => payload.machine_id))].sort();
  const machineOptions = machine && !machines.includes(machine) ? [...machines, machine] : machines;
  const visibleEvents = events.filter(({ type, payload }) =>
    (!machine || payload.machine_id === machine) && (!eventType || type === eventType)
  );

  return (
    <div className="dashboard">
      <header className="topbar">
        <a className="brand" href="#monitor">
          <span className="brand-mark" aria-hidden="true">II</span>
          Industrial IoT
        </a>
        <span className={`status ${status}`} role="status">{STATUS_LABEL[status]}</span>
      </header>
      <aside className="sidebar">
        <nav aria-label="Điều hướng chính">
          <a className="nav-link" href="#monitor" aria-current="page">
            <span className="monitor-icon" aria-hidden="true" /> Monitor
          </a>
        </nav>
      </aside>
      <main id="monitor" className="workspace">
        <header className="page-heading">
          <h1>Live Monitor</h1>
          <p>Dữ liệu cảm biến và cảnh báo từ máy mô phỏng.</p>
        </header>
        <MonitorSummary events={events} machineCount={machines.length} machine={machine || machines[0]} />
        <EventLog
          events={visibleEvents}
          totalEvents={events.length}
          machines={machineOptions}
          machine={machine}
          onMachineChange={setMachine}
          eventType={eventType}
          onEventTypeChange={setEventType}
        />
      </main>
    </div>
  );
}
