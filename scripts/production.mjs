// One local queue, immutable jobs by content, one coordinator for project writes.
import fs from 'node:fs'
import path from 'node:path'
import { hostname } from 'node:os'
import { createHash, randomUUID } from 'node:crypto'
import { pathToFileURL, fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { loadImage } from '@napi-rs/canvas'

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
      board,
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
function describe(snapshot, intent) {
  const { state, board, decisions } = snapshot
  return board.shots.map((s, i) => {
    const r = state.rows[i],
      id = r.rowId
    check(/^[\w-]+$/.test(id), 'invalid row ID')
    const rules = decisions.filter((d) => !d.rowId || d.rowId === id)
    const refs = []
    const add = (file) => {
      const sha = hash(fs.readFileSync(file))
      refs.push({ file, sha })
      return sha
    }
    const people = s.characterIds.map((cid) => {
      const c = board.characters.find((k) => k.id === cid)
      const file = c.refs[s.characterImageSelections?.[cid] ?? 0]
      return { name: c.name, description: c.description, ref: file ? add(file) : null }
    })
    const { shotNotes, ...common } = intent
    const direction = {
      ...common,
      note: shotNotes?.[id],
      decisions: rules.map(({ kind, text, task }) => ({ kind, text, task })),
    }
    const spec = {
      style: board.globalPrompt || board.style,
      frame: [board.width, board.height],
      scene: s.scene,
      note: s.note || s.action,
      people,
      layout: s.layout ? add(s.layout) : null,
      direction,
    }
    const key = digest([state.projectId, id, spec])
    const prompt = [
      spec.style,
      common.theme,
      ...(common.visualRules?.fixed || []),
      spec.scene,
      ...people.map((c) => [c.name, c.description].join(' ')),
      spec.note,
      direction.note,
      ...(common.avoid || []).map((t) => '避免 ' + t),
      ...rules.map((d) => d.kind + ' ' + d.text),
    ]
      .filter(Boolean)
      .join('\n')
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
async function verify(file) {
  const b = fs.readFileSync(file)
  check(b.subarray(0, 8).toString('hex') === '89504e470d0a1a0a', 'Expected PNG')
  const im = await loadImage(b)
  check(im.width > 0 && im.height > 0, 'Invalid image')
  return hash(b)
}
async function main() {
  check(v.dir, 'Use --dir QUEUE')
  const dir = path.resolve(v.dir),
    manifest = path.join(dir, 'queue.json')
  fs.mkdirSync(dir, { recursive: true })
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
  const tasks = describe(snap, intent)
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
    const meta = fs.existsSync(stateFile(t)) ? read(stateFile(t)) : { status: 'pending', attempts: 0 }
    if (
      meta.status === 'ready' &&
      (!fs.existsSync(result(t)) || hash(fs.readFileSync(result(t))) !== meta.sha)
    )
      return { status: 'missing-or-modified', attempts: meta.attempts }
    return meta
  }
  const jobs = tasks.filter((t) => selected(t.id))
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
    save(manifest, queue)
    return jobs.map((t) => ({
      id: t.id,
      job: path.join(folder(t), 'job.json'),
      status: status(t).status,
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
  const usable = jobs.filter((t) => !t.locked && (!t.existing || (v.replace && ids)))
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
              const sha = await verify(tmp)
              fs.renameSync(tmp, result(t))
              save(stateFile(t), { status: 'ready', attempts: n, sha })
              break
            } catch (e) {
              fs.rmSync(tmp, { force: true })
              if (cmd === 'attach') throw e
              save(stateFile(t), { status: 'failed', attempts: n, error: String(e.code || 'invalid output') })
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
      check(meta.status === 'ready' && (await verify(raw)) === meta.sha, 'Missing or changed result')
      if (clean) check(clean.sourceHashes?.[raw] === meta.sha, 'Stale clean result')
      const file = clean ? clean.images[raw] : raw
      const sha = await verify(file)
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
  throw Error('Choose plan / status / run / attach / clean / diff / apply / unlock')
}
main()
  .then((r) => console.log(JSON.stringify(r, null, 2)))
  .catch((e) => {
    console.error(e.message)
    process.exitCode = 2
  })
