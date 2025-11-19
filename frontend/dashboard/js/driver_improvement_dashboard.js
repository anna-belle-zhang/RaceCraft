import { loadDriverAnalysisData } from './analysis_data_loader.js';
import {
    QUALITY_CATEGORY_META,
    formatDriverLabel,
    getCategoryColor,
    populateSelect,
    percentDifference,
    renderInlineMessage,
    safeToFixed
} from './dashboard_common.js';

class DriverImprovementDashboard {
    constructor() {
        this.analyses = [];
        this.elements = {
            driverSelect: document.getElementById('driverSelect'),
            content: document.getElementById('content')
        };
    }

    init() {
        try {
            this.analyses = loadDriverAnalysisData();
            this.setupDriverSelect();

            if (this.analyses.length > 0) {
                this.renderAnalysis(this.analyses[0]);
            }
        } catch (error) {
            console.error('DriverImprovementDashboard:init', error);
            renderInlineMessage(this.elements.content, {
                title: '⚠️ Unable to load driver analysis',
                message: error.message,
                tone: 'danger'
            });
        }
    }

    setupDriverSelect() {
        populateSelect(this.elements.driverSelect, this.analyses, {
            getOptionLabel: formatDriverLabel,
            onChange: (analysis) => {
                if (analysis) {
                    this.renderAnalysis(analysis);
                }
            }
        });
    }

    renderAnalysis(analysis) {
        const { content } = this.elements;
        const moments = Array.isArray(analysis.moments) ? analysis.moments : [];

        if (moments.length === 0) {
            renderInlineMessage(content, {
                title: 'No lap data available',
                message: 'We could not find lap moments for this driver session.',
                tone: 'warning'
            });
            return;
        }

        const categorySummary = this.buildCategorySummary(moments);

        content.innerHTML = `
            <div class="dashboard-grid">
                <div class="card">
                    <h2>📊 Performance Overview</h2>
                    <div class="stats-grid">
                        ${this.renderStat('Avg Quality', `${safeToFixed(analysis.avg_quality_score, 1)}`)}
                        ${this.renderStat('Best Lap', `${safeToFixed(analysis.best_quality_score, 1)}`)}
                        ${this.renderStat('Total Laps', `${analysis.total_laps}`)}
                        ${this.renderStat('Driver Level', `${analysis.driver_level}`)}
                    </div>
                    <h3 style="margin-top: 20px; margin-bottom: 10px; font-size: 1em;">Lap Quality Distribution</h3>
                    <div class="stats-grid">
                        ${this.renderDistributionStat('✓ Excellent', categorySummary.excellent)}
                        ${this.renderDistributionStat('👍 Good', categorySummary.good)}
                        ${this.renderDistributionStat('⚖️ Average', categorySummary.average)}
                        ${this.renderDistributionStat('⚠️ Mistake', categorySummary.mistake)}
                        ${this.renderDistributionStat('⛔ Critical', categorySummary.critical_error)}
                    </div>
                    <div id="lapQualityChart"></div>
                    <div class="legend">
                        ${Object.entries(QUALITY_CATEGORY_META).map(([key, meta]) => `
                            <div class="legend-item">
                                <div class="legend-color" style="background:${meta.color};"></div>
                                <span>${meta.emoji} ${meta.label} (${meta.range})</span>
                            </div>
                        `).join('')}
                    </div>
                    <div class="lap-quality" id="lapQualityGrid"></div>
                </div>
                <div class="card">
                    <h2>🧠 Improvement Opportunities</h2>
                    <p style="color: var(--text-muted); font-size: 0.95rem; margin-bottom: 12px;">
                        Focus on the highest severity items first to close the gap to your best laps.
                    </p>
                    <div id="suggestionsContainer" class="suggestions"></div>
                </div>
                <div class="card">
                    <h2>🏁 Lap Comparison</h2>
                    <div class="comparison">
                        <div class="comparison-card best" id="bestLapCard"></div>
                        <div class="comparison-card worst" id="worstLapCard"></div>
                    </div>
                    <div class="improvement-potential">
                        <h3>Improvement Potential</h3>
                        <div class="improvement-percentage" id="improvementPercentage">--</div>
                        <p style="font-size: 0.9rem; margin-top: 6px;">
                            Gap between your best and worst lap quality in this session.
                        </p>
                    </div>
                </div>
            </div>
        `;

        this.renderLapQualityChart(moments);
        this.renderLapQualityGrid(moments);
        this.renderSuggestions(analysis);
        this.renderComparison(moments);
    }

    renderStat(label, value) {
        return `
            <div class="stat-item">
                <div class="stat-label">${label}</div>
                <div class="stat-value">${value}</div>
            </div>
        `;
    }

    renderDistributionStat(label, count) {
        return `
            <div class="stat-item">
                <div class="stat-label">${label}</div>
                <div class="stat-value">${count}</div>
            </div>
        `;
    }

    buildCategorySummary(moments) {
        return moments.reduce((summary, moment) => {
            const key = moment.category;
            summary[key] = (summary[key] ?? 0) + 1;
            return summary;
        }, {
            excellent: 0,
            good: 0,
            average: 0,
            mistake: 0,
            critical_error: 0
        });
    }

    renderLapQualityChart(moments) {
        const plotly = window.Plotly;
        if (!plotly) {
            console.warn('Plotly library is missing.');
            return;
        }

        const containerId = 'lapQualityChart';
        const container = document.getElementById(containerId);
        if (!container) {
            return;
        }

        const lapLabels = moments.map((m) => `Lap ${m.lap_number}`);
        const scores = moments.map((m) => m.score);
        const colors = moments.map((m) => getCategoryColor(m.category));

        const data = [{
            x: lapLabels,
            y: scores,
            type: 'bar',
            marker: { color: colors },
            hovertemplate: '<b>%{x}</b><br>Quality: %{y:.1f}/100<extra></extra>'
        }];

        const layout = {
            xaxis: { title: 'Lap' },
            yaxis: { title: 'Quality Score (0-100)' },
            height: 300,
            margin: { l: 60, r: 30, t: 10, b: 50 },
            bargap: 0.3
        };

        plotly.newPlot(containerId, data, layout, { responsive: true });
    }

    renderLapQualityGrid(moments) {
        const container = document.getElementById('lapQualityGrid');
        if (!container) {
            return;
        }

        container.innerHTML = moments.map((moment) => `
            <div class="lap-bubble ${moment.category}"
                 title="Lap ${moment.lap_number}: ${safeToFixed(moment.score, 1)} (${moment.category}${moment.moment_type ? ' - ' + moment.moment_type : ''})">
                ${moment.lap_number}
            </div>
        `).join('');
    }

    renderSuggestions(analysis) {
        const container = document.getElementById('suggestionsContainer');
        if (!container) {
            return;
        }

        const suggestions = Array.isArray(analysis.suggestions) ? analysis.suggestions : [];
        if (suggestions.length === 0) {
            container.innerHTML = `
                <p style="color: var(--success); text-align: center; padding: 18px;">
                    ✓ No major issues detected — keep pushing!
                </p>
            `;
            return;
        }

        container.innerHTML = suggestions.slice(0, 3).map((suggestion) => `
            <div class="suggestion-item">
                <div class="suggestion-type">${suggestion.type} [${suggestion.severity.toUpperCase()}]</div>
                <div class="suggestion-issue">${suggestion.issue}</div>
                <div class="suggestion-advice">💡 ${suggestion.suggestion}</div>
            </div>
        `).join('');
    }

    renderComparison(moments) {
        const best = moments.reduce((prev, current) => current.score > prev.score ? current : prev, moments[0]);
        const worst = moments.reduce((prev, current) => current.score < prev.score ? current : prev, moments[0]);

        const bestCard = document.getElementById('bestLapCard');
        const worstCard = document.getElementById('worstLapCard');
        const improvementEl = document.getElementById('improvementPercentage');

        if (bestCard) {
            bestCard.innerHTML = this.buildLapComparisonMarkup('🏆 Best Lap', best);
        }

        if (worstCard) {
            worstCard.innerHTML = this.buildLapComparisonMarkup('📉 Worst Lap', worst);
        }

        if (improvementEl) {
            const improvement = percentDifference(best.score, worst.score);
            improvementEl.textContent = Number.isFinite(improvement)
                ? `${safeToFixed(improvement, 1)}%`
                : '--';
        }
    }

    buildLapComparisonMarkup(title, moment) {
        return `
            <div class="comparison-title">${title} (#${moment.lap_number})</div>
            ${this.buildComparisonMetric('Quality', `${safeToFixed(moment.score, 1)}/100`)}
            ${this.buildComparisonMetric('Duration', `${safeToFixed(moment.lap_duration, 2)}s`)}
            ${this.buildComparisonMetric('Throttle', `${safeToFixed(moment.throttle_mean, 1)}%`)}
            ${this.buildComparisonMetric('Brake', `${safeToFixed(moment.brake_max, 1)}%`)}
            ${this.buildComparisonMetric('Speed', `${safeToFixed(moment.speed_max, 1)} km/h`)}
        `;
    }

    buildComparisonMetric(label, value) {
        return `
            <div class="comparison-metric">
                <span class="metric-label">${label}:</span>
                <span class="metric-value">${value}</span>
            </div>
        `;
    }
}

document.addEventListener('DOMContentLoaded', () => {
    const dashboard = new DriverImprovementDashboard();
    dashboard.init();
});
