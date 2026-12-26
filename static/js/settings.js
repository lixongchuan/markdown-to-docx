// 导出配置：默认值、localStorage 持久化与表单收集
const STORAGE_KEY = 'mdMasterExportSettings';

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
    show_bullets: '1',
    ordered_style: 'decimal',
    bold_list_as_heading: '1',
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
}

export function initSettingsPersistence() {
    let saved = {};
    try {
        saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}') || {};
    } catch (err) {
        saved = {};
    }
    applySettings({ ...DEFAULT_SETTINGS, ...saved });

    const modal = document.getElementById('settings-modal');
    if (!modal) return;
    // 任何控件变化都自动保存，刷新后仍保留
    modal.addEventListener('change', () => saveSettings());
}
