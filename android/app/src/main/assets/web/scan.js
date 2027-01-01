// Scanning the QR code of a key with the camera, instead of typing it.
import * as host from "./host.js";
import { h, iconButton, line, note } from "./widgets.js";
import { icon } from "./icons.js";

let scanner = null;
const KEY = /^[A-Za-z0-9+/]{43}=$/;  // what every key looks like

export function closeScanner() {
  const open = !!scanner;
  scanner?.stop();
  return open;
}

/** Opens the camera until it sees a key. Returns the key, or null if you closed it. */
export function scanKey() {
  closeScanner();
  return new Promise((done) => {
    const video = h("video", { playsInline: true, muted: true, autoplay: true });
    const says = note("Point the camera at the QR code on your other device.");
    const frame = h(".aim", {}, icon("scan", 100, "#ffffff"));
    frame.querySelector("svg").setAttribute("viewBox", "-26 -26 52 52");
    frame.querySelector("svg g").setAttribute("stroke-width", "0.8");
    frame.querySelector("svg g").lastElementChild.remove();  // the line across the middle
    const screen = h(".scanner", {}, h(".mediabar", {}, h(".me.grow", { text: "Scan QR code" }), iconButton("close", "Close", () => finish(null))),
      h(".stage", {}, video, frame), h(".mediabar.low", {}, h(".grow", {}, says)));
    const canvas = document.createElement("canvas"), pen = canvas.getContext("2d", { willReadFrequently: true });
    let stream = null, timer = null, over = false;

    function finish(key) {
      if (over) return;
      over = true;
      scanner = null;
      clearTimeout(timer);
      stream?.getTracks().forEach((track) => track.stop());
      screen.remove();
      done(key);
    }

    function look() {
      if (over) return;
      if (video.videoWidth) {
        // The middle of the picture, as shades of grey. Only ever in memory
        const side = Math.min(video.videoWidth, video.videoHeight), size = Math.min(side, 640);
        canvas.width = canvas.height = size;
        pen.drawImage(video, (video.videoWidth - side) / 2, (video.videoHeight - side) / 2, side, side, 0, 0, size, size);
        const colors = pen.getImageData(0, 0, size, size).data;
        let grey = "";
        for (let at = 0; at < colors.length; at += 4 * 4096) {
          const part = new Uint8Array(Math.min(4096, (colors.length - at) / 4));
          for (let i = 0; i < part.length; i++) part[i] = (colors[at + i * 4] * 77 + colors[at + i * 4 + 1] * 151 + colors[at + i * 4 + 2] * 28) >> 8;
          grey += String.fromCharCode(...part);
        }
        const text = host.readCode(btoa(grey), size, size);
        if (text) {
          if (KEY.test(text.trim())) { navigator.vibrate?.(30); finish(text.trim()); return; }
          says.textContent = "That QR code isn't a Derek Chat key.";
        }
      }
      timer = setTimeout(look, 150);
    }

    scanner = { stop: () => finish(null) };
    document.body.append(screen);
    (async () => {
      try {
        if (!await host.permission("camera")) throw new Error("not allowed");
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 1280 } } });
        if (over) { stream.getTracks().forEach((track) => track.stop()); return; }
        video.srcObject = stream;
        await video.play();
        look();
      } catch {
        says.textContent = "The camera couldn't be used. Check that Derek Chat is allowed to use it in your phone's settings.";
        says.className = "note error";
      }
    })();
  });
}
