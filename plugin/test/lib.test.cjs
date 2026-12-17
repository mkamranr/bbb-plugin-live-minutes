// Unit tests for the plugin's pure logic. Run: npm test
// (compiles src/lib with tsconfig.test.json into .test-build/, then node --test).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const semver = require('semver');

const lib = (m) => require(path.join(__dirname, '..', '.test-build', m));
const { dominantDir, langDir } = lib('dir.js');
const { addCaption, addTranslation, captionText } = lib('store.js');
const { parsePrefs } = lib('prefs.js');
const { translate, uiLang } = lib('i18n.js');
const { Decimator, FRAME } = lib('mic.js');
const { adminSettings, DEFAULT_ADMIN } = lib('runtime.js');

test('direction follows the dominant script, not the first letter', () => {
  assert.equal(dominantDir('Microsoft تعمل على نظام جديد'), 'rtl');
  assert.equal(dominantDir('The meeting with محمد went well'), 'ltr');
  assert.equal(dominantDir(''), 'ltr');
  assert.equal(langDir('ar'), 'rtl');
  assert.equal(langDir('en-US'), 'ltr');
});

test('dir.ts stays ASCII (ranges as \\u escapes)', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'lib', 'dir.ts'));
  assert.equal([...src].filter((b) => b > 127).length, 0);
});

test('captions: dedupe, cap, late translations', () => {
  let list = [];
  const c = (id) => ({ id, speakerId: 'u', speaker: 'A', lang: 'en', text: `t${id}`, tr: {}, ts: id });
  for (let i = 0; i < 5; i += 1) list = addCaption(list, c(i), 3);
  assert.deepEqual(list.map((x) => x.id), [2, 3, 4]);
  assert.equal(addCaption(list, c(4), 3), list);                  // duplicate id: unchanged
  list = addTranslation(list, 3, { ar: 'نص' });
  assert.deepEqual(captionText(list[1], 'ar'), { text: 'نص', translated: true });
  assert.deepEqual(captionText(list[1], 'fr'), { text: 't3', translated: false });   // no fr: original
  assert.deepEqual(captionText(list[1], 'orig'), { text: 't3', translated: false });
});

test('prefs: garbage in, defaults out', () => {
  assert.deepEqual(parsePrefs('not json'), { show: null, readLang: 'orig', speak: '', size: 'm', transcribeMe: true });
  assert.deepEqual(parsePrefs('{"show":false,"size":"xl","transcribeMe":false,"readLang":"ar"}'),
    { show: false, readLang: 'ar', speak: '', size: 'm', transcribeMe: false });
});

test('i18n: Arabic, fallback to English, variables', () => {
  assert.equal(uiLang('ar-SA'), 'ar');
  assert.equal(uiLang('pt-BR'), 'en');
  assert.equal(translate('ar', 'tabMinutes'), 'المحضر');
  assert.equal(translate('de', 'tabMinutes'), 'Minutes');
  assert.equal(translate('en', 'people', { n: 3 }), '3 connected');
});

test('i18n: every Arabic key exists in English', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'lib', 'i18n.ts'), 'utf8');
  const block = (name) => src.slice(src.indexOf(`const ${name}`), src.indexOf('};', src.indexOf(`const ${name}`)));
  const keys = (b) => [...b.matchAll(/^\s+(\w+):/gm)].map((m) => m[1]);
  const en = new Set(keys(block('en')));
  const ar = keys(block('ar'));
  assert.ok(ar.length > 50);
  assert.deepEqual(ar.filter((k) => !en.has(k)), []);
});

test('decimator: 48 kHz -> 16 kHz Int16 frames of 100 ms', () => {
  const frames = [];
  const d = new Decimator(48000, (b) => frames.push(new Int16Array(b)));
  d.push(new Float32Array(48000).fill(0.5));      // one second at 48 kHz
  assert.equal(frames.length, 10);
  assert.equal(frames[0].length, FRAME);
  assert.ok(Math.abs(frames[0][0] - 0.5 * 0x7fff) < 2);
  const frames2 = [];
  const d2 = new Decimator(44100, (b) => frames2.push(b));
  d2.push(new Float32Array(44100));
  assert.ok(frames2.length === 10 || frames2.length === 9);
});

test('admin settings: defaults and a safe server path', () => {
  assert.deepEqual(adminSettings(undefined), DEFAULT_ADMIN);
  assert.equal(adminSettings({ serverPath: '/lm/' }).serverPath, '/lm');
  assert.equal(adminSettings({ serverPath: 'https://evil.example/x' }).serverPath, DEFAULT_ADMIN.serverPath);
  assert.equal(adminSettings({ serverPath: '/x"><script>' }).serverPath, DEFAULT_ADMIN.serverPath);
  assert.equal(adminSettings({ showSubtitlesByDefault: 'false' }).showSubtitlesByDefault, false);
});

test('manifests accept the SDK versions their BigBlueButton releases report', () => {
  const read = (f) => JSON.parse(fs.readFileSync(path.join(__dirname, '..', f), 'utf8'));
  const m40 = read('manifest.bbb40.json');
  const m30 = read('manifest.bbb30.json');
  const pkg = read('package.json');
  // BBB 4.0 builds report SDK 0.1.x (e.g. 0.1.20 on 4.0.0-beta.4) or 1.0.0-beta.x on later builds
  for (const v of ['0.1.20', '0.1.26', '1.0.0-beta.2', '1.0.0-beta.4']) {
    assert.ok(semver.satisfies(v, m40.requiredSdkVersion), `4.0 manifest must accept ${v}`);
  }
  assert.ok(!semver.satisfies('0.0.105', m40.requiredSdkVersion), '4.0 bundle must not load on 3.0');
  assert.ok(semver.satisfies('0.0.105', m30.requiredSdkVersion));
  assert.ok(!semver.satisfies('0.1.20', m30.requiredSdkVersion), '3.0 bundle must not load on 4.0');
  // a bare pre-release range crashes BBB 4.0.0-beta.4's parser - never declare one alone
  assert.ok(!/^\^?1\.0\.0-beta\.\d+$/.test(m40.requiredSdkVersion));
  assert.equal(m40.version, pkg.version);
  assert.equal(m30.version, pkg.version);
  assert.equal(m40.name, 'LiveMinutes');
  assert.ok(!('settingsSchema' in m30), 'BBB 3.0 manifests stay minimal');
});
