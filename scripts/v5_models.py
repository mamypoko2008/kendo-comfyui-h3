"""Pinned assets in ComfyUI's model directory layout."""
import os
from pathlib import Path

ROOT = Path(os.environ.get("KENDO_V5_ROOT", "/workspace/kendo-v5"))
MODELS = ROOT / "models"
H3 = "Comfy-Org/MiniMax-H3/resolve/4b53a35191437de05370da548e59aeabe2a5a09a"
EROS = "TenStrip/10Eros-Max/resolve/e2411fbe43e7a4629e271aba9aad68fe3a5c0137"
FUSION = "OliviaRossi/Minimax-H3-Sulphur3-10Erosmax-SingularityV2-TriPrism-TurboFusion/resolve/8c7524855fce361ace889d80141945aa0e096465"
SR = "PedroMarinhoDev/Kandinsky-SR-ComfyUI/resolve/53fcfe9ef88b3ded2e7dc8af6b4f86184abd0786"
EROS_MODEL = "10Eros_Max_8stepTurbo_v1.0_hybrid-int8_HQ.safetensors"
FUSION_MODEL = "Sulphur3_10ErosMax_SingularityV2_TriPRISM_TurboFusion_realism_h3tiny17b_int8_convrot.safetensors"
AUDIO = "minimax_h3_audio_vae_fp32.safetensors"
TURBO = "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors"
CLIP_044 = "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
CLIP_045 = "qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
VAE_044 = "minimax_h3_video_vae_int8_convrot.safetensors"
VAE_045 = "minimax_h3_video_vae_fp16.safetensors"
DIT = "kandinsky-sr/kandinsky6_vsr_2.0_distilled2steps_int8_convrot.safetensors"
KVAE = "kandinsky-sr/kandinsky_kvae_3d_2.0_t4s16_bf16.safetensors"
X2 = "kandinsky-sr/kandinsky6_sr_latent_upscaler_x2_bf16.safetensors"
X4 = "kandinsky-sr/kandinsky6_sr_latent_upscaler_x4_bf16.safetensors"


def asset(folder, name, repository, size, root_file=False):
    local = f"{folder}/{name}"
    return local, f"https://huggingface.co/{repository}/{name if root_file else local}", size


FILES = [
    asset("diffusion_models", EROS_MODEL, EROS, 22893198448, root_file=True),
    asset("diffusion_models", FUSION_MODEL, FUSION, 17174627664, root_file=True),
    asset("text_encoders", CLIP_044, H3, 15687142551),
    asset("text_encoders", CLIP_045, H3, 27141342152),
    asset("vae", VAE_044, H3, 2811065184),
    asset("vae", VAE_045, H3, 5207808496),
    asset("vae", AUDIO, H3, 605254808),
    asset("loras", TURBO, H3, 1956193000),
    asset("diffusion_models", DIT, SR, 1956649720),
    asset("vae", KVAE, SR, 3477800630),
    asset("latent_upscale_models", X2, SR, 1525535752),
    asset("latent_upscale_models", X4, SR, 2887738800),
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
