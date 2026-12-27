// Independent from cuts. Timings are clip seconds, including after seeking.
const J = require('../vendor/jizura/motion.cjs')
const { GlobalFonts } = require('@napi-rs/canvas')
const path = require('node:path')
const fs = require('node:fs')
const modes = {
  enter: ['cut', 'pop', 'drop', 'spin', 'type'],
  hold: ['still', 'wave', 'breathe'],
  exit: ['cut', 'shrink', 'scatter'],
}
function compile(p, dir) {
  const mode = p.lyricMode
  if (mode !== undefined && !['dynamic', 'static', 'off'].includes(mode))
    throw Error('Invalid lyricMode')
  if (p.hasVocals !== undefined && typeof p.hasVocals !== 'boolean')
    throw Error('hasVocals must be a boolean')
  if (mode === 'off' || (p.hasVocals === false && !mode)) return []
  const required = p.hasVocals || mode || p.lyrics?.some((row) => row[1]?.trim())
  if (!p.typography && !required) return []
  const cfg = p.typography || {}
  const cues =
    cfg.cues ?? p.lyrics?.map(([at, text], i) => ({ at, text, end: p.lyrics[i + 1]?.[0] ?? p.duration }))
  if (!Array.isArray(cues) || (required && !cues.some((cue) => cue.text?.trim())))
    throw Error('Missing lyrics: provide non-empty typography.cues or timed lyrics')
  const families = GlobalFonts.families.map((f) => f.family)
  let font =
    cfg.font ??
    ['Hiragino Sans GB', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Heiti SC'].find((f) => families.includes(f))
  if (cfg.fontFile) {
    const file = path.resolve(dir, cfg.fontFile)
    font = 'MV' + J.sid(file)
    if (!fs.existsSync(file) || !GlobalFonts.registerFromPath(file, font)) throw Error('Cannot register font')
  } else if (font && !families.includes(font)) throw Error('Font unavailable: ' + font)
  const portrait = p.height > p.width
  const compiled = cues.flatMap((row, id) => {
    const a = {
      enter: 'pop',
      hold: 'still',
      exit: 'shrink',
      layer: 'front',
      x: 0.5,
      y: portrait ? 0.73 : 0.82,
      size: 0.1,
      color: p.colors[1],
      ...cfg,
      ...row,
    }
    if (
      typeof row.text !== 'string' ||
      !Number.isFinite(row.at) ||
      !Number.isFinite(row.end) ||
      !(0 <= row.at && row.at < row.end && row.end <= p.duration)
    )
      throw Error('Invalid text interval ' + id)
    if (!row.text.trim()) return []
    if (mode === 'static')
      Object.assign(a, { enter: 'cut', hold: 'still', exit: 'cut', onsets: undefined })
    for (const [key, ids] of Object.entries(modes))
      if (!ids.includes(a[key])) throw Error('Invalid ' + key + ' at cue ' + id)
    if (
      !['front', 'back'].includes(a.layer) ||
      ![a.x, a.y, a.size].every((v) => Number.isFinite(v) && v >= 0 && v <= 1) ||
      !a.size ||
      (a.outline && !/^#[0-9a-f]{6}$/i.test(a.outline)) ||
      !/^#[0-9a-f]{6}$/i.test(a.color)
    )
      throw Error('Invalid text layout ' + id)
    if (!font && /[\u3000-\u9fff]/u.test(row.text)) throw Error('Specify a local CJK font or fontFile')
    const glyphs =
      row.tokens ??
      [...new Intl.Segmenter('zh', { granularity: 'grapheme' }).segment(row.text)].map((x) => x.segment)
    if (
      !Array.isArray(glyphs) ||
      glyphs.some((g) => typeof g !== 'string' || !g) ||
      glyphs.join('') !== row.text
    )
      throw Error('tokens must preserve the exact text')
    if (
      row.onsets &&
      (!Array.isArray(row.onsets) ||
        row.onsets.length !== glyphs.length ||
        row.onsets.some(
          (v, i) => !Number.isFinite(v) || v < row.at || v >= row.end || (i && v < row.onsets[i - 1]),
        ))
    )
      throw Error('One ordered local onset per token')
    const dur = row.end - row.at
    const inDur = a.inDur ?? Math.min(0.5, dur * 0.4)
    const outDur = a.outDur ?? Math.min(0.25, dur * 0.25)
    if (![inDur, outDur].every((v) => Number.isFinite(v) && v > 0) || inDur + outDur > dur + 1e-7)
      throw Error('Text easing exceeds cue')
    return [{ ...a, font: font || 'sans-serif', glyphs, id, dur, inDur, outDur }]
  })
  if (required && mode !== 'static' && !compiled.some((a) =>
    a.enter !== 'cut' || a.hold !== 'still' || a.exit !== 'cut' ||
    a.onsets?.some((time) => time > a.onsets[0])
  )) throw Error('No lyric motion: add dynamics or specify lyricMode "static"')
  return compiled
}
function paint(c, cues, layer, s, record) {
  const { t, w, h } = s
  for (const a of cues) {
    if (a.layer !== layer || t < a.at || t >= a.end) continue
    c.save()
    const lt = t - a.at,
      env = { lt, W: w, H: h, fx: { motion: 1 } }
    const it = {
      size: Math.min(w, h) * a.size,
      seed: a.id + 1,
      charFns: [],
      _m: { lay: { N: a.glyphs.length } },
    }
    J.ENTER[a.enter].apply(env, it, J.clamp(lt / a.inDur), a)
    J.HOLD[a.hold].apply(env, it, 1, a)
    J.EXIT[a.exit].apply(env, it, J.clamp((t - a.end + a.outDur) / a.outDur), a)
    const fn = J.combineChar(it.charFns)
    c.font = 'bold ' + it.size + 'px "' + a.font + '"'
    c.textAlign = 'center'
    c.textBaseline = 'middle'
    const widths = a.glyphs.map((g) => c.measureText(g).width)
    const gap = it.size * (0.045 + (it.track || 0))
    const total = widths.reduce((x, y) => x + y, 0) + gap * (widths.length - 1)
    const fit = Math.min(1, (w * 0.87) / Math.max(1, total))
    c.translate((a.x - 0.5) * w, (a.y - 0.5) * h)
    c.scale(fit, fit)
    let x = -total / 2
    a.glyphs.forEach((g, i) => {
      const tr = fn?.(i, g, widths.length) || {}
      const center = x + widths[i] / 2
      x += widths[i] + gap
      if (tr.hide || (a.onsets && t < a.onsets[i])) return
      c.save()
      c.translate(center + (tr.dx || 0), tr.dy || 0)
      c.rotate((tr.rot || 0) * J.DEG)
      c.scale((tr.s ?? 1) * (tr.sx ?? 1), (tr.s ?? 1) * (tr.sy ?? 1))
      c.globalAlpha = J.clamp((it.alpha ?? 1) * (tr.a ?? 1))
      c.fillStyle = a.color
      if (a.outline) {
        c.lineJoin = 'round'
        c.strokeStyle = a.outline
        c.lineWidth = it.size * 0.1
        c.strokeText(g, 0, 0)
      }
      c.fillText(g, 0, 0)
      if (record)
        record(a, i, g, [
          (a.x - 0.5) * w + fit * (center + (tr.dx || 0)),
          (0.5 - a.y) * h - fit * (tr.dy || 0),
          -(tr.rot || 0) * J.DEG,
          fit * it.size * (tr.s ?? 1) * (tr.sx ?? 1),
          fit * it.size * (tr.s ?? 1) * (tr.sy ?? 1),
          c.globalAlpha,
        ])
      c.restore()
    })
    c.restore()
  }
}
module.exports = { compile, paint, modes }

// Bake evaluated type transforms into data, not an opaque movie.
if (require.main === module) {
  const [file, out] = process.argv.slice(2)
  const p = JSON.parse(fs.readFileSync(file, 'utf8'))
  const { width: w, height: h, fps } = p
  const frames = require('./render.cjs').validate(p)
  const cues = compile(p, path.dirname(file))
  if (!cues.length) throw Error('No visible text')
  const c = require('@napi-rs/canvas').createCanvas(w, h).getContext('2d')
  const tracks = new Map()
  for (let f = 0; f < frames; f++) {
    c.clearRect(0, 0, w, h)
    for (const layer of ['back', 'front'])
      paint(c, cues, layer, { w, h, t: f / fps }, (a, i, g, values) => {
        const key = a.id + '-' + i
        if (!tracks.has(key))
          tracks.set(key, { text: g, layer, color: a.color, outline: a.outline, font: a.font, keys: [] })
        tracks.get(key).keys.push([f, ...values.map((v) => +v.toFixed(5))])
      })
  }
  fs.writeFileSync(out, JSON.stringify({ w, h, fps, frames, tracks: [...tracks.values()] }), { flag: 'wx' })
}
