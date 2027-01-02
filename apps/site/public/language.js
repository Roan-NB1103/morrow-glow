// The page without a language opens the one that the visitor prefers: Japanese or English.
location.replace((navigator.languages || [navigator.language]).find((l) => /^(ja|en)\b/.test(l))?.startsWith('ja') ? '/ja' : '/en');
