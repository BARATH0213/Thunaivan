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
});
