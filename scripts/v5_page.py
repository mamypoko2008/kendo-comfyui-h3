"""Queue V5 generation and saved-clip upscale through one local ComfyUI."""
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import uuid
from urllib.parse import urlencode, urlsplit

import magi2_page as shared
from v5_models import ROOT, progress
import v5_workflows as flows

OUTPUT = ROOT / "output" / "KendoV5"
NAME = re.compile(r"(?:Draft|Upscale)_[0-9a-f]{16}_[0-9]+_?\.mp4")
PREFIX = re.compile(r"KendoV5/((?:Draft|Upscale)_[0-9a-f]{16})")
SOURCE = re.compile(r"(Draft_[0-9a-f]{16})_[0-9]+_?\.mp4")
DRAFTS = ROOT / "draft-recipes"
CODE = ROOT / "mcp-code"
SIZES = {"0.4": (864, 480), "0.7": (1152, 640), "1": (1376, 768)}
PAGE = shared.base.LISTEN_PORT
MCP = int(os.environ.get("KENDO_MCP_PORT", "3001"))
POD = os.environ.get("RUNPOD_POD_ID")


def public_origin(port):
    return f"https://{POD}-{port}.proxy.runpod.net" if POD else f"http://127.0.0.1:{port}"


def draft_assets(stem):
    return (DRAFTS / (stem + ".json"),
            OUTPUT / (stem + "_video_00001_.latent"),
            OUTPUT / (stem + "_audio_00001_.latent"))


def regular_file(path):
    return path.is_file() and not path.is_symlink()


def can_upscale(name):
    match = SOURCE.fullmatch(name)
    return bool(match and all(regular_file(path) for path in draft_assets(match[1])))


def expose_latent(source):
    # Core LoadLatent only lists files in the input directory.
    target = ROOT / "input" / source.name
    try:
        os.link(source, target)
    except FileExistsError:
        pass
    if target.is_symlink() or not source.samefile(target):
        raise ValueError("ไฟล์ latent ใน input ไม่ตรงกับคลิปที่เลือก")
    return target.name


def files(prefix=None):
    matches = OUTPUT.glob(f"{prefix}_*.mp4" if prefix else "*.mp4")
    return sorted(
        ({"name": path.name, "url": "/api/v5/video?" + urlencode({"file": path.name}),
          "kind": "draft" if SOURCE.fullmatch(path.name) else "upscale",
          "can_upscale": can_upscale(path.name), "edited": path.stat().st_mtime}
         for path in matches if NAME.fullmatch(path.name) and path.is_file() and not path.is_symlink()),
        key=lambda item: item["edited"], reverse=True,
    )[:100]


def status():
    state = progress()
    state.update(ready=False, active=None, pending=None, comfy_url=public_origin(8188))
    runtime_path = Path(os.environ.get("KENDO_RUNTIME_FILE", str(ROOT / "v5-runtime.json")))
    try:
        runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        runtime = {}
    state.update(attention=runtime.get("attention", "Native · FALLBACK"),
                 gpu=runtime.get("gpu"), sage=runtime.get("sage"))
    error = ROOT / "download-error.txt"
    if error.is_file():
        state["error"] = error.read_text(encoding="utf-8")[:600]
    try:
        queue = shared.comfy("/queue")
        state.update(active=len(queue["queue_running"]), pending=len(queue["queue_pending"]))
    except (OSError, ValueError, KeyError):
        return state
    state["ready"] = state["files_ready"] == state["files_total"]
    return state


def submit(data, upscale=False):
    seed = data.get("seed")
    if seed is not None and (type(seed) is not int or not 0 <= seed < 2**32):
        raise ValueError("Seed ต้องเป็นจำนวนเต็ม 0–4294967295")
    if upscale:
        name = data.get("source")
        match = SOURCE.fullmatch(name) if isinstance(name, str) else None
        if not match:
            raise ValueError("เลือกคลิปต้นฉบับจากแกลเลอรี V5")
        if not regular_file(OUTPUT / name):
            raise ValueError("ไม่พบคลิปต้นฉบับ")
        if not can_upscale(name):
            raise ValueError("คลิปนี้ไม่มี latent ต้นฉบับ ให้สร้างคลิปใหม่จาก V5 รุ่นนี้ก่อน")
        recipe_file, video_latent, audio_latent = draft_assets(match[1])
        recipe = json.loads(recipe_file.read_text(encoding="utf-8"))
        if seed is None:
            seed = recipe["seed"]
        for ref in recipe["images"]:
            if not shared.REFERENCE_NAME.fullmatch(ref) or not regular_file(ROOT / "input" / ref):
                raise ValueError("ไม่พบภาพอ้างอิงต้นฉบับสำหรับ Refine")
        graph = flows.upscale(recipe, expose_latent(video_latent), expose_latent(audio_latent),
                              "KendoV5/Upscale_" + secrets.token_hex(8), seed)
    else:
        prompt = data.get("prompt")
        refs = data.get("images", [])
        duration = data.get("duration", 5)
        steps = data.get("steps")
        size = str(data.get("megapixels", 1))
        ratio = data.get("ratio", "9:16")
        if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 8000:
            raise ValueError("กรอก Prompt ความยาว 1–8,000 ตัวอักษร")
        if data.get("preset") not in (None, "044"):
            raise ValueError("V5 ใช้โมเดล 10Eros")
        if size not in SIZES or ratio not in ("9:16", "16:9", "1:1"):
            raise ValueError("เลือกขนาดภาพหรือสัดส่วนให้ถูกต้อง")
        if not isinstance(refs, list) or not 1 <= len(refs) <= 9:
            raise ValueError("แนบภาพอ้างอิง 1–9 รูป")
        for ref in refs:
            if not isinstance(ref, str) or not shared.REFERENCE_NAME.fullmatch(ref):
                raise ValueError("ใช้ชื่อภาพที่อัปโหลดผ่านหน้า V5")
            path = ROOT / "input" / ref
            if not path.is_file() or path.is_symlink():
                raise ValueError("ไม่พบภาพอ้างอิงใน Pod นี้")
        if type(duration) not in (int, float) or not 5 <= duration <= 15:
            raise ValueError("เลือกความยาว 5–15 วินาที")
        if steps is None:
            steps = 8
        if type(steps) is not int or not 1 <= steps <= 30:
            raise ValueError("Steps ต้องเป็นจำนวนเต็ม 1–30")
        width, height = SIZES[size]
        if ratio == "9:16":
            width, height = height, width
        elif ratio == "1:1":
            width = height = round((float(size) * 1e6)**0.5 / 32) * 32
        seed = secrets.randbits(32) if seed is None else seed
        stem = "Draft_" + secrets.token_hex(8)
        prompt = prompt.strip()
        graph = flows.generate(prompt, refs, duration, width, height, steps, seed, "KendoV5/" + stem)
        DRAFTS.mkdir(exist_ok=True)
        with (DRAFTS / (stem + ".json")).open("x", encoding="utf-8") as recipe:
            json.dump(dict(prompt=prompt, images=refs, duration=duration, width=width, height=height, seed=seed),
                      recipe, ensure_ascii=False)
    result = shared.comfy("/prompt", {"prompt": graph}, timeout=30)
    return {"job_id": result["prompt_id"], "seed": seed}


def job(job_id):
    result = shared.comfy("/history/" + job_id).get(job_id)
    if result:
        if result.get("status", {}).get("status_str") == "error":
            return {"state": "error"}
        prompt = result.get("prompt") or []
        match = PREFIX.fullmatch(prompt[2].get("save", {}).get("inputs", {}).get("filename_prefix", "")) if len(prompt) > 2 else None
        return {"state": "done", "videos": files(match[1]) if match else []}
    queue = shared.comfy("/queue")
    for key, state in (("queue_running", "running"), ("queue_pending", "queued")):
        if any(item[1] == job_id for item in queue[key]):
            return {"state": state}
    return {"state": "unknown"}


class Handler(shared.Handler):
    def do_GET(self):
        request = urlsplit(self.path)
        try:
            if request.path == "/api/v5/status":
                return self.send_json(200, status())
            if request.path == "/api/v5/files":
                return self.send_json(200, {"videos": files()})
            if request.path == "/api/v5/images" and self.from_page():
                paths = (ROOT / "input" / "magi2-reference").glob("*.png")
                images = sorted(
                    ((path.stat().st_mtime, f"magi2-reference/{path.name}") for path in paths
                     if not path.is_symlink() and shared.REFERENCE_NAME.fullmatch(f"magi2-reference/{path.name}")),
                    reverse=True,
                )
                return self.send_json(200, {"images": [name for _, name in images[:100]]})
            if request.path == "/api/v5/connection" and self.from_page():
                return self.send_json(200, {"url": public_origin(MCP) + "/mcp/" + CODE.read_text().strip()})
            if request.path.startswith("/api/v5/jobs/"):
                identifier = str(uuid.UUID(request.path.rsplit("/", 1)[-1]))
                return self.send_json(200, job(identifier))
            if request.path == "/api/v5/video":
                name = request.query.removeprefix("file=")
                if NAME.fullmatch(name) and not (OUTPUT / name).is_symlink():
                    self.path = "/api/comfy/view?" + urlencode({"filename": name, "subfolder": "KendoV5", "type": "output"})
                    return shared.base.KendoPageHandler.do_GET(self)
        except (OSError, ValueError, KeyError):
            return self.send_json(503, {"error": "ติดต่อ ComfyUI ไม่สำเร็จ"})
        if request.path.startswith("/api/"):
            return self.send_error(404)
        return shared.base.KendoPageHandler.do_GET(self)

    def from_page(self):
        return self.headers.get("X-Kendo-V5") == "1" and self.headers.get("Sec-Fetch-Site") != "cross-site"

    def do_POST(self):
        self.close_connection = True
        route = urlsplit(self.path).path
        if route not in ("/api/v5/upload", "/api/v5/generate", "/api/v5/upscale"):
            return self.send_error(404)
        if not self.from_page():
            return self.send_json(403, {"error": "เปิดผ่านหน้า Kendo V5 หรือ MCP"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if route == "/api/v5/upload":
                if not 0 < length <= shared.MAX_REFERENCE_BYTES:
                    raise ValueError("เลือกรูปขนาดไม่เกิน 12 MB")
                image = shared.save_reference(self.rfile.read(length))
                return self.send_json(201, {"image": image})
            if not 0 < length <= 65536:
                raise ValueError("ขนาดคำขอไม่ถูกต้อง")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("คำขอไม่ถูกต้อง")
            if not status()["ready"]:
                return self.send_json(503, {"error": "รอ ComfyUI และไฟล์โมเดลให้พร้อมก่อน"})
            return self.send_json(200, submit(data, route.endswith("/upscale")))
        except ValueError as error:
            return self.send_json(400, {"error": str(error)})
        except (OSError, KeyError):
            return self.send_json(503, {"error": "ส่งงานไม่สำเร็จ กรุณาตรวจคิวก่อนส่งซ้ำ"})


if __name__ == "__main__":
    shared.REFERENCES = ROOT / "input" / "magi2-reference"
    ThreadingHTTPServer((shared.base.LISTEN_HOST, PAGE), Handler).serve_forever()
