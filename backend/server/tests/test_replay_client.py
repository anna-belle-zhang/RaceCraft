"""
Unit Tests for Replay Client (TDD Approach)

Tests cover:
- Parquet file loading
- DataFrame grouping by vehicle
- Message serialization (telemetry format)
- Replay timing with speed factors
- WebSocket connection management
- Vehicle filtering
- Error handling & graceful disconnection
"""

import pytest
import json
import asyncio
import math
from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import Mock, AsyncMock, patch, MagicMock
import pandas as pd
import numpy as np
from typing import List, Dict, Any

# Assuming replay_client.py will be in backend/server/
# Import will work once the module is created
try:
    from backend.server.replay_client import ReplayClient
except ImportError:
    # Placeholder to avoid test collection errors during initial run
    ReplayClient = None


@pytest.fixture
def sample_telemetry_df():
    """Create sample telemetry DataFrame matching parquet structure."""
    base_time = datetime(2025, 11, 13, 12, 0, 0)

    data = {
        'vehicle_id': ['GR86-001-A'] * 10 + ['GR86-002-B'] * 10,
        'lap': [1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 1, 1, 1, 2, 2, 2, 3, 3, 3, 4],
        'speed': [50.0, 75.5, 95.3, 80.0, 90.0, 100.0, 85.0, 92.5, 98.0, 102.0,
                  48.0, 73.0, 94.0, 79.0, 89.0, 99.0, 84.0, 91.0, 97.0, 101.0],
        'throttle_pct': [25.0, 50.0, 75.0, 30.0, 60.0, 85.0, 40.0, 70.0, 90.0, 95.0,
                         24.0, 49.0, 74.0, 29.0, 59.0, 84.0, 39.0, 69.0, 89.0, 94.0],
        'brake_pct': [0.0, 10.0, 20.0, 15.0, 5.0, 0.0, 12.0, 8.0, 0.0, 0.0,
                      0.0, 11.0, 21.0, 16.0, 6.0, 0.0, 13.0, 9.0, 0.0, 0.0],
        'latitude_deg': [33.530 + i * 0.001 for i in range(20)],
        'longitude_deg': [-86.480 + i * 0.001 for i in range(20)],
        'timestamp': [base_time + timedelta(seconds=i) for i in range(20)]
    }

    return pd.DataFrame(data)


@pytest.fixture
def sample_parquet_file(tmp_path, sample_telemetry_df):
    """Create temporary parquet file for testing."""
    parquet_path = tmp_path / "test_telemetry.parquet"
    sample_telemetry_df.to_parquet(parquet_path, index=False)
    return str(parquet_path)


@pytest.fixture
async def mock_websocket():
    """Create mock WebSocket connection."""
    ws = AsyncMock()
    ws.send = AsyncMock()
    ws.close = AsyncMock()
    return ws


@pytest.mark.skipif(ReplayClient is None, reason="ReplayClient not yet implemented")
class TestReplayClientBasic:
    """Test basic file loading and data preparation."""

    def test_client_initialization(self):
        """Test client can be initialized with config."""
        client = ReplayClient(
            source="test.parquet",
            speed_factor=30,
            server_url="ws://localhost:8000/telemetry"
        )
        assert client.speed_factor == 30
        assert client.server_url == "ws://localhost:8000/telemetry"
        assert client.source == "test.parquet"

    def test_load_parquet_file(self, sample_parquet_file):
        """Test parquet file loading successfully."""
        client = ReplayClient(source=sample_parquet_file)
        df = client.load_parquet()

        assert isinstance(df, pd.DataFrame)
        assert len(df) == 20
        assert set(['vehicle_id', 'lap', 'speed', 'throttle_pct', 'brake_pct',
                   'latitude_deg', 'longitude_deg', 'timestamp']).issubset(df.columns)

    def test_load_parquet_file_not_found(self):
        """Test error handling for missing parquet file."""
        client = ReplayClient(source="/nonexistent/path/file.parquet")
        with pytest.raises((FileNotFoundError, Exception)):
            client.load_parquet()

    def test_group_by_vehicle(self, sample_parquet_file):
        """Test DataFrame grouping by vehicle_id."""
        client = ReplayClient(source=sample_parquet_file)
        df = client.load_parquet()
        vehicles = client.group_by_vehicle(df)

        assert isinstance(vehicles, dict)
        assert 'GR86-001-A' in vehicles
        assert 'GR86-002-B' in vehicles
        assert len(vehicles['GR86-001-A']) == 10
        assert len(vehicles['GR86-002-B']) == 10


@pytest.mark.skipif(ReplayClient is None, reason="ReplayClient not yet implemented")
class TestReplayClientMessageFormat:
    """Test telemetry message serialization."""

    def test_serialize_row_to_telemetry(self, sample_telemetry_df):
        """Test converting DataFrame row to telemetry JSON."""
        client = ReplayClient(source="test.parquet")
        row = sample_telemetry_df.iloc[0]

        message = client.serialize_to_telemetry_message(row)

        # Verify message structure
        assert isinstance(message, dict)
        assert 'timestamp' in message
        assert 'vehicle_id' in message
        assert 'lap' in message
        assert 'speed_kmh' in message
        assert 'throttle_pct' in message
        assert 'brake_pct' in message
        assert 'latitude_deg' in message
        assert 'longitude_deg' in message

    def test_serialize_row_contains_correct_values(self, sample_telemetry_df):
        """Test serialized message contains correct values."""
        client = ReplayClient(source="test.parquet")
        row = sample_telemetry_df.iloc[0]

        message = client.serialize_to_telemetry_message(row)

        assert message['vehicle_id'] == 'GR86-001-A'
        assert message['lap'] == 1
        assert message['speed_kmh'] == 50.0
        assert message['throttle_pct'] == 25.0
        assert message['brake_pct'] == 0.0
        assert message['latitude_deg'] == 33.53
        assert message['longitude_deg'] == -86.48

    def test_serialize_row_denormalizes_minute_coordinates(self, sample_telemetry_df):
        """Replay client should convert legacy minute-based coordinates."""
        client = ReplayClient(source="test.parquet")
        row = sample_telemetry_df.iloc[0].copy()
        row['latitude_deg'] = 0.5588
        row['longitude_deg'] = -1.4436

        message = client.serialize_to_telemetry_message(row)

        assert math.isclose(message['latitude_deg'], 0.5588 * 60, rel_tol=1e-9)
        assert math.isclose(message['longitude_deg'], -1.4436 * 60, rel_tol=1e-9)

    def test_message_is_json_serializable(self, sample_telemetry_df):
        """Test message can be JSON encoded."""
        client = ReplayClient(source="test.parquet")
        row = sample_telemetry_df.iloc[0]
        message = client.serialize_to_telemetry_message(row)

        # Should not raise
        json_str = json.dumps(message)
        assert isinstance(json_str, str)

        # Should deserialize correctly
        deserialized = json.loads(json_str)
        assert deserialized['vehicle_id'] == message['vehicle_id']


@pytest.mark.skipif(ReplayClient is None, reason="ReplayClient not yet implemented")
class TestReplayClientTiming:
    """Test replay timing calculations with speed factors."""

    def test_calculate_delay_1x_speed(self):
        """Test delay calculation at 1x speed."""
        client = ReplayClient(source="test.parquet", speed_factor=1)

        # 1 second apart at 1x speed = 1 second delay
        delta = timedelta(seconds=1)
        delay = client.calculate_delay(delta)

        assert abs(delay - 1.0) < 0.01  # Allow small floating point error

    def test_calculate_delay_30x_speed(self):
        """Test delay calculation at 30x speed."""
        client = ReplayClient(source="test.parquet", speed_factor=30)

        # 30 seconds apart at 30x speed = 1 second delay
        delta = timedelta(seconds=30)
        delay = client.calculate_delay(delta)

        assert abs(delay - 1.0) < 0.01

    def test_calculate_delay_100x_speed(self):
        """Test delay calculation at 100x speed."""
        client = ReplayClient(source="test.parquet", speed_factor=100)

        # 100 seconds apart at 100x speed = 1 second delay
        delta = timedelta(seconds=100)
        delay = client.calculate_delay(delta)

        assert abs(delay - 1.0) < 0.01

    def test_replay_timestamps_respect_original_timing(self, sample_telemetry_df):
        """Test that replay respects original time deltas between rows."""
        client = ReplayClient(source="test.parquet", speed_factor=30)

        # Sample has 1 second deltas between timestamps
        # At 30x speed, should become ~0.033 second deltas
        vehicle_data = sample_telemetry_df[sample_telemetry_df['vehicle_id'] == 'GR86-001-A'].copy()
        delays = client.calculate_replay_delays(vehicle_data)

        # Each row should have ~0.033 second delay (1 second / 30x)
        for delay in delays[1:]:  # Skip first (no delay)
            assert abs(delay - (1.0 / 30)) < 0.01


@pytest.mark.skipif(ReplayClient is None, reason="ReplayClient not yet implemented")
class TestReplayClientFiltering:
    """Test vehicle filtering and data selection."""

    def test_filter_single_vehicle(self, sample_parquet_file):
        """Test filtering to single vehicle."""
        client = ReplayClient(
            source=sample_parquet_file,
            vehicle_filter='GR86-001-A'
        )
        df = client.load_parquet()
        filtered = client.filter_vehicle(df)

        assert len(filtered) == 10
        assert all(filtered['vehicle_id'] == 'GR86-001-A')

    def test_no_filter_returns_all_vehicles(self, sample_parquet_file):
        """Test that no vehicle filter returns all vehicles."""
        client = ReplayClient(source=sample_parquet_file, vehicle_filter=None)
        df = client.load_parquet()
        filtered = client.filter_vehicle(df)

        assert len(filtered) == 20

    def test_filter_nonexistent_vehicle_raises_error(self, sample_parquet_file):
        """Test error when filtering for nonexistent vehicle."""
        client = ReplayClient(
            source=sample_parquet_file,
            vehicle_filter='NONEXISTENT'
        )
        df = client.load_parquet()

        with pytest.raises((ValueError, KeyError)):
            client.filter_vehicle(df)


@pytest.mark.skipif(ReplayClient is None, reason="ReplayClient not yet implemented")
class TestReplayClientWebSocket:
    """Test WebSocket connection and message sending."""

    @pytest.mark.asyncio
    async def test_connect_to_server(self):
        """Test WebSocket connection to server."""
        client = ReplayClient(
            source="test.parquet",
            server_url="ws://localhost:8000/telemetry"
        )

        with patch('websockets.connect', new_callable=AsyncMock) as mock_connect:
            mock_ws = AsyncMock()
            mock_connect.return_value = mock_ws

            ws = await client.connect()
            assert ws is not None
            mock_connect.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_telemetry_message(self, mock_websocket):
        """Test sending telemetry message via WebSocket."""
        client = ReplayClient(source="test.parquet")

        message = {
            'timestamp': '2025-11-13T12:00:05.123Z',
            'vehicle_id': 'GR86-001-A',
            'lap': 1,
            'speed_kmh': 95.3,
            'throttle_pct': 45.0,
            'brake_pct': 62.0,
            'latitude_deg': 33.3699,
            'longitude_deg': -86.4823
        }

        await client.send_message(mock_websocket, message)
        mock_websocket.send.assert_called_once()

        # Verify message was JSON encoded
        sent_data = mock_websocket.send.call_args[0][0]
        assert isinstance(sent_data, str)
        decoded = json.loads(sent_data)
        assert decoded['vehicle_id'] == 'GR86-001-A'

    @pytest.mark.asyncio
    async def test_disconnect_from_server(self, mock_websocket):
        """Test graceful disconnection from server."""
        client = ReplayClient(source="test.parquet")

        await client.disconnect(mock_websocket)
        mock_websocket.close.assert_called_once()


@pytest.mark.skipif(ReplayClient is None, reason="ReplayClient not yet implemented")
class TestReplayClientMainLoop:
    """Test main replay loop execution."""

    @pytest.mark.asyncio
    async def test_replay_single_vehicle(self, sample_parquet_file, mock_websocket):
        """Test replaying a single vehicle's telemetry."""
        client = ReplayClient(
            source=sample_parquet_file,
            speed_factor=1000,  # Very fast for testing
            vehicle_filter='GR86-001-A'
        )

        # Mock the connect method to avoid actual WebSocket
        with patch.object(client, 'connect', return_value=mock_websocket):
            with patch.object(client, 'disconnect', new_callable=AsyncMock):
                # Run replay with timeout
                try:
                    await asyncio.wait_for(
                        client.run_replay(),
                        timeout=5.0
                    )
                except asyncio.TimeoutError:
                    # Expected - replay runs until completion
                    pass

        # Verify messages were sent
        assert mock_websocket.send.call_count > 0

    @pytest.mark.asyncio
    async def test_replay_preserves_vehicle_grouping(self, sample_parquet_file, mock_websocket):
        """Test that replay maintains vehicle separation (doesn't mix vehicles)."""
        client = ReplayClient(
            source=sample_parquet_file,
            speed_factor=1000,
            vehicle_filter='GR86-001-A'
        )

        with patch.object(client, 'connect', return_value=mock_websocket):
            with patch.object(client, 'disconnect', new_callable=AsyncMock):
                try:
                    await asyncio.wait_for(
                        client.run_replay(),
                        timeout=5.0
                    )
                except asyncio.TimeoutError:
                    pass

        # Extract all sent messages
        sent_messages = []
        for call in mock_websocket.send.call_args_list:
            msg_str = call[0][0]
            sent_messages.append(json.loads(msg_str))

        # All should be from the filtered vehicle
        for msg in sent_messages:
            assert msg['vehicle_id'] == 'GR86-001-A'


@pytest.mark.skipif(ReplayClient is None, reason="ReplayClient not yet implemented")
class TestReplayClientErrorHandling:
    """Test error handling and edge cases."""

    def test_invalid_speed_factor_raises_error(self):
        """Test that invalid speed factor raises error."""
        with pytest.raises((ValueError, AssertionError)):
            ReplayClient(source="test.parquet", speed_factor=0)

    def test_invalid_speed_factor_negative_raises_error(self):
        """Test that negative speed factor raises error."""
        with pytest.raises((ValueError, AssertionError)):
            ReplayClient(source="test.parquet", speed_factor=-5)

    @pytest.mark.asyncio
    async def test_handle_websocket_connection_error(self):
        """Test handling of WebSocket connection errors."""
        client = ReplayClient(
            source="test.parquet",
            server_url="ws://invalid:9999/telemetry"
        )

        with patch('websockets.connect', side_effect=Exception("Connection failed")):
            with pytest.raises(Exception):
                await client.connect()

    def test_empty_dataframe_handling(self, tmp_path):
        """Test handling of empty parquet file."""
        # Create empty parquet
        empty_df = pd.DataFrame({
            'vehicle_id': [],
            'lap': [],
            'speed': [],
            'throttle_pct': [],
            'brake_pct': [],
            'latitude_deg': [],
            'longitude_deg': [],
            'timestamp': []
        })

        empty_file = tmp_path / "empty.parquet"
        empty_df.to_parquet(empty_file, index=False)

        client = ReplayClient(source=str(empty_file))
        df = client.load_parquet()

        assert len(df) == 0


@pytest.mark.skipif(ReplayClient is None, reason="ReplayClient not yet implemented")
class TestReplayClientConfigurable:
    """Test configurable parameters and CLI args."""

    def test_default_configuration(self):
        """Test default configuration values."""
        client = ReplayClient(source="test.parquet")

        # Verify reasonable defaults
        assert client.speed_factor >= 1
        assert 'localhost' in client.server_url or '127.0.0.1' in client.server_url

    def test_custom_server_url(self):
        """Test custom server URL configuration."""
        url = "ws://example.com:9000/telemetry"
        client = ReplayClient(source="test.parquet", server_url=url)

        assert client.server_url == url

    def test_all_speed_factors_accepted(self):
        """Test all standard speed factors are accepted."""
        for speed in [1, 10, 30, 100]:
            client = ReplayClient(source="test.parquet", speed_factor=speed)
            assert client.speed_factor == speed
