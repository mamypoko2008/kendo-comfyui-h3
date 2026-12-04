"""Verify every API input against ComfyUI in the built container."""
import json
import time
from urllib.request import urlopen

import v5_workflows as workflows


def metadata():
    for _ in range(70):
        try:
            with urlopen("http://127.0.0.1:48188/object_info", timeout=5) as response:
                return json.load(response)
        except OSError:
            time.sleep(1)
    raise RuntimeError("ComfyUI CPU smoke test did not start")


nodes = metadata()
graphs = [
    workflows.generate("test", ["image.png"], 5, 768, 1376, 8, 42, "test"),
    workflows.upscale(dict(prompt="test", images=["image.png"], duration=5, width=768, height=1376),
                      "video.latent", "audio.latent", "test", 42),
]
for graph in graphs:
    for node in graph.values():
        kind, values = node["class_type"], node["inputs"]
        assert kind in nodes, f"Node not loaded: {kind}"
        schema = nodes[kind]["input"]
        names = {**schema.get("required", {}), **schema.get("optional", {})}
        for key, value in values.items():
            if "." in key:
                assert key.split(".", 1)[0] in names, (kind, key)
                continue
            assert key in names, (kind, key, list(names))
            spec = names[key]
            options = spec[0] if spec and isinstance(spec[0], list) else None
            if options and key in {"sampler_name", "scheduler", "scale", "type"}:
                assert value in options, (kind, key, value, options)
print("Verified V5 generation and upscale nodes and inputs")
