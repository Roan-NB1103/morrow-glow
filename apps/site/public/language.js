// The page without a language opens the one that the visitor prefers: Japanese or English.
(() => {
    const wanted = (navigator.languages || [navigator.language]).find((l) => /^(ja|en)\b/.test(l));
    try {
        sessionStorage.setItem('referrer', document.referrer); // for analytics.js, which would see only this page
    } catch {
        // Storage may be blocked.
    }
    location.replace((wanted?.startsWith('ja') ? '/ja' : '/en') + location.search);
})();
