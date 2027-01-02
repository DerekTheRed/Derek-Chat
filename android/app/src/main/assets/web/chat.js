// The open chat: its messages, writing them, and sending photos and files.
import * as host from "./host.js";
import { py } from "./host.js";
import { app } from "./app.js";
import { calls } from "./calls.js";
import { takePhoto } from "./camera.js";
import { icon } from "./icons.js";
import { backButton } from "./pages.js";
import { preparePhoto } from "./photos.js";
import { scanKey } from "./scan.js";
import { ask, asking, BLUE, face, field, h, HEART, iconButton, line, menu, MUTED, onHold, push, RED, setIcon, squareButton } from "./widgets.js";
import { viewer } from "./viewer.js";

const PAGE = 30;  // messages shown when a chat opens, and added each time you scroll to the top
const GROUP_SECONDS = 300;  // messages closer together than this share one time, under the last one
const TYPING_SHOWN = 6000;  // milliseconds until someone stops being shown as typing, unless their app says it again
const TYPING_AGAIN = 3000;  // how often your own app says it
const LINES = 5;  // how tall the message box can get

export const chat = {
  now: null,  // what refresh() said about the open chat
  typing: new Map(),  // "chat/person" -> until when they're shown as typing, and their newest message before it
  said: { chat: null, at: 0 },  // where you were last said to be typing
  messages: [], count: PAGE, photos: new Map(), states: new Map(), drafts: new Map(),

  reset() {
    this.now = null;
    this.messages = [];
    this.photos.clear();  // "chat/message" -> what load() said about it
    this.states.clear();  // the same -> what a file's bubble says while loading
    this.drafts.clear();
    this.typing.clear();
    this.said = { chat: null, at: 0 };
    this.toSend = [];
    this.build();
  },

  have(id) { return this.now?.id === id ? this.now.number : -1; },

  build() {
    this.photo = face(null, null);
    this.photo.onclick = () => { if (this.now?.picture) viewer.showProfile(this.now.name, `/media/chat/${this.now.id}?${this.now.picture}`); };
    this.groupIcon = icon("people", 16, "#ededed");
    this.name = h(".title.cut");
    this.label = h(".muted.cut");
    this.callButton = iconButton("phone", "Call", () => calls.start(this.now.id));
    this.list = h(".messages");
    this.list.addEventListener("scroll", () => this.scrolled(), { passive: true });
    this.problem = h(".problem", { hidden: true });
    this.replyText = h(".muted.cut.grow");
    this.replyBar = h(".replying", { hidden: true }, this.replyText, iconButton("close", "Cancel reply", () => this.stopReplying()));
    this.input = h("textarea", { placeholder: "Write a message", rows: 1 });
    this.input.addEventListener("input", () => { this.fit(); this.sayTyping(!this.editing && this.input.value.trim() ? this.now?.id : null); });
    this.input.addEventListener("keydown", (event) => {  // on a phone's own keyboard, Enter starts a new line
      if (event.key === "Enter" && !event.shiftKey && matchMedia("(pointer: fine)").matches) { event.preventDefault(); this.send(); }
    });
    this.counter = h(".counter", { hidden: true });
    this.attach = h(".attach", {}, iconButton("photos", "Send from photos", () => this.pick("photos")),
      iconButton("clip", "Send from files", () => this.pick("files")), iconButton("camera", "Take a photo", () => this.pick("camera")));
    this.sendButton = squareButton("send", "Send", () => this.send());
    this.cancelEdit = push("Cancel", () => this.stopEditing(), "fit");
    this.writing = h(".bar", {}, this.attach, h(".typing", {}, this.input, this.counter), this.sendButton, this.cancelEdit);
    this.keyBox = field("Chat key or account key", () => this.submitKey());
    this.locked = h(".bar.flat", {}, this.keyBox, squareButton("scan", "Scan QR code", async () => { const key = await scanKey(); if (key) { this.keyBox.value = key; this.submitKey(); } }),
      squareButton("unlock", "Decrypt", () => this.submitKey()));
    this.noticeText = h(".muted.grow");
    this.acceptButton = push("Accept", () => this.answer("accept"), "send.fit");
    this.declineButton = push("Decline", () => this.answer("decline"), "fit");
    this.pending = h(".bar.flat", {}, this.noticeText, this.acceptButton, this.declineButton);
    this.screen = h("", { style: "display: flex; flex-direction: column; flex: 1; min-height: 0;" },
      h(".top", {}, backButton(() => app.goHome()), this.photo, h(".grow", {}, h(".row", { style: "gap: 6px;" }, this.groupIcon, this.name), this.label),
        this.callButton, iconButton("dots", "Chat info", () => app.show("info"))), line(), this.list,
      h(".compose", {}, this.problem, this.replyBar, line(), this.writing, this.locked, this.pending));
    this.screen.back = () => app.goHome();
    this.screen.shown = () => { this.fit(); if (this.bottom !== false) this.list.scrollTop = this.list.scrollHeight; };
    // Keeps the newest message in view when the keyboard opens
    new ResizeObserver(() => { if (this.bottom) this.list.scrollTop = this.list.scrollHeight; }).observe(this.list);
  },

  open(id, entry) {
    if (this.now?.id !== id) {
      if (this.now) this.drafts.set(this.now.id, this.editing ? this.draft : this.input.value);
      this.sayTyping(null);
      this.closePicker();
      this.stopReplying();
      this.stopEditing();
      this.toSend = [];
      this.now = null;
      this.messages = [];
      this.count = PAGE;
      this.bottom = true;
      this.drawn = new Map();
      this.list.replaceChildren();
      this.input.value = this.drafts.get(id) ?? "";
      this.keyBox.value = "";
    }
    this.say(null);
    this.name.textContent = entry.name;
    this.photo.show(`chat/${id}`, entry.picture, entry.group);
    this.groupIcon.style.display = entry.group ? "" : "none";
    if (!this.now) { this.label.textContent = ""; for (const bar of [this.writing, this.locked, this.pending, this.callButton]) bar.hidden = true; }
  },

  /** Shows what refresh() found. */
  update(found) {
    const first = !this.now;
    if (!found.messages && !first) found.messages = this.messages;
    this.now = found;
    const { status } = found, call = app.now.calls.find((entry) => entry.chat === found.id), ready = status === "ready";
    let label = found.label;
    if (call && !calls.active() && call.people.length) label = `${call.people.length} in a call. Select the phone to join.`;
    this.name.textContent = found.name;
    this.photo.show(`chat/${found.id}`, found.picture, found.group);
    this.groupIcon.style.display = found.group ? "" : "none";
    this.label.textContent = found.problem || label;
    this.label.classList.toggle("error", !!found.problem);
    setIcon(this.callButton, "phone", call ? BLUE : "#d4d4d4");
    this.callButton.hidden = !(ready && app.now.can_call);
    this.writing.hidden = !ready;
    this.locked.hidden = status !== "nokey";
    this.pending.hidden = ready || status === "nokey";
    this.attach.hidden = !!this.editing;
    this.cancelEdit.hidden = !this.editing;
    this.sendButton.disabled = false;
    this.noticeText.textContent = { invite: found.invite, joining: "You'll be let in once someone in the group is online", waiting: `Waiting for ${found.name} to accept`,
      old: "This chat is from an old version and can't be read" }[status] ?? "";
    this.acceptButton.hidden = status !== "invite";
    this.declineButton.hidden = !["invite", "waiting", "joining"].includes(status);
    this.declineButton.textContent = { invite: "Decline", joining: "Leave" }[status] ?? "Cancel";
    const messages = found.messages ?? [];
    if (!first && messages.length > this.messages.length) {
      const added = messages.length - this.messages.length;
      this.count += added;  // so nothing disappears from the top
      if (messages.slice(-added).some((m) => m.mine)) this.bottom = true;  // you just sent one
    }
    this.messages = messages;
    this.draw();
    this.fit();
  },

  // Messages

  /** Takes in what the server said about someone typing. Returns false if it was about something else. */
  heard(text) {
    let found;
    try { found = JSON.parse(text); } catch { return false; }
    if (typeof found?.chat !== "string" || typeof found.user !== "string") return false;
    const place = `${found.chat}/${found.user}`;
    if (found.typing !== true) this.typing.delete(place);
    else if (app.now?.chats.some((entry) => entry.id === found.chat)) {
      this.typing.set(place, { ...this.typing.get(place), until: Date.now() + TYPING_SHOWN });
      setTimeout(() => { if (this.now) this.draw(); }, TYPING_SHOWN + 50);
    }
    if (this.now?.id === found.chat) this.draw();
    return true;
  },

  /** A message that says "..." for everyone who's typing, to show under the real ones. */
  typists() {
    const { id, group, people, info } = this.now, found = [];
    for (const [place, entry] of this.typing) {
      const person = place.slice(id.length + 1), member = people.find((p) => p.id === person && p.state === "joined" && !p.you);
      if (place.startsWith(`${id}/`)) {
        const newest = [...this.messages].reverse().find((m) => m.sender_id === person)?.id ?? null;
        entry.after ??= { newest };
        if (entry.after.newest !== newest) entry.until = 0;  // this is what they were typing
      }
      if (entry.until <= Date.now()) this.typing.delete(place);
      else if (place.startsWith(`${id}/`) && (group ? member : person === info.person))
        found.push({ id: `typing ${person}`, typing: true, locked: false, sender_id: person, mine: false, text: "...", sender: group ? member.name : null,
          event: false, reply_to: null, reactions: [], at: "", edited: false, time: "\u00a0", image: null, file: null });  // a blank time, so it's as tall as other messages
    }
    return found;
  },

  /** Tells the server which chat you're typing in, or null for none. Hiding your online status hides this too. */
  sayTyping(id) {
    const before = this.said;
    if (!app.now?.privacy.show_online) id = null;
    if (before.chat && before.chat !== id) app.live.say({ chat: before.chat, typing: false });
    if (id && (id !== before.chat || Date.now() - before.at >= TYPING_AGAIN)) {
      app.live.say({ chat: id, typing: true });
      this.said = { chat: id, at: Date.now() };
    } else if (!id) this.said = { chat: null, at: 0 };
  },

  draw() {
    const from = Math.max(0, this.messages.length - this.count), shown = [...this.messages.slice(from), ...this.typists()], drawn = new Map();
    const byId = new Map(this.messages.map((m) => [m.id, m]));
    const newest = [...this.messages].reverse().find((m) => m.mine && !m.event)?.id;
    let inRow = false;
    shown.forEach((message, i) => {
      const after = shown[i + 1];
      const run = !!after && after.mine === message.mine && after.sender === message.sender && after.event === message.event && after.typing === message.typing &&
        (Date.parse(after.at) - Date.parse(message.at)) / 1000 < GROUP_SECONDS;
      const look = {
        message, time: message.event || run && !message.edited ? null : message.time + (message.edited ? " · edited" : "") + (message.id === newest && this.now.receipt ? ` · ${this.now.receipt}` : ""),
        sender: message.sender && !inRow ? message.sender : null, face: message.sender ? (run ? "" : this.now.faces[message.sender_id] ?? "none") : null,
        quote: message.reply_to !== null ? this.describe(byId.get(message.reply_to)) : null,
        state: this.states.get(this.place(message)) ?? null, photo: this.photos.get(this.place(message)) ?? null,
      };
      inRow = run;
      const sign = JSON.stringify(look);
      let made = this.drawn?.get(message.id);
      if (made?.sign !== sign) { const lit = made?.bubble.classList.contains("lit"); made = this.bubble(look); made.sign = sign; if (lit) made.bubble.classList.add("lit"); }
      drawn.set(message.id, made);
    });
    this.drawn = drawn;
    const wanted = [...drawn.values()], old = this.list.children;
    if (wanted.length !== old.length || wanted.some((made, i) => made !== old[i])) {
      const height = this.list.scrollHeight, top = this.list.scrollTop;
      const keep = this.keepPlace;
      wanted.forEach((made, i) => { if (this.list.children[i] !== made) this.list.insertBefore(made, this.list.children[i] ?? null); });
      while (this.list.children.length > wanted.length) this.list.lastChild.remove();
      if (this.bottom) this.list.scrollTop = this.list.scrollHeight;
      else if (keep) this.list.scrollTop = top + this.list.scrollHeight - height;
    }
    this.keepPlace = false;
  },

  place(message) { return `${this.now.id}/${message.id}`; },

  scrolled() {
    const { scrollTop, scrollHeight, clientHeight } = this.list;
    this.bottom = scrollTop + clientHeight >= scrollHeight - 40;
    if (scrollTop <= 80 && this.count < this.messages.length) { this.count += PAGE; this.keepPlace = true; this.draw(); }
  },

  bubble({ message, time, sender, face: version, quote, state, photo }) {
    let bubble;
    if (message.event) bubble = h(".bubble.event", { text: message.text });
    else if (message.image) bubble = this.photoBubble(message, state, photo);
    else if (message.file) bubble = this.fileBubble(message, state);
    else bubble = h(`.bubble${message.locked ? ".locked" : ""}`, { text: message.text });
    const made = h(`.message${message.event ? ".event" : message.mine ? ".mine" : ""}${version !== null ? ".grouped" : ""}`);
    if (sender) made.append(h(".sender.cut", { text: sender }));
    if (quote !== null) made.append(h(".quote.cut", { text: quote, onclick: () => this.jumpTo(message.reply_to) }));
    if (version !== null) made.append(version === "" ? h(".face.small") : face(`person/${message.sender_id}`, version === "none" ? null : version, false, ".small"));
    made.append(bubble);
    if (message.reactions.length)
      made.append(h(".reactions", {}, ...message.reactions.map(({ emoji, count, mine }) =>
        h(`button.reaction${mine ? ".my" : ""}`, { text: count === 1 ? emoji : `${emoji} ${count}`, onclick: () => this.react(message.id, emoji) }))));
    if (time !== null) made.append(h(".time", { text: time }));
    if (version) made.querySelector(".face").style.gridRow = [...made.children].filter((part) => !part.classList.contains("face")).indexOf(bubble) + 1;
    made.bubble = bubble;
    if (!message.event && !message.typing) {
      onHold(bubble, (x, y) => this.openMenu(message, x, y));
      let last = 0;
      bubble.addEventListener("click", () => {
        if (bubble.held) return;  // that was for the menu
        if (message.image) { this.openPhoto(message); return; }
        if (message.file) { this.openFile(message); return; }
        if (Date.now() - last < 300 && !message.locked) { last = 0; this.react(message.id, HEART); } else last = Date.now();
      });
    }
    return made;
  },

  photoBubble(message, state, photo) {
    const { width, height, expired } = message.image, bubble = h(".bubble.picture"), scale = Math.min(1, 260 / width, 260 / height);
    const size = expired && !photo ? [210, 50] : [Math.max(70, Math.round(width * scale)), Math.max(50, Math.round(height * scale))];
    [bubble.style.width, bubble.style.height] = size.map((n) => `${n}px`);  // its final size right away, so nothing jumps
    if (photo) {
      if (photo.photo) bubble.append(h("img", { src: `/media/file/${this.place(message)}`, alt: "Photo", draggable: false, onerror: () => { bubble.textContent = "Couldn't display this photo"; } }));
      else bubble.textContent = "Couldn't display this photo";
    } else if (expired) bubble.textContent = "This photo has expired";
    else { bubble.textContent = state ?? "Loading…"; if (!state) this.load(message); }
    return bubble;
  },

  fileBubble(message, state) {
    const { name, size, kind, expired } = message.file, here = this.lastFile === this.place(message);
    const under = expired && !here ? `${size} · Expired` : state ?? `${size} · Select to ${{ text: "read", video: "play", audio: "play" }[kind] ?? "save"}`;
    return h(".bubble.file", {}, h(".cut", { text: name }), h(".cut", { text: under }));
  },

  /** Downloads a photo or file once. Returns what load() in bridge.py said, or null. */
  async load(message) {
    const place = this.place(message);
    if (this.photos.has(place)) return this.photos.get(place);
    this.loading ??= new Map();
    if (!this.loading.has(place)) {
      const [id, number] = [this.now.id, message.id];
      if (message.file) this.setState(place, "Downloading…");
      this.loading.set(place, py("load", id, number).catch(() => null).then((found) => {
        this.loading.delete(place);
        if (found && message.image) this.photos.set(place, found);
        if (found && message.file) this.lastFile = place;
        this.setState(place, found ? null : "Couldn't load. Select to try again.");
        return found;
      }));
    }
    return this.loading.get(place);
  },

  setState(place, text) {
    if (text) this.states.set(place, text); else this.states.delete(place);
    if (this.now && place.startsWith(this.now.id)) this.draw();
  },

  openPhoto(message) {
    const photo = this.photos.get(this.place(message));
    if (photo?.photo) viewer.showMessage(message);
    else if (!photo && !message.image.expired) { this.states.delete(this.place(message)); this.load(message); this.draw(); }
  },

  async openFile(message) {
    const place = this.place(message);
    if (message.file.expired && this.lastFile !== place) return;
    const found = await this.load(message);
    if (!found || this.now?.id !== place.split("/")[0]) return;
    if (message.file.kind) viewer.showMessage(message, found);
    else this.save(message);
  },

  async save(message) {
    const found = message.image ? this.photos.get(this.place(message)) : await this.load(message);
    if (!found) return;
    const problem = await host.save(`file/${this.place(message)}`, message.image ? `photo.${found.ending}` : message.file.name);
    if (viewer.isOpen()) { if (problem !== "") viewer.say(problem ?? "Saved", !!problem); } else this.say(problem);
  },

  describe(message) {
    if (!message) return "Deleted message";
    return `${message.mine ? "You" : message.sender ?? this.now.name}: ${message.text.split(/\s+/).join(" ").slice(0, 200)}`;
  },

  jumpTo(id) {
    const place = this.messages.findIndex((m) => m.id === id);
    if (place < 0) return;  // it was deleted
    this.count = Math.max(this.count, this.messages.length - place + 5);
    this.bottom = false;
    this.draw();
    const { bubble } = this.drawn.get(id);
    bubble.scrollIntoView({ block: "center" });
    bubble.classList.add("lit");
    setTimeout(() => bubble.classList.remove("lit"), 1000);
  },

  async openMenu(message, x, y) {
    if (message.locked) return;  // there's nothing to copy, and no way to reply or react
    const attached = message.image || message.file, hearted = message.reactions.some((r) => r.mine && r.emoji === HEART);
    const choices = [hearted ? "Remove heart" : "Heart", "React", "Reply"];
    if (!attached) choices.push("Copy");
    if (message.image && this.photos.has(this.place(message))) choices.push("Save photo");
    if (message.file && !(message.file.expired && this.lastFile !== this.place(message))) choices.push("Save file");
    if (message.mine) choices.push(...(attached ? ["Delete"] : ["Edit", "Delete"]));
    const picked = await menu(choices, x, y);
    if (picked === "Copy") host.copy(message.text);
    else if (picked === "Save photo" || picked === "Save file") this.save(message);
    else if (picked === "Heart" || picked === "Remove heart") this.react(message.id, HEART);
    else if (picked === "React") this.openPicker(message.id);
    else if (picked === "Reply") this.reply(message);
    else if (picked === "Edit") this.edit(message);
    else if (picked === "Delete") ask("Delete message?", "This permanently deletes the message for everyone. This can't be undone.", () => this.remove(message));
  },

  async remove(message) {
    const error = await py("delete_message", this.now.id, message.id);
    if (!error && this.editing?.id === message.id) this.stopEditing();
    this.say(error);
    app.refresh();
  },

  async react(id, emoji) {
    const message = this.messages.find((m) => m.id === id);  // looked up again, because it may have changed
    if (!message) return;
    // One each: a new emoji replaces yours, and the same one again removes it
    const mine = message.reactions.find((r) => r.mine)?.emoji;
    this.say(await py("react", this.now.id, id, emoji === mine ? null : emoji));
    app.refresh();
  },

  // The emoji picker

  async openPicker(id) {
    this.emojis ??= await py("emojis");
    const list = h(".emojis"), search = field("Search or paste an emoji", () => list.firstChild?.click());
    const choose = (emoji) => { this.closePicker(); this.react(id, emoji); };
    const show = async () => {
      const typed = search.value.trim(), words = typed.toLowerCase().split(/\s+/);
      const found = typed && /[^\x00-\x7f]|[#*\d]/.test(typed) && await py("is_emoji", typed) ? [[typed, ""]] : this.emojis.filter(([, name]) => words.every((word) => name.toLowerCase().includes(word)));
      if (typed !== search.value.trim()) return;  // you've typed more since
      list.replaceChildren(...found.map(([emoji, name]) => h("button", { text: emoji, label: name, onclick: () => choose(emoji) })));
    };
    search.addEventListener("input", show);
    this.picker = h(".shade", {}, h(".ask.picker", {}, search, list, push("Cancel", () => this.closePicker())));
    document.body.append(this.picker);
    show();
  },

  closePicker() {
    const open = !!this.picker;
    this.picker?.remove();
    this.picker = null;
    return open;
  },

  // Writing

  /** Makes the box as tall as what's in it, and counts characters close to the limit. */
  fit() {
    const limit = this.editing ? Math.max(app.now.max_message, this.editing.text.length * 2) : app.now?.max_message ?? 2000, { input } = this;
    if (input.value.length > limit) {  // cut what was just typed or pasted, not the end
      const end = input.selectionEnd, over = input.value.length - limit;
      let start = Math.max(0, end - over);
      if (/[\udc00-\udfff]/.test(input.value[start] ?? "")) start--;  // don't leave half an emoji
      input.value = input.value.slice(0, start) + input.value.slice(Math.max(end, start + over));
      input.setSelectionRange(start, start);
    }
    const used = input.value.length, close = used >= limit * 3 / 4;
    this.counter.hidden = !close;
    this.counter.textContent = `${used}/${limit}`;
    this.counter.style.color = used >= limit ? RED : MUTED;
    input.style.paddingLeft = close ? `${20 + this.counter.offsetWidth}px` : "";
    input.style.height = "36px";
    input.style.height = `${Math.min(Math.max(36, input.scrollHeight + 2), 18 * LINES + 18)}px`;
  },

  reply(message) {
    this.stopEditing();
    this.replying = message;
    this.replyText.textContent = `Replying to ${this.describe(message)}`;
    this.replyBar.hidden = false;
    this.input.focus();
  },

  stopReplying() { this.replying = null; this.replyBar.hidden = true; },

  edit(message) {
    this.stopReplying();
    if (!this.editing) this.draft = this.input.value;  // what you were typing, for afterwards
    this.editing = message;
    this.input.value = message.text;
    setIcon(this.sendButton, "check", "#ffffff");
    this.attach.hidden = true;
    this.cancelEdit.hidden = false;
    this.input.focus();
    this.fit();
    this.say(null);
  },

  stopEditing() {
    if (!this.editing) return;
    this.editing = null;
    this.input.value = this.draft;
    setIcon(this.sendButton, "send", "#ffffff");
    this.attach.hidden = false;
    this.cancelEdit.hidden = true;
    this.fit();
  },

  stopComposing() {
    if (this.editing) { this.stopEditing(); return true; }
    if (this.replying) { this.stopReplying(); return true; }
    return false;
  },

  async send() {
    const text = this.input.value.trim(), { id } = this.now ?? {};
    if (!text || this.sendButton.disabled) return;
    this.sendButton.disabled = true;
    try {
      if (this.editing) {
        const error = text !== this.editing.text ? await py("edit", id, this.editing.id, text, this.editing.reply_to) : null;
        this.say(error);  // what you typed stays in the box
        if (!error) this.stopEditing();
      } else {
        const before = this.input.value, error = await py("send", id, text, this.replying?.id ?? null);
        this.say(error);
        if (!error && this.now?.id === id) {
          this.stopReplying();
          this.sayTyping(null);
          this.input.value = this.input.value.startsWith(before) ? this.input.value.slice(before.length) : "";  // you might have typed more since
          this.bottom = true;
          this.fit();
        }
      }
    } catch { this.say("Couldn't send that. Try again."); } finally { this.sendButton.disabled = false; }
    app.refresh();
  },

  /** Shows a problem just above the message box for a few seconds, or what's happening until it's replaced. */
  say(text, working = false) {
    clearTimeout(this.sayTimer);
    this.problem.hidden = !text;
    this.problem.textContent = text ?? "";
    this.problem.style.color = working ? MUTED : RED;
    if (text && !working) this.sayTimer = setTimeout(() => { this.problem.hidden = true; }, 4000);
  },

  async answer(what) {
    this.say(await py(what, this.now.id));
    await app.refresh();
  },

  async submitKey() {
    const key = this.keyBox.value.trim();
    if (!key) return;
    const error = await py("submit_key", this.now.id, key).catch(() => "Something went wrong. Try again.");
    if (!error) this.keyBox.value = "";
    this.say(error);
    app.refresh();
  },

  // Sending photos and files

  async pick(kind) {
    const { id, name } = this.now;
    const picked = kind === "camera" ? await takePhoto() : await host.pick(kind);
    let replyTo = this.replying?.id ?? null;
    for (const file of picked) {
      if (file.error) { this.say(file.error); continue; }
      // The chat is kept, in case you switch to another one while it sends
      this.toSend.push({ ...file, id, to: name, replyTo });
      replyTo = null;  // only the first one is the reply
    }
    this.nextFile();
  },

  /** Reads the next file you want to send, then asks about it. */
  async nextFile() {
    if (!this.toSend.length || this.busy || asking()) return;
    const file = this.toSend.shift();
    this.setBusy(true);
    this.say(`Preparing ${file.name}…`, true);
    let found;
    try { found = await this.prepare(file); } catch { found = { error: "Couldn't open that file" }; }
    this.setBusy(false);
    this.say(null);
    if (this.now?.id !== file.id || found.error) {  // you've left the chat, or it can't be sent
      py("drop_upload", file.token);
      if (found.error) this.say(found.error);
      this.nextFile();
      return;
    }
    const name = file.name.length > 36 ? `${file.name.slice(0, 20)}…${file.name.slice(-15)}` : file.name;
    let text = `${name} (${found.size}) will be sent to ${file.to}.`;
    if (!found.stripped) text += " It may have metadata, like its author or location, which can't be removed from this type of file.";
    ask("Send file?", text, (strip) => this.sendFile(file, found, strip), { button: "Send", kind: "send",
      option: { text: "Remove metadata", on: found.stripped, fixed: !(found.stripped && found.original) },
      cancel: () => { py("drop_upload", file.token); this.nextFile(); } });
  },

  async prepare({ token }) {
    const found = await py("prepare", token);
    if (found.error) return found;
    if (!found.photo) return { ...found, original: true, strippedSize: null, originalSize: null };
    const photo = await preparePhoto(token, found.limit);
    if (!photo) return { ...found, ...await py("prepare_as_file", token), original: true, strippedSize: null, originalSize: null };
    await py("set_stripped", token, photo.data);
    // With its metadata, it's only sent as a photo if other apps could show it like that
    return { ...found, stripped: true, original: found.fits, strippedSize: photo.size, originalSize: found.untouched || null };
  },

  async sendFile(file, found, strip) {
    this.setBusy(true);
    this.stopReplying();
    const show = async () => {
      const done = await py("progress").catch(() => 0);
      if (this.busy) this.say(`Sending ${file.name}…${done > 0 && done < 1 ? ` ${Math.round(done * 100)}%` : ""}`, true);
    };
    show();
    const timer = setInterval(show, 300);
    const error = await py("send_upload", file.token, file.id, file.replyTo, strip, strip ? found.strippedSize : found.originalSize).catch(() => "Couldn't send that. Try again.");
    clearInterval(timer);
    this.setBusy(false);
    this.bottom = true;
    this.say(error);
    app.refresh();
    this.nextFile();
  },

  setBusy(on) {
    this.busy = on;
    for (const button of this.attach.children) button.disabled = on;
  },
};
