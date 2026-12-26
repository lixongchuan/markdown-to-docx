// static/js/ui.js
import { initSettingsPersistence, saveSettings, resetSettings } from './settings.js';

const PROFILE_KEY = 'mdMasterProfile';
const PROFILES = {
    writer: { label: '写作者' },
    developer: { label: '开发者' },
    guest: { label: '访客' },
};

export function initUI() {
    setupTheme();
    setupResizer();
    setupModals();
    setupLogin();
    setupFontSize();    
    setupWelcomeMessage();
    setupSidebar();
    setupTitlePrank();
    setupEscapeKey();
    
    // 核心新增：统一管理所有彩蛋
    setupEasterEggs();
}

// ==========================================
// 🥚 核心彩蛋逻辑 
// ==========================================
function setupEasterEggs() {
    setupLogoEgg();     // 1. Logo 点击 -> 像素模式
    setupKonamiCode();  // 2. 秘籍 -> 独角兽模式
    setupPoetry();      // 3. 定时 -> 弹幕诗句
}

// 1. Logo 点击彩蛋 (像素模式)
function setupLogoEgg() {
    const logo = document.getElementById('logo');
    let clickCount = 0;
    let resetTimer;

    if (!logo) return;

    logo.addEventListener('click', () => {
        clickCount++;
        logo.classList.add('thinking'); // CSS 动画：跳动一下
        
        // 动画结束后移除类，方便下次跳动
        setTimeout(() => logo.classList.remove('thinking'), 650);

        clearTimeout(resetTimer);
        
        // 连续点击检测
        if (clickCount >= 3) {
            document.body.classList.toggle('pixel-mode');
            const isPixel = document.body.classList.contains('pixel-mode');
            showToast(isPixel ? "👾 8-BIT TIME! 像素模式已开启" : "回到现代世界", 'info');
            clickCount = 0;
        } else {
            // 2秒内没点够次数就重置
            resetTimer = setTimeout(() => { clickCount = 0; }, 2000);
        }
    });
}

// 2. Konami Code 彩蛋 (独角兽模式 - 增强调试版)
function setupKonamiCode() {
    // 标准序列
    const code = ['ArrowUp', 'ArrowUp', 'ArrowDown', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'ArrowLeft', 'ArrowRight', 'b', 'a'];
    let currentPosition = 0;

    document.addEventListener('keydown', (e) => {
        const key = e.key;
        
        // --- 调试日志 (按 F12 打开控制台 Console 查看) ---
        // 如果你按 b 显示为 "Process" 或者其他字符，说明输入法没切成英文
        console.log(`[彩蛋检测] 按键: ${key} | 期望: ${code[currentPosition]} | 当前进度: ${currentPosition}`);

        // 匹配逻辑 (兼容大小写，例如 B 和 b)
        // 注意：ArrowUp 等方向键区分大小写，但字母我们允许 B/b
        const isMatch = (key === code[currentPosition]) || (key.toLowerCase() === code[currentPosition]);

        if (isMatch) {
            currentPosition++;
            if (currentPosition === code.length) {
                // --- 触发成功 ---
                console.log("🚀 独角兽模式触发！");
                document.body.classList.toggle('unicorn-mode');
                
                const isMagic = document.body.classList.contains('unicorn-mode');
                showToast(isMagic ? "🦄 魔法已激活！独角兽模式" : "魔法消散...", 'info');
                
                currentPosition = 0; // 重置
            }
        } else {
            // --- 失败重置逻辑优化 ---
            // 如果按错了，但按下的键刚好是序列的第一个键 (ArrowUp)，
            // 我们不重置为 0，而是重置为 1 (视为新序列的开始)，这样手感更好。
            currentPosition = (key === code[0]) ? 1 : 0;
            
            if (currentPosition === 1) {
                console.log("🔄 序列重新开始...");
            } else {
                console.log("❌ 序列中断，重置。");
            }
        }
    });
}

// 3. 弹幕诗句（低声部 · 极简）
function setupPoetry() {
    const container = document.getElementById('poetry-container');
    if (!container) return;

    const lines = [
        "先让它跑起来。",
        "注释是写给三个月后的自己。",
        "删掉一行，比写十行更需要勇气。",
        "写不出来的时候，去倒杯水。",
        "Ctrl+S 是一种本能。",
        "命名比实现更难。",
        "能复现的问题，都不算问题。",
        "今天的 bug，是昨天的自己留下的。"
    ];

    const FIRST_DELAY = 20000;   // 进页面后先安静 20 秒
    const MIN_GAP = 45000;       // 之后 45~90 秒随机一条
    const MAX_GAP = 90000;
    const MIN_DURATION = 14;     // 单条漂移 14~20 秒
    const MAX_DURATION = 20;

    // --- 暴露给控制台的调试命令 ---
    window.showPoem = () => {
        console.log("🔧 [调试] 手动触发弹幕");
        triggerPoem(true); // true 表示强制显示，忽略输入状态
    };

    const triggerPoem = (force = false) => {
        // 🚫 限制检查：如果用户正在输入，暂不打扰
        if (!force && document.activeElement.tagName === 'TEXTAREA') {
            console.log("🔕 [弹幕] 跳过：用户正在输入中...");
            return;
        }
        if (!force && document.hidden) return;

        const el = document.createElement('div');
        el.className = 'poetry-line';
        el.textContent = lines[Math.floor(Math.random() * lines.length)];

        // 纵向随机落在 16%~76% 视口高度，避开页头与底部按钮栏
        el.style.top = (16 + Math.random() * 60).toFixed(1) + 'vh';

        // 每条速度略有差异，观感更自然
        const duration = MIN_DURATION + Math.random() * (MAX_DURATION - MIN_DURATION);
        el.style.setProperty('--danmaku-duration', duration.toFixed(1) + 's');

        container.appendChild(el);
        el.addEventListener('animationend', () => el.remove());
        console.log(`📜 [弹幕] ${el.textContent} (${duration.toFixed(1)}s)`);
    };

    const scheduleNext = () => {
        const gap = MIN_GAP + Math.random() * (MAX_GAP - MIN_GAP);
        setTimeout(() => {
            triggerPoem(false);
            scheduleNext();
        }, gap);
    };

    setTimeout(() => {
        triggerPoem(false);
        scheduleNext();
    }, FIRST_DELAY);
}

// ==========================================
// 🏗️ 基础 UI 逻辑 
// ==========================================

function setupFontSize() {
    const slider = document.getElementById('font-size-slider');
    const display = document.getElementById('font-size-display');
    const root = document.documentElement;
    if (!slider || !display) return;

    let savedSize = '16';
    try {
        savedSize = localStorage.getItem('editorFontSize') || '16';
    } catch (err) {
        // ignore storage errors
    }
    slider.value = savedSize;
    display.textContent = `${savedSize}px`;
    root.style.setProperty('--editor-font-size', `${savedSize}px`);

    let applyTimer = null;
    let saveTimer = null;
    const applySize = (size) => root.style.setProperty('--editor-font-size', `${size}px`);
    const persist = (size) => {
        try {
            localStorage.setItem('editorFontSize', size);
        } catch (err) {
            // ignore storage errors
        }
    };

    slider.addEventListener('input', (e) => {
        const size = e.target.value;
        // 拖动时只更新数值，代价较高的整页字号重排合并到停顿/松手后执行
        display.textContent = `${size}px`;
        if (applyTimer) clearTimeout(applyTimer);
        applyTimer = setTimeout(() => {
            applyTimer = null;
            applySize(size);
        }, 140);
        if (saveTimer) clearTimeout(saveTimer);
        saveTimer = setTimeout(() => {
            saveTimer = null;
            persist(size);
        }, 300);
    });

    slider.addEventListener('change', (e) => {
        const size = e.target.value;
        if (applyTimer) { clearTimeout(applyTimer); applyTimer = null; }
        if (saveTimer) { clearTimeout(saveTimer); saveTimer = null; }
        applySize(size);
        persist(size);
    });
}

function setupModals() {
    // 设置模态框
    const settingsModal = document.getElementById('settings-modal');
    const settingsOverlay = document.getElementById('settings-overlay');
    const settingsBtn = document.getElementById('settings-btn');
    const closeSettingsBtn = document.getElementById('close-settings');
    const saveSettingsBtn = document.getElementById('save-settings-btn');
    const resetSettingsBtn = document.getElementById('reset-settings-btn');
    
    const toggleSettings = (show) => {
        if(!settingsModal) return;
        if (show) {
            settingsModal.classList.add('visible');
            settingsOverlay.classList.add('visible');
        } else {
            settingsModal.classList.remove('visible');
            settingsOverlay.classList.remove('visible');
        }
    };

    if (settingsBtn) {
        settingsBtn.addEventListener('click', () => toggleSettings(true));
        if(closeSettingsBtn) closeSettingsBtn.addEventListener('click', () => toggleSettings(false));
        if(settingsOverlay) settingsOverlay.addEventListener('click', () => toggleSettings(false));
        initSettingsPersistence();
        if(saveSettingsBtn) saveSettingsBtn.addEventListener('click', () => {
            saveSettings();
            showToast('配置已保存', 'success');
            toggleSettings(false);
        });
        if(resetSettingsBtn) resetSettingsBtn.addEventListener('click', () => {
            resetSettings();
            saveSettings();
            showToast('已恢复默认配置', 'info');
        });
    }

    // Tab 切换
    const tabBtns = document.querySelectorAll('.tab-btn');
    const tabPanes = document.querySelectorAll('.tab-pane');
    tabBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            tabBtns.forEach(b => b.classList.remove('active'));
            tabPanes.forEach(p => p.classList.remove('active'));
            btn.classList.add('active');
            const target = document.getElementById(`tab-${btn.dataset.tab}`);
            if (target) target.classList.add('active');
        });
    });

}

function setupLogin() {
    const loginBtn = document.getElementById('login-btn');
    const modal = document.getElementById('login-modal');
    const overlay = document.getElementById('login-overlay');
    if (!loginBtn || !modal || !overlay) return;

    const closeBtn = document.getElementById('close-login');
    const cancelBtn = document.getElementById('login-cancel');
    const submitBtn = document.getElementById('login-submit');
    const options = Array.from(document.querySelectorAll('.login-option'));
    let currentRole = null;

    const readSavedRole = () => {
        try {
            const role = localStorage.getItem(PROFILE_KEY);
            return PROFILES[role] ? role : null;
        } catch (err) {
            return null;
        }
    };

    const updateButton = (role) => {
        const span = loginBtn.querySelector('span');
        if (!span) return;
        if (role && PROFILES[role]) {
            span.textContent = PROFILES[role].label;
            loginBtn.classList.add('logged-in');
            loginBtn.title = `本地演示身份：${PROFILES[role].label}`;
        } else {
            span.textContent = '登录 / 注册';
            loginBtn.classList.remove('logged-in');
            loginBtn.title = '本地演示登录';
        }
    };

    const selectRole = (role) => {
        currentRole = PROFILES[role] ? role : null;
        options.forEach((opt) => {
            const selected = opt.dataset.type === currentRole;
            opt.classList.toggle('selected', selected);
            opt.setAttribute('aria-checked', String(selected));
        });
        if (submitBtn) {
            submitBtn.textContent = currentRole ? `以${PROFILES[currentRole].label}身份进入` : '进入工作区';
        }
    };

    const open = () => {
        selectRole(readSavedRole() || 'writer');
        modal.classList.add('visible');
        overlay.classList.add('visible');
        const selected = modal.querySelector('.login-option.selected');
        if (selected) selected.focus({ preventScroll: true });
    };

    const close = () => {
        modal.classList.remove('visible');
        overlay.classList.remove('visible');
    };

    options.forEach((opt) => {
        opt.addEventListener('click', () => selectRole(opt.dataset.type));
    });

    loginBtn.addEventListener('click', open);
    if (closeBtn) closeBtn.addEventListener('click', close);
    if (cancelBtn) cancelBtn.addEventListener('click', close);
    overlay.addEventListener('click', close);

    if (submitBtn) {
        submitBtn.addEventListener('click', () => {
            if (!currentRole) {
                showToast('请先选择一种身份', 'error');
                return;
            }
            try {
                localStorage.setItem(PROFILE_KEY, currentRole);
            } catch (err) {
                // ignore storage errors
            }
            updateButton(currentRole);
            close();
            showToast(`已进入工作区：${PROFILES[currentRole].label}（本地演示）`, 'success');
        });
    }

    updateButton(readSavedRole());
}

function setupTheme() {
    const toggle = document.getElementById('theme-toggle');
    const body = document.body;
    const root = document.documentElement;
    const lightIcon = document.getElementById('theme-icon-light');
    const darkIcon = document.getElementById('theme-icon-dark');
    const media = window.matchMedia('(prefers-color-scheme: dark)');

    let saved = null;
    try {
        saved = localStorage.getItem('theme');
    } catch (err) {
        saved = null;
    }
    let current = (saved === 'dark' || saved === 'light')
        ? saved
        : (media.matches ? 'dark' : 'light');

    const applyTheme = (theme) => {
        const isDark = theme === 'dark';
        body.classList.toggle('dark-mode', isDark);
        root.classList.toggle('dark-mode', isDark);
        updateThemeIcons(isDark, lightIcon, darkIcon);
        if (toggle) {
            toggle.setAttribute('aria-pressed', String(isDark));
            toggle.setAttribute('aria-label', isDark ? '切换到浅色主题' : '切换到深色主题');
            toggle.title = isDark ? '切换到浅色主题' : '切换到深色主题';
        }
    };

    applyTheme(current);

    if (toggle) {
        toggle.addEventListener('click', () => {
            current = current === 'dark' ? 'light' : 'dark';
            try {
                localStorage.setItem('theme', current);
            } catch (err) {
                // ignore storage errors
            }
            applyTheme(current);
        });
    }

    if (media.addEventListener) {
        media.addEventListener('change', (e) => {
            try {
                if (localStorage.getItem('theme')) return;
            } catch (err) {
                return;
            }
            current = e.matches ? 'dark' : 'light';
            applyTheme(current);
        });
    }
}

function updateThemeIcons(isDark, lightIcon, darkIcon) {
    if (lightIcon) lightIcon.style.display = isDark ? 'none' : 'block';
    if (darkIcon) darkIcon.style.display = isDark ? 'block' : 'none';
}

function setupResizer() {
    const resizer = document.getElementById('resizer');
    const editorPane = document.getElementById('editor-pane');
    const previewPane = document.getElementById('preview-pane');
    if (!resizer || !editorPane || !previewPane) return;

    let activePointerId = null;

    const onPointerMove = (e) => {
        if (activePointerId !== null && e.pointerId !== activePointerId) return;
        const container = editorPane.parentElement;
        const newW = e.clientX - container.getBoundingClientRect().left;
        const totalW = container.offsetWidth;
        if (newW > 200 && (totalW - newW) > 200) {
            editorPane.style.width = `${newW}px`;
            previewPane.style.width = `calc(100% - ${newW}px - 5px)`;
        }
    };
    const onPointerUp = (e) => {
        if (activePointerId !== null && e.pointerId !== activePointerId) return;
        activePointerId = null;
        resizer.classList.remove('active');
        document.removeEventListener('pointermove', onPointerMove);
        document.removeEventListener('pointerup', onPointerUp);
        document.removeEventListener('pointercancel', onPointerUp);
    };

    resizer.addEventListener('pointerdown', (e) => {
        if (e.pointerType === 'mouse' && e.button !== 0) return;
        e.preventDefault();
        activePointerId = e.pointerId;
        resizer.classList.add('active');
        try {
            resizer.setPointerCapture(e.pointerId);
        } catch (err) {
            // ignore
        }
        document.addEventListener('pointermove', onPointerMove);
        document.addEventListener('pointerup', onPointerUp);
        document.addEventListener('pointercancel', onPointerUp);
    });

    // 双击恢复 50/50
    resizer.addEventListener('dblclick', () => {
        editorPane.style.width = '50%';
        previewPane.style.width = 'calc(50% - 5px)';
    });
}

function setupWelcomeMessage() {
    const el = document.getElementById('welcome-message');
    if (!el) return;
    const hour = new Date().getHours();
    let msg = hour < 6 ? '夜深了' : hour < 12 ? '早上好' : hour < 18 ? '下午好' : '晚上好';
    el.textContent = msg + ", 开始创作吧";
}

// 新增：侧边栏逻辑
function setupSidebar() {
    const btn = document.getElementById('about-btn');
    const sidebar = document.getElementById('about-sidebar');
    const overlay = document.getElementById('about-sidebar-overlay');
    const closeBtn = document.getElementById('close-about');

    if (!btn || !sidebar) return;

    const toggleSidebar = (show) => {
        if (show) {
            sidebar.classList.add('visible');
            overlay.classList.add('visible');
        } else {
            sidebar.classList.remove('visible');
            overlay.classList.remove('visible');
        }
    };

    btn.addEventListener('click', () => toggleSidebar(true));
    closeBtn.addEventListener('click', () => toggleSidebar(false));
    overlay.addEventListener('click', () => toggleSidebar(false));
}

export function showToast(msg, type='success') {
    const container = document.getElementById('toast-container');
    if (!container) return;
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = msg;
    container.appendChild(toast);
    requestAnimationFrame(() => { toast.classList.add('show'); });
    setTimeout(() => {
        toast.classList.remove('show');
        toast.addEventListener('transitionend', () => toast.remove());
    }, 3600);
}

function setupEscapeKey() {
    document.addEventListener('keydown', (e) => {
        if (e.key !== 'Escape') return;
        const pairs = [
            ['settings-modal', 'settings-overlay'],
            ['login-modal', 'login-overlay'],
            ['about-sidebar', 'about-sidebar-overlay'],
        ];
        pairs.forEach(([modalId, overlayId]) => {
            const modal = document.getElementById(modalId);
            const overlay = document.getElementById(overlayId);
            if (modal && modal.classList.contains('visible')) modal.classList.remove('visible');
            if (overlay && overlay.classList.contains('visible')) overlay.classList.remove('visible');
        });
    });
}

// 🤪 标签页标题恶作剧 (优化版：即时触发 + 隐藏图标)
function setupTitlePrank() {
    const originalTitle = document.title;
    
    // 获取当前的 favicon 链接，用于恢复
    const faviconLink = document.querySelector("link[rel*='icon']");
    const originalFavicon = faviconLink ? faviconLink.href : '';
    
    // 一个透明的图片 Base64，用于“隐藏”图标
    const blankFavicon = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';

    document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
            // 🚫 用户离开了：立即变身
            document.title = "😭 糟糕！页面崩溃了...";
            if (faviconLink) faviconLink.href = blankFavicon; // 隐藏图标
        } else {
            // 👋 用户回来了
            document.title = "😊 骗你的，嘿嘿";
            if (faviconLink) faviconLink.href = originalFavicon; // 恢复图标
            
            // 1.3秒后恢复成正经标题
            setTimeout(() => {
                // 只有当用户还在当前页面时才恢复，防止用户快速切出去又切回来导致逻辑混乱
                if (!document.hidden) {
                    document.title = originalTitle;
                }
            }, 1300);
        }
    });
}