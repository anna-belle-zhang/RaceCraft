"""
Utility functions for the Streamlit dashboard
"""

# ============================================================================
# COLOR MAPPING
# ============================================================================

COLOR_MAP = {
    'excellent': '#4CAF50',        # Green
    'good': '#8BC34A',              # Light Green
    'average': '#FFC107',           # Yellow
    'mistake': '#FF9800',           # Orange
    'critical_error': '#F44336'     # Red
}

EMOJI_MAP = {
    'excellent': '✓',
    'good': '👍',
    'average': '⚖️',
    'mistake': '⚠️',
    'critical_error': '⛔'
}

QUALITY_CATEGORY_META = {
    'excellent': {
        'label': 'Excellent',
        'emoji': '✓',
        'color': '#4CAF50',
        'range': '90-100'
    },
    'good': {
        'label': 'Good',
        'emoji': '👍',
        'color': '#8BC34A',
        'range': '75-90'
    },
    'average': {
        'label': 'Average',
        'emoji': '⚖️',
        'color': '#FFC107',
        'range': '60-75'
    },
    'mistake': {
        'label': 'Mistake',
        'emoji': '⚠️',
        'color': '#FF9800',
        'range': '40-60'
    },
    'critical_error': {
        'label': 'Critical Error',
        'emoji': '⛔',
        'color': '#F44336',
        'range': '0-40'
    }
}

# ============================================================================
# FORMATTING FUNCTIONS
# ============================================================================

def get_category_color(category: str) -> str:
    """
    Map category to color for consistency

    Args:
        category: The quality category (excellent, good, average, mistake, critical_error)

    Returns:
        Hex color code
    """
    return COLOR_MAP.get(category, '#999999')


def get_category_emoji(category: str) -> str:
    """
    Get emoji for category

    Args:
        category: The quality category

    Returns:
        Emoji string
    """
    return EMOJI_MAP.get(category, '❓')


def safe_to_fixed(value, decimals: int = 1):
    """
    Format number safely with fixed decimal places

    Args:
        value: The value to format
        decimals: Number of decimal places

    Returns:
        Formatted number or 'N/A' if conversion fails
    """
    try:
        return round(float(value), decimals)
    except (ValueError, TypeError):
        return 'N/A'


def percent_difference(value1: float, value2: float) -> float:
    """
    Calculate percentage difference between two values

    Args:
        value1: First value
        value2: Second value (base for calculation)

    Returns:
        Percentage difference
    """
    if value2 == 0:
        return 0
    return ((value1 - value2) / value2) * 100


def format_driver_label(analysis: dict) -> str:
    """
    Format driver label for display

    Args:
        analysis: Driver analysis dictionary

    Returns:
        Formatted label string
    """
    driver_name = analysis.get('driver_name', 'Unknown')
    track = analysis.get('track', 'Unknown')
    level = analysis.get('driver_level', '')

    if level:
        return f"{driver_name} ({track}) - {level}"
    return f"{driver_name} ({track})"


# ============================================================================
# DATA PROCESSING FUNCTIONS
# ============================================================================

def build_category_summary(moments: list) -> dict:
    """
    Build a summary of lap moments by category

    Args:
        moments: List of lap moment dictionaries

    Returns:
        Dictionary with counts for each category
    """
    summary = {
        'excellent': 0,
        'good': 0,
        'average': 0,
        'mistake': 0,
        'critical_error': 0
    }

    for moment in moments:
        category = moment.get('category', 'unknown')
        if category in summary:
            summary[category] += 1

    return summary


def get_best_lap(moments: list) -> dict:
    """
    Get the best lap from a list of moments

    Args:
        moments: List of lap moment dictionaries

    Returns:
        The moment with the highest score
    """
    if not moments:
        return {}
    return max(moments, key=lambda x: x.get('score', 0))


def get_worst_lap(moments: list) -> dict:
    """
    Get the worst lap from a list of moments

    Args:
        moments: List of lap moment dictionaries

    Returns:
        The moment with the lowest score
    """
    if not moments:
        return {}
    return min(moments, key=lambda x: x.get('score', 0))


def calculate_improvement_potential(moments: list) -> float:
    """
    Calculate the potential improvement between best and worst laps

    Args:
        moments: List of lap moment dictionaries

    Returns:
        Percentage improvement potential
    """
    if len(moments) < 2:
        return 0

    best = get_best_lap(moments)
    worst = get_worst_lap(moments)

    if not best or not worst or worst.get('score', 0) == 0:
        return 0

    return percent_difference(best.get('score', 0), worst.get('score', 0))


# ============================================================================
# VALIDATION FUNCTIONS
# ============================================================================

def validate_analysis_data(analysis: dict) -> bool:
    """
    Validate that analysis data has required fields

    Args:
        analysis: Analysis dictionary to validate

    Returns:
        True if valid, False otherwise
    """
    required_fields = [
        'driver_name',
        'track',
        'moments'
    ]

    return all(field in analysis for field in required_fields)


def validate_moment_data(moment: dict) -> bool:
    """
    Validate that moment data has required fields

    Args:
        moment: Moment dictionary to validate

    Returns:
        True if valid, False otherwise
    """
    required_fields = [
        'lap_number',
        'score',
        'category'
    ]

    return all(field in moment for field in required_fields)


# ============================================================================
# EXAMPLE USAGE
# ============================================================================

if __name__ == '__main__':
    # Test the utility functions
    sample_moment = {
        'lap_number': 1,
        'score': 85.5,
        'category': 'good'
    }

    print(f"Category: {sample_moment['category']}")
    print(f"Color: {get_category_color(sample_moment['category'])}")
    print(f"Emoji: {get_category_emoji(sample_moment['category'])}")
    print(f"Score: {safe_to_fixed(sample_moment['score'], 1)}")
