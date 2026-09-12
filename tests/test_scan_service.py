#!/usr/bin/env python3
"""Tests for clamav_ntfy_service path guards and FastAPI endpoints."""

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

import clamav_ntfy_service as svc  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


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


class TestWebhookHTTP(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name).resolve()
        target = self.root / "target.txt"
        target.write_text("x", encoding="utf-8")
        self.target = target

        runner = self.root / "fake-runner.sh"
        runner.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        runner.chmod(0o755)

        self.config = svc.Config(
            ntfy_topic="test-topic",
            scan_path=self.root,
            scan_root=self.root,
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
        )
        self.service = svc.ScanService(self.config)
        # Worker only; lifespan would also start the scheduler.
        self.service._worker.start()  # noqa: SLF001
        self.app = svc.create_app(self.service)
        # Bypass lifespan so scheduler does not start in unit tests.
        self.client = TestClient(self.app, raise_server_exceptions=True)

    def tearDown(self) -> None:
        # Wait for any queued/running webhook job before deleting the temp runner.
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

    def test_status(self) -> None:
        resp = self.client.get("/status")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIn("scanning", body)
        self.assertEqual(body["scan_path"], str(self.root))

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


class TestLoadConfig(unittest.TestCase):
    def test_requires_topic(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(SystemExit):
                svc.load_config(["--scan-path", "/tmp"])


if __name__ == "__main__":
    unittest.main()
