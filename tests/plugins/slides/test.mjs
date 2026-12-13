import { verifyProvider } from '../../office_provider.mjs';

await verifyProvider('slides', 'Microsoft PowerPoint', { slide: 1, shapeId: 2, bold: true });
