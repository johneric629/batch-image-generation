import unittest

from app.validate import RequestError, chunks_for, parse_prompts, resolve_size, validate_job


class ValidateTests(unittest.TestCase):
    def test_chunks_split_at_ten(self):
        self.assertEqual(chunks_for(1), [1])
        self.assertEqual(chunks_for(10), [10])
        self.assertEqual(chunks_for(25), [10, 10, 5])

    def test_prompts(self):
        self.assertEqual(parse_prompts("  one prompt  ", False), ["one prompt"])
        self.assertEqual(parse_prompts("a\n\nb\n", True), ["a", "b"])
        with self.assertRaises(RequestError):
            parse_prompts("   ", False)

    def test_custom_size_rules(self):
        size, warning = resolve_size("gpt-image-2.5-flare", "custom", 1536, 864)
        self.assertEqual(size, "1536x864")
        self.assertIsNone(warning)
        with self.assertRaises(RequestError):
            resolve_size("gpt-image-2.5-flare", "custom", 1000, 800)
        with self.assertRaises(RequestError):
            resolve_size("gpt-image-1.5", "custom", 1536, 864)

    def test_quality_and_batch_cap(self):
        with self.assertRaises(RequestError):
            validate_job(
                model_id="gpt-image-1.5",
                quality="max",
                output_format="png",
                background="auto",
                output_compression=None,
                count=1,
                prompts=["cup"],
                reference_count=0,
                mode="generate",
            )
        with self.assertRaises(RequestError):
            validate_job(
                model_id="gpt-image-2.6-flare",
                quality="high",
                output_format="png",
                background="auto",
                output_compression=None,
                count=21,
                prompts=["a", "b"],
                reference_count=0,
                mode="generate",
            )

    def test_2_6_model_options_match_api_support(self):
        with self.assertRaises(RequestError):
            resolve_size("gpt-image-2.6-flare", "custom", 1536, 864)
        with self.assertRaises(RequestError):
            validate_job(
                model_id="gpt-image-2.6-sunburst",
                quality="xhigh",
                output_format="png",
                background="auto",
                output_compression=None,
                count=1,
                prompts=["an image"],
                reference_count=0,
                mode="generate",
            )

        self.assertEqual(
            resolve_size("gpt-image-2.5-flare", "custom", 1536, 864),
            ("1536x864", None),
        )
        validate_job(
            model_id="gpt-image-2.5-sunburst",
            quality="xhigh",
            output_format="png",
            background="auto",
            output_compression=None,
            count=1,
            prompts=["an image"],
            reference_count=0,
            mode="generate",
        )

    def test_edit_requires_image(self):
        with self.assertRaises(RequestError):
            validate_job(
                model_id="gpt-image-2.6-sunburst",
                quality="high",
                output_format="jpeg",
                background="transparent",
                output_compression=None,
                count=1,
                prompts=["make it watercolor"],
                reference_count=1,
                mode="edit",
            )


if __name__ == "__main__":
    unittest.main()
