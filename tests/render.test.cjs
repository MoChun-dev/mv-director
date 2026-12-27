const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const { project, validate, effects } = require('../scripts/render.cjs')
const template = require('../assets/timeline-template.json')
const cues = require('../assets/storyboard-template.json')

test('cue table agrees with the demo', () => {
  assert.equal(validate(template), 240)
  assert.deepEqual(
    template.shots.map((s) => [s.at, s.text]),
    cues,
  )
})
test('reject typos, overlapping shots and non-encodable frames', () => {
  for (const patch of [
    { width: 721 },
    { fps: 0 },
    { start: -1 },
    { shots: [] },
    { shots: [{ at: 0, fx: ['toString'] }] },
    {
      shots: [
        { at: 0, fx: [] },
        { at: 0.001, fx: [] },
      ],
    },
    {
      shots: [
        { at: 0, fx: [] },
        { at: 8, fx: [] },
      ],
    },
  ])
    assert.throws(() => validate({ ...template, ...patch }))
})
test('seeking gives the same pixels as sequential playback', async () => {
  const p = await project('assets/timeline-template.json')
  const png = (i) => p.draw(i).toBuffer('image/png')
  const sample = [15, 59, 60, 85, 120, 132, 190]
  const expected = sample.map(png)
  for (let i = 0; i < p.frames; i++) {
    if (sample.includes(i)) assert.deepEqual(png(i), expected[sample.indexOf(i)])
    else p.draw(i)
  }
  assert.deepEqual(expected[1], expected[2]) // fully closed shutter on both cuts
  assert.throws(() => p.draw(240))
})
test('every effect renders and images resolve relative to the project', async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mv-test-'))
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }))
  const file = path.join(dir, 'timeline.json')
  const ids = Object.keys(effects)
  fs.copyFileSync('examples/mini-demo/preview.jpg', path.join(dir, 'still.jpg'))
  const shots = ids.map((id, i) => ({ at: i, fx: [id], text: 'Test', image: 'still.jpg' }))
  fs.writeFileSync(
    file,
    JSON.stringify({ ...template, width: 320, height: 180, shots, duration: shots.length }),
  )
  const p = await project(file)
  for (const shot of shots) assert.equal(p.draw(shot.at * p.fps).data().length, 320 * 180 * 4)
})
test('all local Markdown links resolve inside the distribution', () => {
  const root = path.resolve('.')
  function check(dir) {
    for (const item of fs.readdirSync(dir, { withFileTypes: true })) {
      if (['node_modules', 'build', '.git', '.venv'].includes(item.name)) continue
      const file = path.join(dir, item.name)
      if (item.isDirectory()) check(file)
      else if (item.name.endsWith('.md')) {
        for (const [, link] of fs.readFileSync(file, 'utf8').matchAll(/\]\(([^)\s]+)\)/g)) {
          if (/^https?:|^#/.test(link)) continue
          const dest = path.resolve(dir, link.split('#')[0])
          assert.ok(dest.startsWith(root + path.sep) && fs.existsSync(dest), file + ' -> ' + link)
        }
      }
    }
  }
  check(root)
})

test('beat markers support pickup, local changes, extrapolation and validation', () => {
  const { beatAt } = require('../scripts/render.cjs')
  const beats = [0.25, 0.75, 1.75]
  assert.equal(beatAt(0, beats, 120), -0.5)
  assert.equal(beatAt(0.75, beats, 120), 1)
  assert.equal(beatAt(1.25, beats, 120), 1.5)
  assert.equal(beatAt(2, beats, 120), 2.25)
  assert.equal(beatAt(1, [0.5], 120), 1)
  assert.equal(beatAt(1, [], 120), 2)
  for (const bad of [[0.5, 0.5], [0.8, 0.6], [-0.1], [8], [null]]) {
    assert.throws(() => validate({ ...template, beats: bad }))
  }
  for (const bad of ['hit', 'push', 'enter', 'exit', 'invalid']) {
    assert.throws(() => validate({ ...template, shots: [{ at: 0, fx: [], bgFx: [bad] }] }))
  }
})
test('a transparent foreground stays visible, disabling impact preserves other motion', async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mv-layer-'))
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }))
  const file = path.join(dir, 'plan.json')
  const actor = require('@napi-rs/canvas').createCanvas(320, 180)
  const c = actor.getContext('2d')
  c.fillStyle = '#ff00ff'
  c.fillRect(140, 70, 40, 40)
  fs.writeFileSync(path.join(dir, 'actor.png'), actor.toBuffer('image/png'))
  async function sample(fx, beats, noHit = false) {
    const shots = [{ at: 0, image: 'actor.png', bgFx: ['orbit'], fx }]
    fs.writeFileSync(file, JSON.stringify({ ...template, width: 320, height: 180, shots, beats }))
    const p = await project(file, { noHit })
    return [0, 15].map((f) => Buffer.from(p.draw(f).data()))
  }
  const a = await sample([], [0, 0.5, 1])
  const center = (320 * 90 + 160) * 4
  assert.deepEqual([...a[0].subarray(center, center + 4)], [255, 0, 255, 255])
  assert.notDeepEqual(a[1], (await sample([], [0, 0.6, 1.2]))[1])
  assert.notDeepEqual(a[0], (await sample(['hit'], [0, 0.5, 1]))[0])
  assert.deepEqual(a, await sample(['hit'], [0, 0.5, 1], true))
})

test('JIZURA honors text timing, shot-independent seeking, occlusion and portrait', async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mv-jz-'))
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }))
  const file = path.join(dir, 'plan.json')
  const canvas = require('@napi-rs/canvas').createCanvas(180, 320)
  const c = canvas.getContext('2d')
  c.fillStyle = 'red'
  c.fillRect(0, 0, 180, 320)
  fs.writeFileSync(path.join(dir, 'actor.png'), canvas.toBuffer('image/png'))
  const plan = {
    ...template,
    width: 180,
    height: 320,
    shots: [{ at: 0, image: 'actor.png', fx: [] }],
    typography: { cues: [{ at: 0.5, end: 2, text: 'Test', enter: 'pop', hold: 'wave', exit: 'scatter' }] },
  }
  async function frame(layer) {
    plan.typography.layer = layer
    fs.writeFileSync(file, JSON.stringify(plan))
    const p = await project(file)
    return (f) => Buffer.from(p.draw(f).data())
  }
  const front = await frame('front'),
    back = await frame('back')
  const before = front(0),
    during = front(24)
  assert.notDeepEqual(before, during)
  assert.deepEqual(back(24), before)
  assert.deepEqual(front(60), before)
  assert.deepEqual(during, front(24))
  plan.typography.cues[0].tokens = ['bad']
  await assert.rejects(frame('front'), /tokens/)
})

test('vocal lyrics render by default, move, clear and respect explicit overrides', async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mv-lyrics-'))
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }))
  const file = path.join(dir, 'plan.json')
  const plan = {
    ...template, width: 320, height: 180, fps: 24, duration: 2,
    shots: [{ at: 0, fx: [] }], energy: Array(48).fill(0),
    hasVocals: true, lyrics: [[0.25, 'Test'], [1.5, '']],
  }
  async function pixels(patch) {
    fs.writeFileSync(file, JSON.stringify({ ...plan, ...patch }))
    const p = await project(file)
    return (frame) => Buffer.from(p.draw(frame).data())
  }
  const auto = await pixels({})
  const blank = auto(0)
  assert.notDeepEqual(auto(9), auto(22))
  assert.notDeepEqual(auto(22), blank)
  assert.deepEqual(auto(36), blank)
  assert.deepEqual((await pixels({ hasVocals: undefined }))(22), auto(22))
  assert.deepEqual((await pixels({ hasVocals: false, lyrics: [] }))(22), blank)
  assert.deepEqual((await pixels({ lyricMode: 'off' }))(22), blank)
  const still = await pixels({ lyricMode: 'static' })
  assert.deepEqual(still(7), still(31))
  assert.notDeepEqual(still(7), blank)
  for (const patch of [{ lyrics: [] }, { lyrics: [[0, ' ']] }, { typography: { cues: [] } }])
    await assert.rejects(pixels(patch), /Missing lyrics/)
  await assert.rejects(pixels({ typography: { enter: 'cut', exit: 'cut' } }), /No lyric motion/)
})
