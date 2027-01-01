// The pieces that screens are made of, like the desktop app's ui/widgets.py.
import { icon, silhouette } from "./icons.js";

export const HEART = "\u2764\ufe0f";
export const BLUE = "#3b82f6", MUTED = "#7d7d7d", RED = "#f87171";

/** Makes an element. Text is always plain text, never HTML. */
export function h(kind, details = {}, ...inside) {
  const [tag, ...names] = kind.split(".");
  const made = document.createElement(tag || "div");
  if (names.length) made.className = names.join(" ");
  for (const [name, value] of Object.entries(details)) {
    if (name === "text") made.textContent = value;
    else if (name === "label") made.setAttribute("aria-label", value);
    else if (name.startsWith("on")) made.addEventListener(name.slice(2), value);
    else made[name] = value;
  }
  made.append(...inside.filter((item) => item !== null && item !== undefined));
  return made;
}

export const line = () => h(".line");
export const note = (text = "", kind = "muted") => h(`.note.${kind}`, { text });
export const hint = (text) => h(".hint", { text });
export const pair = (...buttons) => h(".pair", {}, ...buttons);
export const card = (...items) => h(".card", {}, ...items);

export function push(text, action, kind = "") {
  return h(`button.push${kind ? "." + kind : ""}`, { text, onclick: () => action() });
}

export function iconButton(kind, label, action, size = 16) {
  return h("button.icon", { label, onclick: () => action() }, icon(kind, size));
}

export function setIcon(button, kind, color) {
  const old = button.querySelector("svg");
  old.replaceWith(icon(kind, +old.getAttribute("width"), color));
}

export function squareButton(kind, label, action) {
  const button = h("button.square", { label, onclick: () => action() }, icon(kind, 18, "#ffffff"));
  button.addEventListener("pointerdown", (event) => event.preventDefault());  // so the keyboard stays open
  return button;
}

export function field(placeholder, submit, secret = false) {
  const made = h("input.field", { placeholder, type: secret ? "password" : "text", autocomplete: "off", spellcheck: false });
  made.setAttribute("autocapitalize", "none");
  made.addEventListener("keydown", (event) => { if (event.key === "Enter") submit?.(); });
  return made;
}

export function checkBox(text, action, on = false) {
  const box = h("button.check", { onclick: () => { box.set(!box.on); action?.(box.on); } });
  const tick = icon("check", 14, "#ffffff");
  const words = h("span", { text });
  box.append(h("i", {}, tick), words);
  box.setAttribute("role", "checkbox");
  box.set = (value) => { box.on = value; box.classList.toggle("on", value); box.setAttribute("aria-checked", value); };
  box.say = (value) => { words.textContent = value; };
  box.set(on);
  return box;
}

/** Shows one of several choices. choices is {text: value}, or a function that makes that. */
export function dropdown(choices, action) {
  const words = h("span.cut");
  const made = h("button.dropdown", {
    onclick: async () => {
      const list = typeof choices === "function" ? await choices() : choices;
      const place = made.getBoundingClientRect();
      const picked = await menu(Object.keys(list), place.left, place.bottom + 4);
      if (picked !== null) { made.set(picked, list[picked]); action?.(list[picked]); }
    },
  }, words, icon("down", 12, MUTED));
  made.set = (text, value) => { words.textContent = text; made.value = value; };
  return made;
}

export function slider(most, value, action) {
  const made = h("input", { type: "range", min: 0, max: most, value });
  const fill = () => made.style.setProperty("--at", `${(made.value / (made.max || 1)) * 100}%`);
  made.addEventListener("input", () => { fill(); action(+made.value); });
  made.set = (now, top = made.max) => { made.max = top; made.value = now; fill(); };
  made.set(value);
  return made;
}

/** A slider with its percentage beside it. */
export function volumeRow(value, action) {
  const percent = h(".percent", { text: `${value}%` });
  const bar = slider(500, value, (now) => { percent.textContent = `${now}%`; action(now); });
  const row = h(".row.grow", {}, bar, percent);
  row.set = (now) => { bar.set(now); percent.textContent = `${now}%`; };
  return row;
}

export function infoCard(values) {
  return card(...Object.entries(values).map(([name, value]) =>
    h(".row", {}, h("span", { text: name }), h(".value.pick", { text: String(value) }))));
}

/** A heading, groups of things, Back, and a line for messages. Things in a group are 8px apart and groups 20px. */
export function page(title, groups, back, { status, width } = {}) {
  const heading = typeof title === "string" ? h(".heading", { text: title }) : title;
  groups = groups.map((group) => [...group]);
  if (groups[0].length === 1 && groups[0][0].classList.contains("note")) groups[0].unshift(heading);
  else groups.unshift([heading]);
  const end = [push("Back", back)];
  if (status) end.push(h(".status", {}, status));
  const last = groups.at(-1).at(-1);
  if (last.matches("button.push, .pair")) groups.at(-1).push(...end);
  else groups.push(end);
  const box = h("", {}, ...groups.map((group) => h(".group", {}, ...group)));
  if (width) box.style.maxWidth = `${width}px`;
  const made = h(".scroll", {}, h(".page", {}, box));
  made.back = back;
  return made;
}

/** A round picture. path is where its photo is, or null for a silhouette. */
export function face(path, version, group = false, size = "") {
  const made = h(`.face${size}`);
  made.show = (newPath, newVersion, isGroup = group) => {
    const wanted = newPath && newVersion ? `/media/${newPath}?${newVersion}` : `${isGroup}`;
    if (made.shown === wanted) return;
    made.shown = wanted;
    const blank = () => made.replaceChildren(silhouette(isGroup));
    if (!newPath || !newVersion) return blank();
    made.replaceChildren(h("img", { src: wanted, alt: "", draggable: false, onerror: blank }));
  };
  made.show(path, version, group);
  return made;
}

// Menus

const ICONS = { React: "smile", Reply: "reply", Copy: "copy", Edit: "pencil", Delete: "bin", "Save photo": "save", "Save file": "save" };
let closeMenu = null;

/** Returns the choice that was picked, or null. */
export function menu(choices, x, y) {
  closeMenu?.();
  return new Promise((done) => {
    const cover = h(".shade");
    cover.style.cssText = "background: transparent; z-index: 29;";
    const box = h(".menu");
    const finish = (choice) => { cover.remove(); box.remove(); closeMenu = null; done(choice); };
    closeMenu = () => finish(null);
    cover.addEventListener("click", () => finish(null));
    for (const choice of choices) {
      const risky = choice === "Delete", heart = choice === "Heart" || choice === "Remove heart";
      if (risky && choices.length > 1) box.append(h("hr"));
      const option = h(`button${risky ? ".risky" : ""}`, { label: choice, onclick: () => finish(choice) });
      if (heart) option.append(h("span.heart", { text: HEART }));
      else if (ICONS[choice]) option.append(icon(ICONS[choice], 16, risky ? RED : "#d4d4d4"));
      const text = heart ? { Heart: "", "Remove heart": "Remove" }[choice] : choice;
      if (text) option.append(h("span.cut", { text }));
      box.append(option);
    }
    document.body.append(cover, box);
    box.style.left = `${Math.max(8, Math.min(x, innerWidth - box.offsetWidth - 8))}px`;
    box.style.top = `${Math.max(8, Math.min(y, innerHeight - box.offsetHeight - 8))}px`;
  });
}

export const dismissMenu = () => { const open = !!closeMenu; closeMenu?.(); return open; };

// The "are you sure" card

let question = null;

/** action runs only if its button is pressed, with whether the option was on. option is {text, on, fixed}. */
export function ask(title, text, action, { button = "Delete", kind = "danger", option = null, cancel = null } = {}) {
  question?.close();
  const box = option && checkBox(option.text, null, option.on);
  if (box) box.disabled = option.fixed;
  const close = () => { shade.remove(); question = null; };
  const no = () => { close(); cancel?.(); };
  const shade = h(".shade", {}, h(".ask", {}, h(".title.cut", { text: title }), note(text), box,
    pair(push("Cancel", no), push(button, () => { close(); action(box?.on); }, kind))));
  document.body.append(shade);
  question = { close, no };
}

export const asking = () => !!question;
export const dismissQuestion = () => { const open = !!question; question?.no(); return open; };

/** Long presses and right clicks. */
export function onHold(target, action) {
  let timer = null, from = null;
  const stop = () => { clearTimeout(timer); timer = null; };
  target.addEventListener("pointerdown", (event) => {
    from = event;
    target.held = false;
    stop();
    timer = setTimeout(() => { target.held = true; navigator.vibrate?.(15); action(from.clientX, from.clientY); }, 450);
  });
  target.addEventListener("pointermove", (event) => { if (from && Math.hypot(event.clientX - from.clientX, event.clientY - from.clientY) > 10) stop(); });
  for (const over of ["pointerup", "pointercancel", "pointerleave"]) target.addEventListener(over, stop);
  target.addEventListener("contextmenu", (event) => { event.preventDefault(); if (event.pointerType === "mouse") action(event.clientX, event.clientY); });
}
