"""Offline regression tests. No provider calls; HTTP transport is mocked."""
import asyncio
import io
import unittest
from types import SimpleNamespace

import httpx
from PIL import Image
from app.perception.image_utils import validate_and_preprocess_image, ImageValidationError
from app.perception.sam3 import RoboflowSAM3Client, parse_sam3_response, SAM3InferenceError
from app.schemas.scene import BoundingBox


def image(width=800, height=600, orientation=None):
    stream = io.BytesIO()
    img = Image.new("RGB", (width, height), "white")
    exif = Image.Exif()
    if orientation:
        exif[274] = orientation
    img.save(stream, format="JPEG", exif=exif)
    return validate_and_preprocess_image(stream.getvalue())


RING_A = [[10, 10], [20, 10], [20, 20], [10, 20]]
RING_B = [[100, 200], [500, 200], [500, 450], [100, 450]]


def payload(concept="sofa", preds=None):
    return {"prompt_results": [{"echo": {"text": concept},
            "predictions": preds if preds is not None else [{"confidence": 0.93, "masks": [RING_A, RING_B]}]}]}


class CacheDouble:
    def __init__(self):
        self.data = {}
    def get(self, namespace, key):
        return self.data.get((namespace, key))
    def set(self, namespace, key, value):
        self.data[namespace, key] = value


class LedgerDouble:
    def __init__(self):
        self.requests = 0
        self.credits = 0.0
    def check_quota(self, *args, **kwargs):
        return SimpleNamespace(allowed=True, reason="")
    def record_usage(self, provider, requests, credits, cache_hit=False):
        if not cache_hit:
            self.requests += requests
            self.credits += credits


class Phase1CorrectedTests(unittest.TestCase):
    def test_multiple_components_one_instance(self):
        scene = parse_sam3_response(payload(), image(), ["sofa"])
        self.assertEqual(len(scene.objects), 1)
        obj = scene.objects[0]
        self.assertEqual(len(obj.polygons_px), 2)
        self.assertEqual(obj.bbox.x_min, 10)
        self.assertEqual(obj.bbox.x_max, 500)
        self.assertEqual(obj.bbox.y_max, 450)
        self.assertIsNone(obj.depth_relative)
        self.assertEqual(scene.unsegmented_policy, "unknown_not_empty")
        restored = type(scene).model_validate_json(scene.model_dump_json())
        self.assertEqual(len(restored.objects[0].polygons_norm), 2)

    def test_two_predictions_two_objects(self):
        scene = parse_sam3_response(payload(preds=[
            {"confidence": .9, "masks": [RING_A]},
            {"confidence": .8, "masks": [RING_B]}]), image(), ["sofa"])
        self.assertEqual(len(scene.objects), 2)
        self.assertNotEqual(scene.objects[0].id, scene.objects[1].id)

    def test_surface_components(self):
        scene = parse_sam3_response(payload("wall"), image(), ["wall"])
        self.assertEqual(len(scene.surfaces), 1)
        self.assertEqual(len(scene.surfaces[0].polygons_px), 2)
        self.assertIsNone(scene.surfaces[0].depth_relative)

    def test_decoration_is_occupied(self):
        obj = parse_sam3_response(payload("lamp"), image(), ["lamp"]).objects[0]
        self.assertTrue(obj.obstacle)
        self.assertTrue(obj.is_decoration)
        self.assertIsNone(obj.movable)

    def test_orientation_and_dimensions(self):
        img = image(2000, 1000, 6)
        self.assertEqual((img.raw_image_width, img.raw_image_height), (2000, 1000))
        self.assertEqual((img.original_width, img.original_height), (1000, 2000))
        self.assertEqual((img.width, img.height), (640, 1280))
        self.assertAlmostEqual(img.source_to_processed_scale_x, .64)
        with Image.open(io.BytesIO(img.jpeg_bytes)) as canonical:
            self.assertIsNone(canonical.getexif().get(274))

    def test_reject_invalid_image_and_bbox(self):
        with self.assertRaises(ImageValidationError):
            validate_and_preprocess_image(b"bad")
        with self.assertRaises(ValueError):
            BoundingBox(x_min=4, x_max=3, y_min=0, y_max=2)

    def test_bad_response_rejected(self):
        with self.assertRaises(SAM3InferenceError):
            parse_sam3_response({}, image(), ["sofa"])

    def test_cache_key_and_threshold(self):
        async def run():
            calls = []
            def handler(request):
                calls.append(request)
                return httpx.Response(200, json=payload())
            settings = SimpleNamespace(roboflow_api_key="test",
                roboflow_sam3_endpoint="https://mock.invalid/sam3/concept_segment")
            ledger = LedgerDouble()
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
                client = RoboflowSAM3Client(settings, CacheDouble(), ledger, http)
                img = image()
                a = await client.segment_image(img, ["sofa","wall","floor","door","lamp"])
                b = await client.segment_image(img, ["sofa","wall","floor","door","lamp"], .99)
                self.assertFalse(a.cache_hit)
                self.assertTrue(b.raw_cache_hit)
                self.assertEqual(len(b.scene.objects), 0)
                self.assertEqual(len(calls), 1)
                await client.segment_image(img, ["sofa","wall","floor","door","plant"])
                self.assertEqual(len(calls), 2)
                self.assertAlmostEqual(ledger.credits, .001)
        asyncio.run(run())

    def test_failure_attempt_counted(self):
        async def run():
            ledger = LedgerDouble()
            settings = SimpleNamespace(roboflow_api_key="test",
                roboflow_sam3_endpoint="https://mock.invalid/sam3/concept_segment")
            async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda req: httpx.Response(503, text="server error"))) as http:
                client = RoboflowSAM3Client(settings, CacheDouble(), ledger, http)
                with self.assertRaises(SAM3InferenceError):
                    await client.segment_image(image(), ["sofa"])
                self.assertEqual(ledger.requests, 1)
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
