// Only use the filtered observations. In particular, never retain a last-seen position.
export function radar(canvas, view) {
  const ctx = canvas.getContext('2d');
  const { length, width, goal_width } = view.rules;
  const scale = Math.min((canvas.width - 16) / length, (canvas.height - 12) / width);
  const x = (length * scale) / 2,
    y = (width * scale) / 2;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.save();
  ctx.translate(canvas.width / 2, canvas.height / 2);
  ctx.fillStyle = '#284938';
  ctx.fillRect(-x, -y, 2 * x, 2 * y);
  ctx.strokeStyle = '#86a692';
  ctx.lineWidth = 2;
  ctx.strokeRect(-x, -y, 2 * x, 2 * y);
  ctx.beginPath();
  ctx.moveTo(0, -y);
  ctx.lineTo(0, y);
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(0, 0, Math.min(length / 6, width / 6, 1.5) * scale, 0, 2 * Math.PI);
  ctx.stroke();
  for (const sign of [-1, 1]) {
    ctx.fillStyle = sign < 0 ? '#8ac4ff' : '#ffa09a';
    ctx.fillRect(sign * x - 2, (-goal_width * scale) / 2, 4, goal_width * scale);
  }
  function point([a, b], radius, color) {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(a * scale, -b * scale, radius, 0, 2 * Math.PI);
    ctx.fill();
  }
  for (const [id, robot] of Object.entries(view.robots))
    point(
      robot.q,
      id === view.seat ? 7 : 5,
      id === view.seat ? '#d5fa7c' : id.startsWith('blue') ? '#8ac4ff' : '#ffa09a',
    );
  if (view.ball) point(view.ball.q, 4, '#fff9db');
  ctx.restore();
}

export function chase(view) {
  const [x, y, , a, b, c, d] = view.robots[view.seat].q;
  const yaw = Math.atan2(2 * (a * d + b * c), 1 - 2 * (c * c + d * d));
  const dx = view.ball.q[0] - x,
    dy = view.ball.q[1] - y;
  const angle = Math.atan2(dy, dx) - yaw;
  const turn = Math.atan2(Math.sin(angle), Math.cos(angle));
  return [
    1.18 * Math.max(0, Math.cos(angle)),
    0.22 * Math.sin(angle),
    Math.max(-1, Math.min(1, turn * 2)),
  ];
}
