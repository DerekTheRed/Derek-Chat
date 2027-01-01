// Everything outside the screens: the Python side, and what only the phone itself can do.
const waiting = new Map();
let next = 1;

function ask(start) {
  return new Promise((done) => {
    const id = next++;
    waiting.set(id, done);
    start(id);
  });
}

// The phone answers through this
window.hostDone = (id, answer) => {
  const done = waiting.get(id);
  waiting.delete(id);
  done?.(answer);
};

const phone = window.Android;

/** Runs a function in bridge.py and returns what it returned. Throws if it broke. */
export async function py(name, ...values) {
  const answer = await ask((id) => phone.run(id, name, JSON.stringify(values)));
  if (answer.failed) throw new Error(`${name} failed`);
  return answer.ok;
}

export const pick = (kind) => ask((id) => phone.pick(id, kind));  // "photos", "files" or "one photo". Gives [{token, name}]
export const save = (path, name) => ask((id) => phone.save(id, path, name));  // null, "" if you changed your mind, or what went wrong
export const permission = (kind) => ask((id) => phone.permission(id, kind));  // "microphone" or "camera"
export const notify = (details) => phone.notify(JSON.stringify(details));
export const forget = (chat) => phone.forget(chat);  // takes a chat's notification away
export const copy = (text, secret = false) => phone.copy(text, secret);
export const readCode = (pixels, width, height) => phone.readCode(pixels, width, height);
export const inCall = (on, camera) => phone.inCall(on, camera);  // keeps a call going while you use another app
export const pushToken = () => ask((id) => phone.pushToken(id));  // how to wake this phone up, or null if it was built without that
export const forgetAll = () => phone.forgetAll();  // for logging out
export const secret = (on) => phone.secret(on);  // keeps screenshots and the app switcher from showing a key
export const fullScreen = (on) => phone.fullScreen(on);
export const quit = () => phone.quit();
export const assets = () => JSON.parse(phone.assets());
export const ready = () => phone.ready();
