"""Tests for service entry points (websocket_server.py and replay_client.py)."""

import pytest
import subprocess
import time
import socket
import sys
from pathlib import Path


class TestWebSocketServerEntryPoint:
    """Test that websocket_server.py can be run as a standalone script."""

    def test_websocket_server_starts_and_listens(self):
        """websocket_server.py should start and listen on port 8000."""
        # This test WILL FAIL because entry point doesn't exist yet

        # Start server as subprocess
        process = subprocess.Popen(
            [sys.executable, "backend/server/websocket_server.py", "--port", "8000"],
            cwd="/mnt/e/A/Carrace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )

        try:
            # Wait for server to start (max 5 seconds)
            for _ in range(50):
                # Check if port 8000 is listening
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                result = sock.connect_ex(('127.0.0.1', 8000))
                sock.close()

                if result == 0:
                    # Port is open, server is listening ✅
                    print("✅ Server listening on port 8000")
                    return

                time.sleep(0.1)

            # If we get here, port never opened
            pytest.fail("websocket_server.py did not start listening on port 8000")

        finally:
            # Clean up: terminate server
            process.terminate()
            process.wait(timeout=5)

    def test_websocket_server_shows_startup_message(self):
        """websocket_server.py should print startup messages."""
        # This test WILL FAIL because entry point doesn't exist yet

        process = subprocess.Popen(
            [sys.executable, "backend/server/websocket_server.py", "--port", "8001"],
            cwd="/mnt/e/A/Carrace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )

        try:
            time.sleep(2)  # Let server start

            # Check stdout for expected messages
            stdout, stderr = process.communicate(timeout=5)

            assert "listening" in stdout.lower() or "listening" in stderr.lower(), \
                f"Expected 'listening' message. Got stdout: {stdout}, stderr: {stderr}"

        finally:
            process.terminate()

    def test_websocket_server_accepts_cli_arguments(self):
        """websocket_server.py should accept --port and --host arguments."""
        # This test WILL FAIL because argument parsing doesn't exist yet

        result = subprocess.run(
            [sys.executable, "backend/server/websocket_server.py", "--help"],
            cwd="/mnt/e/A/Carrace",
            capture_output=True,
            text=True
        )

        assert result.returncode == 0, "Should have --help"
        assert "--port" in result.stdout, "Should document --port argument"
        assert "--host" in result.stdout, "Should document --host argument"


class TestReplayClientEntryPoint:
    """Test that replay_client.py can be run as a standalone script."""

    def test_replay_client_starts_with_source_argument(self):
        """replay_client.py should accept --source argument and start."""
        # This test WILL FAIL because entry point doesn't exist yet

        source = "processed_data/barber-r1/telemetry_wide_sorted.parquet"

        process = subprocess.Popen(
            [
                sys.executable,
                "backend/server/replay_client.py",
                "--source", source,
                "--speed", "30x",
                "--server-url", "ws://localhost:9999/telemetry"  # Use different port
            ],
            cwd="/mnt/e/A/Carrace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10
        )

        try:
            # Client should try to connect (may fail since server not running, but should try)
            time.sleep(1)

            # Check that process is still running (not exited silently)
            assert process.poll() is None, \
                "replay_client.py exited immediately (should stay running)"

        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()

    def test_replay_client_shows_connection_message(self):
        """replay_client.py should show connection attempt message."""
        # This test WILL FAIL because logging/output doesn't exist yet

        source = "processed_data/barber-r1/telemetry_wide_sorted.parquet"

        process = subprocess.Popen(
            [
                sys.executable,
                "backend/server/replay_client.py",
                "--source", source,
                "--speed", "30x",
                "--server-url", "ws://localhost:9999/telemetry"
            ],
            cwd="/mnt/e/A/Carrace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )

        try:
            time.sleep(2)

            # Kill and get output
            process.terminate()
            stdout, stderr = process.communicate(timeout=5)
            output = stdout + stderr

            assert "connect" in output.lower() or "replay" in output.lower() or "loading" in output.lower(), \
                f"Expected connection/replay message. Got: {output}"

        finally:
            try:
                process.kill()
            except:
                pass

    def test_replay_client_accepts_cli_arguments(self):
        """replay_client.py should accept --source, --speed, --server-url arguments."""
        # This test WILL FAIL because argument parsing doesn't exist yet

        result = subprocess.run(
            [sys.executable, "backend/server/replay_client.py", "--help"],
            cwd="/mnt/e/A/Carrace",
            capture_output=True,
            text=True
        )

        assert result.returncode == 0, "Should have --help"
        assert "--source" in result.stdout, "Should document --source argument"
        assert "--speed" in result.stdout, "Should document --speed argument"
        assert "--server-url" in result.stdout, "Should document --server-url argument"
