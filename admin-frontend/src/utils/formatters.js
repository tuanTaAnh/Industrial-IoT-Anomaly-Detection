const timeFormat = new Intl.DateTimeFormat('en-US', { timeStyle: 'medium', hourCycle: 'h23' });
const numberFormat = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 });

/** Format a telemetry timestamp in the viewer's local time zone. */
export function formatTime(timestamp) {
  return timeFormat.format(new Date(timestamp));
}

/** Format a sensor value using English number conventions. */
export function formatNumber(value) {
  return numberFormat.format(value);
}
