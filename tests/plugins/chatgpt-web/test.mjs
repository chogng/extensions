// The published 1.0 releases used the original desktop metadata contract.
if (/^1\.0\.[0-2]$/.test(process.argv[2])) {
  await import('./published.mjs');
} else {
  await import('./archive.mjs');
  await import('./live.mjs');
}
