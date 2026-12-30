const fs = require('node:fs')
const path = require('node:path')
const { spawn, execFileSync } = require('node:child_process')
const { Readable } = require('node:stream')
const { pipeline } = require('node:stream/promises')
const { once } = require('node:events')
const { project } = require('./render.cjs')

async function encode(p, output, from = 0, to = p.duration, sound = true, lossless = false) {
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
  // A proof pair must differ only in the selected controls. Interframe
  // compression otherwise contaminates protected skin and fine line work.
  if (lossless && (sound || path.extname(output)!=='.mkv'))
    throw Error('Use --lossless only with render.cjs and a .mkv proof file')
  const codec = lossless ? ['-c:v','ffv1','-pix_fmt','bgr0','-f','matroska'] :
    ['-c:v','libx264','-pix_fmt','yuv420p','-crf','16','-movflags','+faststart','-f','mp4']
  args.push('-map_metadata','-1',...codec,path.resolve(output))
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
    const {values,positionals} = require('node:util').parseArgs({
      allowPositionals:true, options:{'no-hit':{type:'boolean'}, 'no-text':{type:'boolean'},
        'freeze-png':{type:'boolean'},lossless:{type:'boolean'},solo:{type:'boolean'},pilot:{type:'string'},trace:{type:'string'},freeze:{type:'string',multiple:true}}
    })
    const [file,out] = positionals
    let [, ,from,to] = positionals
    if (!file || !out || positionals.length>4)
      throw Error('Usage: timeline.json output.mp4 [fromSeconds toSeconds] [--pilot plan-review.json] [--no-hit] [--no-text] [--solo] [--freeze id] [--freeze-png] [--lossless] [--trace new.json]')
    if (values.pilot) {
      if (from!==undefined) throw Error('Choose --pilot or a time range')
      const {pilot,planSha256} = JSON.parse(fs.readFileSync(values.pilot,'utf8')).direction
      if (planSha256 && require('node:crypto').createHash('sha256').update(fs.readFileSync(file)).digest('hex')!==planSha256)
        throw Error('Pilot report does not match this timeline. Rerun storyboard-lint.py')
      from = pilot.startSeconds
      to = pilot.endSeconds
    }
    const trace = values.trace ? {} : null
    if (trace && (from !== undefined || fs.existsSync(values.trace) || path.resolve(values.trace)===path.resolve(out)))
      throw Error('Use --trace with a full export and new separate path')
    const fps = JSON.parse(fs.readFileSync(file,'utf8')).fps
    const range = from===undefined ? null : [Math.round(Number(from)*fps),to===undefined?Infinity:Math.ceil(Number(to)*fps-1e-9)]
    const p = await project(file, {range,auditLyrics:sound,noHit:values['no-hit'],solo:values.solo,noText:values['no-text'],
      freeze:values.freeze,freezePNG:values["freeze-png"],trace})
    await encode(p, out, Number(from ?? 0), Number(to ?? p.duration), sound, values.lossless)
    if (trace) {
      const hash = require('node:crypto').createHash('sha256')
      for await (const buf of fs.createReadStream(out)) hash.update(buf)
      trace.videoSha256 = hash.digest('hex')
      fs.writeFileSync(values.trace,JSON.stringify(trace),{flag:'wx'})
    }
  } catch (e) {
    console.error(e.message)
    process.exitCode = 1
  }
}
module.exports = { main, encode }
if (require.main === module) main(true)
