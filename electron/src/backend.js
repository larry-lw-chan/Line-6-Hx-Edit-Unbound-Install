'use strict';

// The Workbench's Python backend (workbench_demo.py --electron) as a child process: it prints one ready line on
// stdout with the address it listens on, serves the page and its API there, and stops when its stdin closes.

const { spawn } = require('node:child_process');
const { EventEmitter } = require('node:events');

const READY_PREFIX = 'HX_EDIT_UNBOUND_READY ';
const LOG_TAIL = 40;

/** workbench_demo.py's ready line as {url, port}, or null for any other line. */
function parseReadyLine(line) {
  if (typeof line !== 'string' || !line.startsWith(READY_PREFIX)) return null;
  let value;
  try {
    value = JSON.parse(line.slice(READY_PREFIX.length));
  } catch (error) {
    return null;
  }
  if (!value || typeof value.url !== 'string' || typeof value.port !== 'number' || !Number.isInteger(value.port)) return null;
  return { url: value.url, port: value.port };
}

class Backend extends EventEmitter {
  /**
   * @param {{command: string, args: string[], cwd: string, env?: Record<string,string>}} options
   */
  constructor({ command, args, cwd, env = {} }) {
    super();
    this.command = command;
    this.args = args;
    this.cwd = cwd;
    this.env = { ...process.env, ...env };
    this.child = null;
    this.url = null;
    this.port = null;
    this.stopped = false;
  }

  /** Start the backend and resolve with {url, port} once it is listening. */
  start({ timeoutMs = 90000 } = {}) {
    return new Promise((resolve, reject) => {
      let settled = false;
      let stdout = '';
      let stderr = '';
      const stderrTail = [];

      const notes = () => (stderrTail.length ? '\n\n' + stderrTail.slice(-LOG_TAIL).join('\n') : '');

      const keep = line => {
        stderrTail.push(line);
        if (stderrTail.length > LOG_TAIL) stderrTail.shift();
        this.emit('log', `backend: ${line}`);
      };

      let timer = null;
      const finish = (error, value) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        if (error) reject(error);
        else resolve(value);
      };

      let child;
      try {
        child = spawn(this.command, this.args, {
          cwd: this.cwd,
          env: this.env,
          stdio: ['pipe', 'pipe', 'pipe'],
          windowsHide: true,
        });
      } catch (error) {
        reject(error);
        return;
      }
      this.child = child;

      timer = setTimeout(() => {
        finish(new Error(`The Workbench backend did not start within ${Math.round(timeoutMs / 1000)} seconds.${notes()}`));
        this.stop();
      }, timeoutMs);

      child.stdout.on('data', chunk => {
        stdout += chunk.toString('utf8');
        let cut;
        while ((cut = stdout.indexOf('\n')) >= 0) {
          const line = stdout.slice(0, cut).replace(/\r$/, '');
          stdout = stdout.slice(cut + 1);
          if (!line) continue;
          const ready = parseReadyLine(line);
          if (ready) {
            this.url = ready.url;
            this.port = ready.port;
            finish(null, ready);
          } else {
            keep(line);
          }
        }
      });

      child.stderr.on('data', chunk => {
        stderr += chunk.toString('utf8');
        let cut;
        while ((cut = stderr.indexOf('\n')) >= 0) {
          const line = stderr.slice(0, cut).replace(/\r$/, '');
          stderr = stderr.slice(cut + 1);
          if (line) keep(line);
        }
      });

      child.on('error', error => {
        this.child = null;
        finish(new Error(`Could not start the Workbench backend (${this.command}): ${error.message}`));
      });

      child.on('close', (code, signal) => {
        if (stderr.trim()) keep(stderr.trim());
        const wasReady = this.url !== null;
        this.child = null;
        this.url = null;
        this.port = null;
        if (!wasReady) {
          finish(new Error(`The Workbench backend stopped before it was ready (exit ${code}${signal ? ', ' + signal : ''}).${notes()}`));
        } else if (!this.stopped) {
          this.emit('exit', code, signal);
        }
      });
    });
  }

  /**
   * Stop the backend: closing its stdin lets workbench_demo.py stop serving by itself (its _stop_when_stdin_closes);
   * a backend that does not go is terminated, then killed.
   */
  stop({ graceMs = 2000 } = {}) {
    this.stopped = true;
    const child = this.child;
    if (!child) return Promise.resolve();
    return new Promise(resolve => {
      let finished = false;
      let term = null;
      let kill = null;
      const finish = () => {
        if (finished) return;
        finished = true;
        clearTimeout(term);
        clearTimeout(kill);
        resolve();
      };
      child.once('close', finish);
      try { child.stdin.end(); } catch (error) { /* its stdin is already closed */ }
      term = setTimeout(() => {
        try { child.kill('SIGTERM'); } catch (error) { /* gone */ }
      }, graceMs);
      kill = setTimeout(() => {
        try { child.kill('SIGKILL'); } catch (error) { /* gone */ }
        finish();
      }, graceMs * 3);
    });
  }
}

module.exports = { Backend, READY_PREFIX, parseReadyLine };
