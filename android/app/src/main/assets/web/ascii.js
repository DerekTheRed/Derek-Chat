// The animation from the login page. It's the frames in assets/rotation_ascii, drawn as text.
let frames = null;
// How big the window is without the keyboard. The animation stays that size, and the keyboard pushes it up
const room = { width: innerWidth, height: innerHeight, last: innerHeight };
addEventListener("resize", () => {
  const writing = /^(INPUT|TEXTAREA)$/.test(document.activeElement?.tagName);
  // Anything that isn't the keyboard, like turning the phone, really is a new size
  if (room.width !== innerWidth || innerHeight > room.height - 120 || innerHeight < room.last && !writing) Object.assign(room, { width: innerWidth, height: innerHeight });
  room.last = innerHeight;
});

async function load() {
  try {
    const meta = await (await fetch("/assets/rotation_ascii/meta.json")).json();
    const names = (await (await fetch("/list/rotation_ascii/frames")).json()).filter((name) => /^frame_.*\.ans$/.test(name)).sort();
    const fps = +meta.fps, cols = +meta.cols, rows = +meta.rows;
    if (!(Math.min(fps, cols, rows) > 0) || !names.length) return null;
    return { fps, cols, rows, names, ready: new Map() };
  } catch { return null; }
}

/** One frame as [row, column, color, text]. */
function parts(text) {
  const found = [];
  text.split(/\r?\n/).forEach((line, row) => {
    let column = 0, color = "#ffffff";
    for (const [, code, run] of line.matchAll(/\x1b\[([0-9;]*)m|([^\x1b]+)/g)) {
      if (run) { if (run.trim()) found.push([row, column, color, run]); column += run.length; }
      else if (code?.startsWith("38;2;")) color = `rgb(${code.split(";").slice(2, 5).map(Number).join(",")})`;
    }
  });
  return found;
}

export function asciiVideo() {
  const canvas = document.createElement("canvas");
  canvas.className = "video";
  const pen = canvas.getContext("2d");
  let last = -1, lost = 0;

  function draw() {
    if (!canvas.isConnected) { if (++lost > 120) return; } else lost = 0;  // it was put away
    requestAnimationFrame(draw);
    const width = canvas.clientWidth, height = canvas.clientHeight, covered = room.height - innerHeight;
    if (!frames || width < 40 || height < 40) return;
    // Going by the clock keeps the speed right
    const number = Math.floor(performance.now() / 1000 * frames.fps) % frames.names.length, ratio = devicePixelRatio;
    const resized = canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio);
    if (number === last && !resized) return;
    const frame = frames.ready.get(number);
    if (!frame) {
      if (frame === undefined) {
        frames.ready.set(number, null);
        fetch(`/assets/rotation_ascii/frames/${frames.names[number]}`).then((r) => r.text()).then((text) => frames.ready.set(number, parts(text))).catch(() => {});
      }
      return;
    }
    last = number;
    if (resized) { canvas.width = Math.round(width * ratio); canvas.height = Math.round(height * ratio); }
    pen.setTransform(1, 0, 0, 1, 0, 0);
    pen.clearRect(0, 0, canvas.width, canvas.height);
    pen.font = '13px "JetBrains Mono", monospace';
    const size = pen.measureText("M"), cellWidth = size.width, above = size.fontBoundingBoxAscent;
    const cellHeight = Math.round(above + size.fontBoundingBoxDescent);
    const scale = Math.min(1, width / (frames.cols * cellWidth), (height + covered) / (frames.rows * cellHeight));
    pen.setTransform(scale * ratio, 0, 0, scale * ratio, Math.round((width - frames.cols * cellWidth * scale) / 2) * ratio,
      (Math.round((height + covered - frames.rows * cellHeight * scale) / 2) - covered) * ratio);
    for (const [row, column, color, text] of frame) { pen.fillStyle = color; pen.fillText(text, column * cellWidth, row * cellHeight + Math.round(above)); }
  }

  (async () => { frames ??= await load(); if (frames) draw(); })();
  return canvas;
}
