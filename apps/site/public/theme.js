// Dark is the default (brand/brand.css); the visitor's choice is kept.
(() => {
    document.documentElement.classList.add('draws'); // diagrams: their text stays hidden until they are drawn
    try {
        const saved = localStorage.getItem('theme');
        if (saved) document.documentElement.dataset.theme = saved;
    } catch {
        // Storage may be blocked: the default then holds.
    }
})();
