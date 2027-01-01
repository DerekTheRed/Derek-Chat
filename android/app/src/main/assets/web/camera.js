// Taking a photo to send. It's the app's own camera, so photos go straight into the chat and never get saved on the phone.
import * as host from "./host.js";
import { py } from "./host.js";
import { base64 } from "./photos.js";
import { h, iconButton } from "./widgets.js";

let camera = null;
let facing = "environment";  // the back one, until you turn it around

export function closeCamera() {
  const open = !!camera;
  camera?.close();
  return open;
}

/** Returns a list with the photo, like host.pick(), or an empty one if you closed it. */
export function takePhoto() {
  closeCamera();
  return new Promise((done) => {
    const video = h("video", { playsInline: true, muted: true, autoplay: true }), says = h(".says");
    const shutter = h("button.shutter", { label: "Take the photo", onclick: () => take() });
    const flip = iconButton("flip", "Switch camera", () => { facing = facing === "user" ? "environment" : "user"; open(); }, 22);
    const screen = h(".scanner", {}, h(".mediabar", {}, h(".me.grow", { text: "Camera" }), iconButton("close", "Close", () => finish([]))),
      h(".stage", {}, video, says), h(".mediabar.low.taking", {}, h("", { style: "width: 30px;" }), shutter, flip));
    let stream = null, over = false, opening = 0;
    const stop = () => { stream?.getTracks().forEach((track) => track.stop()); stream = null; };

    function finish(found) {
      if (over) return;
      over = true;
      camera = null;
      stop();
      screen.remove();
      done(found);
    }

    async function open() {
      const mine = ++opening;
      shutter.disabled = true;
      says.textContent = "";
      stop();
      try {
        if (!await host.permission("camera")) throw Object.assign(new Error(), { name: "NotAllowedError" });
        const found = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: facing }, width: { ideal: 1920 }, height: { ideal: 1440 } } });
        if (over || mine !== opening) { found.getTracks().forEach((track) => track.stop()); return; }
        stream = found;
        video.srcObject = stream;
        video.classList.toggle("mirrored", facing === "user");
        await video.play();
        shutter.disabled = false;
      } catch (error) {
        if (mine !== opening) return;
        console.log(`Camera: ${error}`);
        says.textContent = { NotAllowedError: "Derek Chat isn't allowed to use the camera. You can change that in your phone's settings.",
          NotReadableError: "Another app is using the camera." }[error.name] ?? "The camera couldn't be used.";
      }
    }

    async function take() {
      if (!video.videoWidth) return;
      shutter.disabled = true;
      const canvas = h("canvas", { width: video.videoWidth, height: video.videoHeight });
      canvas.getContext("2d").drawImage(video, 0, 0);
      video.pause();  // shows what you got while it's getting ready
      const photo = await new Promise((ready) => canvas.toBlob(ready, "image/jpeg", 0.95));
      finish([{ token: await py("add_photo", "photo.jpg", await base64(photo)), name: "photo.jpg" }]);
    }

    camera = { close: () => finish([]) };
    document.body.append(screen);
    open();
  });
}
