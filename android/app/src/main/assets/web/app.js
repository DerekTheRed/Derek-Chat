// The window: logging in, the list of chats, and keeping everything up to date.
import * as host from "./host.js";
import { py } from "./host.js";
import { icon } from "./icons.js";
import { asciiVideo } from "./ascii.js";
import { checkBox, dismissMenu, dismissQuestion, face, field, h, iconButton, line, note, push } from "./widgets.js";
import { calls } from "./calls.js";
import { chat } from "./chat.js";
import { pages } from "./pages.js";
import { closeCamera } from "./camera.js";
import { closeScanner } from "./scan.js";
import { viewer } from "./viewer.js";

/** What every screen knows. now is what refresh() in bridge.py found last. */
export const app = {
  boot: null, now: null, open: null,  // the ID of the open chat
  page: null,  // the name of the page that's covering it, if there is one
  visible: true, client: {},

  async start() {
    await loadFonts();
    this.boot = await py("boot");
    this.client = this.boot.client;
    if (this.boot.logged_in) await this.enter(this.boot.locked);
    else this.showLogin(false);
    host.ready();
  },

  // Logging in

  showLogin(creating, server = this.boot.server) {
    this.now = this.open = this.page = null;
    const error = note("", "error");
    const address = field("Server address", submit), name = field("Username", submit), password = field("Password", submit, true);
    const again = field("Confirm password", submit, true);
    address.value = server;
    address.inputMode = "url";
    const main = push(creating ? "Create account" : "Log in", submit, "send");
    const show = checkBox("Show password", (on) => { password.type = again.type = on ? "text" : "password"; });
    const clip = asciiVideo(), wide = asciiVideo();
    const gear = iconButton("gear", "Settings", () => this.show("login settings"));
    this.area = h(".area");
    this.window = h(".window.home.login", {}, h(".side", {}, h(".video", {}, clip),
      h(".form", {}, h(".heading", { text: creating ? "Create account" : "Log in" }), h("", { style: "height: 8px" }), address, name, password,
        creating ? again : null, show, main,
        h("button.link", { text: creating ? "Log in instead" : "Create account instead", onclick: () => this.showLogin(!creating, address.value) }),
        h(".room", {}, error)),
      h("", {}, line(), h(".bottom", {}, gear, h(".grow"), h(".muted", { text: "Est. 2026" })))), this.area);
    this.startPage = h(".scroll", {}, wide);
    this.area.append(this.startPage);
    document.body.replaceChildren(this.window);

    const self = this;
    async function submit() {
      const typed = password.value, user = name.value.trim(), place = address.value.trim();
      error.textContent = "";
      if (!place) error.textContent = "Enter a server address";
      else if (!user || !typed) error.textContent = "Enter a username and password";
      else if (creating && typed.length < 8) error.textContent = "Passwords must be at least 8 characters";
      else if (creating && typed !== again.value) error.textContent = "Passwords don't match";
      else {
        main.disabled = true;
        const answer = await py("log_in", place, user, typed, creating).catch(() => ({ error: "Something went wrong. Try again." }));
        main.disabled = false;
        if (answer.error) { error.textContent = answer.error; return; }
        self.boot.server = answer.server;
        document.activeElement?.blur();
        self.enter(answer.locked);
      }
    }
  },

  /** Shows the chats. */
  async enter(locked) {
    this.photo = face(null, null);
    this.photo.onclick = () => this.openMyPhoto();
    this.myName = h(".me.cut");
    this.myServer = h(".muted.cut");
    this.noticeRow = h("", { hidden: true });
    this.callRow = h("", { hidden: true });
    this.list = h("");
    const wide = asciiVideo();
    this.startPage = h(".scroll", {}, wide);
    this.area = h(".area", {}, this.startPage);
    this.window = h(".window.home", {}, h(".side", {},
      h(".top", {}, this.photo, h(".grow", {}, this.myName, this.myServer)), line(),
      h(".chats", {}, this.noticeRow, this.callRow, this.list), line(),
      h(".bottom", {}, iconButton("gear", "Settings", () => this.show("settings")), iconButton("plus", "New chat", () => this.show("new chat")))), this.area);
    document.body.replaceChildren(this.window);
    this.rows = new Map();
    chat.reset();
    this.catchingUp = true;
    py("away", !this.visible);
    await this.refresh();
    if (locked && this.now) this.show("unlock");
    this.pace();
    host.permission("notifications");
    this.push = await host.pushToken();
    if (this.push) py("set_push", this.push);
  },

  async logOut(already = false) {
    clearInterval(this.timer);
    this.live.stop();
    viewer.finish();
    await calls.leave();
    if (!already) await py("log_out").catch(() => {});
    host.inCall(false, false);
    host.forgetAll();
    this.showLogin(false, this.now?.server ?? this.boot.server);
  },

  // Staying up to date

  /** Checks the server. Asking again while it's busy checks once more afterwards. */
  refresh() {
    if (this.checking) { this.again ??= this.checking.then(() => { this.again = null; return this.refresh(); }); return this.again; }
    this.checking = this.check().catch((error) => console.log(`Couldn't refresh: ${error}`)).finally(() => { this.checking = null; });
    return this.checking;
  },

  async check() {
    const opened = this.open;
    const found = await py("refresh", opened, this.looking(), chat.have(opened));
    if (!this.window.contains(this.list)) return;  // you logged out in the meantime
    if (found.logged_out) { await this.logOut(true); return; }
    this.now = found;
    this.client = found.client;
    if (found.can_watch) this.live.start(found.server, found.token);
    // What came in while the app was closed already had its notifications
    if (!this.catchingUp) for (const news of found.news) this.notify(news);
    this.catchingUp = false;
    calls.check(found.calls);
    this.showList();
    if (opened && opened === this.open) {
      if (found.open) chat.update(found.open);
      else this.goHome();  // it was deleted
    }
    pages.update();
    viewer.check();
  },

  looking() {
    return this.visible && this.open !== null && !this.page;
  },

  notify(news) {
    if (this.client.notifications && !(this.visible && this.open === news.chat && !this.page)) host.notify(news);
  },

  /** While you're in a call, it keeps going when you use another app. Otherwise the app rests, and the phone checks for
   *  messages by itself. */
  callChanged() {
    host.inCall(calls.active(), calls.camera());
    this.pace();
  },

  showList() {
    const { me, server, chats, notice } = this.now;
    this.photo.show(`person/${me.id}`, me.picture);
    this.myName.textContent = me.name;
    this.myServer.textContent = this.client.hide_address ? "Address hidden" : server.replace("https://", "");
    const rows = new Map();
    for (const entry of chats) {
      const look = JSON.stringify([entry, this.open === entry.id]);
      let row = this.rows.get(entry.id);
      if (row?.look !== look) { row = chatRow(entry, this.open === entry.id, () => this.openChat(entry.id)); row.look = look; }
      rows.set(entry.id, row);
    }
    this.rows = rows;
    const wanted = [...rows.values()];
    if (wanted.length !== this.list.children.length || wanted.some((row, i) => row !== this.list.children[i])) this.list.replaceChildren(...wanted);
    this.noticeRow.hidden = !notice;
    if (notice) this.noticeRow.replaceChildren(chatRow({
      name: "Server notice", subtitle: notice.text.split(/\s+/).join(" ").slice(0, 200), status: notice.seen ? "" : "invite",
      host: true, logo: true }, this.page === "notice", () => this.show("notice")));
  },

  // Going places

  openChat(id) {
    this.page = null;
    this.open = id;
    viewer.finish();
    chat.open(id, this.now.chats.find((entry) => entry.id === id));
    this.display(chat.screen);
    host.forget(id);
    this.showList();
    return this.refresh();
  },

  /** Shows a page over the open chat. */
  async show(name, ...details) {
    const made = await pages.make(name, ...details);
    if (!made) return;
    this.page = name;
    this.display(made);
    if (this.now) this.showList();
    calls.showRow();
  },

  display(screen) {
    if (!screen.contains(document.activeElement)) document.activeElement?.blur();
    host.secret(!!screen.secret);
    this.area.replaceChildren(screen);
    this.window.classList.toggle("home", screen === this.startPage);
    this.screen = screen;
    screen.shown?.();
  },

  /** Back to the open chat, or to the list. */
  closePage() {
    this.page = null;
    if (this.open && this.now) { this.display(chat.screen); this.refresh(); }
    else this.goHome();
    calls.showRow();
  },

  goHome() {
    this.page = this.open = null;
    this.display(this.startPage);
    if (this.now) this.showList();
    calls.showRow();
  },

  /** The phone's back button. Returns false if there's nowhere to go. */
  back() {
    if (dismissMenu() || closeScanner() || closeCamera() || dismissQuestion() || chat.closePicker() || viewer.back()) return true;
    if (this.page) { (this.screen.back ?? (() => this.closePage()))(); return true; }
    if (chat.stopComposing()) return true;
    if (this.open) { this.goHome(); return true; }
    return false;
  },

  openMyPhoto() {
    const { me } = this.now;
    if (me.picture) viewer.showProfile(me.name, `/media/person/${me.id}?${me.picture}`);
  },

  // Hearing about changes right away, instead of having to keep asking

  live: {
    socket: null, wait: 2, on: false, wanted: false,

    start(server, token) {
      this.token = token;
      if (this.wanted && this.server === server) return;
      this.server = server;
      this.wanted = true;
      this.connect();
    },

    connect() {
      clearTimeout(this.timer);
      this.drop();
      if (!this.wanted) return;
      const socket = this.socket = new WebSocket(this.server.replace("http", "ws") + "/live");
      // Also covers a connection that never opens or closes, which wouldn't tell us anything
      this.timer = setTimeout(() => this.connect(), this.wait * 1000 + 10000);
      socket.onopen = () => { clearTimeout(this.timer); this.on = true; socket.send(JSON.stringify({ token: this.token })); app.pace(); };
      socket.onmessage = ({ data }) => { this.wait = 2; if (chat.heard(data)) return; clearTimeout(this.soon); this.soon = setTimeout(() => app.refresh(), 20); };
      socket.onclose = () => {
        if (socket !== this.socket) return;
        this.on = false;
        app.pace();
        clearTimeout(this.timer);
        if (this.wanted) this.timer = setTimeout(() => this.connect(), this.wait * 1000);
        this.wait = Math.min(this.wait * 2, 60);
      };
    },

    say(details) { if (this.on) this.socket.send(JSON.stringify(details)); },

    drop() {
      const old = this.socket;
      this.socket = null;
      this.on = false;
      old?.close();
    },

    stop() { this.wanted = false; clearTimeout(this.timer); this.drop(); },
  },

  /** It still looks now and then, for things like who's online. Not at all once you've left the app, except in a call. */
  pace() {
    clearInterval(this.timer);
    if (!this.visible && !calls.active()) { this.live.stop(); return; }
    this.timer = setInterval(() => this.refresh(), this.live.on ? 10000 : 3000);
  },
};

export function chatRow(entry, open, action) {
  const bright = open || entry.count || entry.status === "invite";
  const color = bright ? "#ffffff" : "#8a8a8a";
  const icons = [[entry.blocked, "blocked", "#f87171"], [entry.status === "nokey", "lock", "#f87171"], [entry.call, "phone", color], [entry.host, "notice", color],
    [entry.pinned, "pin", color], [entry.muted, "muted", "#8a8a8a"], [entry.group, "people", color]].filter(([on]) => on);
  const photo = face(entry.face ?? `chat/${entry.id}`, entry.picture, entry.group);
  if (entry.logo) photo.replaceChildren(logo());
  if (entry.online) photo.classList.add("online");
  const row = h(`.chat${entry.status ? "." + entry.status : ""}${open ? ".open" : ""}${bright ? ".bright" : ""}`, { onclick: action }, photo,
    h(".grow", {}, h(".name", {}, ...icons.map(([, kind, shade]) => icon(kind, 14, shade)), h("span.cut", { text: entry.name })),
      h(".under.cut", { text: entry.subtitle })));
  if (entry.count) row.append(h(`.count${entry.muted ? ".quiet" : ""}`, { text: entry.count > 99 ? "99+" : entry.count }));
  return row;
}

/** The app's logo, for server notices. */
export function logo() {
  const made = h("", { style: "background: #262626; display: grid; place-items: center;" });
  made.append(h("img", { src: "/assets/icon.png", alt: "", style: "width: 58%; height: 58%; object-fit: contain;", onerror: (event) => event.target.remove() }));
  return made;
}

/** The same font files as on the desktop. */
async function loadFonts() {
  const weights = { thin: 100, extralight: 200, light: 300, medium: 500, semibold: 600, extrabold: 800, bold: 700 };
  const inside = await (await fetch("/list/fonts")).json().catch(() => []);  // they might be in a folder of their own
  const files = [...host.assets(), ...inside.map((name) => `fonts/${name}`)];
  await Promise.all(files.filter((name) => name.toLowerCase().endsWith(".ttf")).map(async (name) => {
    const emoji = name.includes("Emoji"), plain = name.toLowerCase();
    const weight = emoji ? "normal" : /\[.*wght.*\]|variable/.test(plain) ? "100 800" : String(weights[Object.keys(weights).find((key) => plain.includes(key))] ?? 400);
    const font = new FontFace(emoji ? "Noto Color Emoji" : "JetBrains Mono", `url("/assets/${name.split("/").map(encodeURIComponent).join("/")}")`, { weight, style: plain.includes("italic") ? "italic" : "normal" });
    document.fonts.add(font);
    if (!emoji) await font.load().catch((error) => console.log(`Couldn't load ${name}: ${error}`));
  }));
}

// What the phone tells the app
window.hostBack = () => app.back();
window.hostVisible = (on) => {
  app.visible = on;
  if (!app.now) return;
  py("away", !on);  // so you only show as online while it's open
  app.pace();
  if (on) { app.catchingUp = true; if (app.open) host.forget(app.open); app.refresh(); }
  else viewer.pause();
};
window.hostOpen = async (id) => {  // a notification was tapped
  if (!app.now) return;
  await app.refresh();
  if (calls.isRinging(id)) app.show("call");
  else if (app.now.chats.some((entry) => entry.id === id)) app.openChat(id);
};
window.app = app;

app.start().catch((error) => {
  console.log(`Couldn't start: ${error.stack ?? error}`);
  document.body.replaceChildren(h(".scroll", {}, h(".page", {}, note("Derek Chat couldn't start. Close it and open it again."))));
});
