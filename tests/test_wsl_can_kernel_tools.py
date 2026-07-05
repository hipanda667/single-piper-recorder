import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools" / "wsl-can-kernel"


class WslCanKernelToolsTests(unittest.TestCase):
    def test_wsl_can_kernel_tool_files_exist(self):
        expected = [
            "README.md",
            "build_wsl_can_kernel.sh",
            "build_wsl_can_kernel_async.sh",
            "self_check_wsl_can.sh",
            "config-can.fragment",
            "wslconfig.example",
            "attach_usb_can.example.ps1",
        ]

        for filename in expected:
            self.assertTrue((TOOLS / filename).exists(), filename)

    def test_wsl_can_kernel_config_fragment_enables_required_options(self):
        fragment = (TOOLS / "config-can.fragment").read_text(encoding="utf-8")

        for option in (
            "CONFIG_CAN=y",
            "CONFIG_CAN_RAW=y",
            "CONFIG_CAN_DEV=y",
            "CONFIG_CAN_GS_USB=y",
            "CONFIG_CAN_SLCAN=y",
            "CONFIG_USBIP_CORE=y",
            "CONFIG_USBIP_VHCI_HCD=y",
        ):
            self.assertIn(option, fragment)

    def test_wsl_can_kernel_readme_documents_success_checks(self):
        readme = (TOOLS / "README.md").read_text(encoding="utf-8")

        for text in (
            "wsl --shutdown",
            "kernel=",
            "usbipd",
            "self_check_wsl_can.sh",
            "CONFIG_CAN_RAW=y",
            "ip -details link show can0",
        ):
            self.assertIn(text, readme)

    def test_build_script_has_no_machine_specific_password_or_user(self):
        script = (TOOLS / "build_wsl_can_kernel.sh").read_text(encoding="utf-8")

        self.assertNotIn("echo 1 | sudo -S", script)
        self.assertNotIn("/home/33", script)
        self.assertNotIn("WINUSER=\"wfc\"", script)
        self.assertIn("OUT_DIR", script)


if __name__ == "__main__":
    unittest.main()

