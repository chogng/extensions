'use strict';
const { existsSync } = require('node:fs');
const { join } = require('node:path');
const { createInterface } = require('node:readline');

// The host supplies this channel only in a verified, offline launch directory.
// The plugin never picks a process, a window or a COM object.
class OfficeDesktop {
  #channel;
  #connections = new Set();

  static fromHost() {
    if (process.platform !== 'win32' || !existsSync(join(__dirname, 'ash-desktop.cjs'))) return undefined;
    return new OfficeDesktop(require('./ash-desktop.cjs'));
  }

  constructor(channel) {
    this.#channel = channel;
  }

  get input() { return this.#channel.input; }
  probe() { return this.#channel.probe(); }

  open({ canRetire, onClose }) {
    if (this.#connections.size >= 16) {
      const idle = [...this.#connections].find(item => !item.pending && item.canRetire());
      if (!idle) return undefined;
      idle.close();
    }
    const connection = new DesktopConnection(this.#channel.open(), canRetire, () => {
      this.#connections.delete(connection);
      onClose();
    });
    this.#connections.add(connection);
    return connection;
  }
}

class DesktopConnection {
  #worker;
  #resolve;
  #timer;
  #onClose;

  constructor(worker, canRetire, onClose) {
    this.#worker = worker;
    this.canRetire = canRetire;
    this.#onClose = onClose;
    const close = () => this.close();
    worker.on('error', close);
    worker.on('exit', close);
    worker.stdin.on('error', close);
    worker.stderr.resume();
    const lines = createInterface({ input: worker.stdout, crlfDelay: Infinity });
    lines.on('close', close);
    lines.on('error', close);
    lines.on('line', line => {
      try {
        const result = JSON.parse(line);
        if (!this.pending || typeof result?.kind !== 'string' || result.kind === 'unavailable') return this.close();
        clearTimeout(this.#timer);
        this.#timer = setTimeout(close, 30 * 60000);
        const resolve = this.#resolve;
        this.#resolve = undefined;
        resolve(result);
      } catch { this.close(); }
    });
  }

  get pending() { return !!this.#resolve; }

  close() {
    const worker = this.#worker;
    if (!worker) return;
    this.#worker = undefined;
    clearTimeout(this.#timer);
    this.#onClose();
    this.#resolve?.({ kind: 'unavailable' });
    this.#resolve = undefined;
    worker.kill();
  }

  async request({ stamp }) {
    if (!this.#worker) return { kind: 'unavailable' };
    if (this.pending) return { kind: 'busy' };
    return new Promise(resolve => {
      clearTimeout(this.#timer);
      this.#timer = setTimeout(() => this.close(), 15000);
      this.#resolve = resolve;
      // The broker already has the authorized call and its exact arguments.
      // Never echo document text or supply a second command over the pipe.
      try { this.#worker.stdin.write(JSON.stringify({ stamp }) + '\n'); }
      catch { this.close(); }
    });
  }
}

module.exports = { OfficeDesktop };
