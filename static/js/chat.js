let mdChat;
let chatHistory = []; // 上下文记忆，最多保留 30 条消息（约 15 轮）
let isSending = false;

export function initChat() {
    if (window.markdownit) {
        mdChat = window.markdownit({
            html: false,
            linkify: true,
            breaks: true,
            highlight: highlightCode,
        });
    }

    // 1. 初始化窗口拖拽
    setupDrag('chat-window', 'chat-header');

    // 2. 初始化图标拖拽
    setupDrag('chat-trigger', 'chat-trigger');

    setupChatLogic();
}

function escapeHtml(str) {
    return String(str).replace(/[&<>"']/g, ch => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
    }[ch]));
}

/**
 * 通用拖拽逻辑（支持鼠标与触摸）
 */
function setupDrag(elementId, handleId) {
    const el = document.getElementById(elementId);
    const handle = document.getElementById(handleId);
    if (!el || !handle) return;

    let isDragging = false;
    let startX, startY, initialLeft, initialTop;
    let hasMoved = false;
    let activePointerId = null;

    handle.addEventListener('pointerdown', (e) => {
        if (e.pointerType === 'mouse' && e.button !== 0) return;
        if (elementId === 'chat-trigger') hasMoved = false;

        const rect = el.getBoundingClientRect();
        initialLeft = rect.left;
        initialTop = rect.top;
        startX = e.clientX;
        startY = e.clientY;

        el.style.bottom = 'auto';
        el.style.right = 'auto';
        el.style.left = `${initialLeft}px`;
        el.style.top = `${initialTop}px`;

        isDragging = true;
        activePointerId = e.pointerId;
        el.classList.add('dragging');
        try {
            handle.setPointerCapture(e.pointerId);
        } catch (err) {
            // 某些浏览器不支持时忽略
        }

        document.addEventListener('pointermove', onPointerMove);
        document.addEventListener('pointerup', onPointerUp);
        document.addEventListener('pointercancel', onPointerUp);
    });

    function onPointerMove(e) {
        if (!isDragging || (activePointerId !== null && e.pointerId !== activePointerId)) return;
        const dx = e.clientX - startX;
        const dy = e.clientY - startY;

        if (Math.abs(dx) > 2 || Math.abs(dy) > 2) hasMoved = true;

        el.style.left = `${initialLeft + dx}px`;
        el.style.top = `${initialTop + dy}px`;
    }

    function onPointerUp(e) {
        if (!isDragging) return;
        if (activePointerId !== null && e.pointerId !== activePointerId) return;
        isDragging = false;
        activePointerId = null;
        el.classList.remove('dragging');
        document.removeEventListener('pointermove', onPointerMove);
        document.removeEventListener('pointerup', onPointerUp);
        document.removeEventListener('pointercancel', onPointerUp);

        if (elementId === 'chat-trigger' && !hasMoved) {
            handleIconClick();
        }
    }
}

function handleIconClick() {
    const windowEl = document.getElementById('chat-window');
    const inputEl = document.getElementById('chat-input');
    if (!windowEl) return;
    windowEl.classList.toggle('visible');
    if (windowEl.classList.contains('visible') && inputEl) inputEl.focus();
}

function setupChatLogic() {
    const closeBtn = document.getElementById('chat-close');
    const sendBtn = document.getElementById('chat-send');
    const inputEl = document.getElementById('chat-input');
    const messagesEl = document.getElementById('chat-messages');

    if (!closeBtn || !sendBtn || !inputEl || !messagesEl) return;

    closeBtn.addEventListener('click', () => document.getElementById('chat-window').classList.remove('visible'));

    const sendMessage = async () => {
        if (isSending) return;
        const text = inputEl.value.trim();
        if (!text) return;

        isSending = true;
        addMessage(text, 'user');
        inputEl.value = '';
        sendBtn.disabled = true;

        chatHistory.push({ role: 'user', content: text });

        const aiMsgId = `ai-${Date.now()}`;
        const aiContentEl = addMessage('Thinking...', 'ai', aiMsgId);

        try {
            const response = await fetch('/chat_stream', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ messages: chatHistory }),
            });

            if (!response.ok || !response.body) {
                let message = `服务返回 ${response.status}`;
                try {
                    const textBody = await response.text();
                    if (textBody) message = textBody;
                } catch (err) {
                    // ignore
                }
                throw new Error(message);
            }

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let fullReply = '';

            aiContentEl.textContent = '';

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;

                const chunk = decoder.decode(value, { stream: true });
                if (!chunk) continue;
                fullReply += chunk;
                renderAiContent(aiContentEl, fullReply);
                messagesEl.scrollTop = messagesEl.scrollHeight;
            }
            const tail = decoder.decode();
            if (tail) {
                fullReply += tail;
                renderAiContent(aiContentEl, fullReply);
            }

            if (!fullReply.trim()) {
                aiContentEl.innerHTML = '<span class="chat-muted">（没有返回内容，再发一次试试）</span>';
                chatHistory.pop();
                return;
            }

            chatHistory.push({ role: 'assistant', content: fullReply });
            if (chatHistory.length > 30) chatHistory = chatHistory.slice(-30);
        } catch (err) {
            const errorEl = document.createElement('div');
            errorEl.className = 'chat-error';
            errorEl.textContent = `[系统错误: ${err.message}]`;
            aiContentEl.appendChild(errorEl);
            chatHistory.pop();
        } finally {
            isSending = false;
            sendBtn.disabled = false;
            inputEl.focus();
        }
    };

    sendBtn.addEventListener('click', sendMessage);
    inputEl.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });
}

function renderAiContent(el, markdown) {
    if (mdChat) {
        el.innerHTML = mdChat.render(markdown);
    } else {
        el.textContent = markdown;
    }
}

function addMessage(text, role, id = null) {
    const messagesEl = document.getElementById('chat-messages');
    const msgDiv = document.createElement('div');
    msgDiv.className = `message ${role}`;
    if (id) msgDiv.id = id;
    msgDiv.textContent = text;
    messagesEl.appendChild(msgDiv);
    messagesEl.scrollTop = messagesEl.scrollHeight;
    return msgDiv;
}

function highlightCode(str, lang) {
    const safeLang = String(lang || 'text').replace(/[^a-zA-Z0-9_+-]/g, '') || 'text';
    return `<pre><code class="language-${safeLang}">${escapeHtml(str)}</code></pre>`;
}
