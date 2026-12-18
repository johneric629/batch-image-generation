import tempfile
import unittest
from pathlib import Path

from app.reference_images import image_files_in_folder, load_images_from_folder, read_reference_images
from app.validate import RequestError


class ReferenceImageTests(unittest.TestCase):
    def test_folder_loads_supported_images_recursively_in_stable_order(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            nested = folder / "nested"
            nested.mkdir()
            (folder / "z.JPG").write_bytes(b"jpeg")
            (nested / "a.png").write_bytes(b"png")
            (nested / "ignore.gif").write_bytes(b"gif")

            self.assertEqual(
                [path.name for path in image_files_in_folder(folder)],
                ["a.png", "z.JPG"],
            )
            self.assertEqual(
                load_images_from_folder(folder),
                [
                    ("a.png", b"png", "image/png"),
                    ("z.JPG", b"jpeg", "image/jpeg"),
                ],
            )

    def test_folder_without_supported_images_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / "animation.gif").write_bytes(b"gif")
            with self.assertRaises(RequestError):
                load_images_from_folder(folder)

    def test_reference_count_and_file_type_are_checked(self):
        with self.assertRaises(RequestError):
            read_reference_images([Path(f"image-{index}.png") for index in range(17)])
        with self.assertRaises(RequestError):
            read_reference_images([Path("image.gif")])


if __name__ == "__main__":
    unittest.main()
