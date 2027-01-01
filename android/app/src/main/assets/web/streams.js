// Watching people's screens and cameras, and sharing this phone's camera. It talks to the desktop app's media/screen.py,
// so the two have to stay the same. Each one has a connection of its own, so it can't hold up anyone's voice.
import { py } from "./host.js";
import { join, Opener, opusDecoder, opusWorks, Sealer, Speakers, toBase64 } from "./voice.js";

const MAX_WIDTH = 1920, MAX_HEIGHT = 1200, TILE = 128, MAX_BACKLOG = 500_000, TILE_MS = 250;
const [TILES, VIDEO, SOUND] = ["P", "V", "S"].map((letter) => letter.charCodeAt(0));
const MEGABITS = 3;  // the most a phone's camera uses, or less if the server says so

function places(width, height) {
  const found = [];
  for (let y = 0; y < height; y += TILE) for (let x = 0; x < width; x += TILE) found.push([x, y, Math.min(TILE, width - x), Math.min(TILE, height - y)]);
  return found;
}

const address = (server, call) => `${server.replace("http", "ws")}/calls/${call}/screen`;
const number = (value, bytes) => Uint8Array.from({ length: bytes }, (_, i) => value / 2 ** (8 * (bytes - 1 - i)) & 0xff);

/** What kind of video this phone can show: 1 for the ordinary kind, or 0 if it has to be separate pictures. */
async function videoLevel() {
  try { return (await VideoDecoder.isConfigSupported({ codec: "avc1.640028" })).supported ? 1 : 0; } catch { return 0; }
}

export class Watch {
  /** tell has shown(canvas), started(whether it's a camera), sound() and ended(). */
  constructor(server, token, call, person, session, volume, tell) {
    Object.assign(this, { tell, volume, over: false, done: Promise.resolve() });
    this.canvas = document.createElement("canvas");
    this.pen = this.canvas.getContext("2d");
    this.start(address(server, call), token, person, session);
  }

  async start(url, token, person, session) {
    const [key, video] = await Promise.all([py("stream_key", person, session), videoLevel()]);
    if (this.over) return;
    if (!key) { this.stop(); return; }
    this.opener = new Opener(key);
    const socket = this.socket = new WebSocket(url);
    socket.binaryType = "arraybuffer";
    socket.onopen = () => socket.send(JSON.stringify({ token, watch: person, video }));
    socket.onmessage = ({ data }) => {
      if (typeof data === "string") { if (data.includes('"ended"')) this.stop(); return; }
      this.done = this.done.then(() => this.hear(new Uint8Array(data))).catch((error) => console.log(`Stream: ${error}`));
    };
    socket.onclose = () => this.stop();
  }

  async hear(data) {
    const piece = await this.opener.open(data.subarray(1));  // the first byte is only for the server
    if (!piece || this.over) return;
    if (piece[0] === SOUND) { await this.hearSound(piece.slice(1)); return; }
    if (piece.length < 6) return;
    const whole = !!(piece[1] & 1), camera = !!(piece[1] & 2), width = piece[2] << 8 | piece[3], height = piece[4] << 8 | piece[5], rest = piece.subarray(6);
    if (!(width > 0 && width <= MAX_WIDTH && height > 0 && height <= MAX_HEIGHT)) return;
    if (camera !== this.camera) { this.camera = camera; this.tell.started(camera); }
    if (piece[0] === VIDEO) this.hearVideo(whole, width, height, rest);
    else if (piece[0] === TILES) await this.draw(whole, width, height, rest);
  }

  resize(width, height) {
    if (this.canvas.width === width && this.canvas.height === height) return false;
    this.canvas.width = width;
    this.canvas.height = height;
    return true;
  }

  /** The video is in FLV, which is a list of parts with their size in front. */
  hearVideo(whole, width, height, data) {
    if (whole) { this.closeVideo(); this.size = [width, height]; }
    let at = String.fromCharCode(...data.subarray(0, 3)) === "FLV" ? 13 : 0;
    while (at + 11 <= data.length) {
      const kind = data[at], size = data[at + 1] << 16 | data[at + 2] << 8 | data[at + 3], body = data.subarray(at + 11, at + 11 + size);
      at += 11 + size + 4;
      if (kind !== 9 || (body[0] & 15) !== 7) continue;  // only H.264
      const details = body.slice(5);
      if (body[1] === 0) this.openVideo(details);
      else if (body[1] === 1 && this.video?.state === "configured") {
        const key = body[0] >> 4 === 1;
        if (!key && !this.ready) continue;
        this.ready = true;
        this.video.decode(new EncodedVideoChunk({ type: key ? "key" : "delta", timestamp: performance.now() * 1000, data: details }));
      }
    }
  }

  openVideo(description) {
    this.closeVideo();
    const codec = `avc1.${[...description.subarray(1, 4)].map((byte) => byte.toString(16).padStart(2, "0")).join("")}`;
    const video = this.video = new VideoDecoder({
      output: (frame) => {
        if (!this.over && this.video === video) { this.resize(...this.size); this.pen.drawImage(frame, 0, 0, ...this.size); this.tell.shown(this.canvas); }
        frame.close();
      },
      error: (error) => { console.log(`Couldn't show the video: ${error}`); if (this.video === video) this.stop(); },
    });
    video.configure({ codec, description, optimizeForLatency: true });
  }

  closeVideo() {
    if (this.video && this.video.state !== "closed") this.video.close();
    this.video = null;
    this.ready = false;
  }

  /** Separate pictures, when someone in the call can't do video. */
  async draw(whole, width, height, data) {
    this.closeVideo();
    if (!whole && (this.canvas.width !== width || this.canvas.height !== height)) return;
    if (this.resize(width, height)) this.pen.fillRect(0, 0, width, height);
    const spots = places(width, height), view = new DataView(data.buffer, data.byteOffset, data.length), tiles = [];
    for (let at = 0; at < data.length;) {
      if (at + 6 > data.length) return;
      const which = view.getUint16(at), length = view.getUint32(at + 2);
      at += 6;
      if (which >= spots.length || at + length > data.length) return;
      tiles.push([spots[which], data.slice(at, at + length)]);
      at += length;
    }
    for (const [[x, y, w, h], jpeg] of tiles) {
      if (!rightSize(jpeg, w, h)) continue;
      const picture = await createImageBitmap(new Blob([jpeg], { type: "image/jpeg" })).catch(() => null);
      if (picture) { this.pen.drawImage(picture, x, y); picture.close(); }
    }
    if (!this.over) this.tell.shown(this.canvas);
  }

  async hearSound(data) {
    if (!this.decoder) {
      if (!await opusWorks()) return;
      this.speakers = await Speakers.open();
      if (this.over) { this.speakers.close(); return; }
      this.decoder = opusDecoder(2, (channels) => this.speakers?.play("stream", channels));
      this.setVolume(this.volume);
      this.tell.sound();
    }
    this.decoder.decode(data);
  }

  setVolume(volume) { this.volume = volume; this.speakers?.volume("stream", volume); }

  stop() {
    if (this.over) return;
    this.over = true;
    this.closeVideo();
    this.decoder?.close();
    this.speakers?.close();
    this.speakers = null;
    this.socket?.close();
    this.tell.ended();
  }
}

/** Whether a JPEG is as big as it should be, checked before it's unpacked because a small file can claim to be enormous. */
function rightSize(data, width, height) {
  for (let at = 2; data[at] === 0xff && at + 9 < data.length; at += 2 + (data[at + 2] << 8 | data[at + 3]))
    if (data[at + 1] >= 0xc0 && data[at + 1] <= 0xc3) return (data[at + 5] << 8 | data[at + 6]) === height && (data[at + 7] << 8 | data[at + 8]) === width;
  return false;
}

/** The part of FLV that says how many pictures a second there are. Without it, the desktop app's ffmpeg guesses 1000. */
function frameRate(fps) {
  const text = (words) => [words.length >> 8, words.length, ...new TextEncoder().encode(words)], value = new Uint8Array(8);
  new DataView(value.buffer).setFloat64(0, fps);
  const body = join([2, ...text("onMetaData"), 8, 0, 0, 0, 1, ...text("framerate"), 0], value, [0, 0, 9]);
  return join([18], number(body.length, 3), new Uint8Array(7), body, number(body.length + 11, 4));
}

export class CameraShare {
  /** opened runs once there's a picture, which is in video. ended gets what went wrong, or "". */
  constructor(server, token, call, me, wanted, limits, opened, ended) {
    Object.assign(this, { server, token, call, me, opened, ended, over: false, viewers: 0, level: 0, whole: true, sent: Promise.resolve(), busy: false });
    this.session = crypto.getRandomValues(new Uint8Array(48));
    this.fps = Math.max(5, Math.min(30, limits.stream_fps ?? 30));
    this.bitrate = Math.max(1, Math.min(MEGABITS, limits.stream_megabits ?? MEGABITS)) * 1_000_000;
    this.start(wanted).catch((error) => { console.log(`Camera: ${error}`); this.stop({ NotAllowedError: "Derek Chat isn't allowed to use the camera", NotFoundError: "No camera found",
      NotReadableError: "Another app is using the camera" }[error.name] ?? "Your camera couldn't be used"); });
  }

  async start(wanted) {
    const size = { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: this.fps } };
    const open = (which) => navigator.mediaDevices.getUserMedia({ video: { ...size, ...which } });
    const stream = wanted ? await open({ deviceId: { exact: wanted } }).catch(() => open({ facingMode: "user" })) : await open({ facingMode: "user" });
    this.stream = stream;
    if (this.over) { stream.getTracks().forEach((track) => track.stop()); return; }
    stream.getVideoTracks()[0].onended = () => this.stop("Your camera couldn't be used");
    // Some phones only keep a video going while it's on the page, so this one always is, even if it's tiny
    this.video = Object.assign(document.createElement("video"), { srcObject: stream, muted: true, playsInline: true, autoplay: true });
    this.video.classList.toggle("mirrored", stream.getVideoTracks()[0].getSettings().facingMode !== "environment");
    this.corner = document.createElement("div");
    this.corner.className = "corner";
    document.body.append(this.corner);
    this.corner.append(this.video);
    await this.video.play();
    this.opened();
    const key = await py("stream_key", this.me, toBase64(this.session));
    if (this.over || !key) { this.stop(); return; }
    this.sealer = new Sealer(key);
    const socket = this.socket = new WebSocket(address(this.server, this.call));
    // The server only gets the first part of the session. The rest is sent to the others with your voice
    socket.onopen = () => socket.send(JSON.stringify({ token: this.token, session: toBase64(this.session.subarray(0, 16)) }));
    socket.onmessage = ({ data }) => this.hear(JSON.parse(data));
    socket.onclose = () => this.stop();
    this.canvas = document.createElement("canvas");
    this.pen = this.canvas.getContext("2d", { alpha: false });
    this.timer = setInterval(() => this.tick().catch((error) => { console.log(`Camera: ${error}`); this.busy = false; this.level = -1; this.whole = true; }), 1000 / this.fps);
  }

  hear(news) {
    if (news.type === "whole") this.whole = true;
    else if (news.type === "viewers") {
      this.viewers = news.count;
      if (this.level !== -1) this.level = Math.min(news.video, 1);
      if (!this.viewers) this.closeEncoder();
    } else if (news.type === "ended") this.stop();
  }

  async tick() {
    if (!this.video.isConnected) { this.corner.append(this.video); await this.video.play(); }  // you left the call's page
    if (!this.viewers || this.busy || !this.video.videoWidth || this.socket.readyState !== 1 || this.socket.bufferedAmount > MAX_BACKLOG) return;
    if (this.level <= 0 && Date.now() - (this.last ?? 0) < TILE_MS) return;
    this.last = Date.now();
    const { videoWidth: w, videoHeight: h } = this.video, most = this.level > 0 ? (w >= h ? [1280, 720] : [672, 1200]) : w >= h ? [640, 352] : [352, 640];
    // Video encoders in phones only take sizes that divide by 16, so a few pixels at the edges are left out
    const scale = Math.min(1, Math.max(most[0] / w, most[1] / h)), width = Math.min(most[0], Math.floor(w * scale / 16) * 16), height = Math.min(most[1], Math.floor(h * scale / 16) * 16);
    if (this.canvas.width !== width || this.canvas.height !== height) { this.canvas.width = width; this.canvas.height = height; this.whole = true; this.closeEncoder(); }
    this.pen.drawImage(this.video, (width - w * scale) / 2, (height - h * scale) / 2, w * scale, h * scale);
    if (this.level > 0) await this.sendVideo(width, height);
    else await this.sendTiles(width, height);
  }

  send(flag, kind, whole, width, height, data) {
    const sealed = this.sealer.seal(join([kind, whole | 2], number(width, 2), number(height, 2), data)), { socket } = this;
    this.sent = this.sent.then(async () => { const piece = await sealed; if (socket.readyState === 1) socket.send(join([flag], piece)); });
  }

  async sendVideo(width, height) {
    if (!this.encoder) {
      const settings = { codec: "avc1.42E01F", width, height, bitrate: this.bitrate, framerate: this.fps, latencyMode: "realtime", avc: { format: "avc" } };
      this.busy = true;
      if (!(await VideoEncoder.isConfigSupported(settings)).supported) throw new Error("no video encoder");
      this.busy = false;
      if (this.over) return;
      const encoder = this.encoder = new VideoEncoder({
        output: (chunk, about) => { if (this.encoder === encoder) this.sendChunk(chunk, about, width, height); },
        error: (error) => { console.log(`The video encoder stopped, so separate pictures are sent instead: ${error}`); this.encoder = null; this.level = -1; this.whole = true; },
      });
      encoder.configure(settings);
      this.whole = true;
      this.began = performance.now();
    }
    if (this.encoder.encodeQueueSize > 2) return;
    const frame = new VideoFrame(this.canvas, { timestamp: Math.round((performance.now() - this.began) * 1000) });
    this.encoder.encode(frame, { keyFrame: this.whole });
    this.whole = false;
    frame.close();
  }

  /** Puts it in FLV, which is what the desktop app reads. Viewers can start at every whole picture. */
  sendChunk(chunk, about, width, height) {
    if (about.decoderConfig?.description) {
      const { description: d } = about.decoderConfig;
      this.description = d instanceof ArrayBuffer ? new Uint8Array(d.slice(0)) : new Uint8Array(d.buffer.slice(d.byteOffset, d.byteOffset + d.byteLength));
    }
    const key = chunk.type === "key", data = new Uint8Array(chunk.byteLength), at = key ? 0 : Math.round(chunk.timestamp / 1000 - this.from);
    if (key) this.from = chunk.timestamp / 1000;
    chunk.copyTo(data);
    const part = (kind, body) => join([9], number(body.length + 5, 3), number(at & 0xffffff, 3), [at >>> 24, 0, 0, 0], [(key ? 0x10 : 0x20) | 7, kind, 0, 0, 0], body, number(body.length + 16, 4));
    const start = key ? join([0x46, 0x4c, 0x56, 1, 1, 0, 0, 0, 9, 0, 0, 0, 0], frameRate(this.fps), part(0, this.description)) : new Uint8Array();
    this.send(key ? 1 : 0, VIDEO, key ? 1 : 0, width, height, join(start, part(1, data)));
  }

  async sendTiles(width, height) {
    this.busy = true;
    const whole = this.whole, parts = [], tile = document.createElement("canvas"), pen = tile.getContext("2d", { alpha: false });
    this.whole = false;
    for (const [which, [x, y, w, h]] of places(width, height).entries()) {
      tile.width = w;
      tile.height = h;
      pen.drawImage(this.canvas, x, y, w, h, 0, 0, w, h);
      const jpeg = new Uint8Array(await (await new Promise((done) => tile.toBlob(done, "image/jpeg", 0.6))).arrayBuffer());
      parts.push(number(which, 2), number(jpeg.length, 4), jpeg);
    }
    this.busy = false;
    if (!this.over) this.send(whole ? 1 : 0, TILES, whole ? 1 : 0, width, height, join(...parts));
  }

  closeEncoder() {
    if (this.encoder && this.encoder.state !== "closed") this.encoder.close();
    this.encoder = null;
    this.whole = true;
  }

  key() { return toBase64(this.session); }

  stop(problem = "") {
    if (this.over) return;
    this.over = true;
    clearInterval(this.timer);
    this.closeEncoder();
    this.video?.remove();
    this.corner?.remove();
    this.stream?.getTracks().forEach((track) => { track.onended = null; track.stop(); });
    this.socket?.close();
    this.ended(problem);
  }
}

