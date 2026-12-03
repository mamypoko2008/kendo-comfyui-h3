"""Encode independently tagged stills for the pinned MAGI-2 ComfyUI model."""

import numpy as np
from PIL import Image, ImageOps
import torch

from .nodes_model import MAGI2TextEncode, _ckpt_dir, _text_encoder

MAX_IMAGES = 10


class KendoMAGI2ReferenceEncode(MAGI2TextEncode):
    @classmethod
    def INPUT_TYPES(cls):
        inputs = super().INPUT_TYPES()
        inputs["required"]["kind"] = (["prompt"],)
        inputs["required"].update({key: inputs["optional"].pop(key) for key in ("vae", "width", "height")})
        inputs["optional"].pop("image")
        inputs["optional"].update({f"image_{index}": ("IMAGE",) for index in range(1, MAX_IMAGES + 1)})
        return inputs

    def encode(self, text, kind, ckpt_root, vae, width, height, text_encoder_device="cpu", **images):
        indices = [index for index in range(1, MAX_IMAGES + 1) if f"image_{index}" in images]
        if not indices or kind != "prompt":
            raise ValueError("Connect at least one still to the MAGI-2 reference prompt")
        figures = [f"<Figure {index}>" for index in indices]
        if any(figure not in text for figure in figures):
            raise ValueError("Address each connected image by its <Figure N> tag")

        device = "cpu" if text_encoder_device == "cpu" else "gpu"
        encoder = _text_encoder(_ckpt_dir(ckpt_root, "text_encoder"), device)
        embedding = encoder.encode(text)
        special = encoder.get_special_token(text, figures, embedding).float().cpu().unsqueeze(0)
        del encoder

        features, lengths = [], []
        side = 512 if len(indices) <= 4 else 320
        for index in indices:
            image = images[f"image_{index}"]
            if len(indices) == 1:
                feature, length = self._image_latent(image, vae, width, height)
            else:
                # The model packs a dense image axis. Letterbox every still to
                # the same canvas so landscape and portrait refs can coexist.
                pixels = image[0, ..., :3].detach().clamp(0, 1).mul(255).round().to(device="cpu", dtype=torch.uint8).numpy()
                canvas = ImageOps.pad(Image.fromarray(pixels), (side, side), Image.Resampling.LANCZOS)
                frame = torch.from_numpy(np.array(canvas, dtype=np.float32) / 255.0).unsqueeze(0)
                feature, length = self._image_latent(frame, vae, side, side)
            features.append(feature)
            lengths.append(length)
        ref = {"feat": torch.cat(features, dim=1), "feat_len": torch.cat(lengths, dim=1), "special": special}
        return ([[embedding.float().cpu(), {"magi2_ref_image": ref}]],)
