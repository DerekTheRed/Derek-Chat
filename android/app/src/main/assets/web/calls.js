// Calls. There's at most one at a time. It has a row at the top of your chats, and a page that opens like one.
import * as host from "./host.js";
import { py } from "./host.js";
import { app, chatRow } from "./app.js";
import { chat } from "./chat.js";
import { backButton, deviceSettings, safetyHelp } from "./pages.js";
import { ask, face, h, iconButton, line, note, page, pair, push, volumeRow } from "./widgets.js";
import { opusWorks, Voice } from "./voice.js";
import { CameraShare, Watch } from "./streams.js";
import { viewer } from "./viewer.js";

const SOUNDS = ["ring", "join", "leave", "share", "end"];

export const calls = {
  now: null,  // what's shown: {id, chat, name, caller, group, ...}
  voice: null, incoming: false, people: [], names: {}, screens: {}, share: null, problem: "", muted: false, since: null, status: "",
  done: new Set(),  // IDs of calls you've answered or declined, which shouldn't ring again
  sounds: {}, rows: new Map(),

  active() { return !!this.voice; },
  camera() { return !!this.share; },
  isRinging(chatId) { return this.incoming && this.now.chat === chatId; },
  async quality() { return await opusWorks() ? "High (Opus)" : "Basic (no Opus)"; },

  play(name, loop = false) {
    const sound = this.sounds[name] ??= new Audio(`/assets/${name}.wav`);
    sound.loop = loop;
    sound.currentTime = 0;
    sound.play().catch(() => {});  // the file might not be there
  },

  stopRinging() { this.incoming = false; this.sounds.ring?.pause(); host.forget("call"); },

  adjust(name, value) {
    if (name === "camera") { if (this.share) { this.share.stop(); this.toggleCamera(); } } else this.voice?.adjust(name, value);
  },

  // The row above your chats, and the page

  showRow() {
    if (!app.now || !app.callRow) return;
    app.callRow.hidden = !this.now;
    if (!this.now) { app.callRow.replaceChildren(); return; }
    const found = app.now.chats.find((entry) => entry.id === this.now.chat);
    app.callRow.replaceChildren(chatRow({ id: this.now.chat, name: this.now.name, subtitle: this.status, status: "invite", call: true, group: this.now.group, picture: found?.picture },
      ["call", "call settings"].includes(app.page), () => app.show("call")));
  },

  screen() {
    if (!this.now) return null;
    this.from = app.open ?? this.from;  // the chat to go back to afterwards
    app.open = null;
    const found = app.now.chats.find((entry) => entry.id === this.now.chat);
    this.noteText = h(".muted.cut");
    this.statusText = h(".title");
    this.list = h(".in-call");
    this.preview = h(".preview", { hidden: true });  // your own camera, while it's on
    this.empty = note("Nobody else is here yet.");
    this.answerButton = push("Answer", () => this.answer(), "send");
    this.muteButton = push("Mute", () => this.toggleMute());
    this.cameraButton = push("Camera", () => this.toggleCamera());
    this.endButton = push("Hang up", () => this.hangUp(), "danger");
    const made = h("", { style: "display: flex; flex-direction: column; flex: 1; min-height: 0;" },
      h(".top", {}, backButton(() => app.goHome()), face(`chat/${this.now.chat}`, found?.picture, this.now.group),
        h(".grow", {}, h(".title.cut", { text: this.now.name }), this.noteText), this.statusText, iconButton("dots", "Call settings", () => app.show("call settings"))),
      line(), this.list, this.preview, line(), h(".bottom", {}, h(".pair.grow", {}, this.answerButton, this.muteButton, this.cameraButton, this.endButton)));
    made.back = () => app.goHome();
    this.rows = new Map();
    this.draw();
    return made;
  },

  async settingsPage() {
    const details = app.now.chats.some((entry) => entry.id === this.now?.chat) ? await py("details", this.now.chat) : null;
    const number = details?.info.safety;
    return page("Call settings", [[await deviceSettings()], ...(number ? [[note("Safety number"), h(".safety.pick", { text: number }), note(safetyHelp(details))]] : [])],
      () => app.show("call"), { width: 460 });
  },

  setStatus(text) {
    this.status = text;
    if (this.statusText) this.statusText.textContent = text;
    const under = app.callRow?.querySelector(".under");
    if (under) under.textContent = text; else this.showRow();
  },

  /** Updates the page to match everything above. */
  draw() {
    this.showRow();
    if (!this.list || !this.now) return;
    const others = this.people.filter((id) => id !== app.now.me.id), count = this.people.length;
    for (const [id, row] of this.rows) if (!others.includes(id)) { row.remove(); this.rows.delete(id); }
    for (const id of others) if (!this.rows.has(id)) this.rows.set(id, this.personRow(id));
    for (const [id, row] of this.rows) row.view.hidden = !this.screens[id];
    if (others.length) { this.empty.remove(); for (const row of this.rows.values()) if (!row.isConnected || row.parentNode !== this.list) this.list.append(row); } else this.list.replaceChildren(this.empty);
    this.noteText.textContent = this.problem || (this.share ? "Your camera is on" : count > 1 ? `${count} people in this call` : "Call");
    this.noteText.classList.toggle("error", !!this.problem);
    this.statusText.textContent = this.status;
    this.answerButton.hidden = !this.incoming;
    this.muteButton.hidden = this.cameraButton.hidden = !this.voice;
    this.muteButton.textContent = this.muted ? "Unmute" : "Mute";
    this.cameraButton.disabled = this.since === null;
    this.preview.hidden = !this.share;
    if (!this.share) this.preview.replaceChildren();
    else if (this.share.video && this.share.video.parentNode !== this.preview) { this.preview.replaceChildren(this.share.video); this.share.video.play().catch(() => {}); }
    this.cameraButton.textContent = this.share ? "Stop camera" : "Camera";
    this.endButton.textContent = this.incoming ? "Decline" : "Hang up";
  },

  nameOf(id) { return this.now.group ? this.names[id] ?? "Someone" : this.now.name; },

  personRow(id) {
    const people = chat.now?.id === this.now.chat ? chat.now.faces : {}, found = app.now.chats.find((entry) => entry.id === this.now.chat);
    const view = push("View", () => this.watch(id), "send");
    const row = h(".person-row", {}, this.now.group ? face(`person/${id}`, people[id] ?? null, false, ".small") : face(`chat/${this.now.chat}`, found?.picture, false, ".small"),
      h(".who.cut", { text: this.nameOf(id) }), view, volumeRow(this.volumes?.[id] ?? 100, (value) => this.changeVolume(id, value)));
    row.view = view;
    return row;
  },

  changeVolume(id, value) {
    this.volumes[id] = value;
    this.voice?.volume(id, value);
    this.changed = { ...this.changed, [id]: value };
    clearTimeout(this.saving);  // saved once you stop dragging, instead of at every step
    this.saving = setTimeout(() => { py("set_call_volumes", this.changed); this.changed = {}; }, 500);
  },

  // Starting and joining

  /** The phone button in a chat. Joins the chat's call if there already is one. */
  async start(chatId) {
    if (this.voice) { app.show("call"); return; }  // one at a time, so this shows the one you're in
    if (this.starting) return;
    this.starting = true;
    try {
      if (!await host.permission("microphone")) { chat.say("Derek Chat isn't allowed to use the microphone. You can change that in your phone's settings."); return; }
      const existing = app.now.calls.find((entry) => entry.chat === chatId);
      const details = await py(existing ? "join_call" : "start_call", chatId);
      if (details.error) { await app.refresh(); chat.say(details.error); return; }  // someone might have just started one
      await this.join(chatId, details, !existing);
    } finally { this.starting = false; }
  },

  async answer() {
    if (!await host.permission("microphone")) { this.problem = "Derek Chat isn't allowed to use the microphone"; this.draw(); return; }
    const { chat: chatId } = this.now;
    const details = await py("join_call", chatId);
    if (details.error) this.over(); else await this.join(chatId, details, false);  // it just ended
  },

  async join(chatId, details, mine) {
    this.stopRinging();
    const was = app.now.chats.find((entry) => entry.id === chatId);
    this.now = { id: details.id, chat: chatId, name: details.name ?? was?.name ?? "Call", caller: details.caller, group: details.group };
    this.done.add(details.id);
    if (details.unsafe) { this.fail("This call wasn't started by someone in this chat, so it isn't safe to join."); return; }
    Object.assign(this, { people: [], screens: {}, problem: "", muted: false, since: null, names: details.names, volumes: details.volumes, knowsScreens: false, mine });
    const only = (work) => (...values) => { if (this.voice === voice) work(...values); };  // an old call can still be closing
    const voice = new Voice(app.now.server, app.now.token, { ...details, me: app.now.me.id }, { mic: app.client.mic, mic_volume: app.client.mic_volume, volumes: { ...details.volumes } }, {
      people: only((people, names) => this.peopleChanged(people, names)), screens: only((screens) => this.screensChanged(screens)),
      speaking: only((talking) => { for (const [id, row] of this.rows) row.classList.toggle("talking", talking.includes(id)); }),
      ended: only((reason) => this.ended(reason)), problem: only((text) => { this.problem = text; this.draw(); }),
    });
    this.voice = voice;
    app.callChanged();
    this.status = mine ? "Calling…" : "Connecting…";
    await app.show("call");
    if (mine) { this.play("ring", true); this.addLine("call"); }  // so you can hear that it's ringing for them
  },

  peopleChanged(people, names) {
    const before = new Set(this.people), now = new Set(people), me = app.now.me.id;
    for (const [id, name] of Object.entries(names)) if (name) this.names[id] = name;
    this.people = people;
    if (people.some((id) => !before.has(id) && id !== me)) this.play("join");  // or they were here when you joined
    else if (people.length > 1 && [...before].some((id) => !now.has(id))) this.play("leave");
    if (people.length > 1 && this.since === null) {
      this.stopRinging();
      this.since = Date.now();
      this.setStatus("0:00");
      this.clock = setInterval(() => {
        const seconds = Math.floor((Date.now() - this.since) / 1000), hours = Math.floor(seconds / 3600), two = (n) => String(n).padStart(2, "0");
        this.setStatus(hours ? `${hours}:${two(Math.floor(seconds / 60) % 60)}:${two(seconds % 60)}` : `${Math.floor(seconds / 60)}:${two(seconds % 60)}`);
      }, 1000);
    }
    this.draw();
  },

  /** Adds a line to the chat, like "derek started a call". It's encrypted like any message. */
  addLine(kind) { py("call_line", this.now.chat, kind).then(() => app.refresh()); },

  // Cameras and screens

  screensChanged(screens) {
    if (this.knowsScreens && Object.entries(screens).some(([id, session]) => this.screens[id] !== session)) this.play("share");
    this.knowsScreens = true;
    this.screens = screens;
    if (this.watching && screens[this.watching.id] !== this.watching.session) viewer.finish();  // they stopped
    this.draw();
  },

  watch(id) {
    const session = this.screens[id];
    if (!session || !this.voice) return;
    const mine = () => this.watching?.stream === stream;
    const stream = new Watch(app.now.server, app.now.token, this.now.id, id, session, viewer.loudness(), {
      shown: (canvas) => { if (mine()) viewer.showStream(canvas); }, sound: () => { if (mine()) viewer.showStreamSound(); },
      started: (camera) => { if (mine()) { viewer.about = camera ? "Camera" : "Screen share"; viewer.say(null); } },
      ended: () => { if (mine()) { this.watching = null; viewer.finish(); } },
    });
    viewer.openStream(this.nameOf(id), stream);
    this.watching = { id, session, stream };
  },

  async toggleCamera() {
    if (this.share) { this.share.stop(); return; }
    if (!await host.permission("camera")) { this.problem = "Derek Chat isn't allowed to use the camera"; this.draw(); return; }
    if (!this.voice || this.share) return;
    this.problem = "";
    const share = this.share = new CameraShare(app.now.server, app.now.token, this.now.id, app.now.me.id, app.client.camera, app.now.limits, () => this.draw(), (problem) => {
      if (this.share !== share) return;
      this.share = null;
      this.voice?.share(null);
      this.problem = problem;
      app.callChanged();
      this.draw();
    });
    this.voice.share(share.key());  // so the others know that it's really from you
    app.callChanged();
    this.draw();
  },

  // Ending

  toggleMute() { this.muted = !this.muted; this.voice.muted = this.muted; this.draw(); },

  /** Also declines a call that's ringing. */
  hangUp() {
    if (this.voice) {
      const talking = this.since !== null;
      // A call ends when only one person is left, and whoever ends it adds the line saying so
      if (talking ? this.people.length <= 2 : this.now.caller === app.now.me.id) this.addLine("call_ended");
      const { voice } = this;
      this.voice = null;
      voice.hangUp();
      if (!talking) py("decline_call", this.now.id);  // in case it hadn't connected yet
    } else if (this.incoming) {
      this.done.add(this.now.id);
      py("decline_call", this.now.id);
    }
    this.over(this.since !== null);
  },

  /** Someone else ended it, or something went wrong. */
  ended(reason) {
    this.voice = null;
    if (reason === "elsewhere" || reason === "busy") {
      this.fail(reason === "elsewhere" ? "You're already in this call on another device." : "You're already in another call on another device.");
      return;
    }
    // Nobody else is left to add these. If someone hung up, their app already did
    const mine = this.now.caller === app.now.me.id, add = { dropped: "call_ended", "no answer": mine && "call_missed", declined: mine && "call_declined" }[reason];
    if (add) this.addLine(add);
    this.over(true);
  },

  /** Puts away the call's row and page. */
  over(sound = false) {
    const here = ["call", "call settings"].includes(app.page);
    this.stopRinging();
    clearInterval(this.clock);
    if (sound) this.play("end");
    this.share?.stop();
    if (this.watching) viewer.finish();
    Object.assign(this, { watching: null, since: null, people: [], screens: {}, now: null, list: null, preview: null, rows: new Map() });
    this.showRow();
    app.callChanged();
    const { from } = this;
    this.from = null;
    if (here) { if (app.now.chats.some((entry) => entry.id === from)) app.openChat(from); else app.goHome(); }
  },

  fail(why) {
    const { chat: chatId } = this.now;
    this.over();
    ask("Call failed", why, async () => { await app.openChat(chatId); this.start(chatId); }, { button: "Call again" });
  },

  /** Notices calls that started or stopped ringing. */
  check(found) {
    if (this.incoming) {
      const call = found.find((entry) => entry.id === this.now.id);
      if (call?.ringing) { this.people = call.people; this.draw(); return; }  // more of the group might have joined
      const { chat: chatId, name, quiet, group, picture } = this.now;
      this.over();
      if ((!call || !call.people.includes(app.now.me.id)) && !quiet) app.notify({ chat: chatId, title: name, lines: [[null, "Missed call"]], group, picture });  // unless you answered on another device
    }
    if (this.voice || this.starting) return;
    const call = found.find((entry) => entry.ringing && entry.ready && entry.safe && !this.done.has(entry.id));
    if (!call) return;
    const photo = app.now.chats.find((entry) => entry.id === call.chat)?.picture ? `chat/${call.chat}` : null;
    this.now = { ...call, picture: photo };
    this.incoming = true;
    this.people = call.people;
    this.names = { [call.caller]: call.caller_name };
    this.volumes = {};
    this.problem = "";
    this.status = call.group ? `${call.caller_name} is calling` : "Calling you";
    this.draw();
    if (call.quiet) return;
    if (!app.visible) { host.notify({ chat: call.chat, title: call.name, lines: [[null, "Incoming call"]], call: true, group: call.group, picture: photo }); return; }
    host.forget("call");  // the screen itself rings now
    this.play("ring", true);
    if (app.visible && !app.page) app.show("call");  // the list with its row is out of sight on a phone
  },

  /** For when the app is closing or you're logging out. */
  async leave() {
    if (this.incoming) { this.over(); return; }
    if (!this.voice) return;
    if (this.people.length === 2 || this.since === null && this.now.caller === app.now.me.id) await py("call_line", this.now.chat, "call_ended").catch(() => {});
    const { voice } = this;
    this.voice = null;
    await voice.hangUp();
    this.over();
  },
};
