// Runs beside the screens, so sound doesn't stutter while they're busy. The same rules as in media/voice.py.
const FRAME = 1920;  // samples in 40 ms
const START_FRAMES = 2, MAX_FRAMES = 8;

/** Collects what the microphone hears into pieces of 40 ms. */
class Microphone extends AudioWorkletProcessor {
  constructor() { super(); this.piece = new Float32Array(FRAME); this.at = 0; }

  process([input]) {
    const samples = input[0];
    if (samples) for (let i = 0; i < samples.length; i++) {
      this.piece[this.at++] = samples[i];
      if (this.at === FRAME) { this.port.postMessage(this.piece, [this.piece.buffer]); this.piece = new Float32Array(FRAME); this.at = 0; }
    }
    return true;
  }
}

/** Turns sound up or down, but never past a safe loudness. */
class Limiter {
  constructor() { this.gain = 1; }

  apply(channels, percent) {
    let total = 0, peak = 0;
    for (const samples of channels) for (const sample of samples) { total += sample * sample; peak = Math.max(peak, Math.abs(sample)); }
    const average = Math.sqrt(total / (channels.length * channels[0].length)), most = percent / 100;
    const need = Math.min(1, 6000 / 32768 / Math.max(average * most, 1e-5), 20000 / 32768 / Math.max(peak * most, 1e-5));
    this.gain = Math.min(need, this.gain + 0.04);
    const scale = percent ? most * this.gain : 0;
    for (const samples of channels) for (let i = 0; i < samples.length; i++) samples[i] *= scale;
    return peak;
  }
}

/** Mixes everyone. Each piece arrives as {id, channels}. */
class Speakers extends AudioWorkletProcessor {
  constructor() {
    super();
    this.people = new Map();
    this.all = new Limiter();
    this.mixed = null;
    this.at = 0;
    this.port.onmessage = ({ data }) => {
      if (data.gone) { this.people.delete(data.gone); return; }
      let person = this.people.get(data.id);
      if (!person) { person = { waiting: [], playing: false, limiter: new Limiter(), volume: 100 }; this.people.set(data.id, person); }
      if (data.volume !== undefined) person.volume = data.volume;
      if (data.channels) { person.waiting.push(data.channels); while (person.waiting.length > MAX_FRAMES) person.waiting.shift(); }
    };
  }

  next() {
    const mixed = [new Float32Array(FRAME), new Float32Array(FRAME)];
    let any = false;
    for (const [id, person] of this.people) {
      if (!person.waiting.length) person.playing = false;
      else if (person.waiting.length >= START_FRAMES) person.playing = true;
      if (!person.playing) continue;
      const channels = person.waiting.shift(), peak = person.limiter.apply(channels, person.volume);
      if (peak > 500 / 32768) this.port.postMessage(id);  // they're talking
      any = true;
      for (let ear = 0; ear < 2; ear++) { const from = channels[ear] ?? channels[0], to = mixed[ear]; for (let i = 0; i < FRAME; i++) to[i] += from[i]; }
    }
    if (!any) return null;
    this.all.apply(mixed, 100);  // several people together shouldn't be too loud either
    return mixed;
  }

  process(_, [output]) {
    const size = output[0].length;
    if (!this.mixed) { this.mixed = this.next(); this.at = 0; if (!this.mixed) return true; }
    for (let ear = 0; ear < output.length; ear++) output[ear].set(this.mixed[ear].subarray(this.at, this.at + size));
    this.at += size;
    if (this.at >= FRAME) this.mixed = null;
    return true;
  }
}

registerProcessor("microphone", Microphone);
registerProcessor("speakers", Speakers);
