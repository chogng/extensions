// One isolated WASM heap per page. No disk cache or network language loader.
const { parentPort, workerData } = require('node:worker_threads');
const { readFileSync } = require('node:fs');
const { gunzipSync } = require('node:zlib');
const createEngine = require('tesseract.js-core/tesseract-core-lstm.js');

async function recognize({ png, language }) {
  const engine = await createEngine({ print() {}, printErr() {} });
  for (const code of language.split('+')) {
    const path = require.resolve(`@tesseract.js-data/${code}/4.0.0_best_int/${code}.traineddata.gz`);
    engine.FS.writeFile(code + '.traineddata', gunzipSync(readFileSync(path)));
  }
  const api = new engine.TessBaseAPI();
  if (api.Init(null, language, engine.OEM_LSTM_ONLY, null) !== 0) throw Error('OCR initialization failed');
  engine.FS.writeFile('/input', png);
  if (api.SetImageFile(1, 0) === 1) throw Error('Invalid page image');
  api.SetPageSegMode(engine.PSM_AUTO);
  if (api.Recognize(null) !== 0) throw Error('Recognition failed');
  // Tesseract separates Han tokens with spaces. Preserve line and column breaks.
  const text = api.GetUTF8Text().trim().replace(/(?<=\p{Script=Han}) (?=\p{Script=Han})/gu, '');
  const limit = 60000;
  parentPort.postMessage({
    text: text.slice(0, limit), text_truncated: text.length > limit,
    confidence: text ? api.MeanTextConf() : null,
  });
}

recognize(workerData).catch(error => { throw error; });
