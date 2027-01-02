// The theme that the visitor chose; without a choice the system's (site.css).
(() => {
    document.documentElement.classList.add('draws'); // diagrams: their text stays hidden until they are drawn
    const saved = localStorage.getItem('theme');
    if (saved) document.documentElement.dataset.theme = saved;
})();
