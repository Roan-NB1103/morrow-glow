// The page without a language opens the visitor's: Japanese or English.
location.replace((navigator.languages || [navigator.language]).some((l) => l.startsWith('ja')) ? '/ja' : '/en');
