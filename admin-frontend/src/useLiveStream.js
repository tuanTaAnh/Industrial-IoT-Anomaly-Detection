import { useEffect, useState } from 'react';

const MAX_EVENTS = 100;

/** Subscribe to the live stream and retain the latest 100 rows. */
export function useLiveStream() {
  const [status, setStatus] = useState('connecting');
  const [events, setEvents] = useState([]);

  useEffect(() => {
    let socket;
    let retry;
    let disposed = false;

    /** Open the same-origin socket and retry after a disconnect. */
    function connect() {
      const url = new URL('/ws', window.location.href);
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
      socket = new WebSocket(url);
      socket.onopen = () => setStatus('connected');
      socket.onmessage = (message) => {
        try {
          const event = JSON.parse(message.data);
          if (event?.payload?.event_id && ['sensor', 'alert'].includes(event.type)) {
            setEvents((current) => [event, ...current].slice(0, MAX_EVENTS));
          }
        } catch (error) {
          console.warn('Bỏ qua sự kiện WebSocket không hợp lệ', error);
        }
      };
      socket.onclose = () => {
        if (disposed) return;
        setStatus('reconnecting');
        retry = window.setTimeout(connect, 2000);
      };
    }

    connect();
    return () => {
      disposed = true;
      window.clearTimeout(retry);
      socket.onopen = null;
      socket.onmessage = null;
      socket.onclose = null;
      socket.close();
    };
  }, []);

  return { status, events };
}
