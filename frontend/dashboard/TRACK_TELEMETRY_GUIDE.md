# GR86 Cup Series - Track Telemetry Dashboard Guide

## Overview

This guide explains how to use the interactive Track Telemetry Dashboard to explore GR86 Cup Series track characteristics based on real telemetry data.

## Two Dashboard Options

### Option 1: Standalone HTML Dashboard (Recommended for Quick Viewing)

**File:** `track_telemetry_dashboard.html`

**How to Use:**
1. Open the file directly in any web browser (no server required)
2. No installation or dependencies needed
3. Fully self-contained with all interactive features

**Features:**
- ✅ Interactive track cards - click to see details
- ✅ Comparative charts (Lateral G, Speed, Braking)
- ✅ Summary table with all key metrics
- ✅ Modal popups showing detailed track information
- ✅ Responsive design - works on mobile and desktop
- ✅ Fast loading - no server needed

**How to Open:**
```bash
# Option A: Direct file open (easiest)
# Windows: double-click the HTML file
# Mac: double-click or right-click → Open With → Browser
# Linux: xdg-open track_telemetry_dashboard.html

# Option B: From terminal
cd /mnt/e/A/Carrace/dashboard
# Windows: start track_telemetry_dashboard.html
# Mac: open track_telemetry_dashboard.html
# Linux: xdg-open track_telemetry_dashboard.html
```

---

### Option 2: Streamlit Dashboard (For Full Analytics Integration)

**File:** `streamlit_app.py` (includes Track Telemetry page)

**How to Use:**
1. Install Streamlit (if not already installed)
2. Run the dashboard from the project root
3. Access via browser at `localhost:8501`

**Installation:**
```bash
pip install streamlit pandas plotly
```

**Running the Dashboard:**
```bash
cd /mnt/e/A/Carrace
streamlit run dashboard/streamlit_app.py
```

**Available Pages:**
- 🏁 **Track Telemetry** ← New! Interactive track analysis with telemetry metrics
- 📊 **Processing Status** - Overview of processed sessions
- 👤 **Driver Profile** - Individual vehicle trends
- 🏎️ **Race Analysis** - Session leaderboards and lap analysis
- 📈 **Comparisons** - Head-to-head driver comparisons

**New Track Telemetry Page Features:**
- 📍 All 6 tracks displayed as interactive cards
- 📊 Comparative telemetry metrics
- 🎯 Track selection for detailed analysis
- 📈 Speed and braking intensity charts
- 📋 Summary table with all key metrics
- 🔧 Setup recommendations per track

---

## Dashboard Features

### Interactive Track Cards

Each track is displayed as a clickable card showing:
- **Track Name** - with color-coded header
- **Location** - City and state
- **Type** - Road Course, F1-grade, Historic, etc.
- **Distance** - Track length
- **Key Metrics** - Max Lateral G, Hard Braking %, Max Speed

**Click on any card** to see:
- Detailed telemetry metrics
- Key insights from actual race data
- Performance implications
- Setup philosophy

---

### Track Details Modal/Popup

When you click on a track, a detailed view shows:

#### Metrics Section
- **Max Lateral Acceleration** - Technical demand indicator
- **Max Longitudinal Acceleration** - Speed capability
- **Hard Braking Percentage** - Brake intensity
- **Average Speed** - Typical pace
- **Max Speed** - Peak achieved
- **Average Throttle** - Driving aggression level

#### Setup Philosophy
A color-coded box showing the recommended approach:
- Barber: "Precision & Modulation"
- COTA: "Speed Management"
- Road America: "Mid-Corner Speed"
- Sebring: "Durability & Adaptation"
- Sonoma: "Modulation & Precision"
- VIR: "Aggressive Exploitation"

#### Key Insights
Real observations from telemetry analysis:
- What makes each track unique
- How drivers approach the track
- Performance characteristics

#### Performance Implications
Technical recommendations:
- Suspension setup guidance
- Brake system considerations
- Tire management strategies
- Driving techniques

---

### Comparative Charts

#### 1. Technical Demand (Lateral G)
Shows how technically demanding each track is based on lateral acceleration forces.
- **Higher = More technical tight corners**
- Barber leads at 0.67G
- Road America is smoothest at 0.25G

#### 2. Maximum Speed
Shows peak speeds achieved at each track.
- **Higher = More speed-oriented layout**
- VIR highest at 135.1 mph
- Sonoma lowest at 119.8 mph (elevation limited)

#### 3. Braking Intensity
Shows how much hard braking each track demands.
- **Higher = More intense braking zones**
- Sebring highest at 1.35%
- Road America lowest at 0.38%

---

### Summary Table

A comprehensive table showing all key metrics in one view:

| Column | What It Means |
|--------|---------------|
| Track | Track name |
| Location | Geographic location |
| Max Lateral G | Technical demand (higher = more technical) |
| Hard Brake % | Braking intensity (higher = more demanding) |
| Max Speed | Top speed achieved at track |
| Setup Philosophy | Recommended driving approach |

**Clickable Rows:** Click any row to see full track details

---

## Track Characteristics Summary

### Barber Motorsports Park
- 🎯 **Technical precision required**
- Max Lateral: 0.67G (highest)
- Avg Speed: 80.1 mph (fastest despite technical nature)
- Characteristic: Elevation changes, tight corners
- Setup: Precision & Modulation

### Circuit of the Americas
- 🏎️ **High-speed F1-grade circuit**
- Max Speed: 132.8 mph (second-highest)
- Moderate lateral loads from flowing corners
- Characteristic: Long straights, mixed corners
- Setup: Speed Management

### Road America
- 🌊 **Smooth and flowing**
- Max Lateral: 0.25G (lowest)
- Hard Braking: 0.38% (lowest)
- Characteristic: Fast, smooth corners
- Setup: Mid-Corner Speed

### Sebring International
- 🏛️ **Historic and demanding**
- Hard Braking: 1.35% (highest)
- Surface irregularities require adaptation
- Characteristic: Bumpy, endurance layout
- Setup: Durability & Adaptation

### Sonoma Raceway
- ⛰️ **Elevation-dominated**
- Max Long G: 0.15G (lowest speed)
- Avg Throttle: 34.0% (most conservative)
- Characteristic: Elevation changes, technical
- Setup: Modulation & Precision

### Virginia International Raceway
- 🎪 **High-grip playground**
- Max Speed: 135.1 mph (highest)
- High driver confidence enables aggression
- Characteristic: Smooth, premium surface
- Setup: Aggressive Exploitation

---

## Data Quality & Validation

### Data Sources
- **Real telemetry** from 2025 GR86 Cup Series races
- **Throttle samples:** 17.7M+
- **Brake samples:** 35M+
- **Coverage:** R1 and R2 sessions across all 6 tracks
- **Confidence Level:** HIGH

### Metrics Explained

**Max Lateral G (Acceleration)**
- Measured from accelerometers (accy_can in CAN-bus data)
- Indicates corner severity and grip demands
- Higher = more technical, tighter corners

**Max Longitudinal G (Acceleration)**
- Measured from accelerometers (accx_can in CAN-bus data)
- Indicates straight-line speed capability
- Higher = longer straights, more acceleration zones

**Hard Braking Percentage**
- Calculated from brake pressure sensor (pbrake_r)
- Events above 50% of max brake pressure
- Higher = more demanding braking zones

**Average Speed & Max Speed**
- Calculated from GPS/wheel speed data
- Average: typical pace during lap
- Max: peak speed achieved at track

**Average Throttle Position**
- Measured from pedal position sensor (aps)
- 0-100% throttle application
- Higher = more aggressive driving style

---

## Tips for Using the Dashboard

### For Drivers
1. **Find your track's characteristics** - Understand what's expected
2. **Check the setup philosophy** - Guides your vehicle setup decisions
3. **Read performance implications** - Technical guidance from data
4. **Compare to other tracks** - See how your track ranks

### For Engineers
1. **Use comparative charts** - See where your track ranks
2. **Check setup recommendations** - Data-backed guidance
3. **Compare suspension needs** - Lateral G tells you how stiff to go
4. **Brake system planning** - Hard braking % shows demands

### For Analysts
1. **Review the summary table** - All metrics at a glance
2. **Check data source notes** - Understand confidence levels
3. **Cross-reference documentation** - See TRACK_TELEMETRY_ANALYSIS.md for details
4. **Validate against your data** - Compare with your own telemetry

---

## File Locations

```
/mnt/e/A/Carrace/
├── dashboard/
│   ├── track_telemetry_dashboard.html      ← Standalone HTML (recommended)
│   ├── streamlit_app.py                    ← Streamlit version
│   ├── pages/
│   │   └── track_telemetry.py             ← Streamlit page source
│   └── TRACK_TELEMETRY_GUIDE.md           ← This file
├── docs/
│   ├── TRACK_TELEMETRY_ANALYSIS.md        ← Detailed telemetry analysis
│   └── TELEMETRY_VALIDATION_SUMMARY.md    ← Data validation report
└── processed/
    ├── track_characteristics_validated.csv ← Summary CSV
    ├── telemetry_track_summary_R1.csv      ← Race summary
    └── telemetry_track_speed_mph.csv       ← Speed metrics
```

---

## Troubleshooting

### HTML Dashboard Won't Load?
- Make sure you have a modern web browser
- Try a different browser (Chrome, Firefox, Safari, Edge)
- Check that JavaScript is enabled

### HTML Dashboard Won't Open?
- Try right-clicking the file → Open With → [Your Browser]
- On Mac: `open track_telemetry_dashboard.html`
- On Linux: `xdg-open track_telemetry_dashboard.html`

### Streamlit Dashboard Issues?

**Error: "No module named streamlit"**
```bash
pip install streamlit pandas plotly
```

**Error: "Track telemetry page not found"**
- Make sure you're in the right directory: `/mnt/e/A/Carrace`
- Check that `dashboard/pages/track_telemetry.py` exists

**Dashboard runs but looks different**
- This is normal - Streamlit styling varies by version
- Try `pip install --upgrade streamlit`

---

## Recommended Workflow

1. **Start with HTML Dashboard**
   - Quick visual exploration
   - Fast loading, no setup needed
   - Click tracks to see details

2. **Dive into Documentation**
   - Read `TRACK_TELEMETRY_ANALYSIS.md`
   - Check specific track details
   - Review performance implications

3. **Validate with Streamlit**
   - More integrated with full analytics
   - Compare drivers across tracks
   - Access race-specific data

4. **Reference CSV Data**
   - Use spreadsheet analysis tools
   - Create custom reports
   - Integrate with your own tools

---

## Contact & Feedback

For questions or improvements to the dashboard:
- Review the source files in `dashboard/`
- Check documentation in `docs/`
- See telemetry data in `processed/`

---

*Last Updated: October 24, 2025*
*Data Source: 2025 GR86 Cup Series Telemetry*
*Dashboard Version: 1.0*
