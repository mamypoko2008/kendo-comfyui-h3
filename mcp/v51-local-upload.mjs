import { createHash, randomBytes } from 'node:crypto';

const MAX_BYTES = 12 * 1024 * 1024;
const MAX_MEDIA_BYTES = 32 * 1024 * 1024;
const MAX_FORM_OVERHEAD = 32 * 1024;
const MAX_IMAGES = 9;
const KIND_LIMIT = { image: MAX_IMAGES, video: 1, audio: 3, upscale: 1 };
const LIFETIME_MS = 15 * 60 * 1000;
const ROUTE = /^\/local-upload\/([a-f0-9]{48})$/;

const script = `
const form = document.querySelector('form');
const files = document.querySelector('#images');
const submit = document.querySelector('button');
const status = document.querySelector('#status');
const upscale = form.dataset.purpose === 'upscale';
const maxFiles = upscale ? 1 : 13;
let uploaded = 0;
form.addEventListener('submit', async event => {
  event.preventDefault();
  const selected = [...files.files];
  if (!selected.length) return;
  const kindOf = file => upscale ? 'upscale' : /\\.mp4$/i.test(file.name) ? 'video' :
    /\\.(wav|mp3|flac|m4a)$/i.test(file.name) ? 'audio' : 'image';
  if (uploaded + selected.length > maxFiles ||
      selected.some(file => !file.size || file.size > (kindOf(file) === 'image' ? 12 : 32) * 1024 ** 2)) {
    status.textContent = upscale ? 'เลือก MP4 1 ไฟล์ ขนาดไม่เกิน 32 MB' :
      'ตรวจจำนวนไฟล์และขนาดสูงสุด ภาพ 12 MB / วิดีโอและเสียง 32 MB';
    return;
  }
  submit.disabled = true;
  files.disabled = true;
  const failed = [];
  try {
    for (const file of selected) {
      status.textContent = 'กำลังส่ง ' + file.name;
      const response = await fetch(location.pathname, {
        method: 'POST', headers: { 'X-Kendo-Upload': '1', 'X-Kendo-Kind': kindOf(file) }, body: file,
        signal: AbortSignal.timeout(90000),
      });
      const state = await response.json();
      if (response.ok) uploaded = state.uploaded_count;
      else failed.push(file.name + ' · ' + state.error);
    }
    status.textContent = ['ส่งเข้า Pod แล้ว ' + uploaded + ' ไฟล์ กลับไปบอก Claude ให้ใช้ไฟล์ชุดนี้ได้เลย', ...failed].join('\\n');
  } catch {
    status.textContent = 'การเชื่อมต่อสะดุด ให้ Claude ตรวจไฟล์ที่ได้รับก่อนส่งซ้ำ';
  } finally {
    files.value = '';
    files.disabled = uploaded >= maxFiles;
    submit.disabled = uploaded >= maxFiles;
  }
});
`;
const scriptHash = createHash('sha256').update(script).digest('base64');
const uploadPage = upscale => `<!doctype html>
<html lang="th"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${upscale ? 'อัปโหลดคลิปสำหรับอัปสเกล' : 'ส่งไฟล์อ้างอิงเข้า Kendo'}</title>
<style>
  body{font:1rem system-ui;color:#f4eff4;background:#171419;margin:2rem auto;padding:0 1rem;max-width:34rem}
  h1{font-size:1.5rem}
  form{display:grid;gap:1rem;background:#221c23;padding:1rem;border-radius:.7rem}
  button{width:fit-content;background:#ffa6ba;color:#29141c;border:0;border-radius:.4rem;padding:.6rem 1rem;font:inherit}
  #status{white-space:pre-wrap;overflow-wrap:anywhere}
</style>
<main><h1>${upscale ? 'อัปโหลดคลิปสำหรับอัปสเกล 2×' : 'ส่งไฟล์อ้างอิงเข้า Kendo V5.1'}</h1>
<p>${upscale ? 'MP4 1 ไฟล์ ขนาดไม่เกิน 32 MB ความยาวไม่เกิน 30 วินาที' :
  'ภาพสูงสุด 9 ไฟล์ (PNG/JPEG/WebP, 12 MB) · วิดีโอ 1 ไฟล์ (MP4, 32 MB) · เสียงสูงสุด 3 ไฟล์ (WAV/MP3/FLAC/M4A, 32 MB)'}</p>
<form data-purpose="${upscale ? 'upscale' : 'reference'}"><label for="images">ไฟล์จากเครื่อง</label>
<input id="images" type="file" ${upscale ? 'accept=".mp4"' :
  'accept=".png,.jpg,.jpeg,.webp,.mp4,.wav,.mp3,.flac,.m4a" multiple'} required>
<button type="submit">อัปโหลดเข้า Pod</button></form>
<p id="status" role="status"></p></main>
<script>${script}</script>
</html>`;

export function createLocalUpload(origin, saveImage) {
  const sessions = new Map();
  let activeUploads = 0;

  function create(purpose = 'reference') {
    const now = Date.now();
    for (const [token, session] of sessions) {
      if (session.expires <= now && !session.busy) sessions.delete(token);
    }
    if (sessions.size >= 128) throw Error('Too many upload links. Try again after an existing link expires.');
    const token = randomBytes(24).toString('hex');
    const upscale = purpose === 'upscale';
    sessions.set(token, { expires: now + LIFETIME_MS, uploaded: [], busy: false, upscale });
    const upload_url = origin + '/local-upload/' + token;
    return {
      upload_url,
      upload_id: token,
      expires_in_seconds: LIFETIME_MS / 1000,
      direct_upload: {
        method: 'POST',
        url: upload_url,
        headers: { 'X-Kendo-Upload': '1' },
        multipart_field: 'image',
        multipart_kind_field: 'kind',
        limits: upscale ? { upscale: { files: 1, bytes: MAX_MEDIA_BYTES } } : { image: { files: MAX_IMAGES, bytes: MAX_BYTES },
          video: { files: 1, bytes: MAX_MEDIA_BYTES }, audio: { files: 3, bytes: MAX_MEDIA_BYTES } },
        max_files: upscale ? 1 : MAX_IMAGES,
        max_file_bytes: upscale ? MAX_MEDIA_BYTES : MAX_BYTES,
      },
      hint: upscale
        ? 'Send the local MP4 as a multipart file in field image. If local file access is unavailable, share upload_url. Call kendo_v5_get_local_upload and use uploaded[0].upscale as the source in kendo_v5_upscale.'
        : 'Use one multipart POST per authorized local file, in order. Send the file in image and set kind=image, video or audio. Omit kind for images for backward compatibility. If local file access is unavailable, share upload_url. Then call kendo_v5_get_local_upload with upload_id.',
    };
  }

  function result(upload_id) {
    const session = sessions.get(upload_id);
    if (!session || session.expires <= Date.now()) throw Error('This upload link expired. Create another upload link.');
    return { uploaded: session.uploaded, uploading: session.busy };
  }

  async function serve(req, res) {
    const match = ROUTE.exec(req.url || '');
    if (!match) return false;
    const session = sessions.get(match[1]);
    res.setHeader('Cache-Control', 'no-store');
    res.setHeader('Referrer-Policy', 'no-referrer');
    res.setHeader('X-Content-Type-Options', 'nosniff');
    const reply = (status, payload) => {
      res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify(payload));
      return true;
    };
    if (!session || session.expires <= Date.now()) {
      return reply(404, { error: 'ลิงก์อัปโหลดหมดอายุ ให้ขอลิงก์ใหม่จาก Claude' });
    }
    if (req.method === 'GET') {
      res.writeHead(200, {
        'Content-Type': 'text/html; charset=utf-8',
        'Content-Security-Policy': `default-src 'none'; script-src 'sha256-${scriptHash}'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`,
      }).end(uploadPage(session.upscale));
      return true;
    }
    if (req.method !== 'POST' || req.headers['x-kendo-upload'] !== '1' || req.headers['sec-fetch-site'] === 'cross-site') {
      return reply(403, { error: 'เปิดลิงก์อัปโหลด หรือส่งไฟล์พร้อมเฮดเดอร์ X-Kendo-Upload' });
    }
    const length = Number(req.headers['content-length']);
    const contentType = req.headers['content-type'] || '';
    const multipart = /^multipart\/form-data(?:;|$)/i.test(contentType);
    const allowedKind = kind => typeof kind === 'string' && Object.hasOwn(KIND_LIMIT, kind) &&
      session.upscale === (kind === 'upscale');
    let kind = req.headers['x-kendo-kind'] || (session.upscale ? 'upscale' : 'image');
    if (!allowedKind(kind)) return reply(400, { error: 'ชนิดไฟล์ไม่ตรงกับลิงก์อัปโหลด' });
    const maxLength = multipart ? MAX_MEDIA_BYTES + MAX_FORM_OVERHEAD : kind === 'image' ? MAX_BYTES : MAX_MEDIA_BYTES;
    if (!Number.isInteger(length) || length < 1 || length > maxLength) {
      return reply(413, { error: 'ไฟล์ใหญ่เกินกำหนด' });
    }
    if (session.busy) return reply(409, { error: 'มีรูปกำลังอัปโหลด กรุณารอแล้วลองใหม่' });
    if (session.uploaded.length >= (session.upscale ? 1 : 13)) return reply(400, { error: 'จำนวนไฟล์เต็มแล้ว' });
    if (activeUploads >= 4) return reply(429, { error: 'Pod กำลังรับหลายไฟล์ กรุณาลองใหม่' });
    session.busy = true;
    activeUploads++;
    req.setTimeout(60000);
    try {
      const chunks = [];
      let size = 0;
      for await (const chunk of req) {
        size += chunk.length;
        if (size > length) return reply(413, { error: 'ขนาดไฟล์ไม่ตรงกับที่ระบุ' });
        chunks.push(chunk);
      }
      if (size !== length) return reply(400, { error: 'ได้รับไฟล์ไม่ครบ' });
      let imageBytes = Buffer.concat(chunks, size);
      if (multipart) {
        const form = await new Response(imageBytes, { headers: { 'Content-Type': contentType } }).formData();
        const files = form.getAll('image');
        kind = form.get('kind') ?? kind;
        if (!allowedKind(kind)) {
          return reply(400, { error: 'ชนิดไฟล์ไม่ตรงกับลิงก์อัปโหลด' });
        }
        if (files.length !== 1 || !(files[0] instanceof Blob) || !files[0].size) {
          return reply(400, { error: 'ส่งหนึ่งไฟล์ต่อคำขอในช่อง image' });
        }
        if (files[0].size > (kind === 'image' ? MAX_BYTES : MAX_MEDIA_BYTES)) {
          return reply(413, { error: 'ไฟล์ใหญ่เกินกำหนด' });
        }
        imageBytes = Buffer.from(await files[0].arrayBuffer());
      }
      if (session.uploaded.filter(item => Object.hasOwn(item, kind)).length >= KIND_LIMIT[kind]) {
        return reply(400, { error: 'จำนวนไฟล์ชนิดนี้เต็มแล้ว' });
      }
      const result = await saveImage(imageBytes, kind);
      const reference = { [kind]: result[kind] };
      session.uploaded.push(reference);
      return reply(201, { ...reference, uploaded_count: session.uploaded.length });
    } catch (error) {
      if (session.upscale && error?.uploadValidation) {
        return reply(400, { error: error.message });
      }
      return reply(400, { error: 'ส่งไฟล์ไม่สำเร็จ ตรวจว่าไฟล์เปิดได้และอยู่ในชนิดที่รองรับ' });
    } finally {
      session.busy = false;
      activeUploads--;
    }
  }

  return { create, result, serve };
}
