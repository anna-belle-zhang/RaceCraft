import { getUniqueDriverSessions, loadDriverAnalysisData } from './analysis_data_loader.js';
import {
    QUALITY_CATEGORY_META,
    formatDriverLabel,
    getCategoryColor,
    getCategoryEmoji,
    populateSelect,
    renderInlineMessage,
    safeToFixed
} from './dashboard_common.js';

class TrackPositionReplay {
    constructor() {
        this.analyses = [];
        this.sessions = [];
        this.currentAnalysis = null;
        this.elements = {
            driverSelect: document.getElementById('driverSelect'),
            lapSelect: document.getElementById('lapSelect'),
            content: document.getElementById('replayContent')
        };
    }

    init() {
        try {
            this.analyses = loadDriverAnalysisData();
            this.sessions = getUniqueDriverSessions(this.analyses);

            if (this.sessions.length === 0) {
                renderInlineMessage(this.elements.content, {
                    title: 'No sessions found',
                    message: 'Upload driver analysis data to explore track replays.',
                    tone: 'warning'
                });
                return;
            }

            this.setupDriverSelect();
        } catch (error) {
            console.error('TrackPositionReplay:init', error);
            renderInlineMessage(this.elements.content, {
                title: '⚠️ Unable to load replay data',
                message: error.message,
                tone: 'danger'
            });
        }
    }

    setupDriverSelect() {
        populateSelect(this.elements.driverSelect, this.sessions, {
            getOptionValue: (session) => String(session.index),
            getOptionLabel: (session) => formatDriverLabel(session.analysis),
            onChange: (session) => {
                if (!session?.analysis) {
                    return;
                }
                this.currentAnalysis = session.analysis;
                this.populateLapSelect(session.analysis);
            }
        });

        const initialSession = this.sessions[0];
        if (initialSession?.analysis) {
            this.currentAnalysis = initialSession.analysis;
            this.populateLapSelect(initialSession.analysis);
        }
    }

    populateLapSelect(analysis) {
        const moments = Array.isArray(analysis.moments) ? analysis.moments : [];
        if (moments.length === 0) {
            renderInlineMessage(this.elements.content, {
                title: 'No lap data',
                message: 'This session does not contain lap-level telemetry.',
                tone: 'warning'
            });
            return;
        }

        populateSelect(this.elements.lapSelect, moments, {
            getOptionValue: (moment) => String(moment.lap_number),
            getOptionLabel: (moment) => {
                const emoji = getCategoryEmoji(moment.category);
                return `Lap ${moment.lap_number} - ${emoji} ${moment.category} (${safeToFixed(moment.score, 1)}/100)`;
            },
            onChange: (moment) => {
                if (moment) {
                    this.renderLap(moment);
                }
            }
        });

        this.renderLap(moments[0]);
    }

    renderLap(moment) {
        if (!this.currentAnalysis) {
            return;
        }

        if (!moment) {
            renderInlineMessage(this.elements.content, {
                title: 'Lap data missing',
                message: 'Pick a lap with valid telemetry information.',
                tone: 'warning'
            });
            return;
        }

        this.elements.content.innerHTML = this.buildLapMarkup(this.currentAnalysis, moment);
        this.renderTrackVisualization(this.currentAnalysis.track);
        this.renderTelemetryTrace(moment);
    }

    buildLapMarkup(analysis, moment) {
        const bestLap = analysis.moments.reduce(
            (best, current) => current.score > best.score ? current : best,
            analysis.moments[0]
        );

        return `
            <div class="info-grid">
                ${this.buildLapPerformanceCard(moment)}
                ${this.buildTelemetrySummaryCard(moment)}
                ${this.buildIssuesCard(moment)}
            </div>
            <div class="chart-container">
                <h3>🗺️ Track Position Map</h3>
                <p style="color: var(--text-muted); font-size: 0.9rem; margin-bottom: 12px;">
                    Visualize where lap quality changed across the circuit.
                </p>
                <div class="track-map-container" id="trackMap"></div>
                <div class="legend">
                    ${Object.entries(QUALITY_CATEGORY_META).map(([key, meta]) => `
                        <div class="legend-item">
                            <div class="legend-color ${key.replace('_', '-')}"></div>
                            <span>${meta.label} (${meta.range})</span>
                        </div>
                    `).join('')}
                </div>
            </div>
            <div class="chart-container">
                <h3>📈 Telemetry Trace Over Lap Time</h3>
                <div id="telemetryTrace" style="height: 350px;"></div>
            </div>
            <div class="chart-container">
                <h3>🎯 What You Should Do Better</h3>
                ${this.buildSuggestionBox(moment, bestLap)}
            </div>
            <div class="chart-container">
                <h3>📍 Corners & Track Sections Analysis</h3>
                ${this.buildCornerAnalysis(moment)}
            </div>
        `;
    }

    buildLapPerformanceCard(moment) {
        return `
            <div class="info-card">
                <h3>📊 Lap Performance</h3>
                ${this.buildInfoRow('Lap Number', moment.lap_number)}
                ${this.buildInfoRow('Quality Score', `${safeToFixed(moment.score, 1)}/100`)}
                ${this.buildInfoRow('Category', moment.category.toUpperCase())}
                ${this.buildInfoRow('Duration', `${safeToFixed(moment.lap_duration, 2)}s`)}
            </div>
        `;
    }

    buildTelemetrySummaryCard(moment) {
        return `
            <div class="info-card">
                <h3>⚙️ Telemetry Summary</h3>
                ${this.buildInfoRow('Max Speed', `${safeToFixed(moment.speed_max, 1)} km/h`)}
                ${this.buildInfoRow('Throttle Avg', `${safeToFixed(moment.throttle_mean, 1)}%`)}
                ${this.buildInfoRow('Brake Max', `${safeToFixed(moment.brake_max, 1)}%`)}
                ${this.buildInfoRow('Lateral G', `${safeToFixed(moment.lateral_g, 3)}g`)}
            </div>
        `;
    }

    buildIssuesCard(moment) {
        const issues = [
            moment.brake_fade ? this.buildInfoRow('🛑 Brake Fade', 'YES') : null,
            moment.throttle_spike ? this.buildInfoRow('⚡ Throttle Spike', 'YES') : null,
            moment.rpm_drop ? this.buildInfoRow('⚙️ RPM Drop', 'YES') : null
        ].filter(Boolean);

        const baseContent = issues.length > 0
            ? issues.join('')
            : this.buildInfoRow('Status', '✅ Clean Lap');

        return `
            <div class="info-card">
                <h3>🚨 Issues Detected</h3>
                ${baseContent}
            </div>
        `;
    }

    buildSuggestionBox(moment, bestLap) {
        const sections = [];

        if (moment.brake_fade) {
            sections.push('• <strong>Brake Fade Detected:</strong> Apply pressure more progressively and stagger heavy braking zones to protect pedal feel.');
        }
        if (moment.throttle_spike) {
            sections.push('• <strong>Throttle Spike:</strong> Smooth, progressive throttle input improves traction on corner exit.');
        }
        if (moment.rpm_drop) {
            sections.push('• <strong>RPM Drop:</strong> Refine downshift timing and rev-matching to keep the engine in the power band.');
        }

        if (bestLap && bestLap.lap_number !== moment.lap_number && bestLap.score > moment.score + 5) {
            const delta = bestLap.score - moment.score;
            const speedDelta = safeToFixed(bestLap.speed_max - moment.speed_max, 1);
            const throttleDelta = safeToFixed(Math.abs(bestLap.throttle_mean - moment.throttle_mean), 1);

            let comparisonLine = `Your best lap (Lap ${bestLap.lap_number}) scored ${safeToFixed(delta, 1)} points higher.`;
            if (Number.isFinite(bestLap.speed_max) && Number.isFinite(moment.speed_max) && Number(bestLap.speed_max - moment.speed_max) > 2) {
                comparisonLine += ` Peak speed was ${speedDelta} km/h higher.`;
            }
            if (Number.isFinite(bestLap.throttle_mean) && Number.isFinite(moment.throttle_mean) && Math.abs(bestLap.throttle_mean - moment.throttle_mean) > 5) {
                comparisonLine += ` Aim for about ${throttleDelta}% more throttle consistency.`;
            }
            sections.push(comparisonLine);
        }

        if (sections.length === 0) {
            sections.push('Solid lap. Compare throttle traces to find micro improvements.');
        }

        return `
            <div class="suggestion-box">
                <strong>Analysis:</strong><br>
                ${sections.join('<br>')}
            </div>
        `;
    }

    buildCornerAnalysis(moment) {
        return `
            <div class="corner-analysis">
                ${this.buildCornerCard('🔹 Acceleration Phase', [
                    this.buildCornerMetric('Throttle', `${safeToFixed(moment.throttle_mean, 1)}%`),
                    this.buildCornerMetric('Speed Build', `${safeToFixed(moment.speed_max, 0)} km/h`)
                ], 'Earlier throttle application builds exit speed.')}
                ${this.buildCornerCard('🔸 Braking Phase', [
                    this.buildCornerMetric('Brake Max', `${safeToFixed(moment.brake_max, 1)}%`),
                    this.buildCornerMetric('Duration', `${safeToFixed(moment.lap_duration * 0.25, 2)}s (est)`)
                ], 'Release the brake gradually into turn-in to keep the front loaded.')}
                ${this.buildCornerCard('🔶 Cornering Phase', [
                    this.buildCornerMetric('Lateral G', `${safeToFixed(moment.lateral_g, 3)}g`),
                    this.buildCornerMetric('Consistency', moment.lateral_g > 0.15 ? '🟢 Aggressive' : '🟡 Cautious')
                ], moment.lateral_g > 0.15
                    ? 'You are pushing hard—maintain this aggression exiting onto straights.'
                    : 'There is more grip available—carry additional speed mid-corner.')}
            </div>
        `;
    }

    buildCornerCard(title, metrics, tip) {
        return `
            <div class="corner-card">
                <div class="corner-name">${title}</div>
                <div class="corner-metrics">
                    ${metrics.join('')}
                </div>
                <div class="suggestion-box">
                    <strong>💡 Tip:</strong> ${tip}
                </div>
            </div>
        `;
    }

    buildCornerMetric(label, value) {
        return `
            <div class="corner-metrics-item">
                <span>${label}:</span>
                <span>${value}</span>
            </div>
        `;
    }

    buildInfoRow(label, value) {
        return `
            <div class="info-row">
                <span class="info-label">${label}:</span>
                <span class="info-value">${value}</span>
            </div>
        `;
    }

    renderTrackVisualization(trackName) {
        const plotly = window.Plotly;
        if (!plotly) {
            console.warn('Plotly library not available.');
            return;
        }

        const getTrackMapFn = window.getTrackMap || ((name) => window.TRACK_MAPS?.[name]);
        if (!getTrackMapFn) {
            this.showTrackMapError('Track maps helper not loaded.');
            return;
        }

        const trackData = getTrackMapFn(trackName);
        if (!trackData || !Array.isArray(trackData.points)) {
            this.showTrackMapError(`Track map not found for ${trackName}`);
            return;
        }

        const normalizeFn = window.normalizeTrackCoordinates || this.basicNormalizeCoordinates;
        const detectFn = window.detectCorners || this.basicDetectCorners;

        const normalizedPoints = normalizeFn.call(window, trackData.points);
        const corners = detectFn.call(window, trackData.points);

        const trackX = normalizedPoints.map((point) => point.x);
        const trackY = normalizedPoints.map((point) => point.y);

        const data = [
            {
                x: trackX,
                y: trackY,
                mode: 'lines',
                type: 'scatter',
                name: 'Track Layout',
                line: { color: '#333333', width: 2 },
                hovertemplate: '<b>Track Position</b><br>X: %{x:.1f}<br>Y: %{y:.1f}<extra></extra>'
            }
        ];

        if (Array.isArray(corners) && corners.length > 0) {
            data.push({
                x: corners.map((corner) => corner.x),
                y: corners.map((corner) => corner.y),
                mode: 'markers',
                type: 'scatter',
                name: 'Detected Corners',
                marker: {
                    size: corners.map((corner) => Math.max(8, corner.severity / 5)),
                    color: corners.map((corner) => corner.severity),
                    colorscale: 'Reds',
                    showscale: true,
                    colorbar: {
                        title: 'Corner<br>Severity',
                        thickness: 15,
                        len: 0.7
                    },
                    line: { color: '#ffffff', width: 1 }
                },
                hovertemplate: '<b>Corner</b><br>Severity: %{marker.color:.0f}%<br>X: %{x:.1f}<br>Y: %{y:.1f}<extra></extra>'
            });
        }

        const mapTypeLabel = trackData.type === 'real_gps' ? '📍 REAL GPS' : '🗺️ SYNTHETIC';
        const pointCount = trackData.points.length;

        const layout = {
            title: `${mapTypeLabel} - ${trackName} Track Layout (${pointCount} data points)`,
            xaxis: {
                title: trackData.type === 'real_gps' ? 'Longitude (normalized)' : 'Lateral Position',
                showgrid: true,
                gridwidth: 1,
                gridcolor: '#eeeeee'
            },
            yaxis: {
                title: trackData.type === 'real_gps' ? 'Latitude (normalized)' : 'Lap Progression',
                showgrid: true,
                gridwidth: 1,
                gridcolor: '#eeeeee'
            },
            height: 600,
            hovermode: 'closest',
            margin: { l: 80, r: 80, t: 100, b: 80 }
        };

        plotly.newPlot('trackMap', data, layout, { responsive: true });
    }

    showTrackMapError(message) {
        const target = document.getElementById('trackMap');
        if (target) {
            target.innerHTML = `
                <div style="padding: 20px; color: #e74c3c;">
                    <strong>Error:</strong> ${message}
                </div>
            `;
        }
    }

    basicNormalizeCoordinates(points) {
        if (!Array.isArray(points) || points.length === 0) {
            return [];
        }

        const extract = (point) => {
            if (typeof point.lon === 'number' && typeof point.lat === 'number') {
                return { x: point.lon, y: point.lat };
            }
            if (typeof point.x === 'number' && typeof point.y === 'number') {
                return { x: point.x, y: point.y };
            }
            return { x: 0, y: 0 };
        };

        const values = points.map(extract);
        const xs = values.map((value) => value.x);
        const ys = values.map((value) => value.y);

        const minX = Math.min(...xs);
        const maxX = Math.max(...xs);
        const minY = Math.min(...ys);
        const maxY = Math.max(...ys);

        const rangeX = maxX - minX || 1;
        const rangeY = maxY - minY || 1;

        return values.map((value) => ({
            x: ((value.x - minX) / rangeX) * 2 - 1,
            y: ((value.y - minY) / rangeY) * 2 - 1
        }));
    }

    basicDetectCorners(points) {
        if (!Array.isArray(points) || points.length < 3) {
            return [];
        }

        const normalized = this.basicNormalizeCoordinates(points);
        const corners = [];
        const sampleStep = Math.max(2, Math.floor(normalized.length / 120));

        for (let i = sampleStep; i < normalized.length - sampleStep; i += sampleStep) {
            const prev = normalized[i - sampleStep];
            const current = normalized[i];
            const next = normalized[i + sampleStep];

            const angle = this.calculateAngle(prev, current, next);
            const severity = Math.min(100, Math.abs(angle) * 180 / Math.PI);

            if (severity > 10) {
                corners.push({
                    x: current.x,
                    y: current.y,
                    severity
                });
            }
        }

        return corners.slice(0, 40);
    }

    calculateAngle(a, b, c) {
        const ab = { x: b.x - a.x, y: b.y - a.y };
        const bc = { x: c.x - b.x, y: c.y - b.y };

        const dot = ab.x * bc.x + ab.y * bc.y;
        const magAB = Math.sqrt(ab.x ** 2 + ab.y ** 2) || 1;
        const magBC = Math.sqrt(bc.x ** 2 + bc.y ** 2) || 1;

        return Math.acos(Math.min(1, Math.max(-1, dot / (magAB * magBC))));
    }

    renderTelemetryTrace(moment) {
        const plotly = window.Plotly;
        if (!plotly) {
            return;
        }

        const lapTime = Number(moment.lap_duration) || 0;
        const points = [];
        for (let i = 0; i <= 100; i += 10) {
            points.push((lapTime * i / 100).toFixed(2));
        }

        const throttleBaseline = Number(moment.throttle_mean) || 0;
        const brakeBaseline = Number(moment.brake_max) || 0;

        const throttleTrace = [
            throttleBaseline * 0.6,
            throttleBaseline * 0.8,
            throttleBaseline * 1.0,
            throttleBaseline * 0.9,
            throttleBaseline * 0.7,
            throttleBaseline * 0.5,
            throttleBaseline * 0.4,
            throttleBaseline * 0.6,
            throttleBaseline * 0.95,
            throttleBaseline * 1.0,
            throttleBaseline * 0.8
        ];

        const brakeTrace = [
            brakeBaseline * 0.5,
            brakeBaseline * 0.8,
            brakeBaseline * 1.0,
            brakeBaseline * 0.6,
            brakeBaseline * 0.3,
            0,
            0,
            brakeBaseline * 0.7,
            brakeBaseline * 0.9,
            0,
            0
        ];

        plotly.newPlot('telemetryTrace', [
            {
                x: points,
                y: throttleTrace,
                name: 'Throttle %',
                type: 'scatter',
                mode: 'lines',
                line: { color: '#f39c12', width: 3 }
            },
            {
                x: points,
                y: brakeTrace,
                name: 'Brake %',
                type: 'scatter',
                mode: 'lines',
                line: { color: '#e74c3c', width: 3 }
            }
        ], {
            title: 'Estimated Telemetry Progression',
            xaxis: { title: 'Lap Time (seconds)' },
            yaxis: { title: 'Input (%)' },
            hovermode: 'x unified',
            height: 350
        }, { responsive: true });
    }
}

document.addEventListener('DOMContentLoaded', () => {
    const replay = new TrackPositionReplay();
    replay.init();
});
