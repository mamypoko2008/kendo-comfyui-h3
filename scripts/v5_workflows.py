"""API graphs shared by V5 Page and MCP."""
import v5_models as models


def node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def generate(prompt, images, preset, duration, width, height, megapixels, steps, seed, prefix):
    fusion = preset == "045"
    graph = {
        "model": node("UNETLoader", unet_name=models.FUSION_MODEL if fusion else models.EROS_MODEL, weight_dtype="default"),
        "clip": node("CLIPLoader", clip_name=models.CLIP_045 if fusion else models.CLIP_044, type="minimax", device="default"),
        "vae": node("VAELoader", vae_name=models.VAE_045 if fusion else models.VAE_044),
        "audio": node("VAELoader", vae_name=models.AUDIO),
        "noise": node("RandomNoise", noise_seed=seed),
        "decode": node("VAEDecode", samples=["sample", 0 if fusion else 1], vae=["vae", 0]),
        "sound": node("VAEDecodeAudio", samples=["sample", 0 if fusion else 1], vae=["audio", 0]),
        "video": node("CreateVideo", images=["decode", 0], audio=["sound", 0], fps=24.0, bit_depth=8),
        "save": node("SaveVideo", filename_prefix=prefix, video=["video", 0], format="mp4", **{"format.codec": "auto"}),
    }
    for i, image in enumerate(images):
        graph[f"image{i}"] = node("LoadImage", image=image)
    frames = max(5, round((duration * 24 - 5) / 17) * 17 + 5) if fusion else round(duration * 24)
    if not fusion:
        frames += (5 - frames) % 17
    ref = dict(prompt=prompt, clip=["clip", 0], vae=["vae", 0], audio_vae=["audio", 0], length=frames)
    if fusion:
        ref.pop("audio_vae")
        graph["resize"] = node("ImageScaleToTotalPixels", image=["image0", 0], upscale_method="nearest-exact", megapixels=megapixels, resolution_steps=32)
        graph["size"] = node("GetImageSize", image=["resize", 0])
        graph["condition"] = node("MiniMaxH3ImageToVideo", **ref, width=["size", 0], height=["size", 1], first_frame=["resize", 0])
        graph["sampler"] = node("KSamplerSelect", sampler_name="res_multistep")
        graph["schedule"] = node("BasicScheduler", model=["model", 0], scheduler="simple", steps=steps, denoise=1.0)
        graph["guider"] = node("BasicGuider", model=["model", 0], conditioning=["condition", 0])
        sampler, sigmas = ["sampler", 0], ["schedule", 0]
    else:
        ref.update({f"ref_images.ref_image_{i}": [f"image{i}", 0] for i in range(len(images))})
        graph["condition"] = node("MiniMaxH3ReferenceToVideo", **ref, width=width, height=height, ref_image_size="max")
        graph["turbo"] = node("LoraLoaderModelOnly", model=["model", 0], lora_name=models.TURBO, strength_model=1.0)
        graph["clock"] = node("MiniMaxH3DualClockSamplerT8", model=["turbo", 0], av_latent=["condition", 1],
                              steps=steps, shift_video=12.0, shift_audio=3.0, sampler_name="dual_clock_euler", scheduler="beta")
        graph["guider"] = node("BasicGuider", model=["clock", 0], conditioning=["condition", 0])
        sampler, sigmas = ["clock", 1], ["clock", 2]
    graph["sample"] = node("SamplerCustomAdvanced", noise=["noise", 0], guider=["guider", 0], sampler=sampler, sigmas=sigmas, latent_image=["condition", 1])
    return graph


def upscale(filename, prefix, seed):
    return {
        "source": node("LoadVideo", file=filename),
        "models": node("KandinskyVideoSRLoader", dit=models.DIT, kvae=models.KVAE, upscaler_x2=models.X2, upscaler_x4=models.X4, second_gpu="none"),
        "sr": node("KandinskyVideoSRUpscale", video=["source", 0], models=["models", 0], scale="2x", seed=seed,
                   overlap=0.2, encoder="auto", kernels="fast", window_frames=361, stitch="pixels"),
        "save": node("SaveVideo", video=["sr", 0], filename_prefix=prefix, format="mp4", **{"format.codec": "auto"}),
    }
