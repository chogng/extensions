// A single-page worker or a document-scoped export process owns the WASM heap.
const { isMainThread, parentPort, workerData } = require('node:worker_threads');
const { readFileSync } = require('node:fs');
const { gunzipSync } = require('node:zlib');
const createEngine = require('tesseract.js-core/tesseract-core-lstm.js');

function positions(tsv, width, height) {
  const words = [];
  let truncated = false;
  for (const row of tsv.split(/\r?\n/)) {
    const fields = row.split('\t');
    if (fields[0] !== '5' || fields.length < 12) continue;
    const [, , block, paragraph, line, , x, y, w, h, confidence] = fields.slice(0, 11).map(Number);
    const text = fields.slice(11).join('\t').trim();
    if (!text) continue;
    if (words.length >= 1200) {
      truncated = true;
      break;
    }
    const left = Math.max(0, x);
    const top = Math.max(0, y);
    const right = Math.min(width, x + w);
    const bottom = Math.min(height, y + h);
    if (![left, top, right, bottom, confidence, block, paragraph, line].every(Number.isFinite)
        || right <= left || bottom <= top || confidence < 0 || confidence > 100 || text.length > 256) {
      truncated = true;
      continue;
    }
    words.push({
      text, confidence, block, paragraph, line,
      bounds: { x: left / width, y: top / height, width: (right - left) / width, height: (bottom - top) / height },
    });
  }
  return { words, words_truncated: truncated };
}

async function createRecognizer(language) {
  const engine = await createEngine({ print() {}, printErr() {} });
  for (const code of language.split('+')) {
    const path = require.resolve(`@tesseract.js-data/${code}/4.0.0_best_int/${code}.traineddata.gz`);
    engine.FS.writeFile(code + '.traineddata', gunzipSync(readFileSync(path)));
  }
  const api = new engine.TessBaseAPI();
  if (api.Init(null, language, engine.OEM_LSTM_ONLY, null) !== 0) throw Error('OCR initialization failed');
  return page => {
    engine.FS.writeFile('/input', page.png);
    try {
      return recognize(api, engine, page);
    } finally {
      api.Clear();
      engine.FS.unlink('/input');
    }
  };
}

function recognize(api, engine, { width, height }) {
  if (api.SetImageFile(1, 0) === 1) throw Error('Invalid page image');
  api.SetPageSegMode(engine.PSM_AUTO);
  if (api.Recognize(null) !== 0) throw Error('Recognition failed');
  // Tesseract separates Han tokens with spaces. Preserve line and column breaks.
  const text = api.GetUTF8Text().trim().replace(/(?<=\p{Script=Han}) (?=\p{Script=Han})/gu, '');
  // Stay within the UTF-16 budget without splitting a supplementary character.
  const last = text.charCodeAt(59999);
  const limit = last >= 0xd800 && last <= 0xdbff ? 59999 : 60000;
  return {
    text: text.slice(0, limit), text_truncated: text.length > limit,
    confidence: text ? api.MeanTextConf() : null,
    ...positions(api.GetTSVText(0), width, height),
  };
}

module.exports = createRecognizer;
if (!isMainThread) {
  createRecognizer(workerData.language).then(recognize => parentPort.postMessage(recognize(workerData)));
}
