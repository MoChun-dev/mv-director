exports.orbit = (c, { t, unit, phase, colors: [ink, paper, hot, cool] }) => {
  c.scale(unit, unit)
  c.rotate(-0.29 + 0.13 * Math.sin(t * 2))
  const radius = 169 + 9 * (1 - phase) ** 4
  // Draw the back and front halves on opposite sides of the planet layer.
  for (const front of [false, true]) {
    if (front) {
      c.save()
      c.beginPath()
      c.arc(0, 0, radius, 0, Math.PI * 2)
      c.fillStyle = hot
      c.fill()
      c.clip()
      c.fillStyle = ink
      for (let y = 0; y < radius; y += 12) c.fillRect(-200, y, 400, 1 + y / 17)
      c.restore()
    }
    for (let i = 0; i < 7; i++) {
      c.beginPath()
      const start = front ? 0 : Math.PI
      const a = 234 + i * 34,
        b = (58 + 8 * i) * (0.85 + 0.35 * Math.sin(t * 2))
      c.ellipse(0, 0, a, b, 0, start, start + Math.PI)
      c.strokeStyle = i === 1 ? cool : paper
      c.lineWidth = i === 1 ? 6 : 1.6
      c.stroke()
      const u = t * (2 + i * 0.3) + i * 2
      if (Math.sin(u) >= 0 === front) {
        c.fillStyle = i % 2 ? cool : paper
        c.beginPath()
        c.arc(a * Math.cos(u), b * Math.sin(u), i % 2 ? 10 : 5, 0, 2 * Math.PI)
        c.fill()
      }
    }
  }
}
exports.tunnel = (c, { w, h, t, beat, phase, colors: [, paper, hot, cool] }) => {
  for (let i = 0; i < 26; i++) {
    const z = (i + 1 - phase) / 26
    const r = (Math.min(w, h) * 0.115) / z
    c.save()
    c.rotate(t * 0.35 + z * 1.9)
    c.strokeStyle = [paper, hot, cool][(i + 27 - ((Math.floor(beat) % 3 + 3) % 3)) % 3]
    c.lineWidth = r * 0.028
    c.globalAlpha = 1 - z * 0.85
    c.strokeRect(-r, -r, 2 * r, 2 * r)
    c.restore()
  }
}
