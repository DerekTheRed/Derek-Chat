// Every page besides the chats themselves. The text is the same as in the desktop app's ui/pages.py and ui/chat.
import * as host from "./host.js";
import { py } from "./host.js";
import { app, logo } from "./app.js";
import { calls } from "./calls.js";
import { chat } from "./chat.js";
import { icon } from "./icons.js";
import { squarePhoto } from "./photos.js";
import { scanKey } from "./scan.js";
import { ask, card, checkBox, dropdown, face, field, h, hint, iconButton, infoCard, line, note, page, pair, push, slider, squareButton, volumeRow } from "./widgets.js";

const SYNC_HELP = "If a chat key is synced, the server keeps a copy of it for your other devices. The copy is encrypted with your account key, so the server can't read it or your messages.\n\n" +
  "If the key isn't synced, the server has no copy, so your account key can't unlock the chat on other devices. You'd have to enter the chat key there instead. If you lose every device that has the key, you can't get the messages back.";
const UNITS = { Minutes: 60, Hours: 3600, Days: 86400, Weeks: 604800 };
const sentence = (error) => `${error.replace(/\.$/, "")}.`;
const home = () => app.goHome();
const to = (name, ...details) => () => app.show(name, ...details);

/** Draws a key's QR code, with the white border that scanners need. */
function codePicture(rows) {
  const scale = 5, border = 4, side = (rows.length + border * 2) * scale;
  const canvas = h("canvas.qr", { width: side, height: side }), pen = canvas.getContext("2d");
  pen.fillStyle = "#fff"; pen.fillRect(0, 0, side, side); pen.fillStyle = "#000";
  rows.forEach((row, y) => [...row].forEach((dark, x) => { if (dark === "1") pen.fillRect((x + border) * scale, (y + border) * scale, scale, scale); }));
  return canvas;
}

function keyText(key) {
  return h(".safety.pick", { text: `${key.slice(0, 22)}\n${key.slice(22)}`, onclick: () => { host.copy(key, true); } });
}

function syncChoice(on = true) {
  const box = checkBox("Sync chat key", null, on);
  const help = iconButton("help", "What's this?", () => ask("Chat key syncing", SYNC_HELP, () => box.set(!box.on),
    box.on ? { button: "Stop syncing" } : { button: "Sync chat key" }));
  help.style.cssText = "width: 22px; height: 22px;";
  return { box, row: h(".row", { style: "justify-content: space-between; padding: 4px 0 0 2px;" }, box, help) };
}

/** Check boxes for this device's settings. */
function clientBoxes(names) {
  return Object.entries(names).map(([name, text]) => {
    const box = checkBox(text, async (on) => {
      app.client[name] = on;
      box.onchanged?.(on);
      const error = await py("set_client", name, on);
      if (error) pages.say(error, true);
      if (app.now) app.showList();
    }, app.client[name]);
    return box;
  });
}

export function safetyHelp(open) {
  if (open.group) return `Compare this number with the other members outside of Derek Chat. If they match, nobody is intercepting this group. Otherwise, ${open.info.mine ? "delete" : "leave"} this group and start a new one. This number changes when people join or leave.`;
  return `Compare this number with ${open.name} outside of Derek Chat. If they match, nobody is intercepting this chat. Otherwise, delete this chat and start a new one.`;
}

/** Ignores presses while something is happening, and shows what went wrong. */
function busy(button, work) {
  return async () => {
    if (button().disabled) return;
    button().disabled = true;
    try { await work(); } catch { pages.say("Something went wrong. Try again.", true); } finally { button().disabled = false; }
  };
}

const PAGES = {
  // Settings

  settings() {
    return page("Settings", [
      [push("Account settings", to("account")), push("Client settings", to("client"))],
      [push("Account info", to("account info")), push("Client info", to("client info")), push("Server info", to("server info"))],
      [push("About", to("about"))],
      [push("Quit", () => calls.leave().then(host.quit)), push("Log out", () => app.logOut(), "danger")],
    ], home);
  },

  "login settings"() {
    return page("Settings", [[push("Client settings", to("client")), push("Client info", to("client info"))], [push("About", to("about"))],
      [push("Quit", host.quit)]], home);
  },

  client(status) {
    const boxes = clientBoxes({ notifications: "Show notifications", message_text: "Show messages in notifications" });
    boxes[1].disabled = !boxes[0].on;  // it does nothing while notifications are off
    boxes[0].onchanged = (on) => { boxes[1].disabled = !on; };
    return page("Client settings", [
      [note(`Derek Chat version ${app.boot.version}\nThese settings only affect this device.`)],
      [card(...boxes, !app.now || app.push && app.now.can_push ? null : hint(`Notifications can take 15 minutes or more while the app is closed, because this ${app.push ? "server" : "app"} isn't set up for faster ones.`)),
        card(...clientBoxes({ hide_address: "Hide server address in the sidebar" }))],
      [push("Audio and camera", to("audio"))],
    ], settingsPage(), { status });
  },

  async audio() {
    return page("Audio and camera", [[note("These settings are for calls, and only affect this device.")], [await deviceSettings()]], to("client"));
  },

  async "client info"(status, text) {
    const info = await py("client_info");
    info.WebView = navigator.userAgent.match(/Chrom\w*\/([\d.]+)/)?.[1] ?? "Unknown";
    if (!app.now) return page("Client info", [[infoCard(info)]], settingsPage());
    const state = app.now.vault;
    info["Account key"] = { ready: "Saved here", locked: "Not on this device", missing: "None yet" }[state] ?? "Unknown";
    info["Call quality"] = await calls.quality();
    status.textContent = text ?? "";
    return page("Client info", [[infoCard(info)], [state === "ready" ?
      push("Show account key", () => ask("Show account key?", "This key unlocks all of your chats. Anyone who gets it and can log in to your account could read everything. Never share it, and make sure nobody can see your screen.",
        () => app.show("account key"), { button: "Show key" }), "danger") :
      pair(push("Enter account key", to("unlock")), push("Generate key", generateKey, "send"))]], settingsPage(), { status });
  },

  about() {
    const sections = app.boot.about.map(([title, points]) => card(h(".title", { text: title }),
      ...points.map((point) => h(".row", { style: "align-items: flex-start;" }, h(".about", { text: "•" }), h(".about", { text: point })))));
    return page("About", [[note(`Derek Chat version ${app.boot.version}`)], sections], settingsPage(), { width: 460 });
  },

  async "server info"() {
    return page("Server info", [[infoCard(await py("server_info"))]], to("settings"));
  },

  async "account info"() {
    return page("Account info", [[infoCard(await py("account_info"))], [push("Blocked users", to("blocked"))]], to("settings"), { width: 410 });
  },

  async blocked(status) {
    status.className = "note error";
    const people = await py("blocked");
    const rows = people.map(([id, name]) => h(".card.person", {}, h(".title.grow.cut", { text: name }), push("Unblock", async () => {
      const error = await py("set_blocked", id, false);
      await app.refresh();
      await app.show("blocked");
      pages.say(error, true);
    })));
    return page("Blocked users", [[note(people.length ? "These people can't message, call or invite you." : "You haven't blocked anyone.")], [h(".list", {}, ...rows)]],
      to("account info"), { status });
  },

  account(status, text) {
    status.textContent = text ?? "";
    return page("Account settings", [
      [push("Change profile photo", changePhoto), push("Change username", to("rename")), push("Change password", to("password"))],
      [push("Privacy", to("privacy")), push("Devices", to("devices"))],
      [push("Delete account", to("delete account"), "danger")],
    ], to("settings"), { status });
  },

  privacy(status) {
    const names = { read_receipts: "Send read receipts", show_online: "Show online status", allow_invites: "Let people invite me to chats" };
    const boxes = Object.fromEntries(Object.entries(names).map(([name, text]) => [name, checkBox(text, async (on) => {
      const answer = await py("set_privacy", name, on).catch(() => ({ error: "Something went wrong. Try again.", privacy: app.now.privacy }));
      for (const [other, box] of Object.entries(boxes)) box.set(answer.privacy[other]);  // flips it back if it wasn't saved
      status.textContent = answer.error ?? "Settings saved";
      app.refresh();
    }, app.now.privacy[name])]));
    return page("Privacy", [
      [card(boxes.read_receipts, boxes.show_online, hint("These work both ways. If you turn off read receipts, you won't see when other people have read your messages. If you hide your online status, you won't see when anyone else is online or typing, and they won't see when you are.")),
        card(boxes.allow_invites, hint("If this is off, nobody can invite you to a chat or group. You can still invite other people."))],
    ], to("account"), { status });
  },

  async devices(status, text) {
    const { devices, error } = await py("devices");
    status.textContent = error ?? text ?? "";
    const again = async (problem, good) => { await app.show("devices", problem ?? good); };
    const rows = (devices ?? []).map((device) => {
      const row = h(".card.person", {}, h(".grow", {}, h(".title.cut", { text: device.name }),
        h(".muted", { text: device.current ? "This device" : `${device.active}\nAdded ${device.since}`, style: "white-space: pre-line; margin-top: 2px;" })));
      if (!device.current) row.append(push("Log out", async () => again(await py("log_out_device", device.id), `${device.name} has been logged out`), "danger"));
      return row;
    });
    const others = push("Log out all other devices", async () => { const problem = await py("log_out_others"); await app.refresh(); again(problem, "Your other devices have been logged out"); }, "danger");
    others.hidden = !devices?.some((device) => !device.current);
    return page("Devices", [[note("These devices are logged in to your account.")], [h(".list", {}, ...rows)], [others]], to("account"), { status });
  },

  rename: () => form("Change username", ["New username", "Current password"], "Save username", async (name, password) => {
    if (!name.trim() || !password) return "Enter a new username and your current password";
    return py("change_username", name.trim(), password);
  }),

  password: () => form("Change password", ["Current password", "New password", "Confirm new password"], "Save password", async (current, fresh, confirm) => {
    if (!current) return "Enter your current password";
    if ([...fresh].length < 8) return "Passwords must be at least 8 characters";
    if (fresh !== confirm) return "Passwords don't match";
    return py("change_password", current, fresh);
  }),

  "delete account": () => form("Delete account", ["Current password"], "Permanently delete account", async (password) =>
    password ? py("delete_account", password) : "Enter your current password",
  "This permanently deletes your account, your messages in groups, and all of your chats, including for the people you chat with. This can't be undone.",
  () => app.logOut()),

  async "account key"() {
    const found = await py("account_key");
    if (!found) return null;
    const made = page("Account key", [
      [note("Enter this on a new device to unlock all your chats there. Keep a copy somewhere safe, in case you lose this device.")],
      [codePicture(found.code), keyText(found.key)],
      [push("Reset account key", confirmNewKey, "danger")]], to("client info"));
    made.secret = true;
    return made;
  },

  unlock(status, error) {
    status.className = "note error";
    status.textContent = error ?? "";
    const box = field("Account key", submit);
    const main = push("Unlock", submit, "send");
    async function submit() {
      if (!box.value.trim() || main.disabled) return;
      main.disabled = true;
      const problem = await py("unlock", box.value).catch(() => "Something went wrong. Try again.");
      main.disabled = false;
      status.textContent = problem ?? "";
      if (!problem) { box.value = ""; await app.refresh(); app.closePage(); }
    }
    return page("Unlock your chats", [
      [note("Enter your account key to open your chats on this device. To find it, use a device that has it and go to Settings, Client info, then Show account key.")],
      [h(".row", {}, box, squareButton("scan", "Scan QR code", async () => { const key = await scanKey(); if (key) { box.value = key; submit(); } })), main],
      [push("Generate a new key instead", generateKey)],
    ], () => app.closePage(), { status });
  },

  // New chats

  "new chat"(status, on = true) {
    status.className = "note error";
    app.open = null;
    const name = field("Username", () => send()), sync = syncChoice(on);
    const main = push("Send invite", () => send(), "send");
    const send = busy(() => main, async () => {
      if (!name.value.trim()) return;
      const { error, chat: id } = await py("invite", name.value.trim(), sync.box.on);
      status.textContent = error ?? "";
      if (!error) { await app.refresh(); id ? app.openChat(id) : home(); }
    });
    return page("New chat", [[note("Enter someone's username to invite them to chat.")], [name, sync.row],
      [main, push("New group instead", () => app.show("new group", sync.box.on))]], home, { status });
  },

  "new group"(status, on = true) {
    status.className = "note error";
    const name = field("Group name", () => create()), sync = syncChoice(on);
    name.maxLength = 40;
    const main = push("Create group", () => create(), "send");
    const create = busy(() => main, async () => {
      const wanted = name.value.split(/\s+/).filter(Boolean).join(" ");
      if (!wanted) { status.textContent = "Enter a name for the group"; return; }
      const { error, chat: id } = await py("create_group", wanted, sync.box.on);
      status.textContent = error ?? "";
      if (!error) { await app.refresh(); await app.openChat(id); app.show("members"); }  // nobody else is in it yet
    });
    return page("New group", [
      [note("You'll be the group's owner, so only you can add and remove people. The server can see who's in it, but not its name, photo or messages.")],
      [name, sync.row], [main, push("New chat instead", () => app.show("new chat", sync.box.on))]], home, { status });
  },

  // A chat's pages

  info() {
    const open = chat.now, { info, id } = open;
    if (!open) return null;
    const checked = info.verified, safe = !!info.safety;
    const title = note({ verified: "Safety number · Verified", changed: "Safety number · Changed since you verified it" }[checked] ?? "Safety number", checked === "changed" ? "error" : "muted");
    const shown = (button, on) => { button.hidden = !on; return button; };
    const again = async (...call) => { const error = await py(...call); await app.refresh(); if (app.page === "info") await app.show("info"); return error; };
    const details = note(`Chat ID: ${id}${info.muted ? `\n${info.muted}` : ""}`);
    details.classList.add("pick");
    const number = shown(h(".safety.pick", { text: info.safety ?? "" }), safe);
    return page(h(".heading", { text: open.name }), [
      [shown(title, safe), number, shown(note(safetyHelp(open)), safe)],
      [pair(shown(push("Members", to("members")), info.inside && open.group), shown(push("Change photo", () => changeGroupPhoto(id)), open.group && open.status === "ready")),
        pair(shown(push(checked === "verified" ? "Unverify" : "Verify", () => {
          if (checked === "verified") { again("set_verified", id, false); return; }
          ask("Do the numbers match?", "Only continue if you compared the safety number with them in person or on a call outside of Derek Chat. You'll be warned if it ever changes." +
            (open.group ? " In a group, that also happens when someone joins or leaves." : ""), () => again("set_verified", id, true), { button: "They match", kind: "send" });
        }), safe),
        shown(push(info.pinned ? "Unpin" : "Pin", () => again("set_pinned", id, !info.pinned)), info.inside),
        shown(push(info.muted ? "Unmute" : "Mute", () => info.muted ? again("mute", id, 0) : app.show("mute")), info.inside)),
        pair(shown(push("Show chat key", to("chat key"), "danger"), safe), shown(push(info.synced ? "Stop syncing" : "Sync chat key", () => {
          const change = async (on) => { const error = await again("set_key_synced", id, on); if (error) ask("Couldn't save that change", sentence(error), () => change(on), { button: "Try again" }); };
          ask("Chat key syncing", SYNC_HELP, () => change(!info.synced), { button: info.synced ? "Stop syncing" : "Sync chat key" });
        }, "danger"), info.synced !== null)),
        pair(shown(push("Leave group", () => leaveGroup(open), "danger"), info.inside && open.group),
          shown(push(info.blocked ? "Unblock" : "Block", () => block(open, again), "danger"), !open.group && info.person),
          shown(push(open.group ? "Delete group" : "Delete chat", () => deleteChat(open), "danger"), info.inside && (!open.group || info.mine)))],
    ], () => app.closePage(), { status: details });
  },

  mute(status) {
    status.className = "note error";
    const id = app.open, number = field("Number", () => custom());
    number.inputMode = "numeric"; number.maxLength = 4; number.value = "1";
    const unit = dropdown(UNITS);
    unit.set("Hours", UNITS.Hours);
    const mute = async (seconds) => { await py("mute", id, seconds); await app.refresh(); app.show("info"); };
    const custom = () => {
      if (!/^\d+$/.test(number.value) || +number.value === 0) status.textContent = "Enter a number, like 30";
      else mute(number.value * unit.value);
    };
    return page("Mute", [
      [note("You won't get notifications from this chat. Unread messages still show in the sidebar. This only affects this device.")],
      [pair(number, unit), push("Mute", custom, "send")], [push("Until I turn it back on", () => mute(null))]], to("info"), { status });
  },

  async "chat key"() {
    const found = await py("chat_key", app.open);
    if (!found) return null;
    const made = page("Chat key", [
      [note(chat.now.group ? "This is your own key to the group, so everyone's is different. Use it to open the group on another of your devices." :
        "Use this to open the chat on another of your devices.")],
      [codePicture(found.code), keyText(found.key)],
      [note("Never share it. Anyone with this key could read everything in this chat, and the key can't be changed.")]], to("info"));
    made.secret = true;
    return made;
  },

  members(status, text) {
    const open = chat.now;
    status.textContent = text ?? "";
    const again = async (error, good) => { await app.refresh(); if (app.page === "members") await app.show("members", error ?? good); };
    const rows = open.people.map((person) => {
      const row = h(".card.person", {}, face(`person/${person.id}`, open.faces[person.id]), h(".grow", {}, h(".title.cut", { text: person.you ? `${person.name} (you)` : person.name }),
        h(".muted", { text: { invited: "Invited", joining: "Joining" }[person.state] ?? (person.owner ? "Owner" : "Member"), style: "margin-top: 2px;" })));
      if (open.info.mine && !person.you) row.append(push("Remove", () => ask(`Remove ${person.name}?`, "They won't be able to read new messages. They may still have copies of old ones.",
        async () => again(await py("remove_member", open.id, person.id), `${person.name} has been removed`), { button: "Remove" }), "danger"));
      return row;
    });
    const name = field("Username", () => add()), main = push("Invite", () => add(), "send.fit");
    const add = busy(() => main, async () => {
      const wanted = name.value.trim();
      if (!wanted) return;
      const error = await py("add_member", open.id, wanted);
      if (error) status.textContent = error;
      else again(null, `${wanted} has been invited`);
    });
    const made = page("Members", [[h(".list", {}, ...rows)], open.info.mine ? [h(".row", {}, name, main)] : []], to("info"), { status });
    made.drawn = JSON.stringify([open.people, open.faces]);
    made.update = () => { if (!name.value && made.drawn !== JSON.stringify([chat.now?.people, chat.now?.faces]) && chat.now?.group) app.show("members", status.textContent); };
    return made;
  },

  notice() {
    app.open = null;
    const text = h(".pick", { text: app.now.notice?.text ?? "", style: "padding: 14px; white-space: pre-wrap; overflow-wrap: anywhere;" });
    const photo = h(".face", {}, logo());
    const made = h("", { style: "display: flex; flex-direction: column; flex: 1; min-height: 0;" },
      h(".top", {}, backButton(home), photo, icon("notice", 16, "#ededed"), h(".title.grow.cut", { text: "Server notice" })), line(), h(".scroll", {}, text));
    made.back = home;
    made.update = () => { if (!app.now.notice) home(); else if (text.textContent !== app.now.notice.text) text.textContent = app.now.notice.text; };
    py("notice_seen").then(() => app.refresh());
    return made;
  },

  call: () => calls.screen(),
  "call settings": () => calls.settingsPage(),
};

function settingsPage() { return to(app.now ? "settings" : "login settings"); }

export function backButton(action) {
  const button = iconButton("left", "Back", action);
  button.classList.add("only-phone");
  button.style.marginLeft = "-8px";
  return button;
}

/** A page of text boxes. submit gets what was typed, and returns an error or null. A warning makes the button red. */
function form(title, names, action, submit, warning = null, done = null) {
  const error = note("", "error");
  const fields = names.map((name) => field(name, () => run(), name.toLowerCase().includes("password")));
  const secret = fields.filter((box) => box.type === "password");
  const show = checkBox(secret.length === 1 ? "Show password" : "Show passwords", (on) => { for (const box of secret) box.type = on ? "text" : "password"; });
  const main = push(action, () => run(), warning ? "danger" : "send");
  const run = busy(() => main, async () => {
    error.textContent = "";
    const problem = await submit(...fields.map((box) => box.value));
    error.textContent = problem ?? "";
    if (problem) return;
    for (const box of fields) box.value = "";
    if (done) { done(); return; }
    await app.refresh();
    app.show("account", `${title[7].toUpperCase()}${title.slice(8)} updated`);
  });
  return page(title, [...(warning ? [[note(warning)]] : []), [...fields, show], [main]], to("account"), { status: error });
}

async function changePhoto() {
  const [data, error] = await squarePhoto();
  if (!data && !error) return;
  const problem = error ?? await py("set_picture", null, data);
  await app.refresh();
  app.show("account", problem ?? "Profile photo updated");
}

async function changeGroupPhoto(id) {
  const [data, error] = await squarePhoto();
  if (!data && !error) return;
  const problem = error ?? await py("set_picture", id, data);
  app.closePage();
  chat.say(problem);
}

async function generateKey() {
  if (app.now.vault !== "missing") { confirmNewKey(); return; }  // there's one already, so this would replace it
  const error = await py("new_account_key");
  await app.refresh();
  if (error) app.show("unlock", error);
  else app.show("client info", "New account key generated");
}

function confirmNewKey() {
  const had = app.now.vault === "ready";
  const start = async () => {
    const error = await py("new_account_key");
    await app.refresh();
    if (!error) app.show("client info", had ? "Account key reset. Your other devices will need the new one." : "New account key generated");
    else if (had) { await app.show("client info"); ask("Couldn't reset your account key", `${sentence(error)} Your account key hasn't changed.`, start, { button: "Try again" }); }
    else app.show("unlock", error);
  };
  ask(had ? "Reset account key?" : "Generate a new key?", had ?
    "The old key will stop working, and your other devices will need the new one. This doesn't change the keys of the chats themselves, so if someone already opened them with the old key, delete those chats and start new ones." :
    "This replaces your account's current key, so your other devices will need the new one. Chats that are locked on this device stay locked, unless you enter their keys one by one.",
  start, { button: had ? "Reset key" : "Generate" });
}

function block(open, again) {
  const change = async () => {
    const error = await again("set_blocked", open.info.person, !open.info.blocked);
    if (error) ask("Couldn't save that change", sentence(error), change, { button: "Try again" });
  };
  if (open.info.blocked) { change(); return; }
  ask(`Block ${open.name}?`, `${open.name} won't be able to message or call you, or invite you to anything, and will be told you've blocked them if they try. You won't be able to message them either.\n\n` +
    "This chat stays here until you delete it. If you're both in a group, you'll still see each other's messages there.", change, { button: "Block" });
}

function leaveGroup(open) {
  const joined = open.people.filter((person) => person.state === "joined").length;
  let text = "You'll need a new invite to come back. Messages you've sent will stay.";
  if (joined === 1) text = "You're the only one here, so this permanently deletes the group.";
  else if (open.info.mine) text += " Whoever has been in the group longest will be the new owner.";
  ask(`Leave ${open.name}?`, text, async () => { const error = await py("leave_group", open.id); app.closePage(); chat.say(error); }, { button: "Leave" });
}

function deleteChat(open) {
  ask(open.group ? "Delete group?" : "Delete chat?", `This permanently deletes the ${open.group ? "group" : "chat"} and all of its messages for ${open.group ? "everyone in it" : `you and ${open.name}`}. This can't be undone.`,
    async () => { const error = await py("delete_chat", open.id); if (error) { app.closePage(); chat.say(error); } else { app.goHome(); app.refresh(); } });
}

/** Your microphone, camera and volume, in a call's settings and in client settings. They save themselves. */
export async function deviceSettings() {
  const save = (name, value) => { app.client[name] = value; py("set_client", name, value); calls.adjust(name, value); };
  const choose = async (title, name, kind) => {
    const list = async () => {
      const found = { "System default": "" };
      for (const device of await navigator.mediaDevices.enumerateDevices().catch(() => [])) {
        if (device.kind !== kind || !device.deviceId || device.deviceId === "default") continue;
        let label = device.label || "Unnamed", count = 2;
        while (label in found) label = `${device.label || "Unnamed"} (${count++})`;
        found[label] = device.deviceId;
      }
      return found;
    };
    const box = dropdown(list, (value) => save(name, value)), now = Object.entries(await list()).find(([, id]) => id === app.client[name]) ?? ["System default", ""];
    box.set(...now);
    return h(".group", {}, h("span", { text: title }), box);
  };
  let timer = null;
  const volume = volumeRow(app.client.mic_volume, (value) => {
    calls.adjust("mic_volume", value);
    clearTimeout(timer);  // saved once you stop dragging, instead of at every step
    timer = setTimeout(() => save("mic_volume", value), 500);
  });
  return card(await choose("Microphone", "mic", "audioinput"), await choose("Camera", "camera", "videoinput"), h(".group", {}, h("span", { text: "Microphone volume" }), volume));
}

export const pages = {
  status: null,

  async make(name, ...details) {
    const status = note();
    try {
      const made = await PAGES[name](status, ...details);
      if (made) { this.status = status; made.name = name; }
      return made;
    } catch (error) {
      console.log(`Couldn't open ${name}: ${error.stack ?? error}`);
      return null;
    }
  },

  say(text, problem = false) {
    if (!this.status) return;
    this.status.className = `note ${problem ? "error" : "muted"}`;
    this.status.textContent = text ?? "";
  },

  /** After something changed. */
  update() { if (app.page) app.screen?.update?.(); },
};
