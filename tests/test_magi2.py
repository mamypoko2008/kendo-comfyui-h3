"""Regression checks for the RunPod page's binding to the publisher's graph."""

import importlib
from io import BytesIO
import json
import sys
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.modules["page_server_base"] = importlib.import_module("page_server")
import magi2_manifest as assets
import magi2_page as page


class MagiWorkflowTest(unittest.TestCase):
    @unittest.skipUnless(page.GRAPH.exists(), "set MAGI2_GRAPH to the pinned upstream API graph")
    def test_1080p_graph_uses_the_matched_vae_and_preserves_preview_audio(self):
        graph, seed = page.build_job({"prompt": "Ocean waves", "seed": 25, "encoder": "gpu (low RAM)"})
        self.assertEqual(seed, 25)
        self.assertEqual(graph["1"]["inputs"]["unet_name"], assets.PREVIEW)
        self.assertEqual(graph["15"]["inputs"]["unet_name"], assets.REFINER)
        self.assertEqual(graph["10"]["inputs"]["vae_name"], assets.VIDEO_VAE)
        self.assertEqual(graph["2"]["inputs"]["text"], "Ocean waves")
        self.assertEqual(graph["3"]["inputs"]["text_encoder_device"], "gpu (low RAM)")
        self.assertEqual((graph["6"]["inputs"]["steps"], graph["18"]["inputs"]["steps"]), (100, 5))
        self.assertEqual((graph["16"]["inputs"]["width"], graph["16"]["inputs"]["height"]), (1920, 1088))
        self.assertEqual(graph["12"]["inputs"]["samples"], ["9", 0])
        self.assertEqual(graph["11"]["inputs"]["samples"], ["20", 0])
        self.assertEqual(graph["16"]["inputs"]["seed"], 25)
        prefix = graph["14"]["inputs"]["filename_prefix"].split("/")[-1]
        self.assertTrue(page.FILE_NAME.fullmatch(prefix + "_00001_.mp4"))

    def test_invalid_settings_are_rejected_before_receiving_a_job_id(self):
        for override in ({"prompt": " "}, {"preview_steps": 0}, {"refiner_steps": 21},
                         {"seed": -1}, {"seed": True}, {"encoder": "other"},
                         {"duration_seconds": 5}, {"resolution": "720p"},
                         {"references": [{"image": "../a.png"}]}, {"references": [{}] * 11}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                page.build_job({"prompt": "Ocean waves", **override})

    @unittest.skipUnless(page.PREVIEW_GRAPH.exists(), "set MAGI2_PREVIEW_GRAPH to the publisher's API graph")
    def test_540p_uses_preview_video_and_audio_without_refiner(self):
        graph, seed = page.build_job({"prompt": "Rain", "seed": 4, "resolution": "540p", "preview_steps": 8})
        self.assertEqual(seed, 4)
        self.assertNotIn("15", graph)
        self.assertEqual((graph["4"]["inputs"]["width"], graph["4"]["inputs"]["height"]), (896, 512))
        self.assertEqual(graph["6"]["inputs"]["steps"], 8)
        self.assertEqual(graph["11"]["inputs"]["samples"], ["9", 0])
        self.assertEqual(graph["12"]["inputs"]["samples"], ["9", 0])
        default, _ = page.build_job({"prompt": "Rain", "resolution": "540p"})
        self.assertEqual(default["6"]["inputs"]["steps"], 100)

    @unittest.skipUnless(page.GRAPH.exists() and page.PREVIEW_GRAPH.exists(), "set both upstream graph paths")
    def test_references_feed_the_preview_in_order_and_refiner_uses_its_latent(self):
        with TemporaryDirectory() as directory, patch.object(page, "REFERENCES", Path(directory)):
            source = BytesIO()
            Image.new("RGB", (40, 80), (12, 44, 90)).save(source, "PNG")
            roles = ["subject", "location", "first_frame"] + ["general"] * 7
            references = [{"image": page.save_reference(source.getvalue()), "role": role} for role in roles]
            for resolution in ("540p", "1080p"):
                graph, _ = page.build_job({"prompt": '{"scene":"Rain","reference_layer":["Keep the lighting."]}', "references": references, "resolution": resolution})
                encoder = graph["2"]
                self.assertEqual(encoder["class_type"], "KendoMAGI2ReferenceEncode")
                instructions = json.loads(encoder["inputs"]["text"])["reference_layer"]
                self.assertEqual(instructions[0], "Keep the lighting.")
                self.assertIn("facial identity", instructions[1])
                self.assertIn("location", instructions[2])
                self.assertIn("first frame", instructions[3])
                for index, item in enumerate(references, 1):
                    node = encoder["inputs"][f"image_{index}"][0]
                    self.assertEqual(graph[node]["inputs"]["image"], item["image"])
                    self.assertIn(f"<Figure {index}>", instructions[index])
                self.assertEqual(graph["5"]["inputs"]["positive"], ["2", 0])
                if resolution == "1080p":
                    self.assertEqual(graph["16"]["inputs"]["samples"], ["9", 0])
                    self.assertEqual(graph["17"]["inputs"]["positive"], ["2", 0])
                else:
                    self.assertNotIn("16", graph)
            references[0]["role"] = "first_frame"
            with self.assertRaisesRegex(ValueError, "1 รูป"):
                page.build_job({"prompt": "Rain", "references": references})
            with self.assertRaisesRegex(ValueError, "PNG"):
                page.save_reference(b"not an image")

    def test_manifest_has_one_preview_and_one_refiner(self):
        diffusion = [name for name, _, _ in assets.FILES if name.startswith("diffusion_models/")]
        self.assertEqual(diffusion, [f"diffusion_models/{assets.PREVIEW}", f"diffusion_models/{assets.REFINER}"])
        self.assertGreater(sum(size for _, _, size in assets.FILES), 140_000_000_000)


if __name__ == "__main__":
    unittest.main()
