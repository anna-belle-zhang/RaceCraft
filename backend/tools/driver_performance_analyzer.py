#!/usr/bin/env python3
"""
Driver Performance Analysis Tool
Analyzes telemetry data to identify driver mistakes and excellent moments,
correlates with skill level, and generates improvement suggestions.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
from collections import defaultdict

# Track characteristics (from telemetry analysis)
TRACK_CHARACTERISTICS = {
    "Barber Motorsports Park": {
        "optimal_brake_pct": 1.14,
        "optimal_throttle_pct": 67.1,
        "optimal_lateral_g": 0.67,
        "avg_lap_time": 98.93,
    },
    "Circuit of the Americas": {
        "optimal_brake_pct": 0.98,
        "optimal_throttle_pct": 51.1,
        "optimal_lateral_g": 0.48,
        "avg_lap_time": 97.5,
    },
    "Road America": {
        "optimal_brake_pct": 0.38,
        "optimal_throttle_pct": 40.3,
        "optimal_lateral_g": 0.25,
        "avg_lap_time": 95.0,
    },
    "Sebring International": {
        "optimal_brake_pct": 1.35,
        "optimal_throttle_pct": 60.0,
        "optimal_lateral_g": 0.65,
        "avg_lap_time": 98.0,
    },
    "Sonoma Raceway": {
        "optimal_brake_pct": 0.67,
        "optimal_throttle_pct": 34.0,
        "optimal_lateral_g": 0.37,
        "avg_lap_time": 92.0,
    },
    "Virginia International Raceway": {
        "optimal_brake_pct": 1.16,
        "optimal_throttle_pct": 59.0,
        "optimal_lateral_g": 0.46,
        "avg_lap_time": 95.5,
    },
}


def categorize_moment(lap_data, track_name):
    """
    Categorize a lap moment as excellent, good, average, mistake, or critical error.
    Based on deviation from optimal track characteristics.
    """
    if track_name not in TRACK_CHARACTERISTICS:
        return "unknown", 50, None

    track = TRACK_CHARACTERISTICS[track_name]
    score = 50  # Start with base 50 points

    moment_type = None

    # Check for critical issues first (heavy penalties)
    if lap_data.get("brake_fade_flag", False):
        score -= 30
        moment_type = "brake_fade"
    if lap_data.get("rpm_drop_flag", False):
        score -= 20
        moment_type = "rpm_drop"
    if lap_data.get("throttle_spike_flag", False):
        score -= 15
        moment_type = "throttle_spike"

    # Analyze throttle control (+/- 15 points)
    throttle_mean = lap_data.get("throttle_pct_mean", 0)
    if throttle_mean > 0:
        throttle_diff_pct = abs(throttle_mean - track["optimal_throttle_pct"]) / track["optimal_throttle_pct"]
        throttle_penalty = min(15, throttle_diff_pct * 30)
        score += 15 - throttle_penalty

    # Analyze braking (+/- 15 points)
    brake_pct = lap_data.get("brake_pct_max", 0)
    if brake_pct > 0:
        brake_diff_pct = abs(brake_pct - track["optimal_brake_pct"]) / track["optimal_brake_pct"]
        brake_penalty = min(15, brake_diff_pct * 30)
        score += 15 - brake_penalty

    # Analyze lateral G (+/- 10 points)
    lateral_g = abs(lap_data.get("accy_can_mean", 0))
    if lateral_g > 0 and track["optimal_lateral_g"] > 0:
        lateral_diff_pct = abs(lateral_g - track["optimal_lateral_g"]) / track["optimal_lateral_g"]
        lateral_penalty = min(10, lateral_diff_pct * 20)
        score += 10 - lateral_penalty

    # Analyze lap time efficiency (+/- 10 points)
    lap_time = lap_data.get("lap_duration_s", 0)
    if lap_time > 0 and track["avg_lap_time"] > 0:
        # If lap is near or better than average, give points
        if lap_time <= track["avg_lap_time"]:
            score += min(10, (1 - (lap_time / track["avg_lap_time"])) * 20)
        else:
            # Penalty for slower laps
            penalty = min(10, ((lap_time / track["avg_lap_time"]) - 1) * 20)
            score -= penalty

    # Analyze speed stability (+/- 5 points)
    speed_max = lap_data.get("speed_max", 0)
    speed_mean = lap_data.get("speed_mean", 0)
    if speed_max > 0 and speed_mean > 0:
        speed_efficiency = speed_mean / speed_max
        if speed_efficiency > 0.9:
            score += 5
        elif speed_efficiency > 0.8:
            score += 2
        else:
            score -= (0.8 - speed_efficiency) * 10

    # Clamp score to 0-100
    score = min(100, max(0, score))

    # Categorize based on score
    if score >= 85:
        category = "excellent"
    elif score >= 70:
        category = "good"
    elif score >= 55:
        category = "average"
    elif score >= 35:
        category = "mistake"
    else:
        category = "critical_error"

    return category, score, moment_type


def analyze_driver_performance(driver_id, track_label, race_num, driver_level):
    """
    Analyze a driver's performance across all laps in a specific race.
    Identify mistakes, good moments, and improvement areas.
    """
    # Load lap summary data
    processed_dir = Path("/mnt/e/A/Carrace/processed")

    # Construct directory name from track label
    track_dir_map = {
        "Barber Motorsports Park": "barber",
        "Circuit of the Americas": "cota",
        "Road America": "road-america",
        "Sebring International": "sebring",
        "Sonoma Raceway": "sonoma",
        "Virginia International Raceway": "vir",
    }

    track_key = track_dir_map.get(track_label, "")
    if not track_key:
        return None

    csv_path = processed_dir / f"{track_key}-r{race_num}" / "lap_summary.csv"

    if not csv_path.exists():
        return None

    df = pd.read_csv(csv_path)
    driver_laps = df[df["vehicle_id"].str.contains(driver_id, na=False, regex=False)]

    if driver_laps.empty:
        return None

    # Analyze each lap
    moments = []
    lap_quality = []

    for idx, lap in driver_laps.iterrows():
        category, score, moment_type = categorize_moment(lap.to_dict(), track_label)

        moment = {
            "lap_number": int(lap["lap"]),
            "category": category,
            "score": float(score),
            "moment_type": moment_type,
            "lap_duration": float(lap["lap_duration_s"]),
            "best_lap": float(lap["lap_duration_s"]),
            "throttle_mean": float(lap.get("throttle_pct_mean", 0)),
            "brake_max": float(lap.get("brake_pct_max", 0)),
            "speed_max": float(lap.get("speed_max", 0)),
            "lateral_g": float(abs(lap.get("accy_can_mean", 0))),
            "brake_fade": bool(lap.get("brake_fade_flag", False)),
            "rpm_drop": bool(lap.get("rpm_drop_flag", False)),
            "throttle_spike": bool(lap.get("throttle_spike_flag", False)),
        }
        moments.append(moment)
        lap_quality.append(score)

    # Generate analysis
    analysis = {
        "driver_id": driver_id,
        "driver_level": driver_level,
        "track": track_label,
        "race": race_num,
        "total_laps": len(moments),
        "avg_quality_score": float(np.mean(lap_quality)),
        "best_quality_score": float(np.max(lap_quality)),
        "worst_quality_score": float(np.min(lap_quality)),
        "moments": moments,
        "statistics": {
            "excellent_laps": len([m for m in moments if m["category"] == "excellent"]),
            "good_laps": len([m for m in moments if m["category"] == "good"]),
            "average_laps": len([m for m in moments if m["category"] == "average"]),
            "mistake_laps": len([m for m in moments if m["category"] == "mistake"]),
            "critical_errors": len([m for m in moments if m["category"] == "critical_error"]),
            "brake_fade_count": len([m for m in moments if m.get("brake_fade")]),
            "rpm_drops": len([m for m in moments if m.get("rpm_drop")]),
            "throttle_spikes": len([m for m in moments if m.get("throttle_spike")]),
        },
    }

    return analysis


def generate_improvement_suggestions(analysis):
    """
    Generate specific improvement suggestions based on analysis.
    """
    if not analysis or "statistics" not in analysis:
        return []

    driver_level = analysis["driver_level"]
    stats = analysis["statistics"]
    moments = analysis["moments"]
    total_laps = stats.get("excellent_laps", 0) + stats.get("good_laps", 0) + stats.get("average_laps", 0) + stats.get("mistake_laps", 0) + stats.get("critical_errors", 0)

    suggestions = []

    # Analyze mistakes by type
    if stats.get("brake_fade_count", 0) > 0:
        suggestions.append({
            "type": "brake_management",
            "severity": "high" if total_laps > 0 and stats["brake_fade_count"] > total_laps * 0.1 else "medium",
            "issue": f"Brake fade detected in {stats['brake_fade_count']} laps",
            "suggestion": "Reduce brake pressure and allow cooling. Manage brake temperature throughout the lap.",
            "priority": 1,
        })

    if stats.get("throttle_spikes", 0) > 0:
        suggestions.append({
            "type": "throttle_control",
            "severity": "high" if total_laps > 0 and stats["throttle_spikes"] > total_laps * 0.15 else "medium",
            "issue": f"Throttle spikes in {stats['throttle_spikes']} laps",
            "suggestion": "Smoother throttle application. Avoid abrupt pedal inputs, especially in turns.",
            "priority": 2,
        })

    if stats.get("rpm_drops", 0) > 0:
        suggestions.append({
            "type": "gear_management",
            "severity": "medium",
            "issue": f"RPM drops detected in {stats['rpm_drops']} laps",
            "suggestion": "Check downshift timing. Ensure smooth gear transitions.",
            "priority": 3,
        })

    # Analyze consistency
    quality_scores = [m["score"] for m in moments]
    consistency = 100 - (np.std(quality_scores) / np.mean(quality_scores) * 100) if np.mean(quality_scores) > 0 else 0

    if consistency < 70:
        suggestions.append({
            "type": "consistency",
            "severity": "high",
            "issue": f"Low lap-to-lap consistency ({consistency:.1f}%)",
            "suggestion": "Focus on repeating the same lines and inputs. Build muscle memory through consistent practice.",
            "priority": 1,
        })

    # Skill-level specific suggestions
    if driver_level == "Rookie":
        suggestions.append({
            "type": "fundamentals",
            "severity": "high",
            "issue": "Early career stage",
            "suggestion": "Focus on smooth inputs and line consistency. Speed will come with practice.",
            "priority": 1,
        })

    elif driver_level == "Amateur":
        suggestions.append({
            "type": "progression",
            "severity": "medium",
            "issue": "Intermediate skill level",
            "suggestion": "Work on edge cases and extreme conditions. Push limits gradually.",
            "priority": 2,
        })

    elif driver_level == "Professional":
        suggestions.append({
            "type": "optimization",
            "severity": "low",
            "issue": "Professional level",
            "suggestion": "Fine-tune setup and technique. Look for marginal gains.",
            "priority": 3,
        })

    return sorted(suggestions, key=lambda x: x["priority"])


def create_replay_data(analysis):
    """
    Create structured data for replay visualization.
    Shows moments where driver can improve.
    """
    if not analysis:
        return None

    moments = analysis["moments"]

    # Identify key moments for replay
    replay_moments = {
        "excellent": [m for m in moments if m["category"] == "excellent"],
        "mistakes": [m for m in moments if m["category"] in ["mistake", "critical_error"]],
        "near_optimal": [m for m in moments if m["category"] == "good"],
    }

    # Create comparison data
    best_moment = max(moments, key=lambda x: x["score"])
    worst_moment = min(moments, key=lambda x: x["score"])

    comparison = {
        "best_lap": {
            "lap_number": best_moment["lap_number"],
            "score": best_moment["score"],
            "details": {
                "throttle": best_moment["throttle_mean"],
                "brake": best_moment["brake_max"],
                "speed": best_moment["speed_max"],
                "lateral_g": best_moment["lateral_g"],
            },
        },
        "worst_lap": {
            "lap_number": worst_moment["lap_number"],
            "score": worst_moment["score"],
            "details": {
                "throttle": worst_moment["throttle_mean"],
                "brake": worst_moment["brake_max"],
                "speed": worst_moment["speed_max"],
                "lateral_g": worst_moment["lateral_g"],
            },
        },
        "improvement_potential": abs(best_moment["score"] - worst_moment["score"]),
    }

    return {
        "analysis": analysis,
        "replay_moments": replay_moments,
        "comparison": comparison,
        "suggestions": generate_improvement_suggestions(analysis),
    }


def load_vehicle_roster():
    """Load vehicle roster to get all driver IDs and levels."""
    roster_path = Path("/mnt/e/A/Carrace/data/vehicle_roster_data.json")
    if roster_path.exists():
        with open(roster_path, "r") as f:
            return json.load(f)
    return []


def main():
    print("=" * 70)
    print("🏁 COMPREHENSIVE DRIVER PERFORMANCE ANALYSIS TOOL")
    print("=" * 70)
    print()

    # Load all drivers from vehicle roster
    drivers = load_vehicle_roster()

    # Track list and their display names
    tracks_to_analyze = [
        ("Barber Motorsports Park", "barber"),
        ("Circuit of the Americas", "cota"),
        ("Road America", "road-america"),
        ("Sebring International", "sebring"),
        ("Sonoma Raceway", "sonoma"),
        ("Virginia International Raceway", "vir"),
    ]

    races = [1, 2]  # Two races per track

    all_analyses = []
    total_analyses = 0
    successful_analyses = 0
    skipped_analyses = 0

    print(f"📊 Processing {len(drivers)} drivers across {len(tracks_to_analyze)} tracks, {len(races)} races each...")
    print()

    for driver in drivers:
        driver_id = driver["vehicle_id"]
        driver_level = driver["driver_level"]

        for track_name, track_dir in tracks_to_analyze:
            for race in races:
                total_analyses += 1

                analysis = analyze_driver_performance(driver_id, track_name, race, driver_level)

                if analysis:
                    successful_analyses += 1
                    all_analyses.append(analysis)

                    # Print progress every 10 analyses
                    if successful_analyses % 10 == 0:
                        print(f"   ✓ {successful_analyses} analyses completed...")
                else:
                    skipped_analyses += 1

    print()
    print("=" * 70)
    print(f"📊 ANALYSIS SUMMARY")
    print("=" * 70)
    print(f"Total driver-track combinations: {total_analyses}")
    print(f"Successful analyses: {successful_analyses}")
    print(f"Skipped (no data): {skipped_analyses}")
    print()

    # Generate improvement suggestions for all analyses
    analyses_with_suggestions = []
    for analysis in all_analyses:
        replay_data = create_replay_data(analysis)
        if replay_data:
            analysis["suggestions"] = replay_data["suggestions"]
            analysis["replay_moments"] = replay_data["replay_moments"]
            analysis["comparison"] = replay_data["comparison"]
        analyses_with_suggestions.append(analysis)

    # Save analysis data
    output_path = Path("/mnt/e/A/Carrace/data/driver_performance_analysis.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w") as f:
        json.dump(analyses_with_suggestions, f, indent=2)

    print(f"✅ All analyses complete!")
    print(f"💾 Saved {len(analyses_with_suggestions)} analyses to {output_path}")
    print("=" * 70)


if __name__ == "__main__":
    main()
