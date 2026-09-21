#!/usr/bin/env python3
"""Tests for api package path guards and FastAPI endpoints."""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import api as svc  # noqa: E402
from api.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _make_config(root: Path, runner: Path, **overrides: object) -> Config:
    base = dict(
        ntfy_topic="test-topic",
        scan_path=root,
        scan_root=root,
        scan_interval=86400,
        scan_recursive=True,
        webhook_host="127.0.0.1",
        webhook_port=0,
        run_freshclam=False,
        runner_path=runner,
        alert_on_completion="0",
        alert_on_findings="1",
        ntfy_token="",
        ntfy_base_url="https://ntfy.sh",
        quarantine_path=None,
        cors_origins=["*"],
        job_history_size=50,
        web_dist=None,
    )
    base.update(overrides)
    return Config(**base)  # type: ignore[arg-type]


class TestResolveUnderRoot(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name).resolve()
        (self.root / "subdir").mkdir()
        (self.root / "subdir" / "file.txt").write_text("ok", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_accepts_path_under_root(self) -> None:
        resolved = svc.resolve_under_root(
            str(self.root / "subdir" / "file.txt"), self.root
        )
        self.assertEqual(resolved, self.root / "subdir" / "file.txt")

    def test_accepts_relative_path(self) -> None:
        resolved = svc.resolve_under_root("subdir/file.txt", self.root)
        self.assertEqual(resolved, self.root / "subdir" / "file.txt")

    def test_rejects_outside_root(self) -> None:
        outside = Path(self._tmpdir.name).parent.resolve()
        with self.assertRaises(ValueError) as ctx:
            svc.resolve_under_root(str(outside), self.root)
        self.assertIn("outside scan root", str(ctx.exception))

    def test_rejects_missing_path(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            svc.resolve_under_root(str(self.root / "missing"), self.root)
        self.assertIn("does not exist", str(ctx.exception))

    def test_rejects_empty_path(self) -> None:
        with self.assertRaises(ValueError):
            svc.resolve_under_root("", self.root)


class TestParseClamscanOutput(unittest.TestCase):
    def test_parses_clean_summary(self) -> None:
        text = "----------- SCAN SUMMARY -----------\nInfected files: 0\nScanned files: 12\n"
        parsed = svc.parse_clamscan_output(text, exit_code=0)
        self.assertEqual(parsed.scan_status, "ok")
        self.assertEqual(parsed.infected_count, 0)
        self.assertEqual(parsed.scanned_count, 12)

    def test_parses_infected_lines(self) -> None:
        text = (
            "/data/bad.bin: Eicar-Test-Signature FOUND\n"
            "Infected files: 1\n"
            "Scanned files: 3\n"
        )
        parsed = svc.parse_clamscan_output(text, exit_code=1)
        self.assertEqual(parsed.scan_status, "infected")
        self.assertEqual(parsed.infected_count, 1)
        self.assertEqual(len(parsed.infected_files), 1)
        self.assertEqual(parsed.infected_files[0].signature, "Eicar-Test-Signature")


class TestWebhookHTTP(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name).resolve()
        target = self.root / "target.txt"
        target.write_text("x", encoding="utf-8")
        self.target = target

        runner = self.root / "fake-runner.sh"
        runner.write_text(
            "#!/bin/sh\necho 'Infected files: 0'\necho 'Scanned files: 1'\nexit 0\n",
            encoding="utf-8",
        )
        runner.chmod(0o755)

        self.quarantine = self.root / "quarantine"
        self.quarantine.mkdir()
        self.config = _make_config(self.root, runner, quarantine_path=self.quarantine)
        self.service = svc.ScanService(self.config)
        self.service._worker.start()  # noqa: SLF001
        self.app = svc.create_app(self.service)
        self.client = TestClient(self.app, raise_server_exceptions=True)

    def tearDown(self) -> None:
        deadline = time.time() + 5
        while time.time() < deadline:
            status = self.service.status()
            if not status.scanning and status.queue_length == 0:
                break
            time.sleep(0.05)
        self.service.stop()
        self._tmpdir.cleanup()

    def test_health(self) -> None:
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok"})

    def test_health_under_api_prefix(self) -> None:
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok"})

    def test_status(self) -> None:
        resp = self.client.get("/status")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIn("scanning", body)
        self.assertEqual(body["scan_path"], str(self.root))
        self.assertTrue(body["quarantine_enabled"])

    def test_scan_queues_job(self) -> None:
        resp = self.client.post("/scan", json={"path": str(self.target)})
        self.assertEqual(resp.status_code, 202)
        body = resp.json()
        self.assertEqual(body["status"], "queued")
        self.assertEqual(body["path"], str(self.target))
        self.assertIn("id", body)

    def test_scan_rejects_outside_root(self) -> None:
        resp = self.client.post("/scan", json={"path": "/etc/passwd"})
        self.assertIn(resp.status_code, (403, 404))
        self.assertIn("error", resp.json())

    def test_scan_rejects_empty_body(self) -> None:
        resp = self.client.post("/scan", json={})
        self.assertEqual(resp.status_code, 422)

    def test_jobs_and_history(self) -> None:
        queued = self.client.post("/scan", json={"path": str(self.target)})
        job_id = queued.json()["id"]
        deadline = time.time() + 5
        while time.time() < deadline:
            detail = self.client.get(f"/jobs/{job_id}")
            if detail.status_code == 200 and detail.json().get("finished_at"):
                break
            time.sleep(0.05)
        jobs = self.client.get("/jobs")
        self.assertEqual(jobs.status_code, 200)
        self.assertGreaterEqual(len(jobs.json()["jobs"]), 1)

    def test_freshclam_queues(self) -> None:
        proc = mock.Mock()
        proc.stdout = iter(["updated\n"])
        proc.wait.return_value = 0
        with mock.patch("api.service.subprocess.Popen", return_value=proc) as popen:
            resp = self.client.post("/freshclam")
            self.assertEqual(resp.status_code, 202)
            job_id = resp.json()["id"]
            deadline = time.time() + 5
            while time.time() < deadline:
                detail = self.client.get(f"/jobs/{job_id}")
                if detail.status_code == 200 and detail.json().get("finished_at"):
                    break
                time.sleep(0.05)
            self.assertTrue(popen.called)

    def test_logs_tail(self) -> None:
        self.client.post("/scan", json={"path": str(self.target)})
        deadline = time.time() + 5
        while time.time() < deadline:
            if self.service.logs():
                break
            time.sleep(0.05)
        resp = self.client.get("/logs?limit=500")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["limit"], 500)
        self.assertGreaterEqual(len(body["entries"]), 1)
        self.assertTrue(any("scan start" in e["line"] for e in body["entries"]))

    def test_quarantine_list_delete_restore(self) -> None:
        qfile = self.quarantine / "eicar.com"
        qfile.write_text("X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR", encoding="utf-8")
        listed = self.client.get("/quarantine")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["files"]), 1)

        dest = self.root / "restored" / "eicar.com"
        dest.parent.mkdir()
        restored = self.client.post(
            "/quarantine/eicar.com/restore",
            json={"path": str(dest)},
        )
        self.assertEqual(restored.status_code, 200)
        self.assertTrue(dest.is_file())
        self.assertFalse(qfile.exists())

        qfile.write_text("again", encoding="utf-8")
        deleted = self.client.delete("/quarantine/eicar.com")
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(qfile.exists())

    def test_serves_web_ui(self) -> None:
        web = self.root / "webdist"
        web.mkdir()
        (web / "index.html").write_text("<html>ok</html>", encoding="utf-8")
        (web / "_nuxt").mkdir()
        (web / "_nuxt" / "app.js").write_text("console.log(1)", encoding="utf-8")
        cfg = _make_config(
            self.root,
            self.config.runner_path,
            quarantine_path=self.quarantine,
            web_dist=web,
        )
        service = svc.ScanService(cfg)
        app = svc.create_app(service)
        client = TestClient(app)
        home = client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("ok", home.text)
        asset = client.get("/_nuxt/app.js")
        self.assertEqual(asset.status_code, 200)
        api = client.get("/api/health")
        self.assertEqual(api.status_code, 200)


class TestLoadConfig(unittest.TestCase):
    def test_requires_topic(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(SystemExit):
                svc.load_config(["--scan-path", "/tmp"])

    def test_allows_zero_interval(self) -> None:
        runner = Path(__file__).resolve().parents[1] / "api" / "clamav-ntfy-runner.sh"
        with mock.patch.dict("os.environ", {"NTFY_TOPIC": "t"}, clear=False):
            cfg = svc.load_config(
                [
                    "--scan-interval",
                    "0",
                    "--scan-path",
                    "/tmp",
                    "--runner-path",
                    str(runner),
                ]
            )
        self.assertEqual(cfg.scan_interval, 0)

    def test_rejects_negative_interval(self) -> None:
        with mock.patch.dict("os.environ", {"NTFY_TOPIC": "t"}, clear=False):
            with self.assertRaises(SystemExit):
                svc.load_config(["--scan-interval", "-1", "--scan-path", "/tmp"])


class TestPeriodicDisabled(unittest.TestCase):
    def test_scheduler_skips_when_interval_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            runner = root / "fake-runner.sh"
            runner.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            runner.chmod(0o755)
            config = _make_config(root, runner, scan_interval=0)
            service = svc.ScanService(config)
            service._scheduler.start()  # noqa: SLF001
            time.sleep(0.2)
            self.assertIsNone(service.next_periodic_at)
            self.assertEqual(service.status().queue_length, 0)
            service.stop()
            service._scheduler.join(timeout=2)  # noqa: SLF001


if __name__ == "__main__":
    unittest.main()
