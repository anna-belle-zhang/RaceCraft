"""
Convert JavaScript analysis data to JSON format for Streamlit

Usage:
    python data_converter.py <input_js_file> <output_json_file>

Example:
    python data_converter.py analysis_data.js data/analysis_data.json
"""

import json
import re
import sys
from pathlib import Path


def convert_js_to_python(js_content: str) -> list:
    """
    Convert JavaScript array/object to Python list/dict

    This is a simple parser for the format used in analysis_data.js.
    For more complex JavaScript, you might need a proper JS parser.

    Args:
        js_content: JavaScript code content

    Returns:
        Parsed Python list/dict
    """

    # Remove JavaScript comments
    js_content = re.sub(r'//.*?$', '', js_content, flags=re.MULTILINE)
    js_content = re.sub(r'/\*.*?\*/', '', js_content, flags=re.DOTALL)

    # Remove the assignment part (e.g., "const analysisData = ")
    js_content = re.sub(r'.*?=\s*', '', js_content, 1)

    # Remove trailing semicolon
    js_content = js_content.rstrip(';').strip()

    # Convert JavaScript syntax to valid JSON
    # Replace single quotes with double quotes
    js_content = js_content.replace("'", '"')

    # Handle undefined values (convert to null)
    js_content = re.sub(r'\bundefined\b', 'null', js_content)

    # Handle trailing commas (common in JS but invalid in JSON)
    js_content = re.sub(r',\s*([}\]])', r'\1', js_content)

    try:
        # Try to parse as JSON
        data = json.loads(js_content)
        return data
    except json.JSONDecodeError as e:
        print(f"Error parsing JavaScript: {e}")
        raise


def convert_file(input_file: str, output_file: str) -> bool:
    """
    Convert a JavaScript file to JSON

    Args:
        input_file: Path to input .js file
        output_file: Path to output .json file

    Returns:
        True if successful, False otherwise
    """

    try:
        # Read the JavaScript file
        with open(input_file, 'r', encoding='utf-8') as f:
            js_content = f.read()

        print(f"📖 Reading {input_file}...")

        # Convert to Python object
        data = convert_js_to_python(js_content)

        # Ensure output directory exists
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Write to JSON file
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        print(f"✅ Successfully converted to {output_file}")
        print(f"📊 Data structure: {type(data).__name__}")

        if isinstance(data, list):
            print(f"   Total entries: {len(data)}")
            if data:
                print(f"   First entry keys: {list(data[0].keys())}")

        return True

    except Exception as e:
        print(f"❌ Error converting file: {e}")
        return False


def create_sample_data(output_file: str = 'data/analysis_data.json') -> bool:
    """
    Create sample analysis data for testing

    Args:
        output_file: Path to write sample data

    Returns:
        True if successful
    """

    sample_data = [
        {
            "driver_name": "Marcus P",
            "track": "Barber Motorsports Park",
            "avg_quality_score": 87.3,
            "best_quality_score": 95.2,
            "total_laps": 15,
            "driver_level": "Advanced",
            "moments": [
                {
                    "lap_number": 1,
                    "score": 87.3,
                    "category": "good",
                    "moment_type": "overall",
                    "lap_time": 128.45,
                    "telemetry": {
                        "max_speed": 180,
                        "avg_speed": 145,
                        "max_throttle": 100,
                        "max_brake": 95
                    },
                    "track_data": {
                        "x": [0, 10, 20, 30, 40, 50],
                        "y": [0, 5, 12, 15, 10, 0],
                        "quality_by_position": [85, 87, 88, 86, 85, 84]
                    },
                    "telemetry_history": [
                        {"distance": 0, "speed": 100, "throttle": 80, "brake": 0},
                        {"distance": 50, "speed": 150, "throttle": 100, "brake": 0},
                        {"distance": 100, "speed": 170, "throttle": 100, "brake": 0},
                        {"distance": 150, "speed": 160, "throttle": 80, "brake": 20}
                    ],
                    "issues": [
                        {
                            "type": "Braking",
                            "description": "Late braking into Turn 3"
                        }
                    ],
                    "suggestions": [
                        "Start braking 50m earlier",
                        "Improve apex speed at Turn 5"
                    ]
                },
                {
                    "lap_number": 2,
                    "score": 92.1,
                    "category": "excellent",
                    "moment_type": "overall",
                    "lap_time": 127.98,
                    "telemetry": {
                        "max_speed": 182,
                        "avg_speed": 148,
                        "max_throttle": 100,
                        "max_brake": 92
                    }
                },
                {
                    "lap_number": 3,
                    "score": 78.5,
                    "category": "average",
                    "moment_type": "overall",
                    "lap_time": 129.12,
                    "telemetry": {
                        "max_speed": 178,
                        "avg_speed": 142,
                        "max_throttle": 95,
                        "max_brake": 98
                    }
                }
            ],
            "suggestions": [
                {
                    "type": "Braking",
                    "severity": "high",
                    "issue": "Inconsistent braking points across laps",
                    "suggestion": "Focus on hitting the same braking markers consistently"
                },
                {
                    "type": "Apex Speed",
                    "severity": "medium",
                    "issue": "Losing speed at technical corners",
                    "suggestion": "Maintain higher apex speeds through Turns 3-5"
                }
            ]
        },
        {
            "driver_name": "John Smith",
            "track": "Road America",
            "avg_quality_score": 81.2,
            "best_quality_score": 89.7,
            "total_laps": 12,
            "driver_level": "Intermediate",
            "moments": [
                {
                    "lap_number": 1,
                    "score": 81.2,
                    "category": "good",
                    "moment_type": "overall",
                    "lap_time": 142.33
                },
                {
                    "lap_number": 2,
                    "score": 85.4,
                    "category": "good",
                    "moment_type": "overall",
                    "lap_time": 141.87
                }
            ]
        }
    ]

    try:
        # Ensure output directory exists
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Write to JSON file
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(sample_data, f, indent=2)

        print(f"✅ Sample data created at {output_file}")
        print(f"📊 Includes {len(sample_data)} drivers")
        return True

    except Exception as e:
        print(f"❌ Error creating sample data: {e}")
        return False


def main():
    """Main entry point"""

    if len(sys.argv) > 1 and sys.argv[1] == '--sample':
        # Create sample data
        output_file = sys.argv[2] if len(sys.argv) > 2 else 'data/analysis_data.json'
        create_sample_data(output_file)
    elif len(sys.argv) > 2:
        # Convert input file
        input_file = sys.argv[1]
        output_file = sys.argv[2]
        convert_file(input_file, output_file)
    else:
        print("""
╔══════════════════════════════════════════════════════════════╗
║         JavaScript to JSON Data Converter                    ║
╚══════════════════════════════════════════════════════════════╝

Usage:
  # Convert JavaScript file to JSON
  python data_converter.py <input.js> <output.json>

  # Create sample data for testing
  python data_converter.py --sample [output.json]

Examples:
  python data_converter.py analysis_data.js data/analysis_data.json
  python data_converter.py --sample
  python data_converter.py --sample data/my_sample.json

The converter will:
1. Remove JavaScript comments
2. Convert JavaScript syntax to valid JSON
3. Handle undefined values
4. Remove trailing commas

Output is written as formatted JSON with 2-space indentation.
        """)


if __name__ == '__main__':
    main()
