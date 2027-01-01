// The sound part of a call: microphone, speakers, encryption and the connection to the server. It talks to the desktop
// app's media/voice.py, so the two have to stay the same. Its keys come from gather() in bridge.py.
import { py } from "./host.js";

export const RATE = 48000, FRAME = 1920, BITRATE = 64000;
const SIZE = BITRATE / 8 * FRAME / RATE;  // bytes in a piece of Opus. Always the same, or the sizes could give away what's said
const SILENT_SECONDS = 15, MAX_LISTS = 4000, QUIET_FRAMES = 10;

export const fromBase64 = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
export const toBase64 = (bytes) => btoa(String.fromCharCode(...bytes));
export const join = (...parts) => {
  const all = new Uint8Array(parts.reduce((size, part) => size + part.length, 0));
  let at = 0;
  for (const part of parts) { all.set(part, at); at += part.length; }
  return all;
};
const makeKey = (text) => crypto.subtle.importKey("raw", fromBase64(text), "AES-GCM", false, ["encrypt", "decrypt"]);

/** Encrypts what you send. Each piece is numbered, so the server can't change, repeat or reorder them. */
export class Sealer {
  constructor(key) { this.key = makeKey(key); this.count = 0; }

  async seal(piece) {
    const iv = new Uint8Array(12), number = ++this.count;
    new DataView(iv.buffer).setBigUint64(4, BigInt(number));
    return join(iv.subarray(4), new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await this.key, piece)));
  }
}

/** Decrypts what one person sends. Pieces have to be given to it one after another. */
export class Opener {
  constructor(key) { this.key = makeKey(key); this.count = 0n; }

  async open(data) {  // null if it wasn't really from them, or was already played
    if (data.length < 24) return null;
    const iv = new Uint8Array(12);
    iv.set(data.subarray(0, 8), 4);
    const number = new DataView(iv.buffer).getBigUint64(4);
    if (number <= this.count) return null;
    try {
      const piece = new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv }, await this.key, data.subarray(8)));
      this.count = number;
      return piece;
    } catch { return null; }
  }
}

// Opus if everyone in the call has it. If not, mu-law, like phone calls use

const OPUS = { codec: "opus", sampleRate: RATE, numberOfChannels: 1, bitrate: BITRATE, bitrateMode: "constant", opus: { frameDuration: 40000, complexity: 8 } };

function opusEncoder(done, failed) {
  const encoder = new AudioEncoder({ output: (chunk) => { const data = new Uint8Array(chunk.byteLength); chunk.copyTo(data); done(data); }, error: failed });
  encoder.configure(OPUS);
  let at = 0;
  return {
    encode(samples) {
      const piece = new AudioData({ format: "f32", sampleRate: RATE, numberOfFrames: FRAME, numberOfChannels: 1, timestamp: at++ * 40000, data: samples });
      encoder.encode(piece);
      piece.close();
    },
    flush: () => encoder.flush(), close: () => { if (encoder.state !== "closed") encoder.close(); },
  };
}

export function opusDecoder(channels, done) {
  let at = 0;
  const make = () => {
    const made = new AudioDecoder({
      output: (sound) => {
        const parts = Array.from({ length: channels }, (_, ear) => {
          const samples = new Float32Array(sound.numberOfFrames);
          sound.copyTo(samples, { planeIndex: ear, format: "f32-planar" });
          return samples;
        });
        sound.close();
        if (parts[0].length === FRAME) done(parts);
      },
      error: () => {},
    });
    made.configure({ codec: "opus", sampleRate: RATE, numberOfChannels: channels });
    return made;
  };
  let decoder = make();
  return {
    decode(data) {
      if (decoder.state === "closed") decoder = make();  // something damaged came in
      try { decoder.decode(new EncodedAudioChunk({ type: "key", timestamp: at++ * 40000, data })); } catch { /* skips it */ }
    },
    close: () => { if (decoder.state !== "closed") decoder.close(); },
  };
}

let works = null;

/** Whether this phone has Opus, and makes every piece the same size. */
export function opusWorks() {
  works ??= (async () => {
    try {
      if (!(await AudioEncoder.isConfigSupported(OPUS)).supported) return false;
      const sizes = [];
      const encoder = opusEncoder((data) => sizes.push(data.length), () => sizes.push(-1));
      for (let part = 0; part < 6; part++) encoder.encode(Float32Array.from({ length: FRAME }, (_, i) => part < 2 ? 0 : Math.sin((part * FRAME + i) / 20) * 0.3 * (part - 1)));
      await encoder.flush();
      encoder.close();
      return sizes.length >= 5 && sizes.every((size) => size === SIZE);
    } catch { return false; }
  })();
  return works;
}

function compressOne(sample) {
  const sign = sample < 0 ? 0x80 : 0, level = Math.min(Math.abs(sample), 32635) + 132, exponent = 31 - Math.clz32(level) - 7;
  return ~(sign | exponent << 4 | level >> exponent + 3 & 0x0f) & 0xff;
}
const EXPANDED = Int16Array.from({ length: 256 }, (_, value) => {
  value = ~value & 0xff;
  const level = ((value & 0x0f) << 3) + 132 << (value >> 4 & 7);
  return value & 0x80 ? 132 - level : level - 132;
});

function compress(samples) {
  const at = (i) => Math.max(-32768, Math.min(32767, Math.round(samples[i] * 32768)));
  return Uint8Array.from({ length: FRAME / 2 }, (_, i) => compressOne(Math.floor((at(Math.max(0, i * 2 - 1)) + 2 * at(i * 2) + at(i * 2 + 1)) / 4)));
}

function expand(data) {
  const samples = new Float32Array(data.length * 2);
  data.forEach((value, i) => { samples[i * 2] = EXPANDED[value] / 32768; });
  for (let i = 0; i < data.length; i++) samples[i * 2 + 1] = (samples[i * 2] + samples[Math.min(i + 1, data.length - 1) * 2]) / 2;
  return samples;
}

/** Tells talking from background noise. In groups only talking is sent, or a big call would need too much data. */
class SpeechDetector {
  constructor() { this.noise = 200; this.left = 0; this.before = null; }

  pick(samples) {
    let total = 0;
    for (let i = 0; i < samples.length; i += 12) total += (samples[i] * 32768) ** 2;
    const level = Math.sqrt(total / (samples.length / 12)), talking = level > Math.max(150, this.noise * 2.5);
    this.noise = level < this.noise ? level : this.noise + Math.min((level - this.noise) * 0.01, 2);
    if (talking) {
      const started = this.left ? null : this.before;
      this.left = QUIET_FRAMES;
      this.before = null;
      return started ? [started, samples] : [samples];
    }
    if (this.left) { this.left--; return [samples]; }
    this.before = samples;
    return [];
  }
}

const tagOf = (bytes) => bytes.reduce((text, byte) => text + String.fromCharCode(byte), "");
const uuid = (bytes) => [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("").replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, "$1-$2-$3-$4-$5");

/** The sound system that calls use. The same one plays the sound of shared screens. */
export class Speakers {
  static async open() {
    const made = new Speakers();
    made.context = new AudioContext({ sampleRate: RATE, latencyHint: "interactive" });
    await made.context.audioWorklet.addModule("sound-worklet.js");
    await made.context.resume();
    made.node = new AudioWorkletNode(made.context, "speakers", { numberOfInputs: 0, outputChannelCount: [2] });
    made.node.port.onmessage = ({ data }) => made.heard?.(data);
    made.node.connect(made.context.destination);
    return made;
  }

  play(id, channels) { this.node.port.postMessage({ id, channels }, channels.map((part) => part.buffer)); }
  volume(id, volume) { this.node.port.postMessage({ id, volume }); }
  drop(id) { this.node.port.postMessage({ gone: id }); }
  close() { this.context.close(); }
}

/** One call's sound. tell has functions for what happens: people, screens, speaking, ended and problem. ended is the last
 * one, with why: "declined", "no answer", "hung up", "dropped", "lost", "elsewhere" or "busy". */
export class Voice {
  constructor(server, token, details, settings, tell) {
    Object.assign(this, { details, settings, tell, me: details.me, others: new Map(), gatherings: new Map(), now: null, listed: {}, sharing: null,
      detector: new SpeechDetector(), loud: new Map(), muted: false, over: false, opened: false, useOpus: false, told: Promise.resolve(), sent: Promise.resolve(), heardAt: Date.now() });
    this.start(`${server.replace("http", "ws")}/calls/${details.id}`, token);
  }

  async start(url, token) {
    this.opus = await opusWorks();
    if (this.over) return;
    const socket = this.socket = new WebSocket(url);
    socket.binaryType = "arraybuffer";
    socket.onopen = () => {
      this.heardAt = Date.now();
      socket.send(JSON.stringify({ token, session: this.details.session, opus: this.opus }));  // not in the address, because those get logged
    };
    // One after another, because the keys for new people have to be ready before what they say is opened
    socket.onmessage = ({ data }) => {
      this.heardAt = Date.now();
      this.told = this.told.then(() => this.over ? null : typeof data === "string" ? this.hearNews(data) : this.hear(new Uint8Array(data))).catch((error) => console.log(`Call: ${error}`));
    };
    socket.onclose = () => this.told.then(() => this.finish("lost"));
    this.timer = setInterval(() => this.check(), 250);
  }

  async hearNews(text) {
    let news;
    try { news = JSON.parse(text); } catch { return; }
    if (news.type === "ended") this.finish(String(news.reason));
    if (news.type !== "people") return;
    const sessions = Object.fromEntries(news.people.map((person) => [String(person.id), person.session]));
    const keys = await py("gather", sessions);
    if (!keys || this.over) return;  // that isn't this call
    this.useOpus = this.opus && news.people.every((person) => person.opus);
    this.listed = Object.fromEntries(news.people.filter((person) => person.screen).map((person) => [String(person.id), person.screen]));
    const tag = fromBase64(keys.tag), name = tagOf(tag);
    // All are kept, because one that comes back has to keep counting
    if (!this.gatherings.has(name)) this.gatherings.set(name, { tag, sessions, sealer: new Sealer(keys.keys[this.me]),
      openers: new Map(Object.entries(keys.keys).filter(([id]) => id !== this.me).map(([id, key]) => [id, new Opener(key)])) });
    this.now = this.gatherings.get(name);
    if (this.gatherings.size > MAX_LISTS) { this.finish("lost"); return; }
    const others = new Map();
    for (const [id, session] of Object.entries(sessions)) {
      if (id === this.me) continue;
      let person = this.others.get(id);
      if (person?.session !== session) { person?.decoder?.close(); person = { session, screen: null, decoder: null }; }
      others.set(id, person);
      this.speakers?.volume(id, this.settings.volumes[id] ?? 100);
    }
    for (const [id, person] of this.others) if (!others.has(id)) { person.decoder?.close(); this.speakers?.drop(id); }
    this.others = others;
    if (this.sharing) this.tellAboutScreen();
    if (others.size && !this.opened) { this.opened = true; this.openDevices(); }
    this.tell.people(Object.keys(sessions), keys.names);
    this.showScreens();
  }

  async hear(bundle) {
    for (let at = 0; at + 18 <= bundle.length;) {
      const id = uuid(bundle.subarray(at, at + 16)), length = bundle[at + 16] << 8 | bundle[at + 17], data = bundle.subarray(at + 18, at + 18 + length);
      at += 18 + length;
      const person = this.others.get(id), gathering = this.gatherings.get(tagOf(data.subarray(0, 8)));
      if (!person || gathering?.sessions[id] !== person.session) continue;
      const piece = await gathering.openers.get(id)?.open(data.subarray(8));
      if (!piece || this.over) continue;
      if (piece[0] === 2) {
        const screen = piece.length === 49 ? toBase64(piece.subarray(1)) : null;
        if (screen !== person.screen) { person.screen = screen; this.showScreens(); }
      } else if (piece[0] === 1 && this.opus) {
        person.decoder ??= opusDecoder(1, (channels) => this.speakers?.play(id, channels));
        person.decoder.decode(piece.slice(1));
      } else if (piece[0] === 0 && piece.length === FRAME / 2 + 1) this.speakers?.play(id, [expand(piece.subarray(1))]);
    }
  }

  async openDevices() {
    try {
      this.speakers ??= await Speakers.open();
      if (this.over) { this.speakers.close(); return; }
      this.speakers.heard = (id) => this.loud.set(id, Date.now());
      for (const id of this.others.keys()) this.speakers.volume(id, this.settings.volumes[id] ?? 100);
    } catch { this.tell.problem("No speakers found"); return; }
    await this.openMicrophone();
  }

  async openMicrophone() {
    this.closeMicrophone();
    const wanted = this.settings.mic;
    try {
      const sound = { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true };
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { ...sound, ...(wanted && { deviceId: { exact: wanted } }) } })
        .catch(() => navigator.mediaDevices.getUserMedia({ audio: sound }));  // it isn't plugged in
      if (this.over || wanted !== this.settings.mic) { stream.getTracks().forEach((track) => track.stop()); return; }
      this.mic = stream;
      const { context } = this.speakers, node = new AudioWorkletNode(context, "microphone", { numberOfOutputs: 1 });
      this.input = context.createMediaStreamSource(stream);
      this.input.connect(node).connect(context.destination);  // it's silent, but only runs if it's connected
      node.port.onmessage = ({ data }) => this.record(data);
      this.recorder = node;
      if (this.opus) this.encoder ??= opusEncoder((data) => this.send(1, data), () => { this.encoder = null; });
      this.tell.problem("");
    } catch { this.tell.problem("No microphone found"); }
  }

  closeMicrophone() {
    this.mic?.getTracks().forEach((track) => track.stop());
    this.input?.disconnect();
    this.recorder?.disconnect();
    if (this.recorder) this.recorder.port.onmessage = null;
    this.mic = this.input = this.recorder = null;
  }

  record(samples) {
    if (this.over) return;
    if (this.muted) {
      if (this.details.group) return;
      samples = new Float32Array(FRAME);  // silence between two people, so the server can't tell
    } else if (this.settings.mic_volume !== 100) samples = samples.map((sample) => Math.max(-1, Math.min(1, sample * this.settings.mic_volume / 100)));
    for (const piece of this.details.group && !this.muted ? this.detector.pick(samples) : [samples]) {
      if (this.useOpus && this.encoder) this.encoder.encode(piece);
      else this.send(0, compress(piece));
    }
  }

  send(kind, data) {
    // If the connection can't keep up, late sound is worse than missing sound
    if (this.over || !this.now || this.socket.readyState !== 1 || this.socket.bufferedAmount > 6000) return;
    const { now, socket } = this, sealed = now.sealer.seal(join([kind], data));
    this.sent = this.sent.then(async () => { const piece = await sealed; if (socket.readyState === 1) socket.send(join(now.tag, piece)); });
  }

  /** Only the person sharing a camera can say that it's real. This also has the part of its key that the server never sees. */
  tellAboutScreen() { this.toldAt = Date.now(); this.send(2, this.sharing ? fromBase64(this.sharing) : new Uint8Array()); }

  share(session) { this.sharing = session; this.tellAboutScreen(); this.showScreens(); }

  showScreens() {
    const said = { [this.me]: this.sharing };
    for (const [id, person] of this.others) said[id] = person.screen;
    this.tell.screens(Object.fromEntries(Object.entries(this.listed).filter(([id, start]) => said[id] && toBase64(fromBase64(said[id]).subarray(0, 16)) === start).map(([id]) => [id, said[id]])));
  }

  check() {
    const now = Date.now();
    if (now - this.heardAt > SILENT_SECONDS * 1000) { this.finish("lost"); return; }
    if (this.sharing && now - this.toldAt > 1000) this.tellAboutScreen();
    const talking = [...this.others.keys()].filter((id) => now - (this.loud.get(id) ?? 0) < 400);
    if (talking.join() !== this.talking) { this.talking = talking.join(); this.tell.speaking(talking); }
  }

  adjust(name, value) {
    this.settings[name] = value;
    if (name === "mic" && this.opened) this.openMicrophone();
  }

  volume(id, value) { this.settings.volumes[id] = value; this.speakers?.volume(id, value); }

  async hangUp() {
    if (!this.over && this.socket?.readyState === 1) this.socket.send("bye");
    this.finish("hung up");
  }

  finish(reason) {
    if (this.over) return;
    this.over = true;
    clearInterval(this.timer);
    this.closeMicrophone();
    this.encoder?.close();
    for (const person of this.others.values()) person.decoder?.close();
    setTimeout(() => { this.socket?.close(); this.speakers?.close(); }, 200);  // once the goodbye has been sent
    this.tell.ended(reason);
  }
}
