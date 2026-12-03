#!/usr/bin/env bash
set -euo pipefail
cd /opt/magi2/ComfyUI
scratch="$(mktemp -d)"
mkdir "$scratch/models" "$scratch/user"
/opt/magi2/venv/bin/python - <<'PY'
import importlib
import sys
from types import ModuleType
import torch

node_file = "/opt/magi2/ComfyUI/custom_nodes/comfyui-magi2-native"
package = ModuleType("magi2_smoke")
package.__path__ = [node_file]
sys.modules[package.__name__] = package
deps = ModuleType("magi2_smoke.nodes_model")
sys.modules[deps.__name__] = deps

class Encoder:
    def encode(self, text):
        return torch.zeros(1, 5120)

    def get_special_token(self, text, tags, embedding):
        assert tags == [f"<Figure {n}>" for n in range(1, 11)]
        return torch.zeros(len(tags), 5120)

class Base:
    @staticmethod
    def _image_latent(frame, vae, width, height):
        assert (width, height) == (320, 320)
        assert frame.shape == (1, 320, 320, 3)
        return torch.zeros(1, 1, 48, 1, 20, 20), torch.tensor([[[20, 20]]])

deps.MAGI2TextEncode = Base
deps._ckpt_dir = lambda *_: ""
deps._text_encoder = lambda *_: Encoder()
module = importlib.import_module("magi2_smoke.kendo_magi2_reference_node")
images = {f"image_{n}": torch.zeros(1, 40, 80, 3) if n % 2 else torch.ones(1, 80, 40, 3) for n in range(1, 11)}
prompt = " ".join(f"<Figure {n}>" for n in range(1, 11))
conditioning, = module.KendoMAGI2ReferenceEncode().encode(prompt, "prompt", "", None, 896, 512, **images)
ref = conditioning[0][1]["magi2_ref_image"]
assert ref["feat"].shape == (1, 10, 48, 1, 20, 20)
assert ref["feat_len"].shape == (1, 10, 2)
assert ref["special"].shape == (1, 10, 5120)
PY
/opt/magi2/venv/bin/python main.py --cpu --disable-auto-launch --listen 127.0.0.1 --port 48188 \
  --models-directory "$scratch/models" --user-directory "$scratch/user" > "$scratch/comfy.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; rm -rf "$scratch"' EXIT
for ((attempt = 0; attempt < 50; attempt++)); do
  if curl --silent --fail --max-time 2 http://127.0.0.1:48188/object_info/KendoMAGI2ReferenceEncode > "$scratch/node.json" 2>/dev/null; then
    grep -q '"image_10"' "$scratch/node.json" || { cat "$scratch/comfy.log"; exit 1; }
    curl --silent --fail --max-time 5 http://127.0.0.1:48188/object_info/MAGI2RefinerLatent | grep '"MAGI2RefinerLatent"' > /dev/null
    exit 0
  fi
  kill -0 "$pid" 2>/dev/null || break
  sleep 1
done
cat "$scratch/comfy.log"
exit 1
