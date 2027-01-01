// mdBook's search splits text at spaces, so it finds no Japanese word. This
// replaces the lookup with a plain substring search over the same index; the
// rest of mdBook's search (field, result list, keys) stays as it is.
(function () {
    'use strict';
    if (typeof elasticlunr === 'undefined') {
        return;
    }
    const CONTEXT_CHARS = 60; // text shown on each side of a match, about two lines
    const TITLE_SCORE = 10; // a match in a heading comes before any match in the text
    const load = elasticlunr.Index.load;

    // mdBook marks a term only at the start of a word, hence the spaces.
    function excerpt(body, term) {
        const at = body.toLowerCase().indexOf(term);
        if (at < 0) {
            return body.slice(0, 2 * CONTEXT_CHARS);
        }
        const end = at + term.length;
        return body.slice(Math.max(0, at - CONTEXT_CHARS), at) + ' ' + body.slice(at, end) + ' ' +
            body.slice(end, end + CONTEXT_CHARS);
    }

    elasticlunr.Index.load = function (data) {
        const index = load.call(elasticlunr.Index, data);
        const docs = Object.entries(index.documentStore.docs);
        index.search = function (query) {
            const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
            if (terms.length === 0) {
                return [];
            }
            const results = [];
            for (const [ref, doc] of docs) {
                const title = doc.title.toLowerCase();
                const text = (doc.breadcrumbs + ' ' + doc.body).toLowerCase();
                if (terms.every((term) => text.includes(term))) {
                    const score = terms.reduce((sum, term) => sum + (title.includes(term) ? TITLE_SCORE : 1), 0);
                    results.push({ ref, score, doc: { ...doc, body: excerpt(doc.body, terms[0]) } });
                }
            }
            return results.sort((a, b) => b.score - a.score);
        };
        return index;
    };
})();
