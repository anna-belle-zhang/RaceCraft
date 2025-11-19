#!/usr/bin/env python3
"""
Extract GPS coordinates from telemetry data for each track
to create real track maps for replay visualization.
"""

import pandas as pd
import json
from pathlib import Path
from collections import defaultdict

# Track mappings
TRACK_MAPPINGS = {
    'barber_r1': ('Barber Motorsports Park', 1),
    'barber_r2': ('Barber Motorsports Park', 2),
    'cota-r1': ('Circuit of the Americas', 1),
    'cota-r2': ('Circuit of the Americas', 2),
    'road-america-r1': ('Road America', 1),
    'road-america-r2': ('Road America', 2),
    'sebring-r1': ('Sebring International', 1),
    'sebring-r2': ('Sebring International', 2),
    'sonoma-r1': ('Sonoma Raceway', 1),
    'sonoma-r2': ('Sonoma Raceway', 2),
    'vir-r1': ('Virginia International Raceway', 1),
    'vir-r2': ('Virginia International Raceway', 2),
}

def extract_track_gps_data():
    """Extract GPS coordinates from telemetry for each track."""

    processed_dir = Path('/mnt/e/A/Carrace/processed')
    output_dir = Path('/mnt/e/A/Carrace/data/track_gps_maps')
    output_dir.mkdir(parents=True, exist_ok=True)

    track_data = defaultdict(lambda: {
        'corners': [],
        'gps_points': [],
        'drivers': defaultdict(list)
    })

    print("Extracting GPS data from telemetry files...")
    print("=" * 70)

    for folder in sorted(processed_dir.iterdir()):
        if not folder.is_dir():
            continue

        # Get track info
        folder_name = folder.name
        track_info = TRACK_MAPPINGS.get(folder_name)
        if not track_info:
            continue

        track_name, race_num = track_info

        # Load parquet file
        parquet_file = folder / 'telemetry_wide.parquet'
        if not parquet_file.exists():
            print(f"⚠️  No telemetry data: {folder_name}")
            continue

        try:
            df = pd.read_parquet(parquet_file)
            print(f"\n✅ {track_name} (R{race_num})")
            print(f"   Records: {len(df):,}")

            # Check for GPS data
            if 'latitude_deg' not in df.columns or 'longitude_deg' not in df.columns:
                print(f"   ⚠️  No GPS coordinates")
                continue

            # Get GPS points
            gps_df = df[['latitude_deg', 'longitude_deg', 'lap', 'time_rel_s', 'steering_angle']].dropna()
            print(f"   GPS Points: {len(gps_df):,}")

            # Sample points to create track map (every 10th point to reduce size)
            sampled = gps_df.iloc[::10].copy()
            gps_points = []
            for _, row in sampled.iterrows():
                gps_points.append({
                    'lat': float(row['latitude_deg']),
                    'lon': float(row['longitude_deg']),
                    'lap': int(row['lap']),
                    'time': float(row['time_rel_s'])
                })

            track_data[track_name]['gps_points'] = gps_points[:1000]  # Limit to 1000 points

            # Detect corners from steering angle
            high_steering = gps_df[gps_df['steering_angle'].abs() > 30]
            print(f"   Detected corners: {len(high_steering)}")

            # Get unique vehicles on this track
            vehicles = df['vehicle_id'].unique()
            track_data[track_name]['drivers'][track_name].extend(list(vehicles))

        except Exception as e:
            print(f"   ❌ Error: {e}")

    # Save track GPS data to JSON
    output_file = output_dir / 'track_gps_maps.json'

    track_output = {}
    for track_name, data in track_data.items():
        track_output[track_name] = {
            'gps_points': data['gps_points'],
            'corner_count': len(data['gps_points']) // 50,  # Estimate
            'driver_count': len(set(sum(data['drivers'].values(), [])))
        }

    with open(output_file, 'w') as f:
        json.dump(track_output, f, indent=2)

    print("\n" + "=" * 70)
    print(f"✅ GPS data saved to: {output_file}")
    print(f"Tracks mapped: {len(track_output)}")

    return track_output

def generate_track_map_javascript():
    """Generate JavaScript file with track GPS data."""

    track_data = extract_track_gps_data()

    # Create JavaScript constant
    js_content = f"""// Track GPS Maps Data
// Real GPS coordinates from telemetry for each track

const TRACK_GPS_MAPS = {json.dumps(track_data, indent=2)};

// Helper function to get track map by name
function getTrackGPS(trackName) {{
    return TRACK_GPS_MAPS[trackName] || null;
}}

// Helper function to normalize coordinates for visualization
function normalizeCoordinates(gpsPoints) {{
    if (!gpsPoints || gpsPoints.length === 0) return [];

    const lats = gpsPoints.map(p => p.lat);
    const lons = gpsPoints.map(p => p.lon);

    const minLat = Math.min(...lats);
    const maxLat = Math.max(...lats);
    const minLon = Math.min(...lons);
    const maxLon = Math.max(...lons);

    const scale = 1000; // Scale to reasonable size

    return gpsPoints.map(p => ({{
        x: ((p.lon - minLon) / (maxLon - minLon)) * scale,
        y: ((p.lat - minLat) / (maxLat - minLat)) * scale,
        lap: p.lap,
        time: p.time
    }}));
}}
"""

    output_file = Path('/mnt/e/A/Carrace/dashboard/track_gps_maps.js')
    with open(output_file, 'w') as f:
        f.write(js_content)

    print(f"✅ JavaScript file created: {output_file}")

if __name__ == '__main__':
    generate_track_map_javascript()
