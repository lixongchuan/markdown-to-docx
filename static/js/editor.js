import { showToast } from './ui.js';
import { collectSettings } from './settings.js';

let md;
const DRAFT_KEY = 'markdownMasterDraft';
const MAX_IMPORT_BYTES = 2 * 1024 * 1024;

export function initEditor() {
    const input = document.getElementById('markdown-input');
    const preview = document.getElementById('preview-pane');
    const formulaToggle = document.getElementById('formula-toggle');

    // 1. 检查依赖库是否加载
    if (typeof window.markdownit === 'undefined') {
        console.error('错误：markdown-it 库未加载。请检查网络或 index.html 中的 CDN 链接。');
        document.getElementById('preview-placeholder').innerHTML = '<p style="color:red">核心库加载失败，请刷新页面重试</p>';
        return;
    }

    // 2. 初始化 Markdown 解析器（关闭原始 HTML，避免预览区 XSS 与导出行为不一致）
    try {
        md = window.markdownit({
            html: false,
            linkify: true,
            typographer: true,
            breaks: false,
            highlight: highlightCode,
        });
    } catch (e) {
        console.error('Markdown-it 初始化失败:', e);
        return;
    }

    // 3. 恢复草稿或使用欢迎示例
    let initial = getInitialText();
    try {
        const saved = localStorage.getItem(DRAFT_KEY);
        if (saved !== null) initial = saved;
    } catch (err) {
        console.warn('读取草稿失败:', err);
    }
    input.value = initial;
    updatePreview();
    updateStats();

    // 4. 输入事件：防抖渲染 + 实时统计 + 草稿自动保存
    const debouncedRender = debounce(() => {
        updatePreview();
        saveDraft();
    }, 250);
    input.addEventListener('input', () => {
        updateStats();
        debouncedRender();
    });

    // 5. 公式开关
    if (formulaToggle) {
        formulaToggle.addEventListener('change', updatePreview);
    }

    // 6. 编辑区滚动同步到预览区（按比例）
    input.addEventListener('scroll', () => {
        const maxEditor = input.scrollHeight - input.clientHeight;
        const maxPreview = preview.scrollHeight - preview.clientHeight;
        if (maxEditor <= 0 || maxPreview <= 0) return;
        preview.scrollTop = (input.scrollTop / maxEditor) * maxPreview;
    }, { passive: true });

    // 7. 本地 .md 文件导入
    const importBtn = document.getElementById('import-btn');
    const fileInput = document.getElementById('md-file-input');
    if (importBtn && fileInput) {
        importBtn.addEventListener('click', () => fileInput.click());
        fileInput.addEventListener('change', () => handleImport(fileInput));
    }

    console.log('编辑器初始化成功！');
    return { input, preview };
}

function updatePreview() {
    const input = document.getElementById('markdown-input');
    const output = document.getElementById('preview-pane');

    if (!input || !output) return;
    const text = input.value;

    if (!text.trim()) {
        output.innerHTML = '<div id="preview-placeholder" class="placeholder"><p>在此实时预览渲染效果</p></div>';
        return;
    }

    try {
        output.innerHTML = md.render(text);
    } catch (e) {
        console.error('渲染错误:', e);
    }

    // 公式渲染 (MathJax)
    const formulaToggle = document.getElementById('formula-toggle');
    if (formulaToggle && formulaToggle.checked && window.MathJax && window.MathJax.typesetPromise) {
        window.MathJax.typesetPromise([output]).catch(err => console.log('MathJax 渲染中或报错:', err));
    }

    enhanceCodeBlocks(output);
}

function updateStats() {
    const input = document.getElementById('markdown-input');
    const el = document.getElementById('editor-stats');
    if (!input || !el) return;

    const text = input.value;
    const chars = text.length;
    const cjkCount = (text.match(/[\u3400-\u9fff]/g) || []).length;
    const latinWords = (text.replace(/[\u3400-\u9fff]/g, ' ').match(/[A-Za-z0-9_'-]+/g) || []).length;
    const words = cjkCount + latinWords;
    const reading = words > 0 ? Math.max(1, Math.ceil(words / 300)) : 0;
    el.textContent = words > 0
        ? `${words} 字 · ${chars} 字符 · 约 ${reading} 分钟`
        : '0 字';
}

function saveDraft() {
    const input = document.getElementById('markdown-input');
    if (!input) return;
    try {
        localStorage.setItem(DRAFT_KEY, input.value);
    } catch (err) {
        console.warn('自动保存草稿失败:', err);
    }
}

async function handleImport(fileInput) {
    const file = fileInput.files && fileInput.files[0];
    if (!file) return;
    if (file.size > MAX_IMPORT_BYTES) {
        showToast('文件过大（最多 2MB）', 'error');
        fileInput.value = '';
        return;
    }
    try {
        const text = await file.text();
        const input = document.getElementById('markdown-input');
        input.value = text;
        updatePreview();
        updateStats();
        saveDraft();
        showToast(`已导入 ${file.name}`, 'success');
    } catch (err) {
        showToast('导入失败：' + (err.message || '无法读取文件'), 'error');
    } finally {
        fileInput.value = '';
    }
}

// --- 导出功能 ---
export async function handleDownload() {
    const btn = document.getElementById('download-btn');
    const text = document.getElementById('markdown-input').value;

    if (!text.trim()) return showToast('内容为空', 'error');

    btn.classList.add('loading');
    btn.disabled = true;

    try {
        const formData = new URLSearchParams();
        formData.append('markdown', text);
        Object.entries(collectSettings()).forEach(([key, value]) => formData.append(key, value));

        const res = await fetch('/convert', {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: formData,
        });

        if (!res.ok) {
            let message = '导出失败';
            try {
                const json = await res.json();
                if (json && json.error) message = json.error;
            } catch (err) {
                // 非 JSON 错误响应，保留默认提示
            }
            throw new Error(message);
        }

        const blob = await res.blob();
        let filename = `Export_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '_')}.docx`;
        const disposition = res.headers.get('Content-Disposition') || '';
        const match = disposition.match(/filename\*?=(?:UTF-8'')?["']?([^;"']+)/i);
        if (match) {
            try {
                filename = decodeURIComponent(match[1]);
            } catch (err) {
                // 保留默认文件名
            }
        }

        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
        showToast('导出成功');
    } catch (err) {
        showToast(err.message || '导出失败', 'error');
    } finally {
        btn.classList.remove('loading');
        btn.disabled = false;
    }
}

export function handleClear() {
    const input = document.getElementById('markdown-input');
    input.value = '';
    try {
        localStorage.removeItem(DRAFT_KEY);
    } catch (err) {
        // ignore storage errors
    }
    updatePreview();
    updateStats();
    showToast('已清空');
}

// --- 辅助函数 ---

function escapeHtml(str) {
    return String(str).replace(/[&<>"']/g, ch => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
    }[ch]));
}

function highlightCode(str, lang) {
    const safeLang = String(lang || 'text').replace(/[^a-zA-Z0-9_+-]/g, '') || 'text';
    return `<pre><code class="language-${safeLang}">${escapeHtml(str)}</code></pre>`;
}

function enhanceCodeBlocks(container) {
    container.querySelectorAll('pre > code').forEach(codeBlock => {
        const pre = codeBlock.parentElement;
        if (pre.querySelector('.code-toolbar')) return;

        const langMatch = codeBlock.className.match(/language-([\w+-]+)/);
        const lang = langMatch ? langMatch[1] : 'text';

        const toolbar = document.createElement('div');
        toolbar.className = 'code-toolbar';

        const langSpan = document.createElement('span');
        langSpan.textContent = lang;

        const copyBtn = document.createElement('button');
        copyBtn.className = 'copy-btn';
        copyBtn.textContent = '复制';

        copyBtn.addEventListener('click', () => {
            navigator.clipboard.writeText(codeBlock.textContent).then(() => {
                copyBtn.textContent = '已复制!';
                copyBtn.classList.add('copied');
                setTimeout(() => {
                    copyBtn.textContent = '复制';
                    copyBtn.classList.remove('copied');
                }, 2000);
            }).catch(() => {
                showToast('复制失败，请手动选择代码', 'error');
            });
        });

        toolbar.appendChild(langSpan);
        toolbar.appendChild(copyBtn);

        const wrapper = document.createElement('div');
        wrapper.className = `language-${lang}`;

        pre.parentNode.insertBefore(wrapper, pre);
        wrapper.appendChild(toolbar);
        wrapper.appendChild(pre);
    });
}

function debounce(func, wait) {
    let timeout;
    return function (...args) {
        const context = this;
        clearTimeout(timeout);
        timeout = setTimeout(() => func.apply(context, args), wait);
    };
}

function getInitialText() {
    return `# Welcome to Markdown Master\n\n开始输入您的内容...`;
}
