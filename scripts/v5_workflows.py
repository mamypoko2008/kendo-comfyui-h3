"""API graphs shared by V5 Page and MCP."""
import v5_models as models

UPSCALE_FACTOR = 1.5


def node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def conditioned_video(prompt, images, duration, width, height, seed, prefix):
    graph = {
        "model": node("UNETLoader", unet_name=models.EROS_MODEL, weight_dtype="default"),
        "clip": node("CLIPLoader", clip_name=models.CLIP_044, type="minimax", device="default"),
        "vae": node("VAELoader", vae_name=models.VAE_044),
        "audio": node("VAELoader", vae_name=models.AUDIO),
        "noise": node("RandomNoise", noise_seed=seed),
        "decode": node("VAEDecode", samples=["sample", 1], vae=["vae", 0]),
        "sound": node("VAEDecodeAudio", samples=["sample", 1], vae=["audio", 0]),
        "video": node("CreateVideo", images=["decode", 0], audio=["sound", 0], fps=24.0, bit_depth=8),
        "save": node("SaveVideo", filename_prefix=prefix, video=["video", 0], format="mp4", **{"format.codec": "auto"}),
    }
    for i, image in enumerate(images):
        graph[f"image{i}"] = node("LoadImage", image=image)
    frames = round(duration * 24)
    frames += (5 - frames) % 17
    ref = dict(prompt=prompt, clip=["clip", 0], vae=["vae", 0], audio_vae=["audio", 0], length=frames)
    ref.update({f"ref_images.ref_image_{i}": [f"image{i}", 0] for i in range(len(images))})
    graph["condition"] = node("MiniMaxH3ReferenceToVideo", **ref, width=width, height=height, ref_image_size="max")
    return graph


def generate(prompt, images, duration, width, height, steps, seed, prefix):
    graph = conditioned_video(prompt, images, duration, width, height, seed, prefix)
    graph["clock"] = node("MiniMaxH3DualClockSamplerT8", model=["model", 0], av_latent=["condition", 1],
                          steps=steps, shift_video=12.0, shift_audio=3.0, sampler_name="dual_clock_euler", scheduler="beta")
    graph["guider"] = node("BasicGuider", model=["clock", 0], conditioning=["condition", 0])
    graph["sample"] = node("SamplerCustomAdvanced", noise=["noise", 0], guider=["guider", 0], sampler=["clock", 1], sigmas=["clock", 2], latent_image=["condition", 1])
    graph["split"] = node("LTXVSeparateAVLatent", av_latent=["sample", 1])
    for stream, index, decoder in (("video", 0, "decode"), ("audio", 1, "sound")):
        key = stream + "_latent"
        graph[key] = node("SaveLatent", samples=["split", index], filename_prefix=f"{prefix}_{stream}")
        graph[decoder]["inputs"]["samples"] = [key, 0]
    return graph


def upscale(recipe, video_file, audio_file, prefix, seed):
    width = round(recipe["width"] * UPSCALE_FACTOR / 32) * 32
    height = round(recipe["height"] * UPSCALE_FACTOR / 32) * 32
    graph = conditioned_video(recipe["prompt"], recipe["images"], recipe["duration"],
                              width, height, seed, prefix)
    graph.update(
        video_latent=node("LoadLatent", latent=video_file),
        audio_latent=node("LoadLatent", latent=audio_file),
        sr=node("MinimaxH3LatentUpscaler3D", latent=["video_latent", 0],
                model_name=models.LATENT_UPSCALER, mode="target dimensions",
                **{"mode.width": width, "mode.height": height}, align=32,
                enable_temporal_chunking=True, force_unload=True, device="cuda", precision="bf16"),
        av=node("LTXVConcatAVLatent", video_latent=["sr", 0], audio_latent=["audio_latent", 0]),
        guider=node("BasicGuider", model=["model", 0], conditioning=["condition", 0]),
        schedule=node("BasicScheduler", model=["model", 0], scheduler="simple", steps=4, denoise=0.25),
        sampler=node("KSamplerSelect", sampler_name="euler"),
        sample=node("SamplerCustomAdvanced", noise=["noise", 0], guider=["guider", 0],
                    sampler=["sampler", 0], sigmas=["schedule", 0], latent_image=["av", 0]),
    )
    graph["sound"]["inputs"]["samples"] = ["audio_latent", 0]
    return graph
