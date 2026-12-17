#!/usr/bin/env node

const { spawn } = require("node:child_process");

// Run npm's JS entry point on Windows without passing CLI arguments through cmd.exe.
const windows = process.platform === "win32";
const path = require("node:path");
const npxCli = path.join(path.dirname(process.execPath), "node_modules/npm/bin/npx-cli.js");
const args = process.argv.slice(2);
const session = process.env.PLAYWRIGHT_CLI_SESSION;
if (session && !args.some(arg => /^(-s|--session)(=|$)/.test(arg))) {
  args.unshift(`-s=${session}`);
}

const child = spawn(
  windows ? process.execPath : "npx",
  [
    ...(windows ? [npxCli] : []),
    // Resolve the pinned tool outside the project's dependency and devEngines rules.
    // npx still launches the CLI in the caller's working directory.
    "--prefix",
    __dirname,
    "--yes",
    "--package",
    "@playwright/cli@0.1.26",
    "playwright-cli",
    ...args,
  ],
  { stdio: "inherit" },
);

child.once("error", (error) => {
  console.error(`Unable to start the official Playwright CLI package: ${error.message}`);
  process.exitCode = 1;
});

child.once("exit", (code, signal) => {
  if (signal) {
    process.kill(process.pid, signal);
    return;
  }
  process.exitCode = code ?? 1;
});
