// Independent from cuts. Timings are clip seconds, including after seeking.
const J = require('../vendor/jizura/motion.cjs')
const { GlobalFonts } = require('@napi-rs/canvas')
const path = require('node:path')
const fs = require('node:fs')
const modes = {
  enter: ['cut', 'pop', 'drop', 'spin', 'type', 'glide', 'blur'],
  hold: ['still', 'wave', 'breathe', 'drift'],
  exit: ['cut', 'shrink', 'scatter', 'fade', 'blur'],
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
      enter: 'glide',
      hold: 'still',
      exit: 'fade',
      layer: 'front',
      x: 0.5,
      y: portrait ? 0.73 : 0.82,
      size: 0.1,
      color: p.colors?.[1] ?? '#ffffff',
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
    const family = row.font ?? font
    if (row.font !== undefined && !families.includes(row.font)) throw Error('Font unavailable: ' + row.font)
    if (!family && /[\u3000-\u9fff]/u.test(row.text)) throw Error('Specify a local CJK font or fontFile')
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
    const focus = a.focus
    if (focus !== undefined) {
      if (!focus || !row.tokens || !Number.isInteger(focus.index) || focus.index<0 || focus.index>=glyphs.length ||
          (focus.color!==undefined && !/^#[0-9a-f]{6}$/i.test(focus.color)) ||
          (focus.scale!==undefined && !(Number.isFinite(focus.scale) && focus.scale>0 && focus.scale<=3)) ||
          (focus.at!==undefined && !(Number.isFinite(focus.at) &&
            focus.at >= (row.onsets?.[focus.index]??row.at) && focus.at<row.end)))
        throw Error('Use focus.index with explicit tokens; verify color, scale and at')
    }
    if (a.amount !== undefined && !(Number.isFinite(a.amount) && a.amount >= 0 && a.amount <= 1))
      throw Error('Unexpected hold amount')
    if (a.blocks !== undefined && (a.vertical || !row.tokens || !Array.isArray(a.blocks) ||
        a.blocks.length !== glyphs.length || a.blocks.some(b => !Array.isArray(b) ||
        ![3,5].includes(b.length) || !b.every(Number.isFinite) || b[2]<=0 || b[2]>5)))
      throw Error('blocks: one [x,y,scale] or [x,y,scale,fromX,fromY] per horizontal token')
    if (a.vertical && glyphs.some(g=>[...new Intl.Segmenter('zh',{granularity:'grapheme'}).segment(g)].length>1))
      throw Error('Use one grapheme per vertical token')
    if (a.tracking!==undefined && !(Number.isFinite(a.tracking) && a.tracking>=0 && a.tracking<=2))
      throw Error('Invalid tracking')
    const dur = row.end - row.at
    const inDur = a.inDur ?? Math.min(0.5, dur * 0.4)
    const outDur = a.outDur ?? Math.min(0.25, dur * 0.25)
    if (![inDur, outDur].every((v) => Number.isFinite(v) && v > 0) || inDur + outDur > dur + 1e-7)
      throw Error('Text easing exceeds cue')
    return [{ ...a, static:mode==='static', font: family || 'sans-serif', glyphs, id, dur, inDur, outDur }]
  })
  if (required && mode !== 'static' && !compiled.some((a) =>
    a.enter !== 'cut' || (a.hold !== 'still' && a.amount !== 0) || a.exit !== 'cut' ||
    a.onsets?.some((time) => time > a.onsets[0]) || (a.focus?.at !== undefined && a.focus?.scale !== 1)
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
      x: 0, seed: a.id + 1,
      charFns: [],
      _m: { lay: { N: a.glyphs.length } },
    }
    if (a.enter !== 'glide') J.ENTER[a.enter].apply(env, it, J.clamp(lt / a.inDur), a)
    env.fx.motion = a.amount ?? 1
    J.HOLD[a.hold].apply(env, it, env.fx.motion, a)
    if (a.exit === 'fade') it.alpha = (it.alpha ?? 1) * (1 - J.smooth(a.end - a.outDur, a.end, t))
    else J.EXIT[a.exit].apply(env, it, J.clamp((t - a.end + a.outDur) / a.outDur), a)
    if (it.blur > .01) c.filter = 'blur(' + (it.blur * Math.min(w,h)/1080) + 'px)'
    const fn = J.combineChar(it.charFns)
    c.font = (a.weight ?? 'bold') + ' ' + it.size + 'px "' + a.font + '"'
    c.textAlign = 'center'
    c.textBaseline = 'middle'
    const accent = a.focus
    const sizeAt = i => accent?.index===i ? (accent.scale??1.2) : 1
    // Reserve maximum advance up front. Revealing a word won't shift its neighbours.
    const widths = a.glyphs.map((g,i) => (a.vertical?it.size:c.measureText(g).width)*sizeAt(i))
    const gap = it.size * ((a.tracking??.045) + (it.track || 0))
    const total = widths.reduce((x, y) => x + y, 0) + gap * (widths.length - 1)
    const space = a.vertical ? h*Math.min(a.y,1-a.y) : w*Math.min(a.x,1-a.x)
    let fit = Math.min(1, Math.min((a.vertical?h:w)*.87, Math.max(1,2*space*.96)) / Math.max(1,total))
    const originX = (a.x - .5) * w + it.x, originY = (a.y - .5) * h
    if (a.blocks) {
      // Reserve the bounds of *all* final words before the first one appears.
      fit = 1
      a.blocks.forEach(([x,y,z],i) => {
        const rx=widths[i]*z/2, ry=it.size*sizeAt(i)*z*.57
        for (const sign of [-1,1]) {
          fit = Math.min(fit, (w*.49-sign*originX)/Math.max(1,rx+sign*x*it.size),
                              (h*.49-sign*originY)/Math.max(1,ry+sign*y*it.size))
        }
      })
      if (fit <= 0) throw Error('Block anchor outside safe area: ' + a.id)
    }
    c.translate(originX, originY)
    c.scale(fit, fit)
    let x = -total / 2
    a.glyphs.forEach((g, i) => {
      const tr = fn?.(i, g, widths.length) || {}
      const center = x + widths[i] / 2
      x += widths[i] + gap
      if (tr.hide || (a.onsets && t < a.onsets[i])) return
      const chosen = i === accent?.index
      const step = chosen && accent.at!==undefined && !a.static
        ? J.smooth(accent.at, Math.min(a.end,accent.at+.18),t) : 1
      const b = a.blocks?.[i]
      const reveal = a.enter==='glide' ? J.clamp((t-(a.onsets?.[i]??a.at))/a.inDur) : 1
      const ease = 1-J.E.outCubic(reveal)
      const factor = J.lerp(1,sizeAt(i),step)*(b?.[2]??1)
      const dx = (b ? b[0]*it.size : a.vertical?0:center)+(tr.dx||0)+ease*(b?.[3]??0)*it.size
      const dy = (b ? b[1]*it.size : a.vertical?center:0)+(tr.dy||0)+ease*(b?.[4]??.36)*it.size
      const sx = factor*(tr.s??1)*(tr.sx??1), sy = factor*(tr.s??1)*(tr.sy??1)
      c.save()
      c.translate(dx,dy)
      c.rotate((tr.rot || 0) * J.DEG)
      c.scale(sx,sy)
      c.globalAlpha = J.clamp((it.alpha ?? 1) * (tr.a ?? 1) * J.smooth(0,.8,reveal))
      const ink = chosen && accent.color ? accent.color : a.color
      c.fillStyle = ink
      if (a.outline) {
        c.lineJoin = 'round'
        c.strokeStyle = a.outline
        c.lineWidth = it.size * 0.1
        c.strokeText(g, 0, 0)
      }
      c.fillText(g, 0, 0)
      if (record)
        record({...a,color:ink}, i, g, [
          originX + fit * dx,
          -originY - fit * dy,
          -(tr.rot || 0) * J.DEG,
          fit * it.size * sx,
          fit * it.size * sy,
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
  if (![w,h].every(x => Number.isInteger(x) && x>0) ||
      ![fps,p.duration].every(x => Number.isFinite(x) && x>0)) throw Error('Invalid text canvas or timebase')
  const frames = Math.ceil(fps*p.duration-1e-9)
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
          tracks.set(key, { text: g, layer, color: a.color, outline: a.outline, font: a.font,
            weight: a.weight ?? 'bold', cue:a.id+1, token:i, keys: [] })
        tracks.get(key).keys.push([f, ...values.map((v) => +v.toFixed(5))])
      })
  }
  fs.writeFileSync(out, JSON.stringify({ w, h, fps, frames, tracks: [...tracks.values()] }), { flag: 'wx' })
}
