"use strict";
const get = id => document.getElementById(id);
const images = [];
const jobs = new Map();
const generate = get("generate");
const upscale = get("upscale");
const preset = get("preset");
let ready = false;
let busy = false;
let selected = null;
let signature = "";

async function api(path, body) {
  const binary = body instanceof File;
  const result = await fetch("/api/v5/" + path, {
    cache: "no-store", signal: AbortSignal.timeout(45000), headers: {
      "X-Kendo-V5": "1", ...(body && !binary && { "Content-Type": "application/json" }),
    },
    ...(body && { method: "POST", body: binary ? body : JSON.stringify(body) }),
  });
  if (!result.ok) {
    const value = await result.json().catch(() => ({}));
    throw Error(value.error || "ติดต่อ Pod ไม่สำเร็จ");
  }
  return result.json();
}

function renderImages() {
  const max = preset.value === "045" ? 1 : 9;
  const figures = images.map((image, index) => {
    const figure = document.createElement("figure");
    const photo = document.createElement("img");
    photo.src = image.preview;
    photo.alt = "Picture " + (index + 1);
    const caption = document.createElement("figcaption");
    caption.textContent = photo.alt;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "minor";
    button.textContent = "เอาออก";
    button.disabled = busy;
    button.addEventListener("click", () => {
      URL.revokeObjectURL(image.preview);
      images.splice(index, 1);
      renderImages();
    });
    figure.append(photo, caption, button);
    return figure;
  });
  get("references").replaceChildren(...figures);
  get("images").disabled = busy || images.length >= max;
  get("images").multiple = max > 1;
  get("copy-refs").hidden = !images.length || images.some(item => !item.name);
  updateButtons();
}

function updateButtons() {
  generate.disabled = !ready || busy || !images.length || images.some(image => !image.name)
    || (preset.value === "045" && images.length !== 1) || jobs.has("generate");
  upscale.disabled = !ready || busy || selected?.kind !== "draft" || jobs.has("upscale");
}

preset.addEventListener("change", () => {
  const fusion = preset.value === "045";
  get("steps").value = fusion ? 7 : 8;
  get("ratio-wrap").hidden = fusion;
  get("reference-label").textContent = fusion ? "ภาพแรก" : "ภาพอ้างอิง";
  get("image-hint").textContent = fusion ? "เลือก 1 รูป · สัดส่วนคลิปจะตามรูปที่แนบ" : "สูงสุด 9 รูป · รูปละไม่เกิน 12 MB · เรียกใน Prompt ด้วย <Picture 1>";
  renderImages();
});

get("images").addEventListener("change", async event => {
  const picked = [...event.target.files];
  event.target.value = "";
  if (images.length + picked.length > (preset.value === "045" ? 1 : 9)) {
    get("generation-status").textContent = "จำนวนภาพเกินที่โหมดนี้รับได้";
    return;
  }
  busy = true;
  renderImages();
  try {
    for (const file of picked) {
      get("generation-status").textContent = "กำลังอัปโหลดภาพ";
      const { image } = await api("upload", file);
      images.push({ name: image, preview: URL.createObjectURL(file) });
    }
    get("generation-status").textContent = "";
  } catch (error) {
    get("generation-status").textContent = error.message;
  } finally {
    busy = false;
    renderImages();
  }
});

async function copy(value, feedback) {
  try {
    await navigator.clipboard.writeText(value);
    feedback.textContent = "คัดลอกแล้ว";
  } catch {
    feedback.textContent = value;
  }
}
get("copy-refs").onclick = () => copy(JSON.stringify(images.map(i => i.name)), get("generation-status"));
get("copy-mcp").onclick = () => copy(get("mcp").value, get("mcp-status"));
document.querySelector(".connection").addEventListener("toggle", async event => {
  if (!event.target.open) return;
  try {
    const { url } = await api("connection");
    get("mcp").value = url;
    get("copy-mcp").disabled = false;
  } catch (error) {
    get("mcp-status").textContent = error.message;
  }
});

function showVideo(clip) {
  if (selected?.name !== clip.name) {
    selected = clip;
    get("video").src = clip.url;
  }
  get("video").hidden = false;
  get("empty").hidden = true;
  get("actions").hidden = false;
  get("download").href = clip.url;
  get("download").download = clip.name;
  upscale.hidden = clip.kind !== "draft";
  for (const item of get("files").children) item.setAttribute("aria-pressed", item.dataset.name === clip.name);
  updateButtons();
}

async function refreshFiles() {
  const { videos } = await api("files");
  const names = videos.map(video => video.name).join("|");
  if (names === signature) return;
  signature = names;
  get("files").replaceChildren(...videos.map(clip => {
    const item = document.createElement("button");
    item.type = "button";
    item.dataset.name = clip.name;
    item.textContent = (clip.kind === "draft" ? "ต้นฉบับ" : "อัปสเกล 2×") + " · " + clip.name;
    item.setAttribute("aria-pressed", selected?.name === clip.name);
    item.onclick = () => showVideo(clip);
    return item;
  }));
  if (!selected && videos[0]) showVideo(videos[0]);
}

async function send(route, body, feedback) {
  busy = true;
  updateButtons();
  try {
    const job = await api(route, body);
    jobs.set(route, { job, feedback });
    feedback.textContent = "เข้าคิวแล้ว · Seed " + job.seed;
  } catch (error) {
    feedback.textContent = error.message;
  } finally {
    busy = false;
    updateButtons();
  }
}

get("generate-form").addEventListener("submit", event => {
  event.preventDefault();
  if (generate.disabled) return;
  void send("generate", { prompt: get("prompt").value, preset: preset.value,
    images: images.map(i => i.name), duration: Number(get("duration").value), steps: Number(get("steps").value),
    ratio: get("ratio").value, megapixels: get("mp").value, seed: get("seed").value ? Number(get("seed").value) : null,
  }, get("generation-status"));
});
upscale.onclick = () => {
  if (!upscale.disabled) void send("upscale", { source: selected.name }, get("upscale-status"));
};

async function refresh() {
  try {
    const state = await api("status");
    ready = state.ready;
    get("status").textContent = ready ? "พร้อมใช้งาน" : "กำลังเตรียมระบบ";
    get("status").dataset.ready = ready;
    get("comfy").href = state.comfy_url;
    get("comfy").hidden = state.active === null;
    get("queue").textContent = state.active === null ? "รอ ComfyUI" : `กำลังรัน ${state.active} · รอ ${state.pending}`;
    get("preparation").hidden = ready;
    get("preparation-text").textContent = state.error || `ไฟล์โมเดล ${state.files_ready}/${state.files_total}`;
    get("progress").value = 100 * state.downloaded_bytes / state.total_bytes;
    for (const [route, pending] of jobs) {
      const value = await api("jobs/" + pending.job.job_id);
      if (value.state === "done" && value.videos?.[0]) showVideo(value.videos[0]);
      if (["done", "error", "unknown"].includes(value.state)) jobs.delete(route);
      pending.feedback.textContent = ({done: "เสร็จแล้ว", error: "งานล้มเหลว ดูรายละเอียดใน ComfyUI", unknown: "ไม่พบงาน ตรวจประวัติใน ComfyUI",
        queued: "กำลังรอคิว", running: "กำลังประมวลผล"})[value.state];
    }
    await refreshFiles();
  } catch {
    ready = false;
    get("status").textContent = "กำลังเชื่อมต่อใหม่";
  } finally {
    updateButtons();
    setTimeout(refresh, 5000);
  }
}
void refresh();
