document.addEventListener('DOMContentLoaded', function () {
    // Scroll chat window to latest message
    const chatWindow = document.getElementById('chat-window');
    if (chatWindow) {
        chatWindow.scrollTop = chatWindow.scrollHeight;
    }

    // Accessible confirmation dialogs
    document.querySelectorAll('[data-confirm]').forEach(function (el) {
        el.addEventListener('click', function (event) {
            const message = el.getAttribute('data-confirm');
            if (message && !window.confirm(message)) {
                event.preventDefault();
            }
        });
    });

    // Submit message on Ctrl+Enter / Cmd+Enter inside chat textarea
    const chatTextarea = document.querySelector('#chat-form textarea');
    if (chatTextarea) {
        chatTextarea.addEventListener('keydown', function (event) {
            if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                event.preventDefault();
                chatTextarea.closest('form').submit();
            }
        });
    }

    // Show/hide eye toggle button on every password input
    document.querySelectorAll('input[type="password"]').forEach(function (input) {
        if (input.closest('.password-toggle-group')) return;

        const group = document.createElement('div');
        group.className = 'input-group password-toggle-group';

        input.parentNode.insertBefore(group, input);
        group.appendChild(input);

        const toggleBtn = document.createElement('button');
        toggleBtn.type = 'button';
        toggleBtn.className = 'btn btn-outline-secondary password-toggle-btn';
        toggleBtn.setAttribute('aria-label', 'Show password');
        toggleBtn.setAttribute('aria-pressed', 'false');
        toggleBtn.innerHTML = '<i class="bi bi-eye" aria-hidden="true"></i>';

        toggleBtn.addEventListener('click', function () {
            const isHidden = input.type === 'password';
            input.type = isHidden ? 'text' : 'password';
            toggleBtn.setAttribute('aria-label', isHidden ? 'Hide password' : 'Show password');
            toggleBtn.setAttribute('aria-pressed', isHidden ? 'true' : 'false');
            toggleBtn.innerHTML = isHidden
                ? '<i class="bi bi-eye-slash" aria-hidden="true"></i>'
                : '<i class="bi bi-eye" aria-hidden="true"></i>';
        });

        group.appendChild(toggleBtn);
    });

    // Global Back button with safe same-origin history & fallback navigation
    document.querySelectorAll('[data-back-btn]').forEach(function (btn) {
        btn.addEventListener('click', function () {
            const fallback = btn.getAttribute('data-fallback-url') || '/';
            let sameOriginReferrer = false;
            if (document.referrer) {
                try {
                    const refUrl = new URL(document.referrer);
                    sameOriginReferrer =
                        refUrl.origin === window.location.origin &&
                        refUrl.href !== window.location.href;
                } catch (e) {
                    sameOriginReferrer = false;
                }
            }
            if (window.history.length > 1 && sameOriginReferrer) {
                window.history.back();
            } else {
                window.location.href = fallback;
            }
        });
    });

    // Show loading skeleton state when filtering Explore Help requests
    const exploreForm = document.getElementById('explore-filter-form');
    const resultsContainer = document.getElementById('explore-results');
    const skeletonContainer = document.getElementById('explore-skeleton') || document.getElementById('explore-skeletons');
    if (exploreForm && resultsContainer && skeletonContainer) {
        exploreForm.addEventListener('submit', function () {
            resultsContainer.classList.add('d-none');
            skeletonContainer.classList.remove('d-none');
        });
    }

    // Attractive Left Sidebar Navigation: Accordions, Slim Rail Collapse & Mobile Drawer
    const leftSidebar = document.getElementById('thLeftSidebar');
    const sidebarBackdrop = document.getElementById('thSidebarBackdrop');

    if (leftSidebar) {
        document.querySelectorAll('[data-sb-group-toggle]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                if (document.documentElement.classList.contains('th-sidebar-collapsed') && window.innerWidth >= 992) {
                    document.documentElement.classList.remove('th-sidebar-collapsed');
                    try { window.localStorage.setItem('thSidebarCollapsed', '0'); } catch (e) {}
                }
                const group = btn.closest('.th-sb-group');
                if (!group) return;
                const willOpen = !group.classList.contains('is-open');
                group.classList.toggle('is-open', willOpen);
                btn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
            });
        });

        document.querySelectorAll('[data-sidebar-collapse]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                const collapsed = document.documentElement.classList.toggle('th-sidebar-collapsed');
                try { window.localStorage.setItem('thSidebarCollapsed', collapsed ? '1' : '0'); } catch (e) {}
            });
        });

        function openMobileSidebar() {
            leftSidebar.classList.add('is-open');
            if (sidebarBackdrop) sidebarBackdrop.classList.add('is-open');
            document.body.style.overflow = 'hidden';
        }

        function closeMobileSidebar() {
            leftSidebar.classList.remove('is-open');
            if (sidebarBackdrop) sidebarBackdrop.classList.remove('is-open');
            document.body.style.overflow = '';
        }

        document.querySelectorAll('[data-sidebar-open]').forEach(function (btn) {
            btn.addEventListener('click', openMobileSidebar);
        });

        document.querySelectorAll('[data-sidebar-close]').forEach(function (btn) {
            btn.addEventListener('click', closeMobileSidebar);
        });
    }

    // Portal Entry / Switch Screen Action (Admin Portal & User Portal)
    const portalOverlay = document.getElementById('thPortalTransition');
    function updatePortalOverlayCopy(mode) {
        if (!portalOverlay) return;
        const titleEl = portalOverlay.querySelector('.th-portal-title');
        const subEl = portalOverlay.querySelector('.th-portal-subtitle');
        const iconEl = portalOverlay.querySelector('.th-portal-emblem i');
        if (mode === 'user') {
            if (titleEl) titleEl.textContent = 'Returning to User Portal';
            if (subEl) subEl.textContent = 'THUNAIVAN Community Workspace';
            if (iconEl) iconEl.className = 'bi bi-people-fill';
        } else {
            if (titleEl) titleEl.textContent = 'Entering Admin Portal';
            if (subEl) subEl.textContent = 'THUNAIVAN Operations, Trust & Governance Mode';
            if (iconEl) iconEl.className = 'bi bi-shield-lock-fill';
        }
    }

    if (portalOverlay && document.documentElement.classList.contains('th-portal-transitioning')) {
        const isUserMode = document.documentElement.classList.contains('th-portal-mode-user');
        updatePortalOverlayCopy(isUserMode ? 'user' : 'admin');
        window.setTimeout(function () {
            portalOverlay.classList.add('is-leaving');
            document.documentElement.classList.remove('th-portal-transitioning');
            window.setTimeout(function () {
                document.documentElement.classList.remove('th-portal-mode-admin', 'th-portal-mode-user');
                portalOverlay.classList.remove('is-leaving');
            }, 460);
        }, 950);
    }

    document.querySelectorAll('[data-portal-switch]').forEach(function (link) {
        link.addEventListener('click', function () {
            const targetMode = link.getAttribute('data-portal-switch') || 'admin';
            try { window.sessionStorage.setItem('thPortalSwitch', targetMode); } catch (e) {}
            if (portalOverlay) {
                updatePortalOverlayCopy(targetMode);
                document.documentElement.classList.remove('th-portal-mode-admin', 'th-portal-mode-user');
                document.documentElement.classList.add('th-portal-transitioning', 'th-portal-mode-' + targetMode);
            }
        });
    });

    window.addEventListener('pageshow', function (event) {
        if (event.persisted) {
            document.documentElement.classList.remove('th-portal-transitioning', 'th-portal-mode-admin', 'th-portal-mode-user', 'th-intro-active');
            if (portalOverlay) {
                portalOverlay.classList.remove('is-leaving');
            }
        }
    });

    // ---------- PWA Service Worker, Install Prompt & Browser Alerts ----------
    const bodyEl = document.body;
    const isAuthenticated = bodyEl && bodyEl.getAttribute('data-auth') === '1';
    const pushSubUrl = bodyEl ? bodyEl.getAttribute('data-push-sub-url') : '';
    const unreadUrl = bodyEl ? bodyEl.getAttribute('data-unread-url') : '';
    let swRegistration = null;
    let deferredInstallPrompt = null;

    function getCsrfToken() {
        const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : '';
    }

    if ('serviceWorker' in navigator) {
        navigator.serviceWorker
            .register('/sw.js', { scope: '/' })
            .then(function (reg) { swRegistration = reg; })
            .catch(function () {});
    }

    const installBtns = document.querySelectorAll('[data-install-pwa-btn]');
    window.addEventListener('beforeinstallprompt', function (e) {
        e.preventDefault();
        deferredInstallPrompt = e;
        installBtns.forEach(function (btn) { btn.classList.remove('d-none'); });
    });

    installBtns.forEach(function (btn) {
        btn.addEventListener('click', function () {
            if (!deferredInstallPrompt) return;
            deferredInstallPrompt.prompt();
            deferredInstallPrompt.userChoice.finally(function () {
                deferredInstallPrompt = null;
                btn.classList.add('d-none');
            });
        });
    });

    const alertBtns = document.querySelectorAll('[data-enable-alerts-btn]');
    if (isAuthenticated && 'Notification' in window) {
        if (Notification.permission !== 'granted' && Notification.permission !== 'denied') {
            alertBtns.forEach(function (btn) { btn.classList.remove('d-none'); });
        }
        alertBtns.forEach(function (btn) {
            btn.addEventListener('click', function () {
                Notification.requestPermission().then(function (perm) {
                    if (perm === 'granted') {
                        alertBtns.forEach(function (b) { b.classList.add('d-none'); });
                        if (pushSubUrl) {
                            fetch(pushSubUrl, {
                                method: 'POST',
                                headers: {
                                    'Content-Type': 'application/json',
                                    'X-CSRFToken': getCsrfToken()
                                },
                                body: JSON.stringify({
                                    endpoint: 'browser://thunaivan/' + (window.location.hostname || 'web')
                                })
                            }).catch(function () {});
                        }
                        if (swRegistration && swRegistration.showNotification) {
                            swRegistration.showNotification('THUNAIVAN Alerts Enabled', {
                                body: 'You will now receive instant alerts for nearby requests & helper updates.',
                                icon: '/static/images/icon-192x192.png'
                            });
                        }
                    }
                });
            });
        });

        // Poll lightweight unread notification feed when permission is granted
        if (unreadUrl && Notification.permission === 'granted') {
            const checkNewAlerts = function () {
                fetch(unreadUrl, { headers: { 'X-Requested-With': 'XMLHttpRequest' } })
                    .then(function (r) { return r.ok ? r.json() : null; })
                    .then(function (data) {
                        if (!data || !data.items || !data.items.length) return;
                        let seenId = 0;
                        try { seenId = parseInt(window.sessionStorage.getItem('thLastAlertId') || '0', 10); } catch (e) {}
                        const latest = data.items[0];
                        if (latest && latest.id > seenId) {
                            try { window.sessionStorage.setItem('thLastAlertId', String(latest.id)); } catch (e) {}
                            if (seenId > 0) {
                                if (swRegistration && swRegistration.showNotification) {
                                    swRegistration.showNotification(latest.title, {
                                        body: latest.message,
                                        icon: '/static/images/icon-192x192.png',
                                        data: { url: latest.link }
                                    });
                                } else {
                                    new Notification(latest.title, { body: latest.message });
                                }
                            }
                        }
                    })
                    .catch(function () {});
            };
            checkNewAlerts();
            window.setInterval(checkNewAlerts, 30000);
        }
    }

    // ---------- Navbar Scroll Elevation & Subtle Card Reveal ----------
    const navbarEl = document.querySelector('.navbar-thunaivan');
    if (navbarEl) {
        const syncNavScroll = function () {
            if (window.scrollY > 12) navbarEl.classList.add('is-scrolled');
            else navbarEl.classList.remove('is-scrolled');
        };
        syncNavScroll();
        window.addEventListener('scroll', syncNavScroll, { passive: true });
    }

    const revealEls = document.querySelectorAll('.th-reveal');
    if (revealEls.length) {
        if ('IntersectionObserver' in window) {
            const revealObs = new IntersectionObserver(function (entries) {
                entries.forEach(function (entry) {
                    if (entry.isIntersecting) {
                        entry.target.classList.add('is-visible');
                        revealObs.unobserve(entry.target);
                    }
                });
            }, { threshold: 0.08 });
            revealEls.forEach(function (el) { revealObs.observe(el); });
        } else {
            revealEls.forEach(function (el) { el.classList.add('is-visible'); });
        }
    }
});
