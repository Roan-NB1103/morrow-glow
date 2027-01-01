(() => {
    'use strict';
    const root = document.documentElement;
    const dark = () => (root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches);

    // Diagrams. The source is kept, because a change of the theme draws them again.
    const diagrams = [...document.querySelectorAll('pre.mermaid')];
    const sources = diagrams.map((d) => d.textContent);
    async function draw() {
        if (diagrams.length === 0 || !window.mermaid) return;
        diagrams.forEach((d, i) => {
            d.removeAttribute('data-processed');
            d.textContent = sources[i];
        });
        window.mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', theme: dark() ? 'dark' : 'neutral', fontFamily: 'system-ui, sans-serif', flowchart: { wrappingWidth: 260 } });
        await window.mermaid.run({ nodes: diagrams });
    }
    window.addEventListener('load', () => void draw());

    document.getElementById('theme').addEventListener('click', () => {
        root.dataset.theme = dark() ? 'light' : 'dark';
        localStorage.setItem('theme', root.dataset.theme);
        void draw();
    });

    const menu = document.getElementById('menu');
    menu?.addEventListener('click', () => {
        const open = document.getElementById('contents').classList.toggle('open');
        menu.setAttribute('aria-expanded', String(open));
    });
    const here = document.querySelector('#contents [aria-current]');
    if (here) here.parentElement.scrollTop = here.offsetTop - here.parentElement.clientHeight / 2; // in the middle

    // A copy button on each command and code example.
    const ja = root.lang === 'ja';
    for (const block of document.querySelectorAll('pre:not(.mermaid)')) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'copy';
        button.textContent = ja ? 'コピー' : 'Copy';
        button.addEventListener('click', async () => {
            await navigator.clipboard.writeText(block.querySelector('code').textContent);
            button.textContent = ja ? 'コピーしました' : 'Copied';
            setTimeout(() => (button.textContent = ja ? 'コピー' : 'Copy'), 1500); // milliseconds
        });
        const box = document.createElement('div');
        box.className = 'code';
        block.replaceWith(box);
        box.append(block, button);
    }

    // The heading that is being read, in the list on the right.
    const links = new Map([...document.querySelectorAll('.toc a')].map((a) => [decodeURIComponent(a.hash.slice(1)), a]));
    const seen = new IntersectionObserver(
        (entries) => {
            for (const e of entries) {
                if (!e.isIntersecting) continue;
                for (const a of links.values()) a.removeAttribute('aria-current');
                links.get(e.target.id)?.setAttribute('aria-current', 'true');
            }
        },
        { rootMargin: '-80px 0px -70% 0px' }, // the upper part of the window, below the header
    );
    for (const id of links.keys()) {
        const heading = document.getElementById(id);
        if (heading) seen.observe(heading);
    }

    // Search: every word must stand in the section. No split into words, which
    // Japanese text does not show by spaces.
    const MOST = 20; // results shown
    const AROUND = 40; // characters before and after the first match
    const dialog = document.getElementById('search');
    const input = dialog.querySelector('input');
    const list = dialog.querySelector('ul');
    let sections;
    async function open() {
        dialog.showModal();
        input.select();
        sections ??= await (await fetch(`/${root.lang}/search.json`)).json();
        show();
    }
    function show() {
        const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
        list.replaceChildren();
        if (words.length === 0 || !sections) return;
        const found = sections
            .map((s) => {
                const title = `${s.page} ${s.heading}`.toLowerCase();
                const text = s.text.toLowerCase();
                if (!words.every((w) => title.includes(w) || text.includes(w))) return null;
                return { s, rank: words.filter((w) => title.includes(w)).length, at: Math.max(0, text.indexOf(words[0])) };
            })
            .filter(Boolean)
            .sort((a, b) => b.rank - a.rank)
            .slice(0, MOST);
        for (const { s, at } of found) {
            const link = document.createElement('a');
            link.href = s.address;
            const name = document.createElement('strong');
            name.textContent = s.page === s.heading ? s.page : `${s.page} › ${s.heading}`;
            const text = document.createElement('span');
            text.textContent = s.text.slice(Math.max(0, at - AROUND), at + 2 * AROUND);
            link.append(name, text);
            link.addEventListener('click', () => dialog.close());
            const item = document.createElement('li');
            item.append(link);
            list.append(item);
        }
        if (found.length === 0) {
            const item = document.createElement('li');
            item.textContent = list.dataset.none;
            list.append(item);
        }
    }
    input.addEventListener('input', show);
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') list.querySelector('a')?.click();
    });
    dialog.addEventListener('click', (e) => e.target === dialog && dialog.close());
    document.getElementById('search-open').addEventListener('click', () => void open());
    document.addEventListener('keydown', (e) => {
        if (dialog.open || e.target.closest('input, textarea')) return;
        if (e.key === '/' || (e.key === 'k' && (e.ctrlKey || e.metaKey))) {
            e.preventDefault();
            void open();
        }
    });
})();
