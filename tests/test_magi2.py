"""Regression checks for the RunPod page's binding to the publisher's graph."""

import importlib
import sys
from pathlib import Path
import unittest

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
        self.assertEqual((graph["6"]["inputs"]["steps"], graph["18"]["inputs"]["steps"]), (3, 5))
        self.assertEqual((graph["16"]["inputs"]["width"], graph["16"]["inputs"]["height"]), (1920, 1088))
        self.assertEqual(graph["12"]["inputs"]["samples"], ["9", 0])
        self.assertEqual(graph["11"]["inputs"]["samples"], ["20", 0])
        self.assertEqual(graph["16"]["inputs"]["seed"], 25)
        prefix = graph["14"]["inputs"]["filename_prefix"].split("/")[-1]
        self.assertTrue(page.FILE_NAME.fullmatch(prefix + "_00001_.mp4"))

    def test_invalid_settings_are_rejected_before_receiving_a_job_id(self):
        for override in ({"prompt": " "}, {"preview_steps": 0}, {"refiner_steps": 21},
                         {"seed": -1}, {"seed": True}, {"encoder": "other"},
                         {"duration_seconds": 5}, {"resolution": "720p"}):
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

    def test_manifest_has_one_preview_and_one_refiner(self):
        diffusion = [name for name, _, _ in assets.FILES if name.startswith("diffusion_models/")]
        self.assertEqual(diffusion, [f"diffusion_models/{assets.PREVIEW}", f"diffusion_models/{assets.REFINER}"])
        self.assertGreater(sum(size for _, _, size in assets.FILES), 140_000_000_000)


if __name__ == "__main__":
    unittest.main()
