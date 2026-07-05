import unittest
from pathlib import Path

from single_piper_recorder.self_check import run_self_check


ROOT = Path(__file__).resolve().parents[1]


class OpenSourceReadinessTests(unittest.TestCase):
    def test_required_distribution_files_exist(self):
        for filename in ("README.md", "LICENSE", "pyproject.toml", "requirements.txt"):
            self.assertTrue((ROOT / filename).exists(), filename)

    def test_readme_documents_reproducible_entrypoints(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")

        for text in (
            "python -m pip install -e .",
            "piper-self-check",
            "piper-drag-record",
            "piper-validate-dataset",
            "piper-visualize-episode",
        ):
            self.assertIn(text, readme)

    def test_pyproject_exposes_console_scripts(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

        for command in (
            "piper-drag-record",
            "piper-validate-dataset",
            "piper-visualize-episode",
            "piper-self-check",
        ):
            self.assertIn(command, pyproject)

    def test_self_check_runs_without_preview_requirement(self):
        errors, lines = run_self_check(can_name="definitely_missing_can0", require_preview=False)

        self.assertIsInstance(errors, int)
        self.assertTrue(any("Python:" in line for line in lines))
        self.assertTrue(any("python module cv2" in line for line in lines))


if __name__ == "__main__":
    unittest.main()

