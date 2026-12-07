import { createHash, randomBytes } from 'node:crypto';

const MAX_BYTES = 12 * 1024 * 1024;
const MAX_FORM_OVERHEAD = 32 * 1024;
const MAX_IMAGES = 9;
const LIFETIME_MS = 15 * 60 * 1000;
const ROUTE = /^\/local-upload\/([a-f0-9]{48})$/;

const script = `
const form = document.querySelector('form');
const files = document.querySelector('#images');
const submit = document.querySelector('button');
const status = document.querySelector('#status');
let uploaded = 0;
form.addEventListener('submit', async event => {
  event.preventDefault();
  const selected = [...files.files];
  if (!selected.length) return;
  if (uploaded + selected.length > 9 || selected.some(file => !file.size || file.size > 12582912)) {
    status.textContent = 'เลือกได้สูงสุด 9 รูปต่อชุด และรูปละไม่เกิน 12 MB';
    return;
  }
  submit.disabled = true;
  files.disabled = true;
  const failed = [];
  try {
    for (const file of selected) {
      status.textContent = 'กำลังส่ง ' + file.name;
      const response = await fetch(location.pathname, {
        method: 'POST', headers: { 'X-Kendo-Upload': '1' }, body: file,
        signal: AbortSignal.timeout(60000),
      });
      const state = await response.json();
      if (response.ok) uploaded = state.uploaded_count;
      else failed.push(file.name + ' · ' + state.error);
    }
    status.textContent = ['ส่งเข้า Pod แล้ว ' + uploaded + ' รูป กลับไปบอก Claude ให้ใช้รูปชุดนี้ได้เลย', ...failed].join('\\n');
  } catch {
    status.textContent = 'การเชื่อมต่อสะดุด ให้ Claude ตรวจรูปที่ได้รับก่อนส่งซ้ำ';
  } finally {
    files.value = '';
    files.disabled = uploaded >= 9;
    submit.disabled = uploaded >= 9;
  }
});
`;
const scriptHash = createHash('sha256').update(script).digest('base64');
const uploadPage = `<!doctype html>
<html lang="th"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ส่งภาพอ้างอิงเข้า Kendo</title>
<style>
  body{font:1rem system-ui;color:#f4eff4;background:#171419;margin:2rem auto;padding:0 1rem;max-width:34rem}
  h1{font-size:1.5rem}
  form{display:grid;gap:1rem;background:#221c23;padding:1rem;border-radius:.7rem}
  button{width:fit-content;background:#ffa6ba;color:#29141c;border:0;border-radius:.4rem;padding:.6rem 1rem;font:inherit}
  #status{white-space:pre-wrap;overflow-wrap:anywhere}
</style>
<main><h1>ส่งภาพอ้างอิงเข้า Kendo V5.1</h1>
<p>เลือก PNG, JPEG หรือ WebP ได้สูงสุด 9 รูป รูปละไม่เกิน 12 MB</p>
<form><label for="images">ภาพจากเครื่อง</label>
<input id="images" type="file" accept="image/png,image/jpeg,image/webp" multiple required>
<button type="submit">อัปโหลดเข้า Pod</button></form>
<p id="status" role="status"></p></main>
<script>${script}</script>
</html>`;

export function createLocalUpload(origin, saveImage) {
  const sessions = new Map();
  let activeUploads = 0;

  function create() {
    const now = Date.now();
    for (const [token, session] of sessions) {
      if (session.expires <= now && !session.busy) sessions.delete(token);
    }
    if (sessions.size >= 128) throw Error('Too many upload links. Try again after an existing link expires.');
    const token = randomBytes(24).toString('hex');
    sessions.set(token, { expires: now + LIFETIME_MS, uploaded: [], busy: false });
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
        max_files: MAX_IMAGES,
        max_file_bytes: MAX_BYTES,
      },
      hint: 'If you have an authorized tool running on the user\'s computer, upload only the files the user selected or named. Use one multipart POST per file with the image field, in order. The response contains its image ID. If local file access or outbound HTTPS is unavailable, give the user upload_url to choose files in their browser. Then call kendo_v5_get_local_upload with upload_id.',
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
      }).end(uploadPage);
      return true;
    }
    if (req.method !== 'POST' || req.headers['x-kendo-upload'] !== '1' || req.headers['sec-fetch-site'] === 'cross-site') {
      return reply(403, { error: 'เปิดลิงก์อัปโหลด หรือส่งไฟล์พร้อมเฮดเดอร์ X-Kendo-Upload' });
    }
    const length = Number(req.headers['content-length']);
    const contentType = req.headers['content-type'] || '';
    const multipart = /^multipart\/form-data(?:;|$)/i.test(contentType);
    const maxLength = MAX_BYTES + (multipart ? MAX_FORM_OVERHEAD : 0);
    if (!Number.isInteger(length) || length < 1 || length > maxLength) {
      return reply(413, { error: 'รูปต้องมีขนาดไม่เกิน 12 MB' });
    }
    if (session.busy) return reply(409, { error: 'มีรูปกำลังอัปโหลด กรุณารอแล้วลองใหม่' });
    if (session.uploaded.length >= MAX_IMAGES) return reply(400, { error: 'ครบ 9 รูปแล้ว' });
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
        if (files.length !== 1 || !(files[0] instanceof Blob) || !files[0].size) {
          return reply(400, { error: 'ส่งหนึ่งไฟล์ต่อคำขอในช่อง image' });
        }
        if (files[0].size > MAX_BYTES) return reply(413, { error: 'รูปต้องมีขนาดไม่เกิน 12 MB' });
        imageBytes = Buffer.from(await files[0].arrayBuffer());
      }
      const { image } = await saveImage(imageBytes);
      session.uploaded.push({ image });
      return reply(201, { image, uploaded_count: session.uploaded.length });
    } catch {
      return reply(400, { error: 'ส่งรูปไม่สำเร็จ ตรวจว่าเป็น PNG, JPEG หรือ WebP ที่เปิดได้' });
    } finally {
      session.busy = false;
      activeUploads--;
    }
  }

  return { create, result, serve };
}
