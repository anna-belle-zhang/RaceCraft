#!/usr/bin/env python3
"""
Generate track maps using:
1. REAL GPS coordinates for Barber Motorsports Park
2. Synthetic maps from telemetry for other tracks (steering angle + speed)
"""

import pandas as pd
import numpy as np
import json
from pathlib import Path
from collections import defaultdict

TRACK_MAPPINGS = {
    'barber_r1': ('Barber Motorsports Park', 1, True),   # Has GPS
    'barber_r2': ('Barber Motorsports Park', 2, True),
    'cota-r1': ('Circuit of the Americas', 1, False),    # No GPS
    'cota-r2': ('Circuit of the Americas', 2, False),
    'road-america-r1': ('Road America', 1, False),
    'road-america-r2': ('Road America', 2, False),
    'sebring-r1': ('Sebring International', 1, False),
    'sebring-r2': ('Sebring International', 2, False),
    'sonoma-r1': ('Sonoma Raceway', 1, False),
    'sonoma-r2': ('Sonoma Raceway', 2, False),
    'vir-r1': ('Virginia International Raceway', 1, False),
    'vir-r2': ('Virginia International Raceway', 2, False),
}

def extract_real_gps_track(parquet_file, track_name):
    """Extract real GPS coordinates for tracks that have them."""
    try:
        df = pd.read_parquet(parquet_file, columns=['latitude_deg', 'longitude_deg', 'speed', 'lap', 'time_rel_s'])

        # Get non-null GPS points
        gps_df = df.dropna(subset=['latitude_deg', 'longitude_deg'])

        if len(gps_df) == 0:
            return None

        # Sample every 50th point to reduce data (still ~20k points)
        sampled = gps_df.iloc[::50].copy()

        points = []
        for idx, row in sampled.iterrows():
            points.append({
                'lat': float(row['latitude_deg']),
                'lon': float(row['longitude_deg']),
                'speed': float(row['speed']),
                'lap': int(row['lap']),
                'time': float(row['time_rel_s'])
            })

        print(f"  ✅ Extracted {len(points)} real GPS points")
        return points

    except Exception as e:
        print(f"  ⚠️ Error extracting GPS: {e}")
        return None

def generate_synthetic_track(parquet_file, track_name):
    """Generate synthetic track map from steering angle and speed data."""
    try:
        df = pd.read_parquet(parquet_file, columns=['steering_angle', 'speed', 'lap', 'time_rel_s', 'throttle_pct', 'brake_pct'])

        # Use steering angle and speed to create synthetic track position
        # Get data for a single lap (representative)
        lap_data = df[df['lap'] == 1].copy() if 1 in df['lap'].values else df[df['lap'] == df['lap'].min()].copy()

        if len(lap_data) == 0:
            return None

        # Normalize steering angle to X position (-1 to 1 = left to right)
        steering = lap_data['steering_angle'].values
        speed = lap_data['speed'].values
        time_rel = lap_data['time_rel_s'].values

        # Create synthetic track coordinates based on steering
        # Y position increases with time (lap progression)
        x_pos = []
        y_pos = []

        cumulative_distance = 0
        prev_speed = 0

        for i, (steer, spd, t) in enumerate(zip(steering, speed, time_rel)):
            # X position: steering angle normalized (-100 to 100 → -1 to 1)
            x = (steer / 100.0) * 50  # Scale for visibility

            # Y position: lap time progression
            y = t

            x_pos.append(x)
            y_pos.append(y)

        # Create track points
        points = []
        sample_rate = max(1, len(x_pos) // 500)  # ~500 points

        for i in range(0, len(x_pos), sample_rate):
            points.append({
                'x': float(x_pos[i]),
                'y': float(y_pos[i]),
                'speed': float(speed[i]),
                'time': float(time_rel[i]),
                'steering': float(steering[i])
            })

        print(f"  ✅ Generated synthetic track with {len(points)} points")
        return points

    except Exception as e:
        print(f"  ⚠️ Error generating synthetic track: {e}")
        return None

def generate_all_track_maps():
    """Generate maps for all tracks."""
    processed_dir = Path('/mnt/e/A/Carrace/processed')
    output_dir = Path('/mnt/e/A/Carrace/data/track_maps')
    output_dir.mkdir(parents=True, exist_ok=True)

    all_tracks = {}

    print("Generating Track Maps")
    print("=" * 70)

    for folder_name, (track_name, race_num, has_gps) in TRACK_MAPPINGS.items():
        folder = processed_dir / folder_name

        if not folder.exists():
            print(f"\n⚠️ {track_name} (R{race_num}) - Folder not found")
            continue

        parquet_file = folder / 'telemetry_wide.parquet'
        if not parquet_file.exists():
            print(f"\n⚠️ {track_name} (R{race_num}) - No telemetry data")
            continue

        print(f"\n📍 {track_name} (R{race_num})")

        # Try to get real GPS or generate synthetic
        if has_gps:
            print("   Type: REAL GPS Data")
            track_points = extract_real_gps_track(parquet_file, track_name)
            map_type = 'real_gps'
        else:
            print("   Type: Synthetic (from telemetry)")
            track_points = generate_synthetic_track(parquet_file, track_name)
            map_type = 'synthetic'

        if track_points:
            all_tracks[track_name] = {
                'type': map_type,
                'race': race_num,
                'points': track_points,
                'point_count': len(track_points)
            }
        else:
            print(f"   ❌ Failed to generate map")

    # Save to JSON
    output_file = output_dir / 'all_track_maps.json'

    # Simplify for JSON (remove some details)
    simplified_tracks = {}
    for track_name, data in all_tracks.items():
        simplified_tracks[track_name] = {
            'type': data['type'],
            'race': data['race'],
            'point_count': data['point_count'],
            'points': data['points']
        }

    with open(output_file, 'w') as f:
        json.dump(simplified_tracks, f, indent=2)

    print("\n" + "=" * 70)
    print(f"✅ Track maps generated: {len(all_tracks)} tracks")
    print(f"💾 Saved to: {output_file}")

    # Print summary
    print("\nTrack Map Summary:")
    for track_name in sorted(all_tracks.keys()):
        data = all_tracks[track_name]
        print(f"  • {track_name}: {data['type'].upper()} ({data['point_count']} points)")

    return all_tracks

def generate_track_maps_javascript(all_tracks):
    """Generate JavaScript file with track maps and helper functions."""

    # Convert to JSON-serializable format
    tracks_data = {}
    for track_name, data in all_tracks.items():
        tracks_data[track_name] = {
            'type': data['type'],
            'race': data['race'],
            'points': data['points']
        }

    js_content = f"""// Track Maps Data
// Real GPS coordinates for Barber Motorsports Park
// Synthetic maps (from telemetry) for other tracks

const TRACK_MAPS = {json.dumps(tracks_data, indent=2)};

/**
 * Get track map for a specific track
 * @param {{string}} trackName - Track name
 * @returns {{object}} Track map data with type and points
 */
function getTrackMap(trackName) {{
    return TRACK_MAPS[trackName] || null;
}}

/**
 * Normalize GPS/synthetic coordinates for visualization
 * Converts lat/lon or x/y to normalized 0-100 scale
 * @param {{array}} points - Track points
 * @returns {{array}} Normalized points ready for plotting
 */
function normalizeTrackCoordinates(points) {{
    if (!points || points.length === 0) return [];

    let minX, maxX, minY, maxY;

    // Determine if using GPS (lat/lon) or synthetic (x/y)
    const hasGPS = points[0].lat !== undefined;

    if (hasGPS) {{
        // GPS coordinates
        const lats = points.map(p => p.lat);
        const lons = points.map(p => p.lon);
        minX = Math.min(...lons);
        maxX = Math.max(...lons);
        minY = Math.min(...lats);
        maxY = Math.max(...lats);

        return points.map((p, idx) => ({{
            x: ((p.lon - minX) / (maxX - minX)) * 100,
            y: ((p.lat - minY) / (maxY - minY)) * 100,
            speed: p.speed,
            lap: p.lap,
            time: p.time,
            order: idx
        }}));
    }} else {{
        // Synthetic coordinates
        const xs = points.map(p => p.x);
        const ys = points.map(p => p.y);
        minX = Math.min(...xs);
        maxX = Math.max(...xs);
        minY = Math.min(...ys);
        maxY = Math.max(...ys);

        return points.map((p, idx) => ({{
            x: ((p.x - minX) / (maxX - minX)) * 100,
            y: ((p.y - minY) / (maxY - minY)) * 100,
            speed: p.speed,
            time: p.time,
            steering: p.steering,
            order: idx
        }}));
    }}
}}

/**
 * Detect corners from track data (high steering angle or low speed)
 * @param {{array}} points - Track points
 * @returns {{array}} Corner locations
 */
function detectCorners(points) {{
    const corners = [];

    if (!points || points.length === 0) return corners;

    // Check if synthetic (has steering) or GPS (no steering)
    const hasSteering = points[0].steering !== undefined;

    if (hasSteering) {{
        // Detect from steering angle
        points.forEach((p, idx) => {{
            if (Math.abs(p.steering) > 20) {{  // High steering = corner
                corners.push({{
                    x: p.x,
                    y: p.y,
                    type: 'corner',
                    severity: Math.min(100, Math.abs(p.steering) / 50 * 100)
                }});
            }}
        }});
    }} else {{
        // Detect from speed drops (GPS data)
        for (let i = 1; i < points.length - 1; i++) {{
            const speed = points[i].speed;
            const prevSpeed = points[i-1].speed;
            const nextSpeed = points[i+1].speed;

            if (speed < prevSpeed && speed < nextSpeed) {{  // Speed valley = corner
                corners.push({{
                    x: points[i].x,
                    y: points[i].y,
                    type: 'corner',
                    severity: (1 - (speed / Math.max(prevSpeed, nextSpeed))) * 100
                }});
            }}
        }}
    }}

    // Deduplicate nearby corners
    const deduped = [];
    const minDistance = 5;  // Minimum distance between corners

    corners.forEach(corner => {{
        const isDuplicate = deduped.some(existing =>
            Math.hypot(corner.x - existing.x, corner.y - existing.y) < minDistance
        );
        if (!isDuplicate) deduped.push(corner);
    }});

    return deduped;
}}

/**
 * Find mistakes on track at specific location
 * @param {{number}} trackX - X coordinate (0-100)
 * @param {{number}} trackY - Y coordinate (0-100)
 * @param {{number}} tolerance - Distance tolerance (0-20)
 * @returns {{array}} Nearby track points
 */
function getTrackSectionByLocation(points, trackX, trackY, tolerance = 5) {{
    if (!points) return [];

    return points.filter(p => {{
        const distance = Math.hypot(p.x - trackX, p.y - trackY);
        return distance <= tolerance;
    }});
}}

console.log('Track maps loaded:', Object.keys(TRACK_MAPS).length, 'tracks');
"""

    output_file = Path('/mnt/e/A/Carrace/dashboard/track_maps.js')
    with open(output_file, 'w') as f:
        f.write(js_content)

    print(f"\n✅ JavaScript file created: {output_file}")
    return output_file

if __name__ == '__main__':
    all_tracks = generate_all_track_maps()
    generate_track_maps_javascript(all_tracks)
