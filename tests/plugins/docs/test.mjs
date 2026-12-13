import { verifyProvider } from '../../office_provider.mjs';

if (['0.7.0', '0.8.0', '0.9.0'].includes(process.argv[2])) {
  await verifyProvider('docs', 'Microsoft Word', { target: '末尾', bold: true });
}
