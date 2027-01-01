// The symbols on buttons and menus. They're the same drawings as in the desktop app's ui/icons.py, which uses the same
// numbers, so change them in both places. "photos", "camera", "scan" and "flip" are only on phones.

class Path {
  constructor() { this.d = ""; }
  moveTo(x, y) { this.d += `M${x} ${y}`; }
  lineTo(x, y) { this.d += `L${x} ${y}`; }
  cubicTo(...points) { this.d += `C${points.join(" ")}`; }
  arcTo(x, y, width, height, start, sweep, move = false) {  // in degrees. Positive goes counterclockwise, like in Qt
    const rx = width / 2, ry = height / 2, cx = x + rx, cy = y + ry;
    const at = (angle) => [cx + rx * Math.cos(angle * Math.PI / 180), cy - ry * Math.sin(angle * Math.PI / 180)].map((n) => +n.toFixed(3));
    this.d += `${move ? "M" : "L"}${at(start).join(" ")}A${rx} ${ry} 0 ${Math.abs(sweep) > 180 ? 1 : 0} ${sweep > 0 ? 0 : 1} ${at(start + sweep).join(" ")}`;
  }
}

class Painter {
  constructor() { this.parts = []; this.turned = 0; this.fill = "none"; }
  path(path) { this.parts.push(`<path d="${path.d}" fill="${this.fill}"/>`); }
  lines(...points) { this.path({ d: "M" + points.map((p) => p.join(" ")).join("L") }); }
  line(x1, y1, x2, y2) { this.lines([x1, y1], [x2, y2]); }
  ellipse(x, y, w, h) { this.parts.push(`<ellipse cx="${x + w / 2}" cy="${y + h / 2}" rx="${w / 2}" ry="${h / 2}" fill="${this.fill}"/>`); }
  rounded(x, y, w, h, r) { this.parts.push(`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${this.fill}"/>`); }
  arc(x, y, w, h, start, span) { const path = new Path(); path.arcTo(x, y, w, h, start, span, true); this.path(path); }
}

const DRAWINGS = {
  plus(p) { p.line(-20, 0, 20, 0); p.line(0, -20, 0, 20); },
  clip(p) {
    p.turned = 40;
    const path = new Path();
    path.moveTo(12, -10); path.lineTo(12, 14); path.arcTo(-12, 2, 24, 24, 0, -180); path.lineTo(-12, -16);
    path.arcTo(-12, -24, 16, 16, 180, -180); path.lineTo(4, 10); path.arcTo(-4, 6, 8, 8, 0, -180); path.lineTo(-4, -8);
    p.path(path);
  },
  people(p) {
    p.ellipse(-19, -24, 21, 21);
    let path = new Path(); path.moveTo(-28, 24); path.arcTo(-28, 5, 39, 38, 180, -180); p.path(path);
    p.arc(4, -24, 21, 21, 95, -190);
    path = new Path(); path.moveTo(19, 7); path.arcTo(-9, 5, 38, 38, 60, -60); p.path(path);
  },
  pin(p) {
    p.turned = 35;
    p.line(-13, -27, 13, -27); p.lines([-8, -27], [-8, -8], [-17, 5], [17, 5], [8, -8], [8, -27]); p.line(0, 5, 0, 28);
  },
  notice(p) {
    p.lines([-26, -9], [-26, 9], [-8, 9], [22, 23], [22, -23], [-8, -9], [-26, -9]);
    p.lines([-18, 9], [-14, 25], [-5, 25], [-8, 9]);
  },
  down(p) { p.lines([-16, -8], [0, 9], [16, -8]); },
  muted(p) {
    const path = new Path();
    path.moveTo(-22, 14); path.lineTo(-16, 5); path.lineTo(-16, -8); path.arcTo(-16, -24, 32, 32, 180, -180);
    path.lineTo(16, 5); path.lineTo(22, 14); path.lineTo(-22, 14);
    p.path(path); p.line(-5, 24, 5, 24); p.line(-27, -27, 27, 27);
  },
  blocked(p) { p.ellipse(-25, -25, 50, 50); p.line(-17, -17, 17, 17); },
  lock(p) {
    p.rounded(-21, -4, 42, 31, 6);
    const path = new Path(); path.moveTo(-12, -4); path.lineTo(-12, -14); path.arcTo(-12, -26, 24, 24, 180, -180); path.lineTo(12, -4);
    p.path(path); p.line(0, 8, 0, 14);
  },
  unlock(p) {
    p.rounded(-21, 0, 42, 27, 6);
    const path = new Path(); path.moveTo(-12, 0); path.lineTo(-12, -15); path.arcTo(-12, -27, 24, 24, 180, -165);
    p.path(path); p.line(0, 11, 0, 16);
  },
  smile(p) { p.ellipse(-26, -26, 52, 52); p.line(-9, -8, -9, -6); p.line(9, -8, 9, -6); p.arc(-14, -14, 28, 28, 205, 130); },
  reply(p) {
    p.lines([-7, -21], [-25, -4], [-7, 13]);
    const path = new Path(); path.moveTo(-25, -4); path.lineTo(6, -4); path.arcTo(-12, -4, 36, 36, 90, -90); path.lineTo(24, 22);
    p.path(path);
  },
  send(p) { p.fill = "currentColor"; p.lines([-23, -24], [28, 0], [-23, 24], [-16, 8], [10, 0], [-16, -8], [-23, -24]); },
  phone(p) {
    const path = new Path();
    path.moveTo(-20, -26); path.lineTo(-13, -26); path.cubicTo(-9, -26, -8, -24, -7, -21); path.lineTo(-4, -13);
    path.cubicTo(-3, -10, -4, -8, -6, -6); path.lineTo(-11, -2); path.cubicTo(-7, 5, -5, 7, 2, 11); path.lineTo(6, 6);
    path.cubicTo(8, 4, 10, 3, 13, 4); path.lineTo(21, 7); path.cubicTo(24, 8, 26, 9, 26, 13); path.lineTo(26, 20);
    path.cubicTo(26, 24, 24, 26, 20, 26); path.cubicTo(-5, 25, -25, 5, -26, -20); path.cubicTo(-26, -24, -24, -26, -20, -26);
    p.path(path);
  },
  left(p) { p.lines([8, -20], [-12, 0], [8, 20]); },
  right(p) { p.lines([-8, -20], [12, 0], [-8, 20]); },
  play(p) { p.fill = "currentColor"; p.lines([-14, -22], [22, 0], [-14, 22], [-14, -22]); },
  pause(p) { p.line(-11, -20, -11, 20); p.line(11, -20, 11, 20); },
  volume(p) { speaker(p); p.arc(-7, -10, 20, 20, 50, -100); p.arc(-15, -22, 44, 44, 50, -100); },
  "volume-off"(p) { speaker(p); p.line(12, -8, 28, 8); p.line(12, 8, 28, -8); },
  expand(p) { for (const [x, y] of CORNERS) p.lines([24 * x, 8 * y], [24 * x, 24 * y], [8 * x, 24 * y]); },
  shrink(p) { for (const [x, y] of CORNERS) p.lines([9 * x, 25 * y], [9 * x, 9 * y], [25 * x, 9 * y]); },
  note(p) { p.ellipse(-23, 8, 17, 17); p.ellipse(9, 2, 17, 17); p.lines([-6, 16], [-6, -18], [26, -25], [26, 10]); },
  help(p) {
    p.ellipse(-28, -28, 56, 56);
    const path = new Path(); path.moveTo(-8, -7); path.arcTo(-8, -16, 16, 16, 170, -215); path.cubicTo(2, 1, 0, 2, 0, 5);
    p.path(path); p.line(0, 14, 0, 15);
  },
  check(p) { p.lines([-22, 2], [-7, 17], [22, -14]); },
  close(p) { p.line(-16, -16, 16, 16); p.line(-16, 16, 16, -16); },
  copy(p) { p.rounded(-12, -12, 38, 38, 6); p.lines([-20, 12], [-26, 12], [-26, -26], [12, -26], [12, -20]); },
  pencil(p) { p.turned = 45; p.lines([-8, -28], [8, -28], [8, 14], [0, 28], [-8, 14], [-8, -28]); p.line(-8, -16, 8, -16); },
  bin(p) {
    p.line(-25, -17, 25, -17); p.lines([-9, -17], [-9, -26], [9, -26], [9, -17]);
    p.lines([-19, -17], [-16, 27], [16, 27], [19, -17]); p.line(-6, -4, -6, 14); p.line(6, -4, 6, 14);
  },
  save(p) { p.line(0, -26, 0, 10); p.lines([-13, -3], [0, 10], [13, -3]); p.lines([-25, 12], [-25, 26], [25, 26], [25, 12]); },
  dots(p) { p.dots = true; for (const x of [-22, 0, 22]) p.ellipse(x - 6, -6, 12, 12); },
  gear(p) {
    const points = [];
    for (let tooth = 0; tooth < 6; tooth++)
      for (const [turn, reach] of [[-21, 20], [-12, 28], [12, 28], [21, 20]]) {
        const angle = (tooth * 60 + 30 + turn) * Math.PI / 180;
        points.push([+(reach * Math.cos(angle)).toFixed(3), +(reach * Math.sin(angle)).toFixed(3)]);
      }
    p.lines(...points, points[0]); p.ellipse(-8, -8, 16, 16);
  },
  // only on phones
  photos(p) { p.rounded(-27, -22, 54, 44, 6); p.ellipse(-17, -13, 9, 9); p.lines([-26, 15], [-10, 1], [3, 13], [12, 5], [26, 17]); },
  camera(p) {
    p.lines([-27, -14], [-14, -14], [-9, -23], [9, -23], [14, -14], [27, -14], [27, 22], [-27, 22], [-27, -14]);
    p.ellipse(-10, -7, 20, 20);
  },
  flip(p) {  // two arrows chasing each other
    p.arc(-22, -22, 44, 44, 20, 130); p.arc(-22, -22, 44, 44, 200, 130);
    p.lines([26, -19], [20.7, -7.5], [9, -12]); p.lines([-26, 19], [-20.7, 7.5], [-9, 12]);
  },
  scan(p) { for (const [x, y] of CORNERS) p.lines([25 * x, 11 * y], [25 * x, 25 * y], [11 * x, 25 * y]); p.line(-15, 0, 15, 0); },
};
const CORNERS = [[-1, -1], [1, -1], [1, 1], [-1, 1]];

function speaker(p) { p.lines([-27, -9], [-15, -9], [0, -22], [0, 22], [-15, 9], [-27, 9], [-27, -9]); }

const parser = new DOMParser();

function picture(size, box, inside, color) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="${box}">${inside}</svg>`;
  const made = document.importNode(parser.parseFromString(svg, "image/svg+xml").documentElement, true);
  if (color) made.style.color = color;
  made.setAttribute("aria-hidden", "true");
  return made;
}

export function icon(kind, size = 16, color = "#d4d4d4") {
  const p = new Painter();
  DRAWINGS[kind](p);
  const pen = p.dots ? 'fill="currentColor" stroke="none"' : 'stroke="currentColor" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"';
  const parts = p.dots ? p.parts.map((part) => part.replace('fill="none"', "")) : p.parts;
  return picture(size, "-36 -36 72 72", `<g ${pen} transform="rotate(${p.turned})">${parts.join("")}</g>`, color);
}

// Who doesn't have a photo. The same as in the desktop app's ui/images.py
export function silhouette(group) {
  const oval = (x, y, w, h, color) => `<ellipse cx="${x + w / 2}" cy="${y + h / 2}" rx="${w / 2}" ry="${h / 2}" fill="${color}"/>`;
  return picture(96, "0 0 96 96", `<rect width="96" height="96" fill="#262626"/>` + (group ?
    oval(52, 22, 26, 26, "#525252") + oval(42, 54, 48, 60, "#525252") + oval(21, 28, 30, 30, "#737373") + oval(6, 64, 60, 60, "#737373") :
    oval(31, 18, 34, 34, "#737373") + oval(14, 60, 68, 64, "#737373")));
}
