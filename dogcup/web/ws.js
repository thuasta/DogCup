const version = 1;
const timeoutMs = 3000;

export function roomConnection({ receive, disconnected, report }) {
  const key = new URLSearchParams(location.hash.slice(1)).get('host') || '';
  let socket, handshake;
  const pending = [];

  function send(op, options = {}) {
    return new Promise((resolve, reject) => {
      if (socket?.readyState !== WebSocket.OPEN) return reject(new Error('连接中断'));
      socket.send(JSON.stringify({ op, ...options }));
      // Replies are FIFO, so a late reply cannot be skipped or matched to another request.
      const timer = setTimeout(() => close('球场响应超时'), timeoutMs);
      pending.push({ resolve, reject, timer });
    });
  }

  function close(reason, retry = true) {
    clearTimeout(handshake);
    socket.onopen = socket.onmessage = socket.onclose = null;
    socket.close();
    for (const job of pending.splice(0)) {
      clearTimeout(job.timer);
      job.reject(new Error(reason));
    }
    disconnected(reason, retry);
    if (retry) setTimeout(connect, 1300);
  }

  function connect() {
    socket = new WebSocket(`ws://${location.host}/ws`);
    handshake = setTimeout(() => close('球场连接超时'), timeoutMs);
    socket.onclose = () => close('球场已断开');
    socket.onopen = () => {
      clearTimeout(handshake);
      send('hello', { key }).catch(report);
    };
    socket.onmessage = (event) => {
      const reply = JSON.parse(event.data);
      if (reply.protocol_version !== undefined && reply.protocol_version !== version) {
        close('协议版本不兼容，请刷新页面', false);
        return;
      }
      const job = pending.shift();
      if (!job) return;
      clearTimeout(job.timer);
      if (reply.error) return job.reject(new Error(reply.error));
      job.resolve(reply);
      if (!reply.preview) receive(reply);
    };
  }

  connect();
  return send;
}
