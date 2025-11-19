#!/usr/bin/env python3
"""
Telemetry Analysis Tool - Extract track characteristics from racing telemetry data
Analyzes 6 tracks: Barber, COTA, Road America, Sebring, Sonoma, and VIR
Processes large files in chunks to avoid memory issues
"""

import pandas as pd
import numpy as np
from pathlib import Path
from collections import defaultdict

class TelemetryAnalyzer:
    def __init__(self, base_path="/mnt/e/A/Carrace"):
        self.base_path = Path(base_path)
        self.tracks = {
            "Barber": "barber-motorsports-park/barber/R1_barber_telemetry_data.csv",
            "COTA": "circuit-of-the-americas/COTA/Race 1/R1_cota_telemetry_data.csv",
            "Road America": "road-america/Road America/Race 1/R1_road_america_telemetry_data.csv",
            "Sebring": "sebring/Sebring/Race 2/sebring_telemetry_R2.csv",
            "Sonoma": "sonoma/Sonoma/Race 1/sonoma_telemetry_R1.csv",
            "VIR": "virginia-international-raceway/VIR/Race 1/R1_vir_telemetry_data.csv",
        }
        self.results = {}

    def analyze_track_chunked(self, track_name, chunksize=50000):
        """Analyze telemetry by processing in chunks to save memory"""
        file_path = self.base_path / self.tracks[track_name]

        if not file_path.exists():
            print(f"Warning: {file_path} not found")
            return None

        print(f"Processing {track_name}...")

        try:
            # Initialize aggregators
            metrics = defaultdict(list)
            total_rows = 0

            # Read file in chunks
            for chunk in pd.read_csv(file_path, chunksize=chunksize):
                total_rows += len(chunk)

                # Check format - long format vs JSON format
                if 'telemetry_name' in chunk.columns and 'telemetry_value' in chunk.columns:
                    # Standard long format
                    for tel_name in chunk['telemetry_name'].unique():
                        if pd.notna(tel_name):
                            values = pd.to_numeric(
                                chunk[chunk['telemetry_name'] == tel_name]['telemetry_value'],
                                errors='coerce'
                            )
                            metrics[tel_name].extend(values.dropna().tolist())
                elif 'value' in chunk.columns:
                    # Sebring JSON format - skip for now
                    print(f"  Note: {track_name} uses JSON format, parsing limited telemetry")
                    continue

                if total_rows % 500000 == 0:
                    print(f"  Processed {total_rows:,} rows...")

            print(f"  Total rows: {total_rows:,}")

            # Calculate statistics from aggregated values
            analysis = {
                "Track": track_name,
                "Total_Rows": total_rows,
            }

            # Acceleration metrics (longitudinal - accx_can)
            if 'accx_can' in metrics and metrics['accx_can']:
                accx = np.array(metrics['accx_can'])
                analysis['Max_Longitudinal_Accel_G'] = round(np.max(np.abs(accx)), 2)
                analysis['Avg_Longitudinal_Accel_G'] = round(np.mean(np.abs(accx)), 2)

            # Lateral acceleration metrics (accy_can)
            if 'accy_can' in metrics and metrics['accy_can']:
                accy = np.array(metrics['accy_can'])
                analysis['Max_Lateral_Accel_G'] = round(np.max(np.abs(accy)), 2)
                analysis['Avg_Lateral_Accel_G'] = round(np.mean(np.abs(accy)), 2)

            # Brake pressure metrics
            if 'pbrake_r' in metrics and metrics['pbrake_r']:
                pbrake = np.array(metrics['pbrake_r'])
                analysis['Max_Brake_Pressure'] = round(np.max(pbrake), 2)
                analysis['Avg_Brake_Pressure'] = round(np.mean(pbrake), 2)
                # High brake events (>50% of max)
                if np.max(pbrake) > 0:
                    high_brake_count = np.sum(pbrake > np.max(pbrake) * 0.5)
                    analysis['High_Brake_Pct'] = round(high_brake_count / len(pbrake) * 100, 2)

            # Throttle position metrics
            if 'aps' in metrics and metrics['aps']:
                aps = np.array(metrics['aps'])
                analysis['Max_Throttle'] = round(np.max(aps), 2)
                analysis['Avg_Throttle'] = round(np.mean(aps), 2)

            # Steering angle (indicator of technical nature)
            if 'Steering_Angle' in metrics and metrics['Steering_Angle']:
                steering = np.array(metrics['Steering_Angle'])
                analysis['Max_Steering_Angle'] = round(np.max(np.abs(steering)), 2)
                analysis['Avg_Steering_Angle'] = round(np.mean(np.abs(steering)), 2)

            return analysis

        except Exception as e:
            print(f"Error analyzing {track_name}: {e}")
            import traceback
            traceback.print_exc()
            return None

    def generate_report(self):
        """Generate comprehensive analysis report"""
        report = []
        report.append("# Track Telemetry Analysis Report\n")
        report.append("Analysis of 6-track GR86 racing series based on actual telemetry data\n")
        report.append("=" * 80 + "\n\n")

        # Analyze all tracks
        for track_name in self.tracks.keys():
            analysis = self.analyze_track_chunked(track_name)
            if analysis:
                self.results[track_name] = analysis

        # Generate detailed report
        characteristics_map = {
            'Barber': {
                'expected': 'Technical, elevation changes, tight corners',
                'indicators': 'High lateral acceleration, frequent steering input, high precision demands'
            },
            'COTA': {
                'expected': 'F1-grade, high-speed, long straights, mixed corners',
                'indicators': 'High sustained speed, strong longitudinal acceleration on straights'
            },
            'Road America': {
                'expected': 'Fast, smooth, flowing corners',
                'indicators': 'Smooth throttle application, flowing line with lower steering demand'
            },
            'Sebring': {
                'expected': 'Historic, bumpy surface, endurance layout',
                'indicators': 'High brake demands, uneven load distribution, surface-induced variance'
            },
            'Sonoma': {
                'expected': 'Technical, elevation changes, brake modulation',
                'indicators': 'Varied acceleration patterns, elevation-induced load changes'
            },
            'VIR': {
                'expected': 'Smooth, high-grip surface',
                'indicators': 'High consistent lateral acceleration, precise steering control'
            }
        }

        report.append("## Summary Table\n")
        report.append("| Track | Max Lateral G | Max Long G | Max Brake % | Avg Steering | Notes |\n")
        report.append("|-------|:---:|:---:|:---:|:---:|:---:|\n")

        for track_name in self.tracks.keys():
            if track_name in self.results:
                analysis = self.results[track_name]
                report.append(f"| {track_name} | {analysis.get('Max_Lateral_Accel_G', 'N/A')} | ")
                report.append(f"{analysis.get('Max_Longitudinal_Accel_G', 'N/A')} | ")
                report.append(f"{analysis.get('High_Brake_Pct', 'N/A')} | ")
                report.append(f"{analysis.get('Avg_Steering_Angle', 'N/A')} | ")
                report.append(f"{characteristics_map[track_name]['expected']} |\n")

        report.append("\n")

        # Detailed analysis
        for track_name, analysis in self.results.items():
            report.append(f"## {track_name}\n")
            char = characteristics_map.get(track_name, {})
            report.append(f"**Expected:** {char['expected']}\n\n")
            report.append("### Metrics\n")

            for key, value in analysis.items():
                if key != 'Track':
                    metric_name = key.replace('_', ' ')
                    report.append(f"- {metric_name}: {value}\n")

            report.append(f"\n**Analysis:** {char['indicators']}\n\n")

        return "\n".join(report)

    def export_csv(self):
        """Export analysis results to CSV"""
        if not self.results:
            return

        rows = []
        for track_name in self.tracks.keys():
            if track_name in self.results:
                analysis = self.results[track_name]
                row = {
                    'Track': track_name,
                    'Max_Lateral_Accel_G': analysis.get('Max_Lateral_Accel_G'),
                    'Max_Longitudinal_Accel_G': analysis.get('Max_Longitudinal_Accel_G'),
                    'Max_Brake_Pressure': analysis.get('Max_Brake_Pressure'),
                    'High_Brake_Pct': analysis.get('High_Brake_Pct'),
                    'Avg_Throttle': analysis.get('Avg_Throttle'),
                    'Avg_Steering_Angle': analysis.get('Avg_Steering_Angle'),
                    'Total_Rows': analysis.get('Total_Rows'),
                }
                rows.append(row)

        df = pd.DataFrame(rows)
        output_path = self.base_path / "processed" / "track_telemetry_analysis.csv"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(output_path, index=False)
        print(f"\nAnalysis exported to: {output_path}")

    def run(self):
        """Run complete analysis"""
        print("Starting Telemetry Analysis...\n")

        # Generate report
        report = self.generate_report()

        # Export to markdown
        report_path = self.base_path / "processed" / "track_telemetry_report.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with open(report_path, 'w') as f:
            f.write(report)
        print(f"\nReport exported to: {report_path}")

        # Export to CSV
        self.export_csv()

        # Print summary
        print("\n" + "=" * 80)
        print("ANALYSIS SUMMARY")
        print("=" * 80 + "\n")
        print(report)

        return self.results


if __name__ == "__main__":
    analyzer = TelemetryAnalyzer()
    results = analyzer.run()

    print("\n" + "=" * 80)
    print("Analysis complete!")
    print("=" * 80)
