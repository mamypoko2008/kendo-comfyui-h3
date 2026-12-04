"""Serve Magi-2 V.1 and submit the pinned MAGI-2 graphs to ComfyUI."""

import http.client
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import re
import uuid
from urllib.parse import parse_qs, urlencode, urlsplit

from PIL import Image, ImageOps

import page_server_base as base
from magi2_manifest import ROOT, progress

GRAPH = Path(os.environ.get("MAGI2_GRAPH", "/opt/magi2/ComfyUI/custom_nodes/comfyui-magi2-native/workflows/magi2_model_1080p_api.json"))
PREVIEW_GRAPH = Path(os.environ.get("MAGI2_PREVIEW_GRAPH", str(GRAPH.with_name("magi2_model_api.json"))))
OUTPUT = ROOT / "output" / "MAGI-2"
REFERENCES = ROOT / "input" / "magi2-reference"
REFERENCE_NAME = re.compile(r"magi2-reference/[0-9a-f]{32}\.png")
MAX_REFERENCE_BYTES = 12 * 1024**2
MAX_REFERENCES = 10
REFERENCE_FORMATS = ("PNG", "JPEG", "WEBP")
REFERENCE_ROLES = {
    "general": "Use {figure} as a visual reference.",
    "subject": "Preserve the subject's facial identity, appearance and wardrobe from {figure} throughout the clip.",
    "location": "Use {figure} for the location, preserving its recognizable layout, background and lighting.",
    "first_frame": "The first frame refers to {figure}.",
}
FILE_NAME = re.compile(r"Magi-2_V1_[0-9a-f]{16}_\d+_?\.mp4")
OUTPUT_PREFIX = re.compile(r"MAGI-2/(Magi-2_V1_[0-9a-f]{16})")
JOB_ID = re.compile(r"[0-9a-f-]{36}")
COMFY_PORT = base.COMFY_PORT
MCP_PORT = int(os.environ.get("MAGI2_MCP_PORT", 3001))
MIN_VRAM = 90 * 1024**3


def comfy(path, payload=None, timeout=5):
    connection = http.client.HTTPConnection("127.0.0.1", COMFY_PORT, timeout=timeout)
    try:
        connection.request("GET" if payload is None else "POST", path,
                           None if payload is None else json.dumps(payload),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        data = json.load(response)
        if response.status >= 400:
            message = data.get("error", {})
            detail = message.get("message") if isinstance(message, dict) else message
            invalid = ", ".join(data.get("node_errors", {}))
            raise ValueError(f"{detail or 'ComfyUI rejected the request'}" + (f" (nodes {invalid})" if invalid else ""))
        return data
    finally:
        connection.close()


def gpu_state():
    stats = comfy("/system_stats")
    cards = [card for card in stats.get("devices", []) if card.get("type") == "cuda"]
    gpu = max(cards, key=lambda card: card["vram_total"], default={})
    return gpu.get("name"), gpu.get("vram_total", 0)


def save_reference(data):
    try:
        with Image.open(BytesIO(data), formats=REFERENCE_FORMATS) as source:
            if source.width * source.height > 24_000_000 or getattr(source, "is_animated", False):
                raise ValueError("เลือกรูปนิ่งขนาดไม่เกิน 24 ล้านพิกเซล")
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError("เปิดรูปไม่ได้ กรุณาใช้ไฟล์ PNG, JPEG หรือ WebP") from error
    name = uuid.uuid4().hex + ".png"
    REFERENCES.mkdir(parents=True, exist_ok=True)
    path = REFERENCES / name
    try:
        with path.open("xb") as output:
            image.save(output, "PNG")
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return f"magi2-reference/{name}"


def reference_inputs(text, settings):
    images = settings.get("references", [])
    if not isinstance(images, list) or len(images) > MAX_REFERENCES:
        raise ValueError("แนบภาพอ้างอิงได้สูงสุด 10 รูป")
    roles, names = [], []
    for item in images:
        name = item.get("image") if isinstance(item, dict) else None
        role = item.get("role", "general") if isinstance(item, dict) else None
        if not isinstance(name, str) or not REFERENCE_NAME.fullmatch(name):
            raise ValueError("เลือกภาพอ้างอิงที่อัปโหลดผ่านหน้า Magi-2")
        if not isinstance(role, str) or role not in REFERENCE_ROLES:
            raise ValueError("เลือกบทบาทของภาพอ้างอิงให้ถูกต้อง")
        path = REFERENCES / name.split("/")[-1]
        if not path.is_file() or path.is_symlink():
            raise ValueError("ไม่พบภาพอ้างอิงใน Pod นี้ กรุณาอัปโหลดอีกครั้ง")
        names.append(name)
        roles.append(role)
    if roles.count("first_frame") > 1:
        raise ValueError("เลือกภาพเริ่มคลิปได้ 1 รูป")
    if not names:
        return text, names
    hints = [REFERENCE_ROLES[role].format(figure=f"<Figure {index}>") for index, role in enumerate(roles, 1)]
    try:
        caption = json.loads(text)
    except json.JSONDecodeError:
        caption = None
    if isinstance(caption, dict):
        existing = caption.get("reference_layer", [])
        caption["reference_layer"] = (existing if isinstance(existing, list) else [existing]) + hints
        return json.dumps(caption, ensure_ascii=False), names
    return text + "\nreference_layer:\n" + "\n".join(hints), names


def build_job(settings):
    prompt = settings.get("prompt")
    if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 8000:
        raise ValueError("กรอก Prompt ความยาว 1–8,000 ตัวอักษร")
    seed = settings.get("seed")
    if seed is None:
        seed = uuid.uuid4().int & 0xffffffff
    preview = settings.get("preview_steps", 100)
    refiner = settings.get("refiner_steps", 5)
    for value, lower, upper in ((seed, 0, 0xffffffff), (preview, 1, 100), (refiner, 1, 20)):
        if type(value) is not int or not lower <= value <= upper:
            raise ValueError(f"ค่าต้องเป็นจำนวนเต็มระหว่าง {lower:,} ถึง {upper:,}")
    encoder = settings.get("encoder", "cpu")
    if encoder not in ("cpu", "gpu (low RAM)"):
        raise ValueError("เลือกอุปกรณ์ Text Encoder ให้ถูกต้อง")
    resolution = settings.get("resolution", "1080p")
    if resolution not in ("540p", "1080p"):
        raise ValueError("เลือกความละเอียด 540p หรือ 1080p")
    if settings.get("duration_seconds", 10) != 10:
        raise ValueError("MAGI-2 Preview รองรับความยาว 10 วินาที")
    text, references = reference_inputs(prompt.strip(), settings)
    source = GRAPH if resolution == "1080p" else PREVIEW_GRAPH
    graph = json.loads(source.read_text(encoding="utf-8"))["prompt"]
    graph["2"]["inputs"].update(text=text, text_encoder_device=encoder)
    if references:
        graph["2"]["class_type"] = "KendoMAGI2ReferenceEncode"
        canvas = graph["4"]["inputs"]
        graph["2"]["inputs"].update(vae=["10", 0], width=canvas["width"], height=canvas["height"])
        for index, name in enumerate(references, 1):
            node_id = str(100 + index)
            graph[node_id] = {"class_type": "LoadImage", "inputs": {"image": name}}
            graph["2"]["inputs"][f"image_{index}"] = [node_id, 0]
    graph["3"]["inputs"]["text_encoder_device"] = encoder
    graph["6"]["inputs"]["steps"] = preview
    graph["8"]["inputs"]["noise_seed"] = seed
    if resolution == "1080p":
        graph["18"]["inputs"]["steps"] = refiner
        graph["16"]["inputs"]["seed"] = seed
    graph["14"]["inputs"]["filename_prefix"] = "MAGI-2/Magi-2_V1_" + uuid.uuid4().hex[:16]
    return graph, seed


def video_list(pattern="*.mp4"):
    return sorted(
        ({"name": path.name, "url": "/api/comfy/view?" + urlencode({
            "filename": path.name, "subfolder": "MAGI-2", "type": "output"
        }), "modified": stat.st_mtime, "bytes": stat.st_size}
         for path in OUTPUT.glob(pattern)
         if FILE_NAME.fullmatch(path.name) and not path.is_symlink()
         and (stat := path.stat()).st_size > 0),
        key=lambda item: item["modified"], reverse=True,
    )[:24]


def connection_url():
    connection = http.client.HTTPConnection("127.0.0.1", MCP_PORT, timeout=2)
    try:
        code = (ROOT / "mcp-code").read_text(encoding="ascii").strip()
        if not re.fullmatch(r"[0-9a-f]{48}", code):
            return None
        connection.request("GET", "/healthz")
        if connection.getresponse().status != 200:
            return None
    except (OSError, http.client.HTTPException, UnicodeError):
        return None
    finally:
        connection.close()
    pod = os.environ.get("RUNPOD_POD_ID", "")
    origin = f"https://{pod}-{MCP_PORT}.proxy.runpod.net" if pod else f"http://127.0.0.1:{MCP_PORT}"
    return f"{origin}/mcp/{code}"


def status():
    info = progress()
    try:
        info["download_error"] = (ROOT / "download-error.txt").read_text(encoding="utf-8")[:1000]
    except FileNotFoundError:
        info["download_error"] = None
    try:
        gpu, vram = gpu_state()
        nodes = comfy("/object_info/MAGI2RefinerLatent")
        ref_nodes = comfy("/object_info/KendoMAGI2ReferenceEncode")
        queue = comfy("/queue")
        pod = os.environ.get("RUNPOD_POD_ID", "")
        info.update(
            gpu=gpu, vram=vram, comfy_ready=True, nodes_ready="MAGI2RefinerLatent" in nodes,
            references_ready="KendoMAGI2ReferenceEncode" in ref_nodes,
            active=len(queue["queue_running"]), pending=len(queue["queue_pending"]),
            comfy_url=f"https://{pod}-8188.proxy.runpod.net/" if pod else "http://localhost:8188/",
        )
    except (OSError, http.client.HTTPException, ValueError):
        info.update(comfy_ready=False, nodes_ready=False)
    info["ready"] = (info["files_ready"] == info["files_total"]
                     and info.get("nodes_ready", False) and info.get("vram", 0) >= MIN_VRAM)
    return info


def job_status(job):
    entry = comfy("/history/" + job).get(job)
    if entry:
        state = entry.get("status", {})
        if state.get("status_str") == "error":
            for kind, message in reversed(state.get("messages", [])):
                if kind == "execution_error":
                    return {"state": "error", "message": str(message.get("exception_message", "ComfyUI error"))[:800]}
            return {"state": "error", "message": "ComfyUI ประมวลผลไม่สำเร็จ"}
        source = entry.get("prompt")
        graph = source[2] if isinstance(source, list) and len(source) > 2 and isinstance(source[2], dict) else {}
        prefix = graph.get("14", {}).get("inputs", {}).get("filename_prefix", "")
        match = OUTPUT_PREFIX.fullmatch(prefix) if isinstance(prefix, str) else None
        videos = video_list(match[1] + "_*.mp4") if match else []
        return {"state": "done", "video": videos[0] if videos else None}
    queue = comfy("/queue")
    for key, state in (("queue_running", "running"), ("queue_pending", "queued")):
        if any(item[1] == job for item in queue[key]):
            return {"state": state}
    return {"state": "unknown"}


class Handler(base.KendoPageHandler):
    def send_json(self, status_code, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def is_video_request(self, parsed):
        params = parse_qs(parsed.query)
        name = params.get("filename", [""])[0]
        return (parsed.path == "/api/comfy/view" and FILE_NAME.fullmatch(name)
                and params.get("type") == ["output"] and params.get("subfolder") == ["MAGI-2"]
                and set(params) == {"filename", "type", "subfolder"}
                and params.get("filename") == [name] and not (OUTPUT / name).is_symlink())

    def do_HEAD(self):
        parsed = urlsplit(self.path)
        if parsed.path.startswith("/api/") and not self.is_video_request(parsed):
            return self.send_error(404)
        super().do_HEAD()

    def do_GET(self):
        parsed = urlsplit(self.path)
        path = parsed.path
        try:
            if path == "/api/magi2/status":
                return self.send_json(200, status())
            if path == "/api/magi2/connection":
                if self.headers.get("X-Magi2-Page") != "1" or self.headers.get("Sec-Fetch-Site") == "cross-site":
                    return self.send_json(403, {"error": "เปิดลิงก์จากหน้า Magi-2 ของ Pod นี้"})
                return self.send_json(200, {"mcp_url": connection_url()})
            if path == "/api/magi2/results":
                return self.send_json(200, {"videos": video_list()})
            if path == "/api/magi2/references":
                if self.headers.get("X-Magi2-Page") != "1" or self.headers.get("Sec-Fetch-Site") == "cross-site":
                    return self.send_json(403, {"error": "เปิดผ่านหน้า Magi-2 หรือ MCP"})
                images = sorted(
                    ((file.stat().st_mtime, f"magi2-reference/{file.name}")
                     for file in REFERENCES.glob("*.png")
                     if not file.is_symlink() and REFERENCE_NAME.fullmatch(f"magi2-reference/{file.name}")),
                    reverse=True,
                )
                return self.send_json(200, {"references": [{"image": name} for _, name in images[:100]]})
            if path.startswith("/api/magi2/jobs/"):
                job = path.rsplit("/", 1)[-1]
                if JOB_ID.fullmatch(job):
                    return self.send_json(200, job_status(job))
            if path.startswith("/api/") and not self.is_video_request(parsed):
                return self.send_json(404, {"error": "ไม่พบรายการ"})
        except (OSError, ValueError, http.client.HTTPException):
            return self.send_json(503, {"error": "กำลังรอ ComfyUI"})
        super().do_GET()

    def do_POST(self):
        route = urlsplit(self.path).path
        if route not in ("/api/magi2/generate", "/api/magi2/reference"):
            return self.send_error(404)
        self.close_connection = True
        if self.headers.get("X-Magi2-Page") != "1" or self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self.send_json(403, {"error": "ส่งงานจากหน้า Magi-2 ของ Pod นี้"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if route == "/api/magi2/reference":
                if not 0 < length <= MAX_REFERENCE_BYTES:
                    return self.send_json(400, {"error": "เลือกรูปขนาดไม่เกิน 12 MB"})
                image = save_reference(self.rfile.read(length))
                return self.send_json(201, {"reference_image": image})
            if not 0 < length <= 65536:
                return self.send_json(400, {"error": "ขนาดคำขอไม่ถูกต้อง"})
            settings = json.loads(self.rfile.read(length))
            if not isinstance(settings, dict):
                raise ValueError("ข้อมูลไม่ถูกต้อง")
            graph, seed = build_job(settings)
            state = status()
            if not state["ready"]:
                return self.send_json(503, {"error": "ระบบยังไม่พร้อมสร้างวิดีโอ"})
            if settings.get("references") and not state.get("references_ready"):
                return self.send_json(503, {"error": "ComfyUI ยังโหลดโหนดภาพอ้างอิงไม่สำเร็จ"})
            result = comfy("/prompt", {"prompt": graph}, timeout=30)
            return self.send_json(200, {
                "job_id": result["prompt_id"], "seed": seed,
                "resolution": settings.get("resolution", "1080p"), "duration_seconds": 10,
            })
        except ValueError as error:
            return self.send_json(400, {"error": str(error)})
        except (OSError, http.client.HTTPException, KeyError):
            if route == "/api/magi2/reference":
                return self.send_json(503, {"error": "บันทึกภาพอ้างอิงไม่ได้ กรุณาตรวจพื้นที่ใน Pod"})
            return self.send_json(503, {"error": "ไม่ได้รับเลขงานจาก ComfyUI กรุณาตรวจคิวก่อนส่งซ้ำ"})


if __name__ == "__main__":
    ThreadingHTTPServer((base.LISTEN_HOST, base.LISTEN_PORT), Handler).serve_forever()
