const QUALITY_CATEGORY_META = Object.freeze({
    excellent: { label: 'Excellent', emoji: '🟢', color: '#27ae60', range: '85+' },
    good: { label: 'Good', emoji: '🔵', color: '#3498db', range: '70-84' },
    average: { label: 'Average', emoji: '🟠', color: '#f39c12', range: '55-69' },
    mistake: { label: 'Mistake', emoji: '🔴', color: '#e74c3c', range: '35-54' },
    critical_error: { label: 'Critical', emoji: '🔴🔴', color: '#c0392b', range: '<35' }
});

function safeToFixed(value, digits = 1, fallback = '--') {
    return Number.isFinite(value) ? value.toFixed(digits) : fallback;
}

function safeNumber(value, fallback = '--') {
    return Number.isFinite(value) ? value : fallback;
}

function formatDriverLabel(analysis) {
    return `${analysis.driver_id} - ${analysis.track} (R${analysis.race})`;
}

function getCategoryColor(category, fallback = '#95a5a6') {
    return QUALITY_CATEGORY_META[category]?.color ?? fallback;
}

function getCategoryEmoji(category, fallback = '⚪') {
    return QUALITY_CATEGORY_META[category]?.emoji ?? fallback;
}

function getCategoryLabel(category, fallback = 'Unknown') {
    return QUALITY_CATEGORY_META[category]?.label ?? fallback;
}

function populateSelect(selectEl, items, options = {}) {
    const {
        getOptionValue = (_, index) => String(index),
        getOptionLabel = (item) => String(item),
        onChange,
        defaultIndex = 0
    } = options;

    if (!(selectEl instanceof HTMLSelectElement)) {
        throw new Error('populateSelect: selectEl must be a <select> element');
    }

    selectEl.innerHTML = '';

    const fragment = document.createDocumentFragment();
    items.forEach((item, index) => {
        const option = document.createElement('option');
        option.value = String(getOptionValue(item, index));
        option.textContent = getOptionLabel(item, index);
        fragment.appendChild(option);
    });
    selectEl.appendChild(fragment);

    if (items.length > 0 && defaultIndex != null && defaultIndex >= 0 && defaultIndex < items.length) {
        const defaultValue = getOptionValue(items[defaultIndex], defaultIndex);
        selectEl.value = String(defaultValue);
    }

    if (typeof onChange === 'function') {
        selectEl.onchange = (event) => {
            const select = event.target;
            const idx = select.selectedIndex;
            const selectedItem = items[idx];
            const value = select.value;
            onChange(selectedItem, idx, value);
        };
    }
}

function renderInlineMessage(targetEl, { title, message, tone = 'info' }) {
    const toneColor = {
        info: '#3498db',
        warning: '#f39c12',
        danger: '#e74c3c'
    }[tone] ?? '#3498db';

    targetEl.innerHTML = `
        <div style="
            background: #ffffff;
            border-left: 4px solid ${toneColor};
            padding: 20px;
            border-radius: 8px;
            box-shadow: 0 5px 15px rgba(0, 0, 0, 0.08);
            text-align: center;
            color: var(--text-muted);
        ">
            <p style="font-weight: 700; color: ${toneColor}; margin-bottom: 8px;">${title}</p>
            <p style="font-size: 0.95rem;">${message}</p>
        </div>
    `;
}

function percentDifference(maxValue, minValue, fallback = '--') {
    if (!Number.isFinite(maxValue) || !Number.isFinite(minValue) || maxValue === 0) {
        return fallback;
    }
    const diff = ((maxValue - minValue) / maxValue) * 100;
    return diff;
}

export {
    QUALITY_CATEGORY_META,
    formatDriverLabel,
    getCategoryColor,
    getCategoryEmoji,
    getCategoryLabel,
    percentDifference,
    populateSelect,
    renderInlineMessage,
    safeNumber,
    safeToFixed
};
