// 导出配置：默认值、localStorage 持久化、旧配置迁移与列表标记预览
const STORAGE_KEY = 'mdMasterExportSettings';

const ORDERED_VALUES = [
    'decimal', 'decimal_paren', 'paren_decimal',
    'chinese_dun', 'chinese_paren', 'chinese_hierarchy', 'circled',
];
const UNORDERED_VALUES = ['dot', 'hollow', 'square', 'none'];
const VALID_MARKERS = new Set(['auto', ...ORDERED_VALUES, ...UNORDERED_VALUES]);

export const DEFAULT_SETTINGS = {
    page_margin_top: '1.0',
    page_margin_bottom: '1.0',
    page_margin_left: '1.25',
    page_margin_right: '1.25',
    line_spacing: '1.25',
    orientation: 'PORTRAIT',
    indent_style: 'first_line_2',
    alignment: 'JUSTIFY',
    space_before: '0',
    space_after: '0',
    body_font: 'song',
    heading_font: 'hei',
    code_font: 'courier',
    font_size: '12',
    page_number: '1',
    list_marker: 'auto',
};

function idFor(key) {
    return 'set-' + key.replace(/_/g, '-');
}

export function collectSettings() {
    const result = {};
    document.querySelectorAll('#settings-modal [id^="set-"]').forEach((el) => {
        const key = el.id.slice(4).replace(/-/g, '_');
        if (el.type === 'checkbox') {
            result[key] = el.checked ? '1' : '0';
        } else {
            result[key] = el.value;
        }
    });
    return result;
}

function applySettings(values) {
    Object.entries(values).forEach(([key, value]) => {
        const el = document.getElementById(idFor(key));
        if (!el) return;
        if (el.type === 'checkbox') {
            el.checked = !['0', 'false', 'no', 'off', ''].includes(String(value).toLowerCase());
        } else {
            el.value = value;
        }
    });
}

/**
 * 迁移旧版 localStorage 配置：
 * - 旧 show_bullets=0  -> list_marker='none'
 * - 旧 ordered_style 非默认 -> list_marker=对应有序样式
 * - 其余 -> list_marker='auto'
 * 并删除旧字段 show_bullets / ordered_style / bold_list_as_heading
 */
function migrateLegacySettings(saved) {
    const next = (saved && typeof saved === 'object') ? { ...saved } : {};
    let changed = false;

    if (!VALID_MARKERS.has(next.list_marker)) {
        if ('show_bullets' in next || 'ordered_style' in next) {
            const showValue = String(next.show_bullets ?? '1').trim().toLowerCase();
            const bulletsHidden = ['0', 'false', 'no', 'off', ''].includes(showValue);
            const oldOrdered = String(next.ordered_style || 'decimal');
            if (bulletsHidden) {
                next.list_marker = 'none';
            } else if (ORDERED_VALUES.includes(oldOrdered) && oldOrdered !== 'decimal') {
                next.list_marker = oldOrdered;
            } else {
                next.list_marker = 'auto';
            }
        } else {
            next.list_marker = 'auto';
        }
        changed = true;
    }

    for (const legacyKey of ['show_bullets', 'ordered_style', 'bold_list_as_heading']) {
        if (legacyKey in next) {
            delete next[legacyKey];
            changed = true;
        }
    }

    const clean = {};
    for (const key of Object.keys(DEFAULT_SETTINGS)) {
        clean[key] = key in next ? String(next[key]) : DEFAULT_SETTINGS[key];
    }
    return { settings: clean, changed };
}

function renderListMarkerPreview() {
    const select = document.getElementById('set-list-marker');
    const box = document.getElementById('list-marker-preview');
    if (!select || !box) return;

    const value = select.value;
    const rows = [];
    const addRow = (marker, text, indent = 0) => {
        const row = document.createElement('div');
        row.className = 'marker-preview-row';
        row.style.paddingLeft = `${indent * 18}px`;

        const markerEl = document.createElement('span');
        markerEl.className = 'marker-preview-marker';
        markerEl.textContent = marker;

        const textEl = document.createElement('span');
        textEl.className = 'marker-preview-text';
        textEl.textContent = text;

        row.appendChild(markerEl);
        row.appendChild(textEl);
        rows.push(row);
    };

    const orderedSamples = {
        decimal: ['1.', '2.', '3.'],
        decimal_paren: ['1)', '2)', '3)'],
        paren_decimal: ['（1）', '（2）', '（3）'],
        chinese_dun: ['一、', '二、', '三、'],
        chinese_paren: ['（一）', '（二）', '（三）'],
        circled: ['①', '②', '③'],
    };
    const bulletSamples = { dot: '•', hollow: '◦', square: '▪', none: '' };

    if (value === 'auto') {
        addRow('1.', '有序列表项');
        addRow('2.', '有序列表项');
        addRow('•', '无序列表项');
    } else if (value === 'chinese_hierarchy') {
        addRow('一、', '一级列表项', 0);
        addRow('（一）', '二级列表项', 1);
        addRow('1.', '三级列表项', 2);
    } else if (orderedSamples[value]) {
        orderedSamples[value].forEach((marker) => addRow(marker, '列表项'));
    } else if (value in bulletSamples) {
        for (let i = 0; i < 3; i += 1) addRow(bulletSamples[value], '列表项');
    }

    box.replaceChildren(...rows);
}

export function saveSettings() {
    const data = collectSettings();
    try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
    } catch (err) {
        console.warn('保存导出配置失败:', err);
    }
    return data;
}

export function resetSettings() {
    try {
        localStorage.removeItem(STORAGE_KEY);
    } catch (err) {
        console.warn('清除导出配置失败:', err);
    }
    applySettings(DEFAULT_SETTINGS);
    renderListMarkerPreview();
}

export function initSettingsPersistence() {
    let saved = {};
    try {
        saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}') || {};
    } catch (err) {
        saved = {};
    }
    const { settings, changed } = migrateLegacySettings(saved);
    applySettings(settings);
    if (changed) {
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
        } catch (err) {
            // ignore storage errors
        }
    }
    renderListMarkerPreview();

    const modal = document.getElementById('settings-modal');
    if (!modal) return;
    // 任何控件变化都自动保存；列表标记变化时同步刷新预览
    modal.addEventListener('change', () => {
        saveSettings();
        renderListMarkerPreview();
    });
}
