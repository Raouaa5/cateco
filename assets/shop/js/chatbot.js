/**
 * CATECO AI Shopping Assistant — Chatbot Widget
 * ==============================================
 * Handles: toggle, send/receive, typing indicator,
 *          product card rendering, suggestion chips,
 *          conversation history (last 6 messages)
 */

(function () {
    'use strict';

    // ── Config ────────────────────────────────────────────
    const CHAT_ENDPOINT = '/chatbot/chat';
    const MAX_HISTORY   = 6; // messages kept in memory

    // ── State ─────────────────────────────────────────────
    let history = [];
    let isOpen  = false;
    let isBusy  = false;

    // ── DOM refs ──────────────────────────────────────────
    const btn    = document.getElementById('cateco-chat-btn');
    const window_= document.getElementById('cateco-chat-window');
    const msgs   = document.getElementById('cateco-chat-messages');
    const input  = document.getElementById('cateco-chat-input');
    const send   = document.getElementById('cateco-chat-send');
    const badge  = document.getElementById('cateco-chat-badge');
    const close_ = document.getElementById('cateco-chat-close');

    if (!btn || !window_ || !msgs || !input || !send) return;

    // ── Toggle ────────────────────────────────────────────
    function openChat() {
        isOpen = true;
        window_.classList.add('open');
        btn.classList.add('open');
        if (badge) badge.style.display = 'none';
        input.focus();
    }

    function closeChat() {
        isOpen = false;
        window_.classList.remove('open');
        btn.classList.remove('open');
    }

    btn.addEventListener('click', () => isOpen ? closeChat() : openChat());
    if (close_) close_.addEventListener('click', closeChat);

    // Close on Escape
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && isOpen) closeChat();
    });

    // ── Send on Enter (Shift+Enter = new line) ────────────
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });

    // Auto-resize textarea
    input.addEventListener('input', () => {
        input.style.height = 'auto';
        input.style.height = Math.min(input.scrollHeight, 100) + 'px';
    });

    send.addEventListener('click', sendMessage);

    // ── Global function for suggestion chips ──────────────
    window.catecoChatSendSuggestion = function(text) {
        if (!isOpen) openChat();
        input.value = text;
        sendMessage();
    };

    // ── Core send function ────────────────────────────────
    function sendMessage() {
        const text = input.value.trim();
        if (!text || isBusy) return;

        // Append user message
        appendMessage('user', text);
        history.push({ role: 'user', content: text });

        input.value = '';
        input.style.height = 'auto';
        setBusy(true);

        // Show typing indicator
        const typingId = showTyping();

        // Call backend
        fetch(CHAT_ENDPOINT, {
            method:  'POST',
            headers: { 'Content-Type': 'application/json' },
            body:    JSON.stringify({
                message: text,
                history: history.slice(-MAX_HISTORY),
            }),
        })
        .then(r => {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        })
        .then(data => {
            removeTyping(typingId);

            const reply    = data.reply    || 'Désolé, une erreur est survenue.';
            const products = data.products || [];
            const fallback = data.fallback || false;

            // Append bot reply
            appendBotMessage(reply, products, fallback);

            // Save to history
            history.push({
                role:     'assistant',
                content:  reply,
                products: products,
            });

            // Keep history bounded
            if (history.length > MAX_HISTORY) {
                history = history.slice(-MAX_HISTORY);
            }
        })
        .catch(err => {
            removeTyping(typingId);
            appendMessage('bot', '⚠️ Impossible de joindre l\'assistant. Vérifiez votre connexion et réessayez.');
            console.error('[Chatbot]', err);
        })
        .finally(() => {
            setBusy(false);
        });
    }

    // ── UI Helpers ────────────────────────────────────────
    function setBusy(busy) {
        isBusy = busy;
        send.disabled = busy;
        input.disabled = busy;
    }

    function appendMessage(role, text) {
        const div = document.createElement('div');
        div.className = 'chat-msg ' + role;

        const bubble = document.createElement('div');
        bubble.className = 'chat-bubble';
        bubble.innerHTML = escapeHtml(text).replace(/\n/g, '<br>');

        const time = document.createElement('div');
        time.className = 'chat-time';
        time.textContent = getTime();

        div.appendChild(bubble);
        div.appendChild(time);
        msgs.appendChild(div);
        scrollToBottom();
        return div;
    }

    function appendBotMessage(text, products, fallback) {
        const div = document.createElement('div');
        div.className = 'chat-msg bot';

        // Reply bubble
        const bubble = document.createElement('div');
        bubble.className = 'chat-bubble';
        bubble.innerHTML = escapeHtml(text).replace(/\n/g, '<br>');
        div.appendChild(bubble);

        // Product cards
        if (products && products.length > 0) {
            const grid = document.createElement('div');
            grid.className = 'chat-products-grid';

            products.forEach(p => {
                grid.appendChild(buildProductCard(p));
            });

            div.appendChild(grid);

            // Fallback note
            if (fallback) {
                const note = document.createElement('div');
                note.style.cssText = 'font-size:10px;color:#9CA3AF;margin-top:4px;padding:0 4px;';
                note.textContent = '📊 Produits populaires du moment';
                div.appendChild(note);
            }
        }

        const time = document.createElement('div');
        time.className = 'chat-time';
        time.textContent = getTime();
        div.appendChild(time);

        msgs.appendChild(div);
        scrollToBottom();
    }

    function buildProductCard(p) {
        const a = document.createElement('a');
        a.className   = 'chat-product-card';
        a.href        = p.url || '#';
        a.target      = '_self';
        a.rel         = 'noopener';
        a.title       = p.name || 'Voir le produit';

        // Image
        if (p.image_url) {
            const img = document.createElement('img');
            img.className = 'chat-product-img';
            img.src       = p.image_url;
            img.alt       = p.name || '';
            img.loading   = 'lazy';
            img.onerror   = function() {
                this.parentNode.replaceChild(buildImgPlaceholder(), this);
            };
            a.appendChild(img);
        } else {
            a.appendChild(buildImgPlaceholder());
        }

        // Info
        const info = document.createElement('div');
        info.className = 'chat-product-info';

        const name = document.createElement('div');
        name.className   = 'chat-product-name';
        name.textContent = p.name || 'Produit CATECO';
        info.appendChild(name);

        if (p.price) {
            const price = document.createElement('div');
            price.className   = 'chat-product-price';
            price.textContent = p.price;
            info.appendChild(price);
        }

        a.appendChild(info);

        // Arrow
        const arrow = document.createElement('div');
        arrow.className = 'chat-product-arrow';
        arrow.innerHTML = '<svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2.5"><path stroke-linecap="round" stroke-linejoin="round" d="M9 5l7 7-7 7"/></svg>';
        a.appendChild(arrow);

        return a;
    }

    function buildImgPlaceholder() {
        const div = document.createElement('div');
        div.className = 'chat-product-img-placeholder';
        div.innerHTML = '<svg width="22" height="22" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z"/></svg>';
        return div;
    }

    let typingCount = 0;
    function showTyping() {
        const id = 'typing-' + (++typingCount);
        const div = document.createElement('div');
        div.className = 'chat-msg bot';
        div.id = id;

        const indicator = document.createElement('div');
        indicator.className = 'chat-typing';
        indicator.innerHTML = '<span></span><span></span><span></span>';
        div.appendChild(indicator);

        msgs.appendChild(div);
        scrollToBottom();
        return id;
    }

    function removeTyping(id) {
        const el = document.getElementById(id);
        if (el) el.remove();
    }

    function scrollToBottom() {
        requestAnimationFrame(() => {
            msgs.scrollTop = msgs.scrollHeight;
        });
    }

    function getTime() {
        return new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
    }

    function escapeHtml(str) {
        return str
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

})();
