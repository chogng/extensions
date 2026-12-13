import { verifyProvider } from '../../office_provider.mjs';

if (process.argv[2] === '0.7.0') {
  await verifyProvider('docs', 'Microsoft Word', { target: '末尾', bold: true });
}
