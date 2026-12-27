exports.rain = (c, { w, h, t, unit, colors: [, paper, , cool] }) => {
  for (let i = 1; i <= 180; i++) {
    const d = ((i % 7) + 1) / 7
    const y = (((t * (0.5 + d) + i * 0.3791) % 1) - 0.5) * h * 1.25
    const x = (((i * 0.6137) % 1) - 0.5) * w * 1.5 - 0.19 * y
    c.strokeStyle = i % 3 ? cool : paper
    c.globalAlpha = d * 0.75
    c.lineWidth = unit * (1 + 2 * d)
    c.beginPath()
    c.moveTo(x, y)
    c.lineTo(x - 10 * unit * d, y + 53 * unit * d)
    c.stroke()
  }
}
exports.ripples = (c, { w, h, beat, unit, colors: [, paper] }) => {
  for (let i = 0; i < 5; i++) {
    const d = ((((beat + i) % 5) + 5) % 5) / 5
    c.strokeStyle = paper
    c.globalAlpha = (1 - d) ** 2
    c.lineWidth = unit * 3
    c.beginPath()
    c.ellipse(0, 0.23 * h, d * w * 0.6, d * h * 0.16, 0, 0, 2 * Math.PI)
    c.stroke()
  }
}

// Graphic seascape. The tide inverts on alternating beats, and the reflection
// splits across the water. There is no frame translation or global scale.
exports.tide = (c, { w, h, unit, t, beat, localBeat, phase, energy, colors: [ink, paper, sun, sea] }) => {
  const ease = (x) => x * x * (3 - 2 * x)
  const lift = (Math.floor(beat) & 1 ? -1 : 1) * (1 - 2 * ease(Math.min(1, phase * 1.6)))
  const r = Math.min(w, h) * 0.16
  // Hold the sun still after its one reveal. Let the waves carry the pulse.
  const cy = h * (0.046 - 0.156 * ease(Math.min(1, Math.max(0, localBeat))))
  const horizon = 0.127 * h
  c.fillStyle = paper
  c.fillRect(-w / 2, -h / 2, w, h)
  c.translate(0, cy)
  for (let i = 0; i < 52; i++) {
    const a = (Math.PI * 2 * i) / 52 + 0.03 * t,
      len = r * (1.51 + 0.16 * lift + 0.28 * energy + 0.12 * Math.cos(i * 5))
    c.strokeStyle = ink
    c.lineWidth = (i % 4 ? 1.2 : 3) * unit
    c.beginPath()
    c.moveTo(Math.cos(a) * r * 1.16, Math.sin(a) * r * 1.16)
    c.lineTo(Math.cos(a) * len, Math.sin(a) * len)
    c.stroke()
  }
  c.fillStyle = sun
  c.beginPath()
  c.arc(0, 0, r, 0, 2 * Math.PI)
  c.fill()
  c.translate(0, -cy)
  // Fold the rays into a flock after the second beat.
  const release = Math.max(0, localBeat - 2)
  if (release > 0) {
    c.fillStyle = ink
    for (let j = 0; j < 11; j++) {
      const d = Math.max(0, release - j * 0.065)
      const x = w * d * (0.12 + 0.012 * Math.cos(j * 9))
      const y = cy - h * Math.sqrt(d) * (0.077 + 0.055 * Math.sin(j * 3.52))
      const size = unit * (10 + j) * ease(Math.min(1, d * 2))
      const wing = Math.sin(5 * d + j) * size * 0.46
      for (const side of [-1, 1]) {
        c.beginPath()
        c.moveTo(x, y)
        c.quadraticCurveTo(x + side * 0.36 * size, y - size * 0.37, x + side * size, y - wing)
        c.quadraticCurveTo(x + side * 0.42 * size, y - size * 0.21, x, y + size * 0.18)
        c.fill()
      }
    }
  }
  for (let j = 0; j < 32; j++) {
    const y = horizon + j * h * 0.014
    const wave = (x) =>
      y +
      (0.01 + 0.002 * j) * h * Math.sin(x * 9 + j * 0.21 + t * 2.4) +
      0.017 * h * Math.sin(x * 27 - j * 0.42 + t * 1.8) +
      lift * 0.055 * h * Math.sin(5 * x + 0.25 * j)
    c.beginPath()
    for (let k = -64; k <= 64; k++) c.lineTo((w * k) / 120, wave(k / 120))
    c.lineTo(w * 0.55, h)
    c.lineTo(-w * 0.55, h)
    c.closePath()
    c.fillStyle = j % 5 ? sea : ink
    c.fill()
    c.strokeStyle = j % 5 ? ink : paper
    c.lineWidth = unit * 1.3
    c.stroke()
    const dx = Math.sin(j * 10 + t) * r * 0.14,
      half = r * (1 - j / 34) * (0.65 + 0.3 * Math.cos(j * 3 + t * 2))
    c.beginPath()
    for (let k = -10; k <= 10; k++) {
      const x = dx + (half * k) / 10
      c.lineTo(x, wave(x / w) + unit * 3)
    }
    c.lineWidth = unit * 5
    c.strokeStyle = j % 4 ? sun : paper
    c.stroke()
  }
}
