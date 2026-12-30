const fs = require('node:fs')
const path = require('node:path')
const { createCanvas, loadImage } = require('@napi-rs/canvas')
const lyrics = require('./lyrics.cjs')
const { stage } = require('./stage.cjs')
const { openRig } = require('./png-rig.cjs')
const effects = Object.create(null)
for (const group of [
  'camera',
  'character',
  'environment',
  'flashback',
  'geometry',
  'impact',
  'particles',
  'transitions',
  'typography',
]) {
  Object.assign(effects, require('../effects/' + group + '/index.cjs'))
}

function validate(p) {
  const { width, height, fps, bpm, duration, colors, shots, start = 0 } = p
  if (![width, height].every((x) => Number.isInteger(x) && x >= 2 && x <= 8192 && x % 2 === 0))
    throw Error('width and height must be even integers in [2, 8192]')
  if (
    ![fps, bpm, duration].every((x) => Number.isFinite(x) && x > 0) ||
    !Number.isInteger(fps) ||
    !Number.isFinite(start) ||
    start < 0
  )
    throw Error('Use positive integer fps, positive bpm and duration, nonnegative start')
  if (!Array.isArray(colors) || colors.length !== 4 || !colors.every((x) => /^#[0-9a-f]{6}$/i.test(x)))
    throw Error('Set four #RRGGBB colors')
  if (!Array.isArray(shots) || shots[0]?.at !== 0) throw Error('First shot must start at 0')
  if (
    p.beats !== undefined &&
    (!Array.isArray(p.beats) ||
      p.beats.some((t, i) => !Number.isFinite(t) || t < 0 || t >= duration || (i && t <= p.beats[i - 1])))
  )
    throw Error('beats must increase in local seconds inside the excerpt')
  const frames = Math.ceil(duration * fps - 1e-9)
  if (
    p.energy !== undefined &&
    (!Array.isArray(p.energy) ||
      p.energy.length !== frames ||
      p.energy.some((v) => !Number.isFinite(v) || v < 0 || v > 1))
  )
    throw Error('One normalized energy value per frame')
  let prev = -1
  for (const shot of shots) {
    const f = Math.round(shot.at * fps)
    if (!Number.isFinite(shot.at) || shot.at >= duration || f <= prev || f >= frames)
      throw Error('Shot frames must increase and fit duration')
    if (!Array.isArray(shot.fx) || !shot.fx.every((id) => typeof id === 'string' && effects[id]))
      throw Error('Unknown effect or invalid fx at ' + shot.at)
    if (
      shot.bgFx !== undefined &&
      (!Array.isArray(shot.bgFx) ||
        !shot.bgFx.every(
          (id) =>
            typeof id === 'string' &&
            Object.hasOwn(effects, id) &&
            !['hit', 'push', 'enter', 'exit'].includes(id),
        ))
    )
      throw Error('Use registered drawing layers in bgFx at ' + shot.at)
    prev = f
  }
  return frames
}

// Piecewise beat position, independent of render order. The nearest measured
// interval carries the pickup/tail. Use BPM only if the grid is unavailable.
function beatAt(t, beats, bpm) {
  if (!beats?.length) return (t * bpm) / 60
  if (beats.length === 1) return ((t - beats[0]) * bpm) / 60
  let lo = 0,
    hi = beats.length - 1
  while (hi - lo > 1) {
    const mid = Math.floor((lo + hi) / 2)
    if (beats[mid] <= t) lo = mid
    else hi = mid
  }
  return lo + (t - beats[lo]) / (beats[hi] - beats[lo])
}

async function project(file, { noHit = false, solo = false, noText = false, auditLyrics = false, trace = null, freeze = [], freezePNG = false, range = null } = {}) {
  const p = JSON.parse(fs.readFileSync(file, 'utf8'))
  const frames = validate(p)
  require('./face-policy.cjs').checkFaces(p.shots)
  const permissions=await require('./motion-policy.cjs').reviewMotion(p.shots,path.dirname(file),{},true,false,p.fps,p.duration)
  if(permissions.issues.length)throw Error(permissions.issues.map(v=>v.message).join('\n'))
  const { width: w, height: h, fps, bpm, shots, colors, start = 0 } = p
  const cues = (noText || solo) && p.typography?.renderer === 'custom'
    ? [] : lyrics.compile(p, path.dirname(file))
  if (auditLyrics && !noText && !solo && p.lyricMode !== 'off') {
    if (p.hasVocals === undefined && !cues.length)
      throw Error('Listen to this excerpt and set hasVocals before exporting with audio')
    if (cues.length && p.lyricMode !== 'static') lyrics.audit(p, cues)
  }
  const resolve = (rel) => path.resolve(path.dirname(file), rel)
  const images = new Map()
  async function load(src) {
    if (!images.has(src)) images.set(src, await loadImage(fs.readFileSync(resolve(src))))
    return images.get(src)
  }
  for (const shot of shots) shot.frame = Math.round(shot.at * fps)
  const stages = [], controls = new Set()
  for (const [i,shot] of shots.entries()) {
    const length = (shots[i+1]?.frame ?? frames)-shot.frame
    if (range && (shot.frame+length<=range[0] || shot.frame>=range[1])) {
      stages.push(null)
      continue
    }
    if (shot.pngRig !== undefined && (typeof shot.pngRig!=='string' || !shot.pngRig || shot.image))
      throw Error('Use shot.pngRig for an actor and layers for other artwork. Remove shot.image at '+shot.at)
    if (shot.image) await load(shot.image)
    const rig = shot.pngRig ? await openRig(resolve(shot.pngRig),fps,length) : null
    if (rig) for (const id of rig.parts) controls.add(id)
    stages.push(await stage(shot, length, w, h, load, rig))
  }
  if (trace) {
    if (solo || noText || noHit || freeze.length || freezePNG) throw Error('Capture trace on the final render only')
    Object.assign(trace,{fps, start, frames, shots:{},
      planSha256:require('node:crypto').createHash('sha256').update(fs.readFileSync(file)).digest('hex')})
  }
  if (freezePNG && !controls.size) throw Error("No PNG rig in the requested range")
  for (const id of freeze)
    if (!controls.has(id) && !shots.some(s=>s.layers?.some(l=>l.id===id))) throw Error('Unknown freeze layer: '+id)
  const canvas = createCanvas(w, h)
  const c = canvas.getContext('2d')
  function draw(frame) {
    if (!Number.isInteger(frame) || frame < 0 || frame >= frames) throw Error('Frame outside timeline')
    const i = shots.findLastIndex((s) => s.frame <= frame)
    const shot = shots[i],
      end = shots[i + 1]?.frame ?? frames
    const t = frame / fps,
      beat = beatAt(t, p.beats, bpm)
    const s = {
      w,
      h,
      unit: Math.min(w / 1280, h / 720),
      shot,
      energy: p.energy?.[frame] ?? 0,
      colors,
      t,
      beat,
      phase: beat - Math.floor(beat),
      localBeat: beat - beatAt(shot.frame / fps, p.beats, bpm),
      local: (frame - shot.frame) / fps,
      progress: (frame - shot.frame) / (end - shot.frame),
      remaining: (end - frame - 1) / fps,
    }
    c.fillStyle = solo ? '#797979' : colors[0]
    c.fillRect(0, 0, w, h)
    c.save()
    c.translate(w / 2, h / 2)
    c.save()
    if (!solo) {
      for (const id of shot.fx) if (id === 'push' || (id === 'hit' && !noHit)) effects[id](c, s)
      for (const id of shot.bgFx ?? []) layer(id)
      if (!noText) lyrics.paint(c, cues, 'back', s)
    }
    const data = trace && stages[i] && (trace.shots[i+1] ??= {})
    if (stages[i]) stages[i](c,frame-shot.frame,{solo,trace:data,freeze,freezePNG})
    const image = images.get(shot.image)
    if (image) {
      const k = Math.max(w / image.width, h / image.height)
      c.drawImage(image, (-image.width * k) / 2, (-image.height * k) / 2, image.width * k, image.height * k)
    }
    function layer(id) {
      c.save()
      effects[id](c, s)
      c.restore()
    }
    if (!solo) for (const id of shot.fx) if (!['push', 'hit', 'enter', 'exit'].includes(id)) layer(id)
    c.restore()
    if (!solo && !noText) lyrics.paint(c, cues, 'front', s)
    if (!solo) for (const id of shot.fx) if (['enter', 'exit'].includes(id)) layer(id)
    c.restore()
    return canvas
  }
  return { w, h, fps, frames, start, duration: p.duration, audio: p.audio && resolve(p.audio), draw }
}
module.exports = { project, validate, effects, beatAt }
if (require.main === module) require('./export.cjs').main(false)
