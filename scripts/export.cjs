const fs = require('node:fs')
const path = require('node:path')
const { spawn, execFileSync } = require('node:child_process')
const { Readable } = require('node:stream')
const { pipeline } = require('node:stream/promises')
const { once } = require('node:events')
const { project } = require('./render.cjs')

async function encode(p, output, from = 0, to = p.duration, sound = true) {
  if (
    !(from >= 0 && from < to && to <= p.duration) ||
    Math.abs(Math.round(from * p.fps) - from * p.fps) > 1e-7
  )
    throw Error('Select an in-range interval starting on a frame boundary')
  const begin = Math.round(from * p.fps),
    end = Math.ceil(to * p.fps - 1e-9)
  const args = [
    '-v',
    'error',
    '-n',
    '-xerror',
    '-f',
    'rawvideo',
    '-pix_fmt',
    'rgba',
    '-s',
    p.w + 'x' + p.h,
    '-framerate',
    String(p.fps),
    '-i',
    'pipe:0',
  ]
  if (sound) {
    if (!p.audio || !fs.statSync(p.audio).isFile())
      throw Error('Set audio or use render.cjs for silent export')
    const seconds = Number(
      execFileSync(
        'ffprobe',
        [
          '-v',
          'error',
          '-select_streams',
          'a:0',
          '-show_entries',
          'stream=duration',
          '-of',
          'csv=p=0',
          p.audio,
        ],
        { encoding: 'utf8' },
      ).trim(),
    )
    if (Number.isFinite(seconds) && seconds + 0.01 < p.start + to) throw Error('Audio shorter than range')
    args.push(
      '-ss',
      String(p.start + from),
      '-t',
      String(to - from),
      '-i',
      p.audio,
      '-map',
      '0:v:0',
      '-map',
      '1:a:0',
      '-c:a',
      'aac',
      '-b:a',
      '192k',
    )
  }
  fs.mkdirSync(path.dirname(output), { recursive: true })
  if (fs.existsSync(output)) throw Error('Choose a new output file: ' + output)
  args.push(
    '-map_metadata',
    '-1',
    '-c:v',
    'libx264',
    '-pix_fmt',
    'yuv420p',
    '-crf',
    '16',
    '-movflags',
    '+faststart',
    '-f',
    'mp4',
    path.resolve(output),
  )
  const proc = spawn('ffmpeg', args, { stdio: ['pipe', 'ignore', 'inherit'] })
  function* pixels() {
    for (let i = begin; i < end; i++) yield Buffer.from(p.draw(i).data())
  }
  const [[code]] = await Promise.all([
    once(proc, 'close'),
    pipeline(Readable.from(pixels(), { highWaterMark: 1 }), proc.stdin),
  ])
  if (code !== 0) throw Error('FFmpeg failed, check the output before retrying')
  console.log(output, end - begin, 'frames')
}
async function main(sound) {
  try {
    const args = process.argv.slice(2)
    const [file, out, from, to] = args.filter((arg) => arg !== '--no-hit')
    if (!file || !out) throw Error('Usage: timeline.json output.mp4 [fromSeconds toSeconds] [--no-hit]')
    const p = await project(file, { noHit: args.includes('--no-hit') })
    await encode(p, out, Number(from ?? 0), Number(to ?? p.duration), sound)
  } catch (e) {
    console.error(e.message)
    process.exitCode = 1
  }
}
module.exports = { main, encode }
if (require.main === module) main(true)
