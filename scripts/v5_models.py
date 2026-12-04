"""Pinned assets in ComfyUI's model directory layout."""
import os
from pathlib import Path

ROOT = Path(os.environ.get("KENDO_V5_ROOT", "/workspace/kendo-v5"))
MODELS = ROOT / "models"
H3 = "Comfy-Org/MiniMax-H3/resolve/4b53a35191437de05370da548e59aeabe2a5a09a"
EROS = "TenStrip/10Eros-Max/resolve/e2411fbe43e7a4629e271aba9aad68fe3a5c0137"
H3_UPSCALE = "LBH-123-AI/Minimax_h3_latent_Upscaler/resolve/85a0187096046badc0a71ab6bd6be182ab06c0f4"
EROS_MODEL = "10Eros_Max_8stepTurbo_v1.0_hybrid-int8_HQ.safetensors"
AUDIO = "minimax_h3_audio_vae_fp32.safetensors"
CLIP_044 = "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
VAE_044 = "minimax_h3_video_vae_int8_convrot.safetensors"
LATENT_UPSCALER = "minimax_h3_latent_upscaler_3d_conv_v1_bf16.safetensors"


def asset(folder, name, repository, size, root_file=False):
    local = f"{folder}/{name}"
    return local, f"https://huggingface.co/{repository}/{name if root_file else local}", size


FILES = [
    asset("diffusion_models", EROS_MODEL, EROS, 22893198448, root_file=True),
    asset("text_encoders", CLIP_044, H3, 15687142551),
    asset("vae", VAE_044, H3, 2811065184),
    asset("vae", AUDIO, H3, 605254808),
    (f"latent_upscale_models/{LATENT_UPSCALER}",
     f"https://huggingface.co/{H3_UPSCALE}/minimax_h3_latent_upscaler_3d_conv_v1/{LATENT_UPSCALER}",
     690592992),
]


def file_size(path):
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def progress():
    sizes = [(file_size(MODELS / name), file_size(MODELS / (name + ".part")), size) for name, _, size in FILES]
    return {
        "files_ready": sum(actual == expected for actual, _, expected in sizes),
        "files_total": len(sizes),
        "downloaded_bytes": sum(actual if actual == expected else min(part, expected) for actual, part, expected in sizes),
        "total_bytes": sum(expected for _, _, expected in sizes),
    }
