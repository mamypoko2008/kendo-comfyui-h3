"use strict";

const byId = id => document.getElementById(id);
const form = byId("form");
const generate = byId("generate");
const video = byId("video");
const feedback = byId("feedback");
const storageKey = "magi2-v1-job";
let job = null;
try {
  job = sessionStorage.getItem(storageKey);
} catch {}
let ready = false;
let submitting = false;
let activeVideo = null;
let resultSignature = "";
const resolution = byId("resolution");
const refiner = byId("refiner-steps");
const connectionPanel = document.querySelector(".connection");
const mcpUrl = byId("mcp-url");
const copyMcp = byId("copy-mcp");
const referenceInput = byId("reference-image");
const referenceList = byId("reference-list");
const uploadReference = byId("upload-reference");
const copyReference = byId("copy-reference");
const references = [];
const referenceRoles = {
  general: "ภาพอ้างอิงทั่วไป",
  subject: "ใบหน้า / ตัวละคร",
  location: "สถานที่ / ฉาก",
  first_frame: "ภาพเริ่มคลิป",
};

function refreshResolution() {
  const enabled = resolution.value === "1080p";
  byId("refiner-control").hidden = !enabled;
  refiner.disabled = !enabled;
  generate.textContent = "สร้างวิดีโอ " + resolution.value;
}

resolution.addEventListener("change", refreshResolution);
refreshResolution();

async function api(path, options) {
  const response = await fetch(path, { cache: "no-store", signal: AbortSignal.timeout(40000), ...options });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "เชื่อมต่อ Pod ไม่สำเร็จ");
  return data;
}

function message(text, error = false) {
  feedback.textContent = text;
  feedback.dataset.error = error;
}

function referencePayload() {
  return references.map(({ image, role }) => ({ image, role }));
}

function renderReferences() {
  const cards = references.map((item, index) => {
    const tag = `Figure ${index + 1}`;
    const card = document.createElement("div");
    card.className = "reference-card";
    const thumbnail = document.createElement("img");
    thumbnail.src = item.preview;
    thumbnail.alt = tag;
    const controls = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = tag;
    const select = document.createElement("select");
    select.setAttribute("aria-label", "บทบาทของ " + tag);
    select.disabled = submitting;
    for (const [role, label] of Object.entries(referenceRoles)) {
      select.add(new Option(label, role));
    }
    select.value = item.role;
    select.addEventListener("change", () => {
      if (select.value === "first_frame" && references.some(other => other !== item && other.role === "first_frame")) {
        select.value = item.role;
        message("เลือกภาพเริ่มคลิปได้ 1 รูป", true);
        return;
      }
      item.role = select.value;
    });
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "reference-button";
    remove.textContent = "เอารูปออก";
    remove.setAttribute("aria-label", "เอา " + tag + " ออก");
    remove.disabled = submitting;
    remove.addEventListener("click", () => {
      URL.revokeObjectURL(item.preview);
      references.splice(index, 1);
      renderReferences();
    });
    controls.append(title, select, remove);
    card.append(thumbnail, controls);
    return card;
  });
  referenceList.replaceChildren(...cards);
  referenceList.hidden = cards.length === 0;
  uploadReference.hidden = !references.some(item => !item.image);
  uploadReference.disabled = submitting;
  copyReference.hidden = !references.length || references.some(item => !item.image);
}

referenceInput.addEventListener("change", async () => {
  const selected = Array.from(referenceInput.files);
  referenceInput.value = "";
  if (!selected.length) return;
  if (references.length + selected.length > 10) return message("แนบภาพอ้างอิงได้สูงสุด 10 รูป", true);
  if (selected.some(file => !file.size || file.size > 12 * 1024**2)) return message("เลือกรูปขนาดไม่เกิน 12 MB ต่อไฟล์", true);
  for (const file of selected) references.push({ file, preview: URL.createObjectURL(file), role: "general", image: null });
  await sendReferencesToPod();
});
copyReference.addEventListener("click", async () => {
  const value = JSON.stringify(referencePayload());
  try {
    await navigator.clipboard.writeText(value);
    message("คัดลอกรายการภาพสำหรับ MCP แล้ว");
  } catch {
    message(value);
  }
});

async function uploadReferences() {
  for (const [index, item] of references.entries()) {
    if (item.image) continue;
    message(`กำลังอัปโหลดภาพอ้างอิง ${index + 1}/${references.length}`);
    const image = await api("/api/magi2/reference", {
      method: "POST",
      headers: { "X-Magi2-Page": "1" },
      body: item.file,
    });
    item.image = image.reference_image;
  }
}

function setSubmitting(value) {
  submitting = value;
  referenceInput.disabled = value;
  generate.disabled = value || !ready || Boolean(job);
  renderReferences();
}

async function sendReferencesToPod() {
  if (submitting) return;
  setSubmitting(true);
  try {
    await uploadReferences();
    message("ส่งรูปเข้า Pod แล้ว ใช้ magi2_list_references ใน MCP หรือคัดลอกรายการภาพ");
  } catch (error) {
    message(error.message, true);
  } finally {
    setSubmitting(false);
  }
}
uploadReference.addEventListener("click", sendReferencesToPod);

function setJob(id) {
  job = id;
  try {
    if (id) sessionStorage.setItem(storageKey, id);
    else sessionStorage.removeItem(storageKey);
  } catch {}
}

function showVideo(item) {
  if (activeVideo === item.url) return;
  activeVideo = item.url;
  video.src = item.url;
  video.hidden = false;
  byId("empty").hidden = true;
  byId("video-details").hidden = false;
  byId("video-title").textContent = item.name;
  byId("download").href = item.url;
  byId("download").download = item.name;
}

async function refreshResults(showNewest = false) {
  const { videos } = await api("/api/magi2/results");
  if (!videos.length) return;
  if (showNewest || !activeVideo) showVideo(videos[0]);
  const signature = videos.map(item => item.name).join("|");
  if (signature === resultSignature) return;
  resultSignature = signature;
  const items = videos.map(item => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = new Date(item.modified * 1000).toLocaleString("th-TH") + " · " + item.name;
    button.addEventListener("click", () => showVideo(item));
    return button;
  });
  byId("files").replaceChildren(...items);
  byId("recent").hidden = false;
}

async function refreshStatus() {
  const state = await api("/api/magi2/status");
  ready = state.ready;
  const pct = Math.min(100, 100 * state.downloaded_bytes / state.total_bytes);
  const status = byId("status");
  status.textContent = ready ? "พร้อมสร้างวิดีโอ" : "กำลังเตรียมระบบ";
  status.dataset.ready = ready;
  const preparation = byId("preparation");
  preparation.hidden = ready;
  preparation.dataset.error = Boolean(state.download_error || (state.comfy_ready && !state.nodes_ready));
  let label = "กำลังรอ ComfyUI";
  if (state.files_ready < state.files_total) label = `ดาวน์โหลดโมเดล ${state.files_ready}/${state.files_total} ไฟล์`;
  else if (state.comfy_ready && !state.nodes_ready) label = "ComfyUI ยังโหลด MAGI-2 Nodes ไม่สำเร็จ ดู Pod Logs";
  else if (state.nodes_ready && !ready) label = "เลือก GPU 96 GB สำหรับ MAGI-2 1080p";
  byId("preparation-message").textContent = state.download_error || label;
  byId("percent").textContent = pct.toFixed(1) + "%";
  byId("progress").value = pct;
  byId("queue").textContent = state.comfy_ready ? `กำลังรัน ${state.active} · รอ ${state.pending}` : "ยังอ่านคิวไม่ได้";
  byId("gpu").textContent = state.gpu ? `${state.gpu} · VRAM ${(state.vram / 2**30).toFixed(0)} GiB` : "";
  if (state.comfy_url) {
    byId("comfy-link").href = state.comfy_url;
    byId("comfy-link").hidden = false;
  }
}

async function refreshConnection() {
  try {
    const { mcp_url: url } = await api("/api/magi2/connection", { headers: { "X-Magi2-Page": "1" } });
    mcpUrl.value = url || "";
    mcpUrl.placeholder = url ? "" : "ลิงก์จะแสดงเมื่อ MCP พร้อม";
    copyMcp.disabled = !url;
  } catch {
    mcpUrl.placeholder = "กำลังเชื่อมต่อ MCP";
  }
}

connectionPanel.addEventListener("toggle", () => {
  if (connectionPanel.open) void refreshConnection();
});
copyMcp.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(mcpUrl.value);
    byId("mcp-feedback").textContent = "คัดลอก URL แล้ว นำไปวางใน Claude Connectors";
  } catch {
    mcpUrl.select();
    byId("mcp-feedback").textContent = "เลือก URL ให้แล้ว กด Ctrl+C เพื่อคัดลอก";
  }
});

async function refreshJob() {
  if (!job) return;
  const monitored = job;
  const result = await api("/api/magi2/jobs/" + encodeURIComponent(monitored));
  if (job !== monitored) return;
  switch (result.state) {
    case "done":
      if (result.video) showVideo(result.video);
      await refreshResults(!result.video);
      message("สร้างวิดีโอเสร็จแล้ว");
      break;
    case "error":
      message(result.message, true);
      break;
    case "queued":
      return message("งานอยู่ในคิว");
    case "running":
      return message("กำลังสร้างคลิปและเพิ่มรายละเอียด");
    default:
      message("ไม่พบงานในคิวปัจจุบัน ตรวจผลลัพธ์หรือประวัติใน ComfyUI", true);
  }
  setJob(null);
}

async function refresh() {
  try {
    await refreshStatus();
    if (connectionPanel.open && !mcpUrl.value) await refreshConnection();
    await refreshJob();
    await refreshResults();
  } catch {
    ready = false;
    byId("status").dataset.ready = false;
    byId("status").textContent = "กำลังเชื่อมต่อใหม่";
  } finally {
    generate.disabled = !ready || submitting || Boolean(job);
    setTimeout(refresh, 5000);
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (!ready || submitting || job) return;
  setSubmitting(true);
  const seed = byId("seed").value;
  let submittingJob = false;
  try {
    await uploadReferences();
    submittingJob = true;
    message("กำลังส่งงานเข้า ComfyUI");
    const result = await api("/api/magi2/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Magi2-Page": "1" },
      body: JSON.stringify({
        prompt: byId("prompt").value,
        resolution: resolution.value,
        preview_steps: Number(byId("preview-steps").value),
        refiner_steps: refiner.disabled ? undefined : Number(refiner.value),
        seed: seed === "" ? null : Number(seed),
        encoder: byId("encoder").value,
        references: referencePayload(),
      }),
    });
    setJob(result.job_id);
    message("ส่งเข้าคิวแล้ว · Seed " + result.seed);
  } catch (error) {
    message(error.message + (submittingJob ? " · ตรวจคิวก่อนกดส่งซ้ำ" : ""), true);
  } finally {
    setSubmitting(false);
  }
});

void refresh();
