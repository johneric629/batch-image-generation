import base64
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app.batches as batch_module
from app.batches import build_input_jsonl, retrieve_image_batch, submit_image_batch
from app.validate import RequestError


class FakeFiles:
    def __init__(self):
        self.uploads = []
        self.deleted = []
        self.contents = {}

    def create(self, *, file, purpose, extra_body=None):
        if isinstance(file, tuple):
            filename, content, mime_type = file
            self.uploads.append((purpose, content, filename, mime_type, extra_body))
        else:
            file.seek(0)
            self.uploads.append((purpose, file.read(), file.name, None, extra_body))
        return SimpleNamespace(id=f"file_{purpose}_{len(self.uploads)}")

    def content(self, file_id):
        return SimpleNamespace(text=self.contents[file_id])

    def delete(self, file_id):
        self.deleted.append(file_id)


class FakeBatches:
    def __init__(self):
        self.batch = SimpleNamespace(
            id="batch_test123",
            status="validating",
            endpoint="/v1/images/generations",
            output_file_id=None,
            error_file_id=None,
            request_counts=SimpleNamespace(total=1, completed=0, failed=0),
        )
        self.created = None

    def create(self, **kwargs):
        self.created = kwargs
        return self.batch

    def retrieve(self, batch_id):
        self.retrieved = batch_id
        return self.batch


class BatchInputTests(unittest.TestCase):
    def build(self, **overrides):
        options = {
            "mode": "generate",
            "model": "gpt-image-2.5-flare",
            "prompts": ["first prompt"],
            "count": 1,
            "size": "1024x1024",
            "quality": "high",
            "output_format": "png",
            "background": "auto",
            "output_compression": None,
            "image_file_ids": [],
        }
        options.update(overrides)
        return build_input_jsonl(**options)

    def test_batch_jsonl_splits_output_count_into_api_requests(self):
        content, request_count = self.build(count=11)
        rows = [json.loads(line) for line in content.decode("utf-8").splitlines()]

        self.assertEqual(request_count, 2)
        self.assertEqual([row["body"]["n"] for row in rows], [10, 1])
        self.assertEqual(
            [row["url"] for row in rows],
            ["/v1/images/generations", "/v1/images/generations"],
        )
        self.assertEqual(len({row["custom_id"] for row in rows}), 2)

    def test_edit_requests_use_uploaded_image_file_ids(self):
        content, request_count = self.build(
            mode="edit",
            image_file_ids=["file_ref_1", "file_ref_2"],
        )
        row = json.loads(content.decode("utf-8").splitlines()[0])

        self.assertEqual(request_count, 1)
        self.assertEqual(row["url"], "/v1/images/edits")
        self.assertEqual(
            row["body"]["images"],
            [{"file_id": "file_ref_1"}, {"file_id": "file_ref_2"}],
        )

    def test_batch_rejects_models_without_documented_support(self):
        with self.assertRaises(RequestError):
            self.build(model="gpt-image-2.6-flare")

    def test_submit_uploads_jsonl_and_records_batch_id(self):
        with tempfile.TemporaryDirectory() as temporary:
            files = FakeFiles()
            batches = FakeBatches()
            client = SimpleNamespace(files=files, batches=batches)
            with patch.object(batch_module, "BATCH_JOB_DIR", Path(temporary) / "jobs"):
                result = submit_image_batch(
                    client,
                    mode="generate",
                    model="gpt-image-2.5-flare",
                    prompts=["one image"],
                    count=1,
                    size="1024x1024",
                    quality="high",
                    output_format="png",
                    background="auto",
                    output_compression=None,
                    images=[],
                )
                manifest = json.loads(
                    (Path(temporary) / "jobs" / "batch_test123.json").read_text(encoding="utf-8")
                )

        self.assertEqual(result["id"], "batch_test123")
        self.assertEqual(batches.created["endpoint"], "/v1/images/generations")
        self.assertEqual(files.uploads[0][0], "batch")
        self.assertEqual(json.loads(files.uploads[0][1].decode("utf-8"))["url"], "/v1/images/generations")
        self.assertEqual(manifest["request_count"], 1)

    def test_edit_submission_uploads_references_and_uses_their_file_ids(self):
        with tempfile.TemporaryDirectory() as temporary:
            files = FakeFiles()
            client = SimpleNamespace(files=files, batches=FakeBatches())
            with patch.object(batch_module, "BATCH_JOB_DIR", Path(temporary) / "jobs"):
                submit_image_batch(
                    client,
                    mode="edit",
                    model="gpt-image-2.5-sunburst",
                    prompts=["make this warmer"],
                    count=1,
                    size="1024x1024",
                    quality="high",
                    output_format="png",
                    background="auto",
                    output_compression=None,
                    images=[("source.png", b"source-bytes", "image/png")],
                )

        self.assertEqual(files.uploads[0][:4], ("vision", b"source-bytes", "source.png", "image/png"))
        row = json.loads(files.uploads[1][1].decode("utf-8"))
        self.assertEqual(row["url"], "/v1/images/edits")
        self.assertEqual(row["body"]["images"], [{"file_id": "file_vision_1"}])

    def test_polling_saves_completed_images_and_deletes_temporary_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            output_dir = Path(temporary) / "output"
            job_dir = Path(temporary) / "jobs"
            output_dir.mkdir()
            files = FakeFiles()
            batches = FakeBatches()
            client = SimpleNamespace(files=files, batches=batches)
            with patch.object(batch_module, "OUTPUT_DIR", output_dir), patch.object(
                batch_module, "BATCH_JOB_DIR", job_dir
            ):
                submitted = submit_image_batch(
                    client,
                    mode="generate",
                    model="gpt-image-2.5-flare",
                    prompts=["one image"],
                    count=1,
                    size="1024x1024",
                    quality="high",
                    output_format="png",
                    background="auto",
                    output_compression=None,
                    images=[],
                )
                encoded_image = base64.b64encode(b"generated-image").decode("ascii")
                files.contents["file_output"] = json.dumps(
                    {
                        "custom_id": "p001-c001",
                        "response": {
                            "status_code": 200,
                            "body": {
                                "model": "gpt-image-2.5-flare",
                                "size": "1024x1024",
                                "quality": "high",
                                "data": [{"b64_json": encoded_image}],
                            },
                        },
                        "error": None,
                    }
                )
                batches.batch.status = "completed"
                batches.batch.output_file_id = "file_output"
                batches.batch.request_counts = SimpleNamespace(total=1, completed=1, failed=0)

                result = retrieve_image_batch(client, submitted["id"])

            self.assertEqual(result["status"], "completed")
            self.assertEqual(len(result["images"]), 1)
            self.assertEqual(
                (output_dir / result["images"][0]["file"]).read_bytes(),
                b"generated-image",
            )
            self.assertIn("file_batch_1", files.deleted)
            self.assertIn("file_output", files.deleted)


if __name__ == "__main__":
    unittest.main()
