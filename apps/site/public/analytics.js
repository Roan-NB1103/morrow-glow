// Google Analytics 4, only on a site exported with GA_MEASUREMENT_ID. No advertising features.
(() => {
    'use strict';
    const id = document.currentScript.dataset.id;
    const KEY = 'analytics'; // kept in the browser: 'off' when the visitor turned it off
    let off = false;
    let from = '';
    try {
        off = localStorage.getItem(KEY) === 'off';
        from = sessionStorage.getItem('referrer') ?? '';
        sessionStorage.removeItem('referrer');
    } catch {
        // Storage may be blocked.
    }

    // Google sets its cookies for the widest domain that it can.
    function forget() {
        const names = document.cookie.split('; ').map((c) => c.split('=')[0]).filter((n) => n.startsWith('_ga'));
        const parts = location.hostname.split('.');
        for (const name of names) {
            document.cookie = `${name}=; path=/; max-age=0`;
            parts.forEach((_, i) => (document.cookie = `${name}=; path=/; max-age=0; domain=${parts.slice(i).join('.')}`));
        }
    }

    const button = document.getElementById('analytics');
    if (button) {
        button.textContent = off ? button.dataset.on : button.dataset.off;
        button.hidden = false;
        button.addEventListener('click', () => {
            if (!off) forget();
            try {
                localStorage.setItem(KEY, off ? 'on' : 'off');
                location.reload();
            } catch {
                // Storage is blocked: off for this page only.
                window[`ga-disable-${id}`] = true;
                button.disabled = true;
            }
        });
    }
    if (off) return;

    window.dataLayer = window.dataLayer || [];
    function gtag() {
        window.dataLayer.push(arguments); // gtag.js reads the arguments object, not an array
    }
    const ads = { ad_storage: 'denied', ad_user_data: 'denied', ad_personalization: 'denied' };
    gtag('consent', 'default', { ...ads, analytics_storage: 'granted' });
    // Where cookies need consent first (EEA with its
    // outer regions, United Kingdom, Switzerland): none, only counts without an identifier.
    const region = 'AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB CH GP MQ GF RE YT MF AX'.split(' ');
    gtag('consent', 'default', { ...ads, analytics_storage: 'denied', region });
    gtag('js', new Date());
    // language.js keeps where the visitor came from when "/" sends them on.
    gtag('config', id, { allow_google_signals: false, allow_ad_personalization_signals: false, ...(from && { page_referrer: from }) });

    const script = document.createElement('script');
    script.async = true;
    script.src = `https://www.googletagmanager.com/gtag/js?id=${id}`;
    document.head.append(script);
})();
