"""
Replay Client for Real-Time Telemetry Simulation

This module reads historical telemetry data from parquet files and streams it
over WebSocket to simulate real-time race data. Supports configurable playback
speeds and vehicle filtering.

Usage:
    client = ReplayClient(
        source="processed_data/barber-r1/telemetry_wide_sorted.parquet",
        speed_factor=30,
        server_url="ws://localhost:8000/telemetry",
        vehicle_filter="GR86-001-A"
    )
    await client.run_replay()
"""

import asyncio
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
import websockets

LOGGER = logging.getLogger("backend.server.replay_client")


class ReplayClient:
    """
    WebSocket client that replays historical telemetry data as live feed.

    Reads parquet files containing race telemetry and streams each row
    over WebSocket at configurable playback speeds while respecting
    original timing relationships between data points.
    """

    def __init__(
        self,
        source: str,
        speed_factor: int = 30,
        server_url: str = "ws://localhost:8000/telemetry",
        vehicle_filter: Optional[str] = None,
        start_lap: Optional[int] = None
    ):
        """
        Initialize replay client with configuration.

        Args:
            source: Path to parquet file containing telemetry data
            speed_factor: Playback speed multiplier (1=realtime, 30=30x faster)
            server_url: WebSocket server URL to connect to
            vehicle_filter: Optional vehicle_id to filter (None = all vehicles)
            start_lap: Optional lap number to start from (None = all laps)

        Raises:
            ValueError: If speed_factor <= 0
        """
        if speed_factor <= 0:
            raise ValueError("speed_factor must be greater than 0")

        self.source = source
        self.speed_factor = speed_factor
        self.server_url = server_url
        self.vehicle_filter = vehicle_filter
        self.start_lap = start_lap

    def load_parquet(self) -> pd.DataFrame:
        """
        Load telemetry data from parquet file.

        Returns:
            DataFrame with columns: vehicle_id, lap, speed, throttle_pct,
            brake_pct, latitude_deg, longitude_deg, timestamp

        Raises:
            FileNotFoundError: If parquet file doesn't exist
        """
        source_path = Path(self.source)
        if not source_path.exists():
            raise FileNotFoundError(f"Parquet file not found: {self.source}")

        df = pd.read_parquet(self.source)
        return df

    def group_by_vehicle(self, df: pd.DataFrame) -> Dict[str, pd.DataFrame]:
        """
        Group DataFrame by vehicle_id.

        Args:
            df: DataFrame containing telemetry data

        Returns:
            Dictionary mapping vehicle_id to DataFrame of that vehicle's data
        """
        vehicles = {}
        for vehicle_id in df['vehicle_id'].unique():
            vehicles[vehicle_id] = df[df['vehicle_id'] == vehicle_id].copy()
        return vehicles

    def filter_vehicle(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Filter DataFrame to single vehicle if vehicle_filter is set.

        Args:
            df: DataFrame containing telemetry data

        Returns:
            Filtered DataFrame (or original if no filter set)

        Raises:
            ValueError: If filtered vehicle not found in data
        """
        if self.vehicle_filter is None:
            return df

        filtered = df[df['vehicle_id'] == self.vehicle_filter].copy()

        if len(filtered) == 0:
            raise ValueError(
                f"Vehicle '{self.vehicle_filter}' not found in telemetry data"
            )

        return filtered

    def filter_lap(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Filter DataFrame to start from specified lap if start_lap is set.

        Args:
            df: DataFrame containing telemetry data

        Returns:
            Filtered DataFrame (or original if no start_lap specified)

        Raises:
            ValueError: If specified lap not found in data
        """
        if self.start_lap is None:
            return df

        filtered = df[df['lap'] >= self.start_lap].copy()

        if len(filtered) == 0:
            raise ValueError(
                f"Lap {self.start_lap} not found in telemetry data"
            )

        LOGGER.info(f"Starting from lap {self.start_lap} ({len(filtered)} rows)")
        return filtered

    def serialize_to_telemetry_message(self, row: pd.Series) -> dict:
        """
        Convert DataFrame row to telemetry JSON message.

        Args:
            row: Single row from telemetry DataFrame

        Returns:
            Dictionary with telemetry message format, including:
            - timestamp (ISO format string)
            - vehicle_id
            - lap
            - speed_kmh (renamed from 'speed')
            - throttle_pct
            - brake_pct
            - latitude_deg
            - longitude_deg
        """
        # Convert timestamp to ISO format string
        timestamp = row['timestamp']
        if isinstance(timestamp, pd.Timestamp):
            timestamp_str = timestamp.isoformat()
        elif isinstance(timestamp, datetime):
            timestamp_str = timestamp.isoformat()
        else:
            timestamp_str = str(timestamp)

        # Build message with renamed 'speed' -> 'speed_kmh'
        lat_value, lon_value = self._denormalize_coordinates(
            row.get("latitude_deg"),
            row.get("longitude_deg"),
        )

        message = {
            'timestamp': timestamp_str,
            'vehicle_id': str(row['vehicle_id']),
            'lap': int(row['lap']),
            'speed_kmh': float(row['speed']),  # Rename speed to speed_kmh
            'throttle_pct': float(row['throttle_pct']),
            'brake_pct': float(row['brake_pct']),
            'latitude_deg': float(lat_value if lat_value is not None else 0.0),
            'longitude_deg': float(lon_value if lon_value is not None else 0.0)
        }

        return message

    @staticmethod
    def _denormalize_coordinates(
        latitude: Optional[float],
        longitude: Optional[float],
    ) -> Tuple[Optional[float], Optional[float]]:
        """Fix legacy telemetry files that divided GPS coordinates by 60.

        Some processed parquet files accidentally converted decimal degrees into
        'minutes' by dividing by 60, which yields values near ±1.4/0.55 instead
        of the expected ±80/33 for US tracks. Detect that signature (both lat
        and lon within ±5°) and scale the values back up so downstream clients
        always see real-world coordinates.
        """

        def _to_float(value: Optional[float]) -> Optional[float]:
            if value is None:
                return None
            try:
                return float(value)
            except (TypeError, ValueError):
                return None

        lat_value = _to_float(latitude)
        lon_value = _to_float(longitude)
        if lat_value is None or lon_value is None:
            return lat_value, lon_value

        if abs(lat_value) < 5.0 and abs(lon_value) < 5.0:
            return lat_value * 60.0, lon_value * 60.0
        return lat_value, lon_value

    def calculate_delay(self, time_delta: timedelta) -> float:
        """
        Calculate delay in seconds based on time delta and speed factor.

        Args:
            time_delta: Time difference between consecutive rows

        Returns:
            Delay in seconds to apply between sending messages
            Formula: delay = time_delta.total_seconds() / speed_factor
        """
        return time_delta.total_seconds() / self.speed_factor

    def calculate_replay_delays(self, vehicle_df: pd.DataFrame) -> List[float]:
        """
        Calculate delays for each row based on timestamp differences.

        Args:
            vehicle_df: DataFrame for a single vehicle (sorted by timestamp)

        Returns:
            List of delays (in seconds) for each row. First row has 0 delay,
            subsequent rows have delay = (timestamp[i] - timestamp[i-1]) / speed_factor
        """
        delays = [0.0]  # First row has no delay

        for i in range(1, len(vehicle_df)):
            prev_timestamp = vehicle_df.iloc[i - 1]['timestamp']
            curr_timestamp = vehicle_df.iloc[i]['timestamp']

            # Calculate time delta
            time_delta = curr_timestamp - prev_timestamp

            # Convert to seconds and apply speed factor
            delay = self.calculate_delay(time_delta)
            delays.append(delay)

        return delays

    async def connect(self):
        """
        Connect to WebSocket server.

        Returns:
            WebSocket connection object

        Raises:
            Exception: If connection fails
        """
        ws = await websockets.connect(self.server_url)
        return ws

    async def send_message(self, ws, message: dict) -> None:
        """
        Send telemetry message via WebSocket.

        Args:
            ws: WebSocket connection
            message: Telemetry message dictionary

        Raises:
            Exception: If send fails
        """
        json_str = json.dumps(message)
        await ws.send(json_str)

    async def disconnect(self, ws) -> None:
        """
        Gracefully close WebSocket connection.

        Args:
            ws: WebSocket connection to close
        """
        await ws.close()

    async def run_replay(self) -> None:
        """
        Main replay loop - load data, connect, and stream telemetry.

        This is the primary method that orchestrates the entire replay process:
        1. Load parquet file
        2. Filter by vehicle (if specified)
        3. Group by vehicle
        4. Connect to WebSocket server
        5. For each vehicle:
           a. Calculate delays for each row
           b. For each row:
              - Wait for calculated delay
              - Serialize to telemetry message
              - Send via WebSocket
        6. Disconnect gracefully

        Raises:
            Various exceptions from underlying methods (file not found,
            connection errors, etc.)
        """
        # Step 1: Load parquet file
        LOGGER.info(f"Loading telemetry from {self.source}")
        df = self.load_parquet()

        # Step 2: Filter by vehicle (if specified)
        df = self.filter_vehicle(df)

        # Step 2b: Filter by lap (if specified)
        df = self.filter_lap(df)

        # Step 3: Group by vehicle
        vehicles = self.group_by_vehicle(df)
        LOGGER.info(f"Loaded {len(df)} rows for {len(vehicles)} vehicle(s)")

        # Step 4: Connect to WebSocket server
        LOGGER.info(f"Connecting to {self.server_url}")
        ws = await self.connect()
        LOGGER.info("Connected to WebSocket server")

        try:
            # Step 5: Replay each vehicle's telemetry
            for vehicle_id, vehicle_df in vehicles.items():
                LOGGER.info(
                    f"Replaying {len(vehicle_df)} rows for {vehicle_id} "
                    f"at {self.speed_factor}x speed"
                )

                # Calculate delays respecting original timing
                delays = self.calculate_replay_delays(vehicle_df)

                # Send each row with proper timing
                current_lap = 0
                rows_sent = 0
                for idx, (_, row) in enumerate(vehicle_df.iterrows()):
                    # Wait for calculated delay
                    if delays[idx] > 0:
                        await asyncio.sleep(delays[idx])

                    # Serialize and send
                    message = self.serialize_to_telemetry_message(row)
                    await self.send_message(ws, message)

                    # Log lap changes
                    lap = int(row['lap'])
                    if lap != current_lap:
                        current_lap = lap
                        LOGGER.info(f"[LAP {lap}] Sending data for {vehicle_id} | Speed: {row['speed']:.1f} km/h | Throttle: {row['throttle_pct']:.1f}%")

                    # Log every 50 rows for visibility
                    rows_sent += 1
                    if rows_sent % 50 == 0:
                        LOGGER.info(
                            f"[SENDING] Lap {lap} | Row {rows_sent}/{len(vehicle_df)} | "
                            f"Pos: ({message['latitude_deg']:.4f}, {message['longitude_deg']:.4f}) | "
                            f"Speed: {message['speed_kmh']:.1f} km/h"
                        )

                LOGGER.info(f"Finished replaying {vehicle_id}")

        finally:
            # Step 6: Disconnect gracefully
            LOGGER.info("Disconnecting from WebSocket server")
            await self.disconnect(ws)
            LOGGER.info("Replay completed")


def parse_args() -> "argparse.Namespace":
    """Parse command-line arguments."""
    import argparse

    parser = argparse.ArgumentParser(
        description="RaceCraft Telemetry Replay Client"
    )
    parser.add_argument(
        "--source",
        type=str,
        required=True,
        help=(
            "Path to parquet telemetry file "
            "(e.g., processed_data/barber-r1/telemetry_wide_sorted.parquet)"
        )
    )
    parser.add_argument(
        "--speed",
        type=str,
        default="30x",
        help="Replay speed factor: 1x, 10x, 30x, 100x (default: 30x)"
    )
    parser.add_argument(
        "--server-url",
        type=str,
        default="ws://localhost:8000/telemetry",
        help="WebSocket server URL (default: ws://localhost:8000/telemetry)"
    )
    parser.add_argument(
        "--vehicle",
        type=str,
        default=None,
        help="Optional: Filter to single vehicle (e.g., GR86-002-000)"
    )
    parser.add_argument(
        "--start-lap",
        type=int,
        default=None,
        help="Optional: Start replay from this lap number (e.g., 5)"
    )
    return parser.parse_args()


def parse_speed_factor(speed_str: str) -> float:
    """Parse speed string like '30x' to float 30.0."""
    normalized = speed_str.strip().lower()
    if normalized.endswith('x'):
        normalized = normalized[:-1]
    try:
        speed = float(normalized)
    except ValueError as exc:
        raise ValueError(
            f"Invalid speed: {speed_str}. Use format like '30x', '1x', '100x'"
        ) from exc

    if speed <= 0:
        raise ValueError("Speed must be greater than 0")

    return speed


async def main() -> None:
    """Main entry point."""
    args = parse_args()

    try:
        speed_factor = parse_speed_factor(args.speed)
    except ValueError as exc:
        print(f"Error: {exc}")
        return

    client = ReplayClient(
        source=args.source,
        speed_factor=speed_factor,
        server_url=args.server_url,
        vehicle_filter=args.vehicle,
        start_lap=args.start_lap
    )

    logger = logging.getLogger(__name__)
    logger.info("Starting replay client")
    logger.info(f"Source: {args.source}")
    logger.info(f"Speed: {speed_factor}x")
    logger.info(f"Server: {args.server_url}")
    if args.vehicle:
        logger.info(f"Vehicle filter: {args.vehicle}")
    if args.start_lap:
        logger.info(f"Start lap: {args.start_lap}")

    try:
        await client.run_replay()
    except FileNotFoundError as exc:
        logger.error(f"Telemetry file not found: {exc}", exc_info=True)
    except KeyboardInterrupt:
        logger.info("Replay stopped.")
    except Exception as exc:
        logger.error(f"Error during replay: {exc}", exc_info=True)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="[%(levelname)s] %(asctime)s | %(message)s"
    )

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nReplay client stopped.")
    except Exception as exc:
        print(f"Fatal error: {exc}")
