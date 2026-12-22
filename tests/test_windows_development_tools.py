from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which("powershell.exe"), "Windows PowerShell required")
class WindowsDevelopmentToolsTests(unittest.TestCase):
    def run_scenario(self, name):
        helper = Path(__file__).with_name("windows_development_tools.ps1")
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "RemoteSigned",
                 "-File", str(helper), "-Scenario", name, "-Sandbox", directory],
                capture_output=True, text=True, timeout=60, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_configuration_reuse_and_dpapi_replacement(self):
        self.run_scenario("configuration")

    def test_git_preflight_and_fast_forward(self):
        self.run_scenario("git")

    def test_dependency_changes(self):
        self.run_scenario("dependencies")

    def test_database_update_success_and_failures(self):
        self.run_scenario("migration")

    def test_launcher_ownership_and_shutdown_signal(self):
        self.run_scenario("ownership")

    def test_postgresql_and_keycloak_readiness(self):
        self.run_scenario("services")

    def test_failed_migration_blocks_restart(self):
        self.run_scenario("restart-gate")

    def test_keycloak_theme_sync_repairs_stale_or_missing_assets_and_skips_identical_files(self):
        self.run_scenario("keycloak-theme")

    def test_updater_launcher_child_excludes_credentials(self):
        self.run_scenario("child-environment")
