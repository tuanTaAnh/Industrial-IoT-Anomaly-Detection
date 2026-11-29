const timeFormat = new Intl.DateTimeFormat('vi-VN', { timeStyle: 'medium' });
const numberFormat = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 });

/** Format a telemetry timestamp in the viewer's local time zone. */
export function formatTime(timestamp) {
  return timeFormat.format(new Date(timestamp));
}

/** Format a sensor value using Vietnamese number conventions. */
export function formatNumber(value) {
  return numberFormat.format(value);
}
