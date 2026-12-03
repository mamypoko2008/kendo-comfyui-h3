"""The exact files needed by Colnb83's MAGI-2 model workflow."""

import os
from pathlib import Path

ROOT = Path(os.environ.get("MAGI2_WORKSPACE", "/workspace/magi2"))
MODELS = ROOT / "models"
CONVERTED = "https://huggingface.co/colinb83/MAGI-2-preview-NVFP4/resolve/adf7f8bee06777687fe63f33b40f98179e11b5d1"
ORIGINAL = "https://huggingface.co/sand-ai/MAGI-2-preview/resolve/2dea51b64db47ee5b4402d36fd90829a0c58913b"
PREVIEW = "magi2_preview_nvfp4_comfy.safetensors"
REFINER = "magi2_refiner.safetensors"
VIDEO_VAE = "Wan2.2_VAE.pth"

SHARDS = (
    5263851872, 5347741440, 5347741504, 5347741504, 5347741504, 5347741504,
    5347741496, 5368714128, 5347745520, 5347749200, 2148512760,
)
SUPPORT_FILES = {
    "stable-audio-open-1.0/model.safetensors": 4853889016,
    "stable-audio-open-1.0/model_config.json": 4207,
    "text_encoder/config.json": 4134,
    "text_encoder/generation_config.json": 244,
    "text_encoder/merges.txt": 3353259,
    "text_encoder/model.safetensors.index.json": 126601,
    "text_encoder/preprocessor_config.json": 390,
    "text_encoder/tokenizer.json": 12807982,
    "text_encoder/tokenizer_config.json": 16710,
    "text_encoder/video_preprocessor_config.json": 385,
    "text_encoder/vocab.json": 6722759,
}
SUPPORT_FILES.update({
    f"text_encoder/model.safetensors-{i:05d}-of-00011.safetensors": size
    for i, size in enumerate(SHARDS, 1)
})

FILES = [
    (f"diffusion_models/{PREVIEW}", f"{CONVERTED}/comfyui/diffusion_models/{PREVIEW}", 71829599560),
    (f"diffusion_models/{REFINER}", f"{CONVERTED}/comfyui/diffusion_models/{REFINER}", 13484643888),
    (f"vae/{VIDEO_VAE}", f"{CONVERTED}/comfyui/vae/{VIDEO_VAE}", 2818839170),
] + [(f"magi2/{name}", f"{ORIGINAL}/{name}", size) for name, size in SUPPORT_FILES.items()]


def file_size(path):
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def progress():
    ready, downloaded = 0, 0
    for name, _, size in FILES:
        path = MODELS / name
        if file_size(path) == size:
            ready += 1
            downloaded += size
        else:
            downloaded += min(file_size(path.with_name(path.name + ".part")), size)
    return {
        "files_ready": ready,
        "files_total": len(FILES),
        "downloaded_bytes": downloaded,
        "total_bytes": sum(size for _, _, size in FILES),
    }
