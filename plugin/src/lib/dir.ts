// Text direction by DOMINANT script, not by the first strong character.
// An Arabic sentence that begins with an English product name ("Microsoft ...")
// must still read right-to-left; dir="auto" would make it left-to-right.
// Keep this file ASCII: the ranges are written as \u escapes on purpose.

const RTL = /[\u0590-\u05FF\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]/;
const LTR = /[A-Za-z\u00C0-\u024F\u0370-\u03FF\u0400-\u04FF]/;

export function dominantDir(text: string): 'rtl' | 'ltr' {
  let rtl = 0;
  let ltr = 0;
  for (const ch of text || '') {
    if (RTL.test(ch)) rtl += 1;
    else if (LTR.test(ch)) ltr += 1;
  }
  return rtl > ltr ? 'rtl' : 'ltr';
}

const RTL_LANGS = new Set(['ar', 'fa', 'ur', 'he']);

export function langDir(lang: string): 'rtl' | 'ltr' {
  return RTL_LANGS.has((lang || '').slice(0, 2).toLowerCase()) ? 'rtl' : 'ltr';
}
