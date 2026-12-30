// One local queue, immutable jobs by content, one coordinator for project writes.
import fs from 'node:fs'
import path from 'node:path'
import { hostname } from 'node:os'
import { createHash, randomUUID } from 'node:crypto'
import { pathToFileURL, fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import cutout from './cutout.cjs'
import { createCanvas, loadImage } from '@napi-rs/canvas'
import faces from './face-policy.cjs'
import art from './art-budget.cjs'

const {
  values: v,
  positionals: [cmd],
} = parseArgs({
  allowPositionals: true,
  options: {
    ...Object.fromEntries(
      'project timeline cli dir intent ids worker jobs retries image clean python'
        .split(' ')
        .map((k) => [k, { type: 'string' }]),
    ),
    accept: { type: 'boolean' },
    replace: { type: 'boolean' },
  },
})
const check = (ok, msg) => {
  if (!ok) throw Error(msg)
}
const read = (f) => JSON.parse(fs.readFileSync(f, 'utf8'))
const hash = (x) => createHash('sha256').update(x).digest('hex')
const digest = (x) => hash(JSON.stringify(x))
const save = (file, data) => {
  const tmp = file + '.' + randomUUID()
  fs.writeFileSync(tmp, JSON.stringify(data, null, 2))
  fs.renameSync(tmp, file)
}
// Pin bundled art by content so a renamed copy cannot acquire a new role.
const sheetHash = '05e3b5cc6c717a1a9ae210c8d564a91bdab0e168a01b5b9845d2f94c8c39f02b'
const styleHashes = new Map([
  ['daylight', '496e4adcd83e548b1a1d38c68d843ace2351a8ab62282f74ba4e7f20a2c1aa36'],
  ['neutral', 'bde16076b04be2262539e7faefcb1f51af472deee98086b0cdc3bb96f1376016'],
  ['night', 'c0afb12444a9034281536ade02b85fc926ff99677b6e01ff3a14842514b1574a'],
])
const styleDir = fileURLToPath(new URL('../assets/style-references/', import.meta.url))

const ids = v.ids?.split(',')
const selected = (id) => !ids || ids.includes(id)
// Atomic hard-link acquisition: never leave an empty lock on interruption.
function acquire(lock) {
  const tmp = lock + '.' + randomUUID()
  save(tmp, { host: hostname(), pid: process.pid })
  try {
    fs.linkSync(tmp, lock)
  } finally {
    fs.unlinkSync(tmp)
  }
}
function unlock(lock) {
  const owner = read(lock)
  check(owner.host === hostname() && Number.isInteger(owner.pid) && owner.pid > 0, 'Cannot verify lock owner')
  try {
    process.kill(owner.pid, 0)
  } catch (e) {
    if (e.code === 'ESRCH') {
      fs.unlinkSync(lock)
      return
    }
    throw e
  }
  throw Error('Job still running')
}
async function snapshot() {
  if (v.timeline) {
    check(!v.project && !['apply', 'diff'].includes(cmd), 'Writeback requires CoPulse')
    const file = path.resolve(v.timeline),
      board = read(file)
    const absolute = (f) => path.resolve(path.dirname(file), f)
    board.characters ??= []
    board.lyrics ??= []
    for (const c of board.characters) c.refs = (c.refs || []).map(absolute)
    const rows = board.shots.map((s, i) => {
      check(!Array.isArray(s) && Number.isFinite(s.at), 'Local seconds required')
      if (s.layout) s.layout = absolute(s.layout)
      s.characterIds ??= []
      return { rowId: s.rowId || 'shot_' + (i + 1), outputPreview: s.image }
    })
    check(new Set(rows.map((r) => r.rowId)).size === rows.length, 'Duplicate rowId')
    return {
      state: { projectId: digest(file), revision: digest(board), rows, fps: board.fps },
      board, base: path.dirname(file),
      decisions: [],
    }
  }
  // Never load modules from the project being processed. Use a trusted CLI installation.
  const cli =
    v.cli ||
    process.env.COPULSE_CLI ||
    process.env.PATH.split(path.delimiter)
      .map((d) => path.join(d, 'copulse'))
      .find((f) => path.isAbsolute(f) && fs.existsSync(f))
  check(cli && v.project, 'Specify --project and a trusted CoPulse installation (--cli)')
  const module = (name) => import(pathToFileURL(path.join(path.dirname(fs.realpathSync(cli)), name)))
  const { Store } = await module('store.mjs')
  const { active } = await module('memory.mjs')
  const { storyboard } = await module('director.mjs')
  const db = new Store(v.project),
    state = db.load()
  const board = storyboard(db, state)
  const decisions = active(state)
  return { db, state, board, decisions }
}
// Each scope replaces the preceding one. An explicit text-only artBible must
// never reactivate a picture from a less specific scope or an older field.
function artInput(item) {
  return item.artBible ?? (item.styleMaster == null ? undefined : { styleMaster: item.styleMaster })
}
function describe(snapshot, intent, intentFile) {
  const { state, board, decisions } = snapshot
  const generating = ['plan','request','run'].includes(cmd)
  const mouth = faces.checkFaces(board.shots, generating ? 'generate' : 'inspect',
    i => cmd === 'plan' || selected(state.rows[i].rowId))
  return board.shots.map((s, i) => {
    const r = state.rows[i],
      id = r.rowId
    check(/^[\w-]+$/.test(id), 'invalid row ID')
    const rules = decisions.filter((d) => !d.rowId || d.rowId === id)
    const refs = []
    const fromPlan = snapshot.base ? (artInput(s) ?? artInput(board)) : (s.artBible ?? board.artBible)
    const art = fromPlan ?? artInput(intent)
    const cast = s.characterIds.map((cid) => {
      const c = board.characters.find((k) => k.id === cid)
      check(c, 'Unknown character ' + cid)
      const fallback = snapshot.base && !c.refs?.length && c.identityMaster != null
      if (fallback)
        check(typeof c.identityMaster === 'string' && /\.(png|jpeg|jpg|webp)$/i.test(c.identityMaster),
          'Specify an explicit local PNG, JPEG or WebP identityMaster for ' + cid)
      return {cid, c, images: fallback ? [path.resolve(snapshot.base, c.identityMaster)] : (c.refs ?? []), fallback}
    })
    if (s.layerBrief != null) check(typeof s.layerBrief === 'string' && s.layerBrief.trim(), 'Empty layerBrief for ' + id)
    // Foregrounds are isolated by construction. Leave scenic illustrations,
    // backgrounds and unmarked legacy scene jobs unchanged.
    const separate = s.motionDriver === 'pngRig' || s.pngRig || s.layers?.some(l=>l.role==='actor')
      || (s.artUse && s.expression && cast.length && !s.scene)
    const actorBacking = s.actorBacking ?? (separate ? 'transparent' : 'scene')
    check(['scene','transparent','green'].includes(actorBacking), 'actorBacking 需 transparent、green 或 scene')
    check(actorBacking==='scene' || faces.actor(s), '独立人物底色仅用于角色层')
    // Bundled styles are opt-in per drawing. Never inherit them from a project
    // or append them to an approved master or a text-only art direction.
    const defaults = art?.styleMaster != null || art?.textOnlyReason ? [] : (s.defaultStyleRefs ?? [])
    check(Array.isArray(defaults) && defaults.length <= 2 && new Set(defaults).size === defaults.length
      && defaults.every(key => styleHashes.has(key)), 'Invalid defaultStyleRefs for ' + id)
    check(!defaults.length || cast.length, 'Default styles require a character shot')
    // A fresh, full redraw must change the task when its geometry changes.
    // A blink, repair note or later reveal belongs to separate work.
    const plate = s.artUse && !s.artUse.fromRow ? {
      pose: s.poseId, view: s.artUse.view, contact: s.artUse.contact,
      costume: s.artUse.costume, style: s.style,
    } : null
    const labelled = actorBacking !== 'scene' || plate != null || s.expression != null || defaults.length > 0 || art != null || s.artBrief != null || s.layerBrief != null || cast.some(c => c.fallback)
    const add = (file, role, styleKey) => {
      const real = fs.realpathSync(file)
      check(!/(^|[\\/])assets[\\/]previews[\\/]/i.test(real), 'Chooser previews are not production references')
      check(!/(^|[\\/])assets[\\/]character-examples[\\/]/i.test(real), 'Character sheet examples are design-only')
      const sha = hash(fs.readFileSync(real))
      check(sha !== sheetHash, 'Character sheet examples are design-only')
      if (styleKey) {
        check(sha === styleHashes.get(styleKey), 'Unexpected default style image: ' + styleKey)
      } else {
        check(!real.startsWith(styleDir) && !Array.from(styleHashes.values()).includes(sha),
          'Bundled styles must use defaultStyleRefs')
      }
      if (labelled) {
        const same = refs.find((ref) => fs.realpathSync(ref.file) === real)
        if (same) {
          if (!same.roles.includes(role)) same.roles.push(role)
          return same.sha
        }
      }
      refs.push(labelled ? { file, sha, roles: [role] } : { file, sha })
      return sha
    }
    const people = cast.map(({cid,c,images}) => {
      const file = images[s.characterImageSelections?.[cid] ?? 0]
      if (labelled && images.length) check(file, 'Invalid identity reference for ' + cid)
      return { name: c.name, description: c.description, ref: file ? add(file, 'identity:' + cid) : null }
    })
    check(!defaults.includes('night') || people.every(person => person.ref),
      'Night style requires project identity images. Use neutral with night lighting for text-only characters.')
    for (const key of defaults) add(path.join(styleDir, key + '.png'), 'style', key)
    const { shotNotes, artBible, ...common } = intent
    let look
    if (art != null) {
      check(typeof art === 'object' && !Array.isArray(art), 'Expected an artBible object')
      const { styleMaster, line, shading, texture, composition, paletteBySection,
              allowedChanges = [], exclusions = [] } = art
      const palette = paletteBySection?.[s.section] ?? paletteBySection?.default
      check([line, shading, texture, composition, palette].every(a => a == null || typeof a === 'string')
        && [allowedChanges, exclusions].every(a => Array.isArray(a) && a.every(b => typeof b === 'string')),
        'Use text for look and section palettes, lists of text for allowedChanges and exclusions')
      let master = null
      if (styleMaster != null) {
        const dir = fromPlan ? snapshot.base : path.dirname(intentFile)
        check(dir && typeof styleMaster === 'string' && /\.(png|jpeg|jpg|webp)$/i.test(styleMaster),
          'Specify an explicit local PNG, JPEG or WebP styleMaster relative to its JSON')
        master = add(path.resolve(dir, styleMaster), 'style')
      }
      look = { master, line, shading, texture, composition, palette, allowedChanges, exclusions }
    }
    if (s.artBrief != null) check(typeof s.artBrief === 'string' && s.artBrief.trim(), 'Empty artBrief for ' + id)
    if (s.expression != null)
      check(typeof s.expression.visible === 'string' && s.expression.visible.trim(),
        'expression.visible must describe this drawing: ' + id)
    const direction = {
      ...common,
      note: shotNotes?.[id],
      decisions: rules.map(({ kind, text, task }) => ({ kind, text, task })),
    }
    const spec = {
      style: board.globalPrompt || plate?.style || board.style,
      ...(plate ? {plate} : {}),
      ...(actorBacking!=='scene' ? {actorBacking} : {}),
      frame: [board.width, board.height],
      scene: s.scene,
      note: s.note || s.action,
      concept: board.concept,
      motifState: s.state,
      performance: s.performance,
      ...(mouth[i] ? { mouthInstruction: mouth[i] } : {}),
      ...(s.expression ? { acting: s.expression.visible.trim() } : {}),
      ...(s.layerBrief != null ? { layerBrief: s.layerBrief } : {}),
      sceneAction: s.sceneAction,
      musicEvents: board.musicEvents?.filter(e=>{
        const f=Math.round(e.at*board.fps)+(e.offsetFrames??0)
        return f>=Math.round(s.at*board.fps) && f<Math.round((board.shots[i+1]?.at??board.duration)*board.fps)
      }),
      people,
      layout: s.layout ? add(s.layout, 'layout') : null,
      direction,
      ...(labelled ? { look, artBrief: s.artBrief, framing: s.framing, focus: s.focus,
        refs: refs.map(({ sha, roles }) => ({sha, roles})) } : {}),
    }
    const legacy = [
      spec.style,
      common.theme,
      ...(common.visualRules?.fixed || []),
      spec.scene,
      ...people.map((c) => [c.name, c.description].join(' ')),
      spec.note,
      spec.concept,
      spec.motifState,
      spec.sceneAction,
      ...(s.performance?.keys??[]).map(([f,pose])=>'F'+f+' '+pose),
      s.performance?.anchor && '保持对位 '+s.performance.anchor,
      ...(spec.musicEvents??[]).map(e=>e.sound+' → '+e.event),
      direction.note,
      ...(common.avoid || []).map((t) => '避免 ' + t),
      ...rules.map((d) => d.kind + ' ' + d.text),
    ]
    // A single frame must not show later revelations, camera instructions or every exposure.
    const still = [
      '单张原画，画幅 ' + spec.frame.join('×'),
      ...refs.map((r, i) => '图' + (i+1) + ' ' + (r.roles ?? []).map(role => {
        if (role === 'style' && defaults.length)
          return '仅取线条、发束组织和阴影画法。人物外形、发色、服装、配饰、构图与光色按本镜设定，不沿用图中人物或场景'
        if (role === 'style') return r.roles.length > 1 ? '同时对照画法' : '仅取画法，忽略原图的场景、动作和身份'
        if (role === 'layout') return r.roles.length > 1 ? '同时对照空间构图' : '仅取空间构图'
        const cid = role.slice(9)
        return (board.characters.find(c => c.id === cid)?.name || cid) + ' 的身份、比例、服装和左右'
      }).join('，')),
      ...(common.visualRules?.fixed || []),
      board.globalPrompt || (!look && !plate?.style && board.style),
      plate?.style && '本张画法 ' + plate.style,
      plate && '原画姿势 ' + plate.pose + '，视角 ' + plate.view + '，接触与遮挡 ' + plate.contact,
      plate?.costume && '本张服装 ' + plate.costume,
      ...people.map(c => [c.name,c.description].join(' ')),
      look?.line, look?.shading, look?.texture, look?.composition, look?.palette,
      ...(look?.allowedChanges ?? []).map(t => '可变 ' + t),
      ...[spec.framing, spec.focus, spec.scene, spec.artBrief || (!spec.acting && spec.note)].filter(x => typeof x === 'string'),
      // Only what the artist must draw. Private motivation, a later climax
      // and sound intensity do not specify the expression of this exposure.
      spec.acting && spec.acting !== spec.artBrief && '此帧人物表演 ' + spec.acting,
      spec.layerBrief && '构图与遮挡 ' + spec.layerBrief,
      actorBacking==='transparent' && '单独一层人物，轮廓和细发丝清楚，透明通道留空。场景只决定人物受光，画外无背景、投影或模拟透明的棋盘格。',
      actorBacking==='green' && '单独一层人物，均匀纯绿 #00ff00 整底，发隙同色，轮廓清楚。保持原定人物色，不加绿反光、渐变、投影、描边或背景图案。',
      spec.performance?.anchor && '保持对位 ' + spec.performance.anchor,
      ...[...(look?.exclusions || []), ...(common.avoid || [])].map(t => '避免 ' + t),
    ]
    const drawing = (labelled ? still : legacy).filter(Boolean).join('\n')
    if (generating) faces.checkPrompt(drawing,mouth[i],id)
    const prompt = [drawing, mouth[i]].filter(Boolean).join('\n')
    const key = digest(labelled ? [state.projectId, id, spec, prompt] : [state.projectId, id, spec])
    return {
      id,
      key,
      spec,
      prompt,
      refs,
      locked: rules.some((d) => d.kind === 'lock'),
      existing: !!r.outputPreview,
      at: s.at,
      end: board.shots[i + 1]?.at ?? board.duration,
      action: s.action,
      camera: s.camera,
    }
  })
}
async function verify(file, kind) {
  const b = fs.readFileSync(file)
  check(b.subarray(0, 8).toString('hex') === '89504e470d0a1a0a', 'Expected PNG')
  const im = await loadImage(b)
  check(im.width > 0 && im.height > 0, 'Invalid image')
  if (kind) {
    const c = createCanvas(im.width,im.height).getContext('2d')
    c.drawImage(im,0,0)
    cutout.prepare(c.getImageData(0,0,im.width,im.height),{mode:kind})
  }
  return hash(b)
}
async function main() {
  check(v.dir, 'Use --dir QUEUE')
  const dir = path.resolve(v.dir),
    manifest = path.join(dir, 'queue.json')
  if (cmd !== 'request') fs.mkdirSync(dir, { recursive: true })
  const snap = await snapshot()
  const { state, db } = snap
  check((v.timeline || Number.isSafeInteger(state.revision)) && state.projectId, 'Invalid project metadata')
  const prior = fs.existsSync(manifest) ? read(manifest) : null
  check(!prior || prior.projectId === state.projectId, 'Wrong project')
  const intentFile = v.intent ? path.resolve(v.intent) : prior?.intentFile
  const intent = intentFile ? read(intentFile) : {}
  if (intentFile)
    check(
      intent.theme &&
        Array.isArray(intent.emotionalArc) &&
        Array.isArray(intent.visualRules?.fixed) &&
        Array.isArray(intent.visualRules?.variable) &&
        Array.isArray(intent.motifs),
      'Invalid director brief',
    )
  const budget = art.budget(snap.board)
  const tasks = describe(snap, intent, intentFile)
  const byId = new Map(tasks.map(t => [t.id, t]))
  if (snap.base) {
    // A rig already has a character source. Never launch a fresh full pose
    // for it merely because the top-level image field was replaced by pngRig.
    for (const [i, t] of tasks.entries()) {
      const shot = snap.board.shots[i]
      if (!shot.artUse || shot.artUse.fromRow) continue
      const files = art.plateFiles(shot)
      for (const input of files) {
        check(fs.statSync(path.resolve(snap.base,input), {throwIfNoEntry:false})?.isFile(),
          t.id+' 已登记的主原画或绑定不存在，先核对 '+input)
      }
      if (files.length) {
        t.existing = true
        t.supplied = true
      }
    }
  }
  for (const use of budget.reuses) {
    const t = byId.get(use.id), source = byId.get(use.fromRow)
    check(t && source, 'Re-check reuse row identifiers')
    t.key = digest([t.key, use, source.key])
    t.reuse = use
    // Even a manually opened work packet must not contain a second image request.
    delete t.prompt
    t.refs = []
  }
  if (intent.shotNotes)
    check(
      Object.keys(intent.shotNotes).every((id) => tasks.some((t) => t.id === id)),
      'Detached director notes: reassign or archive before planning',
    )
  if (ids) check(ids.length && ids.every((id) => tasks.some((t) => t.id === id)), 'Unknown row')
  const folder = (t) => path.join(dir, t.key)
  const result = (t) => path.join(folder(t), 'art.png')
  const stateFile = (t) => path.join(folder(t), 'state.json')
  const status = (t) => {
    if (t.reuse) {
      const root = byId.get(t.reuse.fromRow)
      const state = status(root)
      return {status:'reuse', fromRow:root.id, via:t.reuse.via, sourceStatus:state.status,
        ...(state.status==='ready'?{source:result(root)}:root.existing?{existingSource:true}:{})}
    }
    const meta = fs.existsSync(stateFile(t)) ? read(stateFile(t)) : { status: t.supplied ? 'supplied' : 'pending', attempts: 0 }
    if (
      meta.status === 'ready' &&
      (!fs.existsSync(result(t)) || hash(fs.readFileSync(result(t))) !== meta.sha)
    )
      return { status: 'missing-or-modified', attempts: meta.attempts }
    return meta
  }
  const jobs = tasks.filter((t) => selected(t.id))
  if (['plan', 'request', 'run'].includes(cmd)) {
    const checked = new Set()
    const masters = new Set((snap.base ? snap.board.characters : [])
      .filter(c => !c.refs.length && c.identityMaster != null).map(c => 'identity:' + c.id))
    for (const t of cmd === 'plan' ? tasks : jobs) {
      for (const ref of t.refs) {
        if (!ref.roles?.some(role => role === 'style' || masters.has(role)) || checked.has(ref.sha)) continue
        const b = fs.readFileSync(ref.file)
        check(hash(b) === ref.sha, 'Reference changed during review')
        const header = b.subarray(0, 12).toString('hex')
        check(/^(89504e470d0a1a0a|ffd8ff|52494646.{8}57454250)/.test(header), 'Invalid production reference image header')
        const im = await loadImage(b)
        check(im.width > 0 && im.height > 0, 'Invalid production reference image')
        checked.add(ref.sha)
      }
    }
  }
  if (cmd === 'plan') {
    for (const [i, t] of tasks.entries()) {
      const sub = folder(t)
      fs.mkdirSync(sub, { recursive: true })
      save(path.join(sub, 'job.json'), t)
      const neighbors = tasks
        .slice(Math.max(0, i - 1), i + 2)
        .map(({ id, action, at, end, camera }) => ({ id, action, at, end, camera }))
      for (const role of ['art', 'scene', 'type', 'review']) {
        const work = path.join(sub, 'work', String(state.revision), role)
        fs.mkdirSync(work, { recursive: true })
        save(path.join(work, 'context.json'), {
          projectId: state.projectId,
          baseRevision: state.revision,
          sceneMode: snap.board.shots[i].sceneMode,
          sceneAction: snap.board.shots[i].sceneAction,
          accents: snap.board.shots[i].accents,
          typography: snap.board.typography?.cues?.filter((c) => c.at < t.end && c.end > t.at),
          id: t.id,
          role,
          writeOnly: work,
          input: t,
          neighbors,
          fps: state.fps,
          beats: snap.board.beats?.filter((b) => b >= t.at && b < t.end),
          lyrics: snap.board.lyrics.filter(([b]) => b >= t.at && b < t.end),
        })
      }
    }
    const queue = {
      projectId: state.projectId,
      baseRevision: state.revision,
      intentFile,
      rows: tasks.map((t) => ({ id: t.id, key: t.key })),
    }
    save(path.join(dir, 'art-budget.json'), budget)
    save(manifest, queue)
    return jobs.map((t) => ({
      id: t.id,
      job: path.join(folder(t), 'job.json'),
      status: status(t).status,
      ...(t.reuse ? {reuse:t.reuse} : {}),
      locked: t.locked,
      existing: t.existing,
      changed: !!prior && prior.rows.find((x) => x.id === t.id)?.key !== t.key,
    }))
  }
  check(
    prior &&
      prior.baseRevision === state.revision &&
      digest(prior.rows) === digest(tasks.map((t) => ({ id: t.id, key: t.key }))),
    'Stale queue. Review changes and re-plan.',
  )
  if (['request','attach','unlock'].includes(cmd) || (cmd==='run' && ids)) {
    const alias=jobs.find(t=>t.reuse)
    if(alias) throw Error(alias.id+' 复用 '+alias.reuse.fromRow+'。请从来源镜取主原画，本镜只独立合成或准备局部差分')
  }
  if (cmd === 'request') {
    check(ids?.length === 1, 'Select a single shot with --ids')
    const {prompt, refs, spec} = jobs[0]
    return {prompt, ...(spec.actorBacking ? {transparent_background:spec.actorBacking==='transparent'} : {}),
      ...(refs.length ? {referenced_image_paths: refs.map(r => r.file)} : {})}
  }
  const usable = jobs.filter((t) => !t.reuse && !t.locked && (!t.existing || (v.replace && ids)))
  if (cmd === 'unlock') {
    check(ids?.length === 1, 'Select one interrupted job')
    unlock(path.join(folder(jobs[0]), 'busy'))
    return { unlocked: jobs[0].id }
  }
  if (cmd === 'status')
    return jobs.map((t) => ({ id: t.id, ...status(t), locked: t.locked, existing: t.existing }))
  if (cmd === 'attach' || cmd === 'run') {
    const limit = Number(v.jobs ?? 1),
      retries = Number(v.retries ?? 0)
    check(
      Number.isInteger(limit) &&
        limit >= 1 &&
        limit <= 8 &&
        Number.isInteger(retries) &&
        retries >= 0 &&
        retries <= 3,
      'Check jobs/retries',
    )
    if (cmd === 'attach')
      check(ids?.length === 1 && usable.length === 1 && v.image, 'Select one unlocked row and --image')
    else
      check(
        v.worker && path.isAbsolute(v.worker) && fs.statSync(v.worker).isFile(),
        'Provide trusted absolute --worker executable',
      )
    const pending = usable.filter((t) => cmd === 'attach' || status(t).status !== 'ready')
    const reports = []
    async function consume() {
      while (pending.length) {
        const t = pending.shift(),
          sub = folder(t),
          lock = path.join(sub, 'busy')
        acquire(lock)
        try {
          if (cmd === 'run' && status(t).status === 'ready') continue
          let n = status(t).attempts
          for (let i = 0; i <= (cmd === 'attach' ? 0 : retries); i++) {
            const tmp = path.join(sub, randomUUID() + '.png')
            n++
            try {
              if (cmd === 'attach') fs.copyFileSync(v.image, tmp)
              else {
                // Construct worker data from current project, never execute strings from prompts.
                const input = tmp + '.json'
                save(input, t)
                try {
                  await promisify(execFile)(v.worker, [input, tmp], { timeout: 300000 })
                } finally {
                  fs.rmSync(input, { force: true })
                }
              }
              const sha = await verify(tmp,t.spec.actorBacking)
              fs.renameSync(tmp, result(t))
              save(stateFile(t), { status: 'ready', attempts: n, sha })
              break
            } catch (e) {
              fs.rmSync(tmp, { force: true })
              if (cmd === 'attach') throw e
              save(stateFile(t), { status: 'failed', attempts: n, error: String(e.code || (t.spec.actorBacking && e.message) || 'invalid output') })
            }
          }
          reports.push({ id: t.id, ...status(t) })
        } finally {
          fs.unlinkSync(lock)
        }
      }
    }
    await Promise.all(Array.from({ length: limit }, consume))
    if (reports.some((r) => r.status === 'failed')) process.exitCode = 1
    return reports
  }
  if (cmd === 'clean') {
    check(ids && ids.length === usable.length, 'Select unlocked source image IDs')
    const raw = usable.map((t) => {
      check(status(t).status === 'ready', 'Missing or changed result')
      return result(t)
    })
    check(v.clean, 'Specify a dedicated --clean directory')
    const py = v.python || 'python3'
    const { stdout } = await promisify(execFile)(py, [
      path.join(import.meta.dirname || path.dirname(fileURLToPath(import.meta.url)), 'prepare-art.py'),
      '--out',
      path.resolve(v.clean),
      ...(v.accept ? ['--accept'] : []),
      ...raw,
    ])
    const report = JSON.parse(stdout)
    report.sourceHashes = Object.fromEntries(usable.map((t) => [result(t), status(t).sha]))
    return report
  }
  if (cmd === 'diff' || cmd === 'apply') {
    check(
      ids && usable.length === ids.length,
      'Explicit unlocked --ids required. Existing pictures also need --replace.',
    )
    const clean = v.clean ? read(v.clean) : null
    if (clean) check(clean.status === 'ready', 'Review denoise sample first')
    const edits = []
    for (const t of usable) {
      const meta = status(t),
        raw = result(t)
      check(meta.status === 'ready' && (await verify(raw,t.spec.actorBacking)) === meta.sha, 'Missing or changed result')
      if (clean) check(clean.sourceHashes?.[raw] === meta.sha, 'Stale clean result')
      const file = clean ? clean.images[raw] : raw
      const sha = await verify(file,t.spec.actorBacking)
      edits.push({ id: t.id, file, sha })
    }
    if (cmd === 'diff') return { baseRevision: state.revision, edits }
    for (const { id, file, sha } of edits) {
      const r = state.rows.find((row) => row.rowId === id)
      const bytes = fs.readFileSync(file)
      check(hash(bytes) === sha, 'Changed output')
      if (r.outputPreview)
        r.outputHistory.unshift({
          preview: r.outputPreview,
          version: r.outputVersion,
          updatedAt: r.updatedAt,
          label: r.outputLabel,
        })
      Object.assign(r, {
        outputPreview: db.put(bytes, 'png'),
        outputVersion: (r.outputVersion || 0) + 1,
        outputStatus: 'done',
        outputError: '',
        updatedAt: new Date().toISOString(),
        outputLabel: 'MV Director',
      })
    }
    const next = db.commit(state, prior.baseRevision, 'mv-director')
    return { revision: next.revision, updated: edits.map((e) => e.id) }
  }
  throw Error('Choose plan / request / status / run / attach / clean / diff / apply / unlock')
}
main()
  .then((r) => console.log(JSON.stringify(r, null, 2)))
  .catch((e) => {
    console.error(e.message)
    process.exitCode = 2
  })
