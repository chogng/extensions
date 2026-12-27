'use strict';

// Portable stdio entry for hosts with the native tool already installed.
const { spawn } = require('node:child_process');
const child = spawn('ty', ["server"], { stdio: 'inherit', windowsHide: true });
child.on('error', error => {
    console.error(error.message);
    process.exitCode = 1;
});
child.on('exit', code => { process.exitCode = code ?? 1; });
for (const signal of ['SIGINT', 'SIGTERM']) {
    process.on(signal, () => child.kill(signal));
}
