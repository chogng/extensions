// Preloaded only by the simulated worker test. Older releases use execFile.
const childProcess = require('node:child_process');
const { syncBuiltinESMExports } = require('node:module');

for (const method of ['spawn', 'execFile']) {
  const launch = childProcess[method];
  childProcess[method] = (command, args, ...options) => command === process.env.ASH_FILE_RUNTIME
    ? launch(process.execPath, [command, ...args], ...options)
    : launch(command, args, ...options);
}
syncBuiltinESMExports();
