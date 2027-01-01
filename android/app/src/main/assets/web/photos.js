// Getting photos ready to send, in the same way as the desktop app's ui/images.py. Drawing them again leaves
// everything behind that isn't the picture, like where it was taken.
import * as host from "./host.js";
import { py } from "./host.js";

const MOST = 1600;  // pixels. Bigger photos are shrunk before they're sent

export async function read(url) {
  const image = new Image();
  image.src = url;
  await image.decode();
  return image;
}

function draw(image, width, height, cut = null) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const pen = canvas.getContext("2d");
  pen.imageSmoothingQuality = "high";
  if (cut) pen.drawImage(image, ...cut, 0, 0, width, height);
  else pen.drawImage(image, 0, 0, width, height);
  return canvas;
}

const encode = (canvas, kind, quality) => new Promise((done) => canvas.toBlob(done, kind, quality));

export async function base64(blob) {
  const text = await new Promise((done) => { const reader = new FileReader(); reader.onload = () => done(reader.result); reader.readAsDataURL(blob); });
  return text.slice(text.indexOf(",") + 1);
}

/** Returns {data, size}, or null if it isn't really a photo. */
export async function preparePhoto(token, limit) {
  let image;
  try { image = await read(`/media/upload/${token}`); } catch { return null; }
  const scale = Math.min(1, MOST / Math.max(image.naturalWidth, image.naturalHeight));
  const width = Math.max(1, Math.round(image.naturalWidth * scale)), height = Math.max(1, Math.round(image.naturalHeight * scale));
  const canvas = draw(image, width, height), small = Math.min(1_000_000, limit);
  let blob = await encode(canvas, "image/png");  // perfect quality, good for screenshots
  if (!blob) return null;
  if (blob.size > small) {  // JPEG is far smaller for photos, but can't be see-through
    const pen = canvas.getContext("2d");
    pen.globalCompositeOperation = "destination-over";
    pen.fillRect(0, 0, width, height);
    for (const quality of [0.88, 0.7, 0.5]) {
      blob = await encode(canvas, "image/jpeg", quality);
      if (blob.size <= limit) break;
    }
  }
  return { data: await base64(blob), size: [width, height] };
}

/** Asks for a photo and cuts it to a square for a profile photo. Returns [PNG data, error]. */
export async function squarePhoto() {
  const [picked] = await host.pick("one photo");
  if (!picked) return [null, null];
  try {
    const image = await read(`/media/upload/${picked.token}`), side = Math.min(image.naturalWidth, image.naturalHeight);
    const canvas = draw(image, 256, 256, [(image.naturalWidth - side) / 2, (image.naturalHeight - side) / 2, side, side]);
    return [await base64(await encode(canvas, "image/png")), null];
  } catch { return [null, "Couldn't open that photo"]; } finally { py("drop_upload", picked.token); }
}
