// The theme that the visitor chose; without a choice the system's (site.css).
(() => {
    const saved = localStorage.getItem('theme');
    if (saved) document.documentElement.dataset.theme = saved;
})();
