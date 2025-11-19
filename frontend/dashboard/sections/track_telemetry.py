"""
Track Telemetry Analysis Page - Interactive dashboard for track characteristics
Displays track images, telemetry metrics, and comparative analysis
Enhanced Streamlit interface integrating HTML dashboard functionality
"""

import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from typing import Dict


# Track data with comprehensive characteristics matching HTML dashboard
TRACKS_DATA = {
    "Barber Motorsports Park": {
        "location": "Birmingham, AL",
        "type": "Road Course",
        "distance": "2.38 miles",
        "characteristics": "Technical, elevation changes, tight corners",
        "max_lateral_g": 0.67,
        "max_long_g": 0.25,
        "hard_brake_pct": 1.14,
        "avg_speed_mph": 80.1,
        "max_speed_mph": 117.5,
        "avg_throttle": 67.1,
        "setup_philosophy": "Precision & Modulation",
        "image": "https://commons.wikimedia.org/wiki/Special:FilePath/Barber_Motorsports_Park.svg",
        "insights": [
            "Highest lateral acceleration (0.67G) - technical tight corners",
            "Fastest average speed (80.1 mph) despite technical layout",
            "High throttle usage (67.1%) shows driver aggression",
            "Requires smooth inputs and elevation awareness",
        ],
        "implications": [
            "**Suspension:** Stiffer anti-roll bars, responsive damping",
            "**Brake Bias:** Forward-biased for corner entry control",
            "**Tire Pressures:** Higher due to lateral load",
            "**Technique:** Smooth throttle application, elevation awareness",
        ],
        "color": "#FF6B6B",
        "technical_rating": "🔴 Very Technical",
        "speed_capability": "🏎️ Very Fast",
    },
    "Circuit of the Americas": {
        "location": "Austin, TX",
        "type": "F1-grade",
        "distance": "3.41 miles",
        "characteristics": "High-speed, long straights, mixed corners",
        "max_lateral_g": 0.48,
        "max_long_g": 0.21,
        "hard_brake_pct": 0.98,
        "avg_speed_mph": 61.5,
        "max_speed_mph": 132.8,
        "avg_throttle": 51.1,
        "setup_philosophy": "Speed Management",
        "image": "https://commons.wikimedia.org/wiki/Special:FilePath/Circuit_of_the_Americas.svg",
        "insights": [
            "Second-highest max speed (132.8 mph) from long straights",
            "Moderate lateral loads due to high-speed layout",
            "Fewer hard braking zones but more aggressive when they occur",
            "Requires smooth throttle transitions and early acceleration",
        ],
        "implications": [
            "**Aerodynamics:** More critical due to long straights",
            "**Brake System:** High-speed braking with longer cooling",
            "**Tire Management:** High-speed wear, temperature critical",
            "**Technique:** Smooth throttle transitions, early acceleration",
        ],
        "color": "#4ECDC4",
        "technical_rating": "🟡 Moderately Technical",
        "speed_capability": "⚡ Very Fast",
    },
    "Road America": {
        "location": "Elkhart Lake, WI",
        "type": "Road Course",
        "distance": "4.05 miles",
        "characteristics": "Fast, smooth, flowing corners",
        "max_lateral_g": 0.25,
        "max_long_g": 0.17,
        "hard_brake_pct": 0.38,
        "avg_speed_mph": 51.4,
        "max_speed_mph": 128.8,
        "avg_throttle": 40.3,
        "setup_philosophy": "Mid-Corner Speed",
        "image": "https://commons.wikimedia.org/wiki/Special:FilePath/Road_America.svg",
        "insights": [
            "Lowest lateral acceleration (0.25G) - confirmed smooth layout",
            "Lowest hard braking events (0.38%) - fewest precision demands",
            "Conservative throttle usage (40.3%) suggests steady pace",
            "Rewards smooth inputs over aggression",
        ],
        "implications": [
            "**Suspension:** Can use softer springs due to smooth layout",
            "**Brake System:** Lightest braking loads of any track",
            "**Technique:** Smooth throttle critical - abrupt inputs cost time",
            "**Setup:** Focus on mid-corner speed over turn-in precision",
        ],
        "color": "#95E1D3",
        "technical_rating": "🟢 Smooth",
        "speed_capability": "⚡ Fast",
    },
    "Sebring International Raceway": {
        "location": "Sebring, FL",
        "type": "Historic",
        "distance": "3.74 miles",
        "characteristics": "Bumpy surface, endurance layout, mixed grip",
        "max_lateral_g": 0.65,
        "max_long_g": 0.22,
        "hard_brake_pct": 1.35,
        "avg_speed_mph": None,
        "max_speed_mph": None,
        "avg_throttle": None,
        "setup_philosophy": "Durability & Adaptation",
        "image": "https://commons.wikimedia.org/wiki/Special:FilePath/Sebring_International_Raceway.svg",
        "insights": [
            "Highest hard braking percentage (1.35%) - demanding braking",
            "Historic airport circuit with surface irregularities confirmed",
            "Brake system durability critical for endurance",
            "Requires adaptation to changing grip levels",
        ],
        "implications": [
            "**Suspension:** Stiffer for bump compliance and control",
            "**Brake Durability:** High load variance requires robust system",
            "**Tire Management:** Variable grip demands quick adaptation",
            "**Strategy:** Prioritize durability over raw performance",
        ],
        "color": "#F38181",
        "technical_rating": "🔴 Very Technical",
        "speed_capability": "🚗 Moderate",
    },
    "Sonoma Raceway": {
        "location": "Sonoma, CA",
        "type": "Road Course",
        "distance": "1.99 miles",
        "characteristics": "Technical, elevation changes, brake modulation",
        "max_lateral_g": 0.37,
        "max_long_g": 0.15,
        "hard_brake_pct": 0.67,
        "avg_speed_mph": 41.0,
        "max_speed_mph": 119.8,
        "avg_throttle": 34.0,
        "setup_philosophy": "Modulation & Precision",
        "image": "https://commons.wikimedia.org/wiki/Special:FilePath/Sonoma_Raceway.svg",
        "insights": [
            "Lowest longitudinal acceleration (0.15G) - elevation-limited speed",
            "Most conservative throttle usage (34.0%) - technical/elevation demands",
            "Elevation changes create unique brake modulation characteristics",
            "Requires specific technique for elevation management",
        ],
        "implications": [
            "**Suspension:** Responsive to elevation, anti-dive critical",
            "**Brake Bias:** Forward-biased for elevation compensation",
            "**Technique:** Progressive braking, elevator management crucial",
            "**Momentum:** Low speed rewards smooth entries and exits",
        ],
        "color": "#FFB86C",
        "technical_rating": "🟡 Moderately Technical",
        "speed_capability": "🚗 Moderate",
    },
    "Virginia International Raceway": {
        "location": "Alton, VA",
        "type": "Road Course",
        "distance": "3.27 miles",
        "characteristics": "Smooth, high-grip surface",
        "max_lateral_g": 0.46,
        "max_long_g": 0.20,
        "hard_brake_pct": 1.16,
        "avg_speed_mph": 73.3,
        "max_speed_mph": 135.1,
        "avg_throttle": 59.0,
        "setup_philosophy": "Aggressive Exploitation",
        "image": "https://commons.wikimedia.org/wiki/Special:FilePath/Virginia_International_Raceway.svg",
        "insights": [
            "Highest max speed (135.1 mph) - confirms high-grip surface",
            "Second-highest hard braking (1.16%) - driver confidence in grip",
            "Aggressive throttle usage (59.0%) shows exploitation of grip",
            "Premium facility enables confident, aggressive driving",
        ],
        "implications": [
            "**Suspension:** Aggressive stiffness, exploit confidence",
            "**Brake System:** Can afford forward-aggressive for hard braking",
            "**Tire Management:** Manage tire degradation at high grip levels",
            "**Technique:** Aggressive style rewarded; confident entries",
        ],
        "color": "#A8E6CF",
        "technical_rating": "🟡 Moderately Technical",
        "speed_capability": "🏎️ Very Fast",
    },
}


def render_track_card(track_name: str, track_info: dict) -> None:
    """Render individual track card with metrics"""
    col1, col2 = st.columns([1, 2])

    with col1:
        st.markdown(
            f"""
            <div style="
                background: linear-gradient(135deg, {track_info['color']}20 0%, {track_info['color']}10 100%);
                border-left: 5px solid {track_info['color']};
                border-radius: 8px;
                padding: 16px;
            ">
                <h4 style="color: {track_info['color']}; margin: 0 0 8px 0;">{track_name}</h4>
                <p style="margin: 4px 0; font-size: 0.9em; color: #666;">
                    📍 {track_info['location']}
                </p>
                <p style="margin: 4px 0; font-size: 0.85em; color: #999;">
                    {track_info['type']} • {track_info['distance']}
                </p>
                <p style="margin: 4px 0; font-size: 0.85em; color: #777;">
                    {track_info['characteristics']}
                </p>
            </div>
            """,
            unsafe_allow_html=True
        )

    with col2:
        col_a, col_b, col_c = st.columns(3)
        with col_a:
            st.metric("Lateral G", f"{track_info['max_lateral_g']}")
        with col_b:
            st.metric("Braking %", f"{track_info['hard_brake_pct']}%")
        with col_c:
            if track_info['max_speed_mph']:
                st.metric("Top Speed", f"{track_info['max_speed_mph']} mph")
            else:
                st.metric("Status", "N/A")


def render_track_details(track_name: str) -> None:
    """Render detailed track analysis with modal-like expander"""
    track = TRACKS_DATA[track_name]

    with st.expander(f"📊 {track_name} - Detailed Analysis", expanded=True):
        # Header info
        col1, col2 = st.columns([2, 1])
        with col1:
            st.markdown(f"""
            **Type:** {track['type']}
            **Location:** {track['location']}
            **Distance:** {track['distance']}
            **Character:** {track['characteristics']}
            """)

        with col2:
            st.markdown(f"""
            <div style="
                background: {track['color']}20;
                border-left: 4px solid {track['color']};
                padding: 12px;
                border-radius: 4px;
            ">
                <strong style="color: {track['color']};">{track['setup_philosophy']}</strong>
            </div>
            """, unsafe_allow_html=True)

        image_url = track.get("image")
        if image_url:
            st.image(image_url, caption=f"{track_name} layout overview")

        st.markdown("---")

        # Key metrics in grid
        st.markdown("### 📈 Performance Metrics")
        metric_cards = []

        if track["max_lateral_g"] is not None:
            metric_cards.append({
                "title": "LATERAL DEMAND",
                "value": f"{track['max_lateral_g']}G",
                "color": "#667eea",
                "footnote": track.get("technical_rating", ""),
            })

        if track["max_long_g"] is not None:
            metric_cards.append({
                "title": "LONGITUDINAL LOAD",
                "value": f"{track['max_long_g']}G",
                "color": "#8b5cf6",
                "footnote": "Launch & braking profile",
            })

        if track["hard_brake_pct"] is not None:
            brake_label = (
                "🛑 Intense" if track["hard_brake_pct"] > 1.2
                else "⚠️ Moderate" if track["hard_brake_pct"] > 0.8
                else "✅ Light"
            )
            metric_cards.append({
                "title": "BRAKING DEMAND",
                "value": f"{track['hard_brake_pct']}%",
                "color": "#FF6B6B",
                "footnote": brake_label,
            })

        if track["max_speed_mph"] is not None:
            metric_cards.append({
                "title": "MAX SPEED",
                "value": f"{track['max_speed_mph']}",
                "color": "#4ECDC4",
                "footnote": "mph",
            })

        if track["avg_throttle"] is not None:
            throttle_label = (
                "🔥 Aggressive" if track["avg_throttle"] > 60
                else "⚡ Moderate" if track["avg_throttle"] > 45
                else "🌊 Conservative"
            )
            metric_cards.append({
                "title": "DRIVER AGGRESSION",
                "value": f"{track['avg_throttle']}%",
                "color": "#FFB86C",
                "footnote": throttle_label,
            })

        if metric_cards:
            metric_cols = st.columns(len(metric_cards))
            for col, card in zip(metric_cols, metric_cards):
                with col:
                    st.markdown(
                        f"""
                        <div style="
                            background: linear-gradient(135deg, #f5f7fa 0%, #c3cfe2 100%);
                            padding: 15px;
                            border-radius: 8px;
                            border-left: 4px solid {card['color']};
                            text-align: center;
                        ">
                            <div style="font-weight: bold; color: {card['color']}; font-size: 0.85em; margin-bottom: 5px;">{card['title']}</div>
                            <div style="font-size: 1.6em; font-weight: bold; color: #333;">{card['value']}</div>
                            <div style="font-size: 0.8em; color: #666; margin-top: 5px;">{card['footnote']}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

        st.markdown("---")

        # Key insights
        st.markdown("### 🎯 Key Insights")
        for insight in track["insights"]:
            st.markdown(f"→ {insight}")

        # Performance implications
        st.markdown("### 🔧 Performance Implications")
        for implication in track["implications"]:
            st.markdown(f"• {implication}")


def render_comparative_analysis() -> None:
    """Render comparative charts across all tracks"""
    st.markdown("---")
    st.markdown("### 📊 Track Comparison Analysis")

    # Prepare data
    tracks_list = list(TRACKS_DATA.keys())
    lateral_g = [TRACKS_DATA[t]["max_lateral_g"] for t in tracks_list]
    long_g = [TRACKS_DATA[t]["max_long_g"] for t in tracks_list]
    brake_pct = [TRACKS_DATA[t]["hard_brake_pct"] for t in tracks_list]
    colors = [TRACKS_DATA[t]["color"] for t in tracks_list]

    # Lateral G vs Braking
    col1, col2 = st.columns(2)

    with col1:
        fig1 = go.Figure()
        fig1.add_trace(go.Bar(
            x=tracks_list,
            y=lateral_g,
            name="Max Lateral G",
            marker_color=colors,
            text=[f"{v}G" for v in lateral_g],
            textposition='auto',
        ))
        fig1.update_layout(
            title="Technical Demand (Max Lateral Acceleration)",
            xaxis_title="Track",
            yaxis_title="G-Force",
            height=400,
            margin=dict(b=100),
            showlegend=False
        )
        st.plotly_chart(fig1)

    with col2:
        fig2 = go.Figure()
        fig2.add_trace(go.Bar(
            x=tracks_list,
            y=brake_pct,
            name="Hard Braking %",
            marker_color=colors,
            text=[f"{v}%" for v in brake_pct],
            textposition='auto',
        ))
        fig2.update_layout(
            title="Braking Intensity",
            xaxis_title="Track",
            yaxis_title="Hard Brake %",
            height=400,
            margin=dict(b=100),
            showlegend=False
        )
        st.plotly_chart(fig2)

    fig_long = go.Figure()
    fig_long.add_trace(go.Bar(
        x=tracks_list,
        y=long_g,
        name="Max Long G",
        marker_color=colors,
        text=[f"{value}G" for value in long_g],
        textposition='auto',
    ))
    fig_long.update_layout(
        title="Acceleration & Brake Load (Max Longitudinal G)",
        xaxis_title="Track",
        yaxis_title="G-Force",
        height=400,
        margin=dict(b=100),
        showlegend=False,
    )
    st.plotly_chart(fig_long)

    # Speed comparison
    speed_data = {
        k: v for k, v in TRACKS_DATA.items()
        if v["max_speed_mph"] is not None
    }

    if speed_data:
        st.markdown("### 🏎️ Speed Capabilities")
        speed_tracks = list(speed_data.keys())
        avg_speeds = [speed_data[t]["avg_speed_mph"] for t in speed_tracks]
        max_speeds = [speed_data[t]["max_speed_mph"] for t in speed_tracks]
        speed_colors = [TRACKS_DATA[t]["color"] for t in speed_tracks]

        fig3 = go.Figure()
        fig3.add_trace(go.Bar(
            x=speed_tracks,
            y=avg_speeds,
            name="Average Speed",
            marker_color=[c for c in speed_colors],
            opacity=0.7,
            text=[f"{v} mph" for v in avg_speeds],
            textposition='auto',
        ))
        fig3.add_trace(go.Bar(
            x=speed_tracks,
            y=max_speeds,
            name="Max Speed",
            marker_color=speed_colors,
            text=[f"{v} mph" for v in max_speeds],
            textposition='auto',
        ))
        fig3.update_layout(
            title="Average vs Maximum Speeds by Track",
            xaxis_title="Track",
            yaxis_title="Speed (mph)",
            barmode="group",
            height=400,
            margin=dict(b=100)
        )
        st.plotly_chart(fig3)


def render_summary_table() -> None:
    """Render comprehensive track summary table"""
    st.markdown("---")
    st.markdown("### 📋 Track Summary Table")

    summary_data = []
    for track_name, track_info in TRACKS_DATA.items():
        summary_data.append({
            "Track": track_name,
            "Location": track_info["location"],
            "Type": track_info["type"],
            "Max Long G": track_info["max_long_g"],
            "Max Lateral G": track_info["max_lateral_g"],
            "Hard Brake %": track_info["hard_brake_pct"],
            "Avg Speed (mph)": track_info["avg_speed_mph"],
            "Max Speed (mph)": track_info["max_speed_mph"],
            "Avg Throttle (%)": track_info["avg_throttle"],
            "Setup Philosophy": track_info["setup_philosophy"],
        })

    summary_df = pd.DataFrame(summary_data)
    display_df = summary_df.copy()
    for column, formatter in [
        ("Max Long G", "{:.2f}"),
        ("Max Lateral G", "{:.2f}"),
        ("Hard Brake %", "{:.2f}"),
    ]:
        display_df[column] = display_df[column].apply(
            lambda value: formatter.format(value) if pd.notnull(value) else "N/A"
        )

    for column in ["Avg Speed (mph)", "Max Speed (mph)", "Avg Throttle (%)"]:
        display_df[column] = display_df[column].apply(
            lambda value: f"{value:.1f}" if pd.notnull(value) else "N/A"
        )

    st.dataframe(display_df, hide_index=True)


def render(metrics: Dict[str, pd.DataFrame]) -> None:
    """Main render function for track telemetry page"""

    _ = metrics  # Metrics reserved for future dynamic telemetry usage.
    st.title("🏁 Track Telemetry Analysis")
    st.markdown("""
    Interactive analysis of GR86 Cup Series tracks with comprehensive telemetry data.
    Select a track to view detailed characteristics, performance implications, and setup recommendations.
    """)

    st.markdown("---")

    # Track selection and quick view
    st.markdown("## 📍 Track Selection")
    col1, col2 = st.columns([3, 1])
    with col1:
        selected_track = st.selectbox(
            "Select a track for detailed analysis:",
            list(TRACKS_DATA.keys()),
            index=0,
        )

    st.markdown("---")

    # Display all track cards
    st.markdown("## 🏎️ All Tracks")
    for track_name, track_info in TRACKS_DATA.items():
        render_track_card(track_name, track_info)
        st.markdown("")

    st.markdown("---")

    # Selected track detailed view
    st.markdown("## 📊 Detailed Track Analysis")
    render_track_details(selected_track)

    # Comparative analysis
    render_comparative_analysis()

    # Summary table
    render_summary_table()

    # Data source
    st.markdown("---")
    st.markdown("""
    ### 📊 Data Source
    All metrics derived from actual telemetry data collected during 2025 GR86 Cup Series races.
    - **Throttle Samples:** 17.7M+
    - **Brake Samples:** 35M+
    - **Coverage:** R1 and R2 sessions across all 6 tracks
    - **Confidence Level:** HIGH

    See `docs/TRACK_TELEMETRY_ANALYSIS.md` for detailed analysis and methodology.
    """)


if __name__ == "__main__":
    render()
