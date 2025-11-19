function ensureBrowserContext() {
    if (typeof window === 'undefined') {
        throw new Error('Driver analysis data loader must run in a browser context.');
    }
}

function normalizeAnalysisRecord(record) {
    return record;
}

function loadDriverAnalysisData() {
    ensureBrowserContext();

    if (typeof window.DRIVER_ANALYSIS_DATA === 'undefined') {
        throw new Error('Analysis data not loaded: missing analysis_data.js');
    }

    const analyses = window.DRIVER_ANALYSIS_DATA;
    if (!Array.isArray(analyses) || analyses.length === 0) {
        throw new Error('Analysis data is empty or incorrectly formatted.');
    }

    return analyses.map(normalizeAnalysisRecord);
}

function getUniqueDriverSessions(analyses) {
    const sessions = [];
    const seen = new Set();

    analyses.forEach((analysis, index) => {
        const key = `${analysis.driver_id}-${analysis.track}-${analysis.race}`;
        if (!seen.has(key)) {
            seen.add(key);
            sessions.push({ analysis, index });
        }
    });

    return sessions;
}

export { getUniqueDriverSessions, loadDriverAnalysisData };
