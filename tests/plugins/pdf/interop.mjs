// Independent checks for the synthetic copies supplied by test.py.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const { pages, edits, kind, sizes } = JSON.parse(readFileSync(0, 'utf8'));
const pdfjs = await import(pathToFileURL(process.env.ASH_TEST_PDFJS).href);
const task = pdfjs.getDocument({
  data: new Uint8Array(readFileSync(process.argv[2])),
  isEvalSupported: false, useSystemFonts: false, disableFontFace: true, verbosity: 0,
});
try {
  const document = await task.promise;
  assert.equal(document.numPages, pages);
  if (kind) {
    if (kind === 'redact' || kind === 'sanitize') {
      assert.equal(await document.getAttachments(), null);
      assert.equal(await document.getJSActions(), null);
      const { info, metadata } = await document.getMetadata();
      assert.equal(info.Title, undefined);
      assert.equal(metadata, null);
    }
    for (let number = 1; number <= pages; number++) {
      const page = await document.getPage(number);
      const { width, height } = page.getViewport({ scale: 1 });
      assert.deepEqual([width, height], sizes[number - 1]);
      const text = (await page.getTextContent()).items.map(item => item.str).join('');
      if (kind === 'redact' || kind === 'rotated' || kind === 'scaled') {
        assert.equal(text, '');
        assert.equal(page.rotate, 0);
      } else if (kind === 'sanitize') {
        assert.ok(text.includes(number === 1 ? 'VISIBLESECRET' : 'Unmarked page'));
      } else if (kind === 'crop') {
        assert.equal(page.rotate, (number - 1) * 90);
      }
      assert.deepEqual(await page.getAnnotations(), []);
    }
  } else if (edits) {
    const fields = await document.getFieldObjects();
    const page = await document.getPage(1);
    assert.equal(Object.keys(fields).length, 7);
    assert.equal((await page.getAnnotations()).filter(row => row.subtype === 'Widget').length, 8);
    for (const [name, value] of Object.entries({ ...edits, fixed: 'seed' })) {
      const values = fields[name].filter(item => item.type).map(item => item.value);
      const expected = name === 'agree' || name === 'method' ? value.slice(1) : value;
      assert.deepEqual(values, name === 'method' ? [expected, expected] : [expected], name);
    }
  } else {
    for (let number = 1; number <= pages; number++) {
      const page = await document.getPage(number);
      assert.equal(page.rotate, (number - 1) * 90);
      const { items } = await page.getTextContent();
      const text = items.map(item => item.str).join('');
      assert.ok(text.includes('English Report 2026'));
      assert.ok(text.includes('\u4e2d\u6587\u6d4b\u8bd5'));
    }
  }
} finally {
  await task.destroy();
}
