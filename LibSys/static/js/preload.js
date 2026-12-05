/**
 * Link preloading on idle viewport intersection and hover/touch, respecting Data Saver / slow connections.
 */
window.addEventListener("load", () => {
    const preloaded = new Set();

    const isSlowConnection = () => {
        const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
        if (conn) {
            return Boolean(conn.saveData || /(2g|3g)/.test(conn.effectiveType));
        }
        return false;
    };

    const preload = (url) => {
        if (!url || isSlowConnection()) return;
        try {
            const parsedUrl = new URL(url, window.location.href);
            if (parsedUrl.origin !== window.location.origin) return;
            const cleanUrl = parsedUrl.pathname + parsedUrl.search;
            if (preloaded.has(cleanUrl) || cleanUrl.startsWith('#') || cleanUrl.startsWith('/logout') || cleanUrl.startsWith('/login') || cleanUrl.startsWith('/users/') || cleanUrl.startsWith('/register') || cleanUrl.startsWith('/admin')) return;

            preloaded.add(cleanUrl);
            const link = document.createElement('link');
            link.rel = 'prefetch';
            link.href = cleanUrl;
            document.head.appendChild(link);
        } catch (e) {
            // Ignore malformed URLs
        }
    };

    const links = document.querySelectorAll('a[href]');
    if ('IntersectionObserver' in window) {
        const observer = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    preload(entry.target.href);
                    observer.unobserve(entry.target);
                }
            });
        });
        links.forEach(link => observer.observe(link));
    }

    links.forEach(link => {
        link.addEventListener('mouseenter', () => preload(link.href), { passive: true });
        link.addEventListener('touchstart', () => preload(link.href), { passive: true });
    });
});
