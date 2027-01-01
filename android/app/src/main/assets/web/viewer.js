// Shows photos, videos, sound, text and other people's cameras and screens over everything else.
import * as host from "./host.js";
import { py } from "./host.js";
import { app } from "./app.js";
import { chat } from "./chat.js";
import { icon } from "./icons.js";
import { h, iconButton, MUTED, setIcon, slider } from "./widgets.js";

const TYPES = { mp4: "video/mp4", m4v: "video/mp4", mov: "video/mp4", webm: "video/webm", mkv: "video/x-matroska", avi: "video/x-msvideo", mp3: "audio/mpeg",
  m4a: "audio/mp4", aac: "audio/aac", wav: "audio/wav", ogg: "audio/ogg", opus: "audio/ogg", flac: "audio/flac" };
const MAX_ZOOM = 8, MAX_LINE = 5000, HIDE_AFTER = 2500;

const clock = (seconds) => {
  seconds = Math.floor(seconds || 0);
  const hours = Math.floor(seconds / 3600), minutes = Math.floor(seconds / 60) % 60, rest = String(seconds % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
};

export const viewer = {
  screen: null, kind: null, showing: null,

  isOpen() { return !!this.screen; },

  open(showing, title, about) {
    this.stop();
    this.showing = showing;
    this.about = about;
    this.kind = null;
    if (!this.screen) this.build();
    this.title.textContent = title;
    this.say(null);
    this.saveButton.hidden = this.copyButton.hidden = true;
    this.controls.hidden = true;
    this.screen.querySelector(".reader")?.remove();
    this.stage.hidden = false;
    this.showText("Loading…");
    this.arrows();
    this.wake();
  },

  build() {
    this.title = h(".me.cut");
    this.details = h(".muted.cut", { style: "margin-top: 2px;" });
    this.copyButton = iconButton("copy", "Copy", () => { host.copy(this.text); this.say("Copied"); });
    this.saveButton = iconButton("save", "Save", () => { const message = this.viewed(); if (message) chat.save(message); });
    this.fullButton = iconButton("expand", "Full screen", () => this.setFull(!this.full));
    this.stage = h(".stage");
    this.playButton = iconButton("play", "Play", () => this.toggle());
    this.time = h(".muted");
    this.seek = slider(100, 0, (value) => { if (this.media) this.media.currentTime = value; });
    this.seek.step = "any";
    this.soundButton = iconButton("volume", "Mute", () => this.setVolume(this.volume.value > 0 ? 0 : this.loud || 100));
    this.volume = slider(100, app.client.media_volume, (value) => this.setVolume(value));
    this.volume.classList.add("short");
    this.controls = h(".mediabar.low", { hidden: true }, this.playButton, this.seek, this.time, h(".grow", { hidden: true }), this.soundButton, this.volume);
    this.before = h("button.arrow.before", { label: "Previous", onclick: () => this.step(-1) }, icon("left"));
    this.after = h("button.arrow.after", { label: "Next", onclick: () => this.step(1) }, icon("right"));
    this.screen = h(".viewer", {}, h(".mediabar", {}, h(".grow", {}, this.title, this.details), this.copyButton, this.saveButton, this.fullButton,
      iconButton("close", "Close", () => this.finish())), this.stage, this.controls, this.before, this.after);
    this.screen.addEventListener("pointerdown", () => this.wake());
    this.gestures();
    document.body.append(this.screen);
    this.setVolume(app.client.media_volume, false);
  },

  showText(text, symbol = null) {
    this.stage.replaceChildren(h(".says", {}, symbol ? icon(symbol, 64, MUTED) : null, h("span", { text })));
  },

  /** Replaces the line under the name for a few seconds, or puts it back. */
  say(text, problem = false) {
    clearTimeout(this.sayTimer);
    this.details.textContent = text || this.about;
    this.details.classList.toggle("error", !!text && problem);
    if (text) this.sayTimer = setTimeout(() => this.say(null), 4000);
  },

  // From a chat

  media_() {
    return chat.messages.filter((m) => m.image && (chat.photos.has(chat.place(m)) || !m.image.expired) ||
      m.file?.kind && (!m.file.expired || chat.lastFile === chat.place(m)));
  },

  viewed() { return this.showing === null ? null : chat.messages.find((m) => m.id === this.showing) ?? null; },

  async showMessage(message, found = null) {
    const all = this.media_(), place = all.findIndex((m) => m.id === message.id);
    const details = [message.mine ? "You" : message.sender ?? chat.now.name, message.day === message.time.slice(0, 5) ? message.time : `${message.day}, ${message.time}`];
    if (message.file) details.push(message.file.size);
    if (all.length > 1) details.push(`${place + 1} of ${all.length}`);
    this.open(message.id, message.file?.name ?? "Photo", details.join(" · "));
    found ??= await chat.load(message);
    if (this.showing !== message.id || !this.screen) return;  // you've moved on
    if (!found) { this.showText("Couldn't load this. Check your connection and try again."); return; }
    const url = `/media/file/${chat.place(message)}`;
    if (message.image) { found.photo ? this.showPhoto(url) : this.showText("Couldn't display this photo"); this.saveButton.hidden = !found.photo; return; }
    this.saveButton.hidden = false;
    if (found.kind === "fake") this.showText("This file doesn't match its name, so it can't be opened here. You can still save it.");
    else if (found.kind !== "text") this.play(url, message.file.name, found.kind, message.id);
    else if (found.text === null) this.showText("This can't be shown as text, but you can still save it");
    else this.read(found.text, message.file.name);
  },

  showProfile(name, url) {
    this.open(null, name, "Profile photo");
    this.showPhoto(url, true);
  },

  arrows() {
    const all = this.showing === null ? [] : this.media_(), place = all.findIndex((m) => m.id === this.showing);
    this.before.hidden = place <= 0;
    this.after.hidden = place < 0 || place >= all.length - 1;
  },

  step(way) {
    const all = this.media_(), next = all[all.findIndex((m) => m.id === this.showing) + way];
    if (next) this.showMessage(next);
  },

  /** After the chat changed. */
  check() {
    if (!this.screen || this.showing === null) return;
    if (!this.viewed()) { this.finish(); chat.say("That message was deleted"); } else this.arrows();
  },

  // Photos

  showPhoto(url, enlarge = false) {
    const image = h("img.shown", { src: url, alt: "", draggable: false });
    this.kind = "photo";
    this.zoom = 1;
    this.offset = [0, 0];
    image.onload = () => {
      if (image.parentNode !== this.stage && this.stage.contains(image)) return;
      const place = () => {
        const most = Math.min(this.stage.clientWidth / image.naturalWidth, this.stage.clientHeight / image.naturalHeight);
        // Photos never start out bigger than they really are. Profile photos are small, so those are enlarged a bit
        const scale = Math.min(most, enlarge ? 360 / Math.max(image.naturalWidth, image.naturalHeight) : 1);
        this.size = [image.naturalWidth * scale, image.naturalHeight * scale];
        [image.style.width, image.style.height] = this.size.map((n) => `${n}px`);
        this.move();
      };
      this.place = place;
      place();
    };
    image.onerror = () => this.showText("Couldn't display this photo");
    this.picture = image;
    this.stage.replaceChildren(image);
  },

  move() {
    const across = Math.max((this.size[0] * this.zoom - this.stage.clientWidth) / 2, 0), down = Math.max((this.size[1] * this.zoom - this.stage.clientHeight) / 2, 0);
    this.offset = [Math.max(-across, Math.min(across, this.offset[0])), Math.max(-down, Math.min(down, this.offset[1]))];
    this.picture.style.transform = `translate(calc(-50% + ${this.offset[0]}px), calc(-50% + ${this.offset[1]}px)) scale(${this.zoom})`;
  },

  /** Zooms while keeping what's under the point where it is. */
  zoomTo(zoom, x, y) {
    zoom = Math.max(1, Math.min(MAX_ZOOM, zoom));
    const box = this.stage.getBoundingClientRect(), at = [x - box.left - box.width / 2, y - box.top - box.height / 2];
    this.offset = this.offset.map((from, i) => at[i] - (at[i] - from) * (zoom / this.zoom));
    this.zoom = zoom;
    this.move();
  },

  gestures() {
    const fingers = new Map();
    let moved = false, apart = 0, last = 0, start = null, timer = null;
    const spread = () => { const [a, b] = [...fingers.values()]; return [Math.hypot(a.x - b.x, a.y - b.y), (a.x + b.x) / 2, (a.y + b.y) / 2]; };
    this.stage.addEventListener("pointerdown", (event) => {
      this.stage.setPointerCapture(event.pointerId);
      fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (fingers.size === 1) { moved = false; start = { x: event.clientX, y: event.clientY }; } else { moved = true; apart = spread()[0]; }
    });
    this.stage.addEventListener("pointermove", (event) => {
      const finger = fingers.get(event.pointerId);
      if (!finger) return;
      const by = [event.clientX - finger.x, event.clientY - finger.y];
      finger.x = event.clientX; finger.y = event.clientY;
      if (Math.hypot(event.clientX - start.x, event.clientY - start.y) > 8) moved = true;
      if (this.kind !== "photo" || !this.size) return;
      if (fingers.size === 2) { const [now, x, y] = spread(); this.zoomTo(this.zoom * now / (apart || now), x, y); apart = now; }
      else if (moved && this.zoom > 1) { this.offset = this.offset.map((from, i) => from + by[i]); this.move(); }
    });
    const up = (event) => {
      if (!fingers.delete(event.pointerId) || fingers.size || event.type === "pointercancel") return;
      if (moved) {
        const across = event.clientX - start.x;  // a swipe goes to the next one
        if (Math.abs(across) > 60 && Math.abs(across) > 2 * Math.abs(event.clientY - start.y) && !(this.kind === "photo" && this.zoom > 1)) this.step(across < 0 ? 1 : -1);
        return;
      }
      const double = Date.now() - last < 300;
      last = double ? 0 : Date.now();
      clearTimeout(timer);
      if (double) {
        if (this.kind === "photo" && this.size) this.zoomTo(this.zoom > 1 ? 1 : 2.5, event.clientX, event.clientY);
        else if (this.kind === "video") this.setFull(!this.full);
      } else if (this.kind === "video") timer = setTimeout(() => this.toggle(), 300);
      else if (this.kind === "photo") {
        const box = this.picture?.getBoundingClientRect(), { clientX: x, clientY: y } = event;
        if (box && (x < box.left || x > box.right || y < box.top || y > box.bottom)) timer = setTimeout(() => this.finish(), 300);
      }
    };
    this.stage.addEventListener("pointerup", up);
    this.stage.addEventListener("pointercancel", up);
    new ResizeObserver(() => { if (this.kind === "photo" && this.size) this.place?.(); }).observe(this.stage);
  },

  // Text

  async read(text, name) {
    this.kind = "text";
    this.text = text;
    this.copyButton.hidden = false;
    let lines = text.split("\n");
    if (lines.some((one) => one.length > MAX_LINE)) {
      lines = lines.map((one) => one.length <= MAX_LINE ? one : `${one.slice(0, MAX_LINE)}…`);
      this.say("Some lines are too long to show. Copy or save it to get everything.");
    }
    const showing = this.showing, code = await py("is_code", name);
    if (this.showing !== showing || this.kind !== "text") return;
    const rows = lines.map((one, i) => { const row = h("div", { textContent: one }); row.dataset.line = i + 1; return row; });
    const reader = h(`.reader${code ? ".code" : ""}`, {}, h("section", {}, ...rows));
    reader.style.setProperty("--room", `calc(${Math.max(String(rows.length).length, 2)}ch + 20px)`);
    this.stage.hidden = true;
    this.stage.after(reader);
    const shown = lines.join("\n"), slow = new Promise((done) => setTimeout(() => done("slow"), 10000));
    const colors = await Promise.race([py("color", shown, name).catch(() => "broken"), slow]);
    if (this.showing !== showing || this.kind !== "text") return;
    if (typeof colors === "string") { this.say(`Couldn't color this file, because ${colors === "slow" ? "it took too long" : "something went wrong"}`, true); return; }
    colors?.forEach((parts, i) => {
      if (!parts.length || !rows[i]) return;
      const pieces = [];
      let at = 0;
      for (const [from, length, color] of parts) {
        if (from > at) pieces.push(lines[i].slice(at, from));
        const piece = h("span", { text: lines[i].slice(from, from + length) });
        piece.style.color = color;
        pieces.push(piece);
        at = from + length;
      }
      rows[i].replaceChildren(...pieces, lines[i].slice(at));
    });
  },

  // Videos and sound

  async play(url, name, kind, showing) {
    this.kind = kind;
    const ending = name.split(".").pop().toLowerCase();
    const data = await (await fetch(url)).blob();
    if (this.showing !== showing || this.kind !== kind) return;
    this.url = URL.createObjectURL(new Blob([data], { type: TYPES[ending] ?? "" }));  // straight from memory
    const media = this.media = h(kind, { src: this.url, playsInline: true, autoplay: true });
    media.onloadedmetadata = () => { this.seek.set(0, media.duration || 1); this.tell(); };
    media.ontimeupdate = () => { if (!this.seek.matches(":active")) this.seek.set(media.currentTime); this.tell(); };
    media.onplay = media.onpause = media.onended = () => {
      setIcon(this.playButton, media.paused ? "play" : "pause");
      this.playButton.setAttribute("aria-label", media.paused ? "Play" : "Pause");
      this.wake();
    };
    media.onerror = () => { if (this.media === media) { this.controls.hidden = true; this.kind = null; this.showText("This can't be played here, but you can still save it"); } };
    for (const part of [this.playButton, this.seek, this.time]) part.hidden = false;
    this.controls.hidden = false;
    this.setVolume(+this.volume.value, false);
    if (kind === "video") this.stage.replaceChildren(media);
    else { this.showText(name, "note"); this.stage.append(media); }
    media.play().catch(() => {});
  },

  tell() { this.time.textContent = `${clock(this.media?.currentTime)} / ${clock(this.media?.duration)}`; },

  toggle() {
    if (this.media) { if (this.media.paused) this.media.play(); else this.media.pause(); }
  },

  pause() { this.media?.pause(); },

  setVolume(value, save = true) {
    this.volume.set(value);
    if (value) this.loud = value;
    setIcon(this.soundButton, value ? "volume" : "volume-off");
    this.soundButton.setAttribute("aria-label", value ? "Mute" : "Unmute");
    if (this.media) this.media.volume = (value / 100) ** 2;  // closer to how loud it sounds
    this.watching?.setVolume(this.loudness());
    if (!save) return;
    app.client.media_volume = value;
    clearTimeout(this.volumeTimer);
    this.volumeTimer = setTimeout(() => py("set_client", "media_volume", value), 500);
  },

  loudness() { return Math.round(app.client.media_volume ** 2 / 100); },  // in percent

  // Someone's camera or screen. watching draws on a canvas that it gives to showStream()

  openStream(title, watching) {
    this.open(null, title, "Screen share");
    this.kind = "stream";
    this.watching = watching;
  },

  showStream(canvas) { if (this.kind === "stream" && !this.stage.contains(canvas)) this.stage.replaceChildren(canvas); },

  showStreamSound() {
    for (const part of [this.playButton, this.seek, this.time]) part.hidden = true;
    this.controls.hidden = false;
  },

  // Full screen and closing

  setFull(on) {
    if (!this.screen || !!this.full === on) return;
    this.full = on;
    this.screen.classList.toggle("full", on);
    setIcon(this.fullButton, on ? "shrink" : "expand");
    host.fullScreen(on);
    this.wake();
  },

  /** Shows the controls. They only get out of the way of something that's moving in full screen. */
  wake() {
    clearTimeout(this.idle);
    this.screen?.classList.remove("still");
    if (this.full) this.idle = setTimeout(() => {
      if (this.full && (this.kind === "stream" || this.kind === "video" && this.media && !this.media.paused)) this.screen.classList.add("still");
    }, HIDE_AFTER);
  },

  stop() {
    const { watching } = this;
    this.watching = null;
    watching?.stop();
    if (this.media) { const old = this.media; this.media = null; old.pause(); old.removeAttribute("src"); old.load(); }
    if (this.url) { URL.revokeObjectURL(this.url); this.url = null; }
    this.picture = this.size = this.place = null;
    this.text = "";
  },

  back() {
    if (!this.screen) return false;
    if (this.full) this.setFull(false); else this.finish();
    return true;
  },

  finish() {
    if (!this.screen) return;
    this.setFull(false);
    this.screen.remove();
    this.screen = this.kind = this.showing = null;  // first, because stopping a stream runs this again
    this.stop();
    clearTimeout(this.idle);
    clearTimeout(this.sayTimer);
  },
};
