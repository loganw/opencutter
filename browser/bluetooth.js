// SPDX-License-Identifier: GPL-3.0-or-later
// GATT/GPGL constants and sequencing derived from OpenCutter device/protocol.py and daemon.py.
export const SERVICE = 'e2088282-4fde-42f9-bb22-6ec3c7ed8f91';
const DATA = '6d92661d-f429-4d67-929b-28e7a9780912';
const REPLY = '8dcf199a-30e7-4bd4-beb6-beb57dca866c';
const STATUS = '61490654-b5b4-458c-a867-9e15bc1471e0';
const encoder = new TextEncoder();
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const timeout = (promise, ms, message) => {
  let timer;
  return Promise.race([promise, new Promise((_, reject) => {timer = setTimeout(() => reject(new Error(message)), ms);})]).finally(() => clearTimeout(timer));
};
export class CameoBluetooth {
  constructor(notify = () => {}) {
    this.notify = notify; this.connected = false; this.running = false;
    this.cancelled = false; this.motion = false; this.pending = null; this.buffer = [];
    this.tail = Promise.resolve(); this.stopPromise = null; this.fault = null;
  }
  async connect(bluetooth = navigator.bluetooth) {
    if (this.running || this.connecting || this.connected) throw new Error('Disconnect the existing session first.');
    if (!bluetooth) throw new Error('Web Bluetooth is unavailable. Open this page in Chrome on macOS.');
    this.connecting = true; this.fault = null; this.cancelled = false;
    try {
      this.device = await bluetooth.requestDevice({filters: [{services: [SERVICE]}, {namePrefix: 'CAMEO'}], optionalServices: [SERVICE]});
      this.device.addEventListener('gattserverdisconnected', () => this.lost());
      const server = await this.device.gatt.connect();
      const service = await server.getPrimaryService(SERVICE);
      this.data = await service.getCharacteristic(DATA);
      for (const [uuid, status] of [[REPLY, false], [STATUS, true]]) {
        const characteristic = await service.getCharacteristic(uuid);
        characteristic.addEventListener('characteristicvaluechanged', e => this.receive(e.target.value, status));
        await characteristic.startNotifications();
      }
      this.connected = true;
      await delay(500);
      const status = await this.query([27, 5]);
      if (!['0', '2'].includes(status)) throw new Error('Machine is busy, paused or unclear. Release it in Studio, then reconnect.');
      const model = await this.query(encoder.encode('FG\x03'));
      if (!/^CAMEO 4 PLUS V(?:1|5)\.\d{2} {4}$/.test(model)) throw new Error('This test requires an identified CAMEO 4 PLUS on firmware 1.xx or 5.xx.');
      this.model = model.trim();
      this.notify(`${this.model} · ${status === '0' ? 'Ready' : 'Load media'} · physical compatibility unverified`);
      return this.model;
    } catch (error) {
      await this.disconnect(); throw error;
    } finally { this.connecting = false; }
  }
  lost() {
    this.connected = false; this.cancelled = true;
    this.pending?.reject(new Error('Bluetooth disconnected. No automatic resume.'));
    this.pending = null;
    this.notify(this.motion ? 'Connection lost; motion may continue. Use the machine controls. No automatic resume.' : 'Disconnected');
  }
  receive(view, status) {
    const bytes = new Uint8Array(view.buffer, view.byteOffset, view.byteLength);
    if (status) {
      const value = new TextDecoder().decode(bytes);
      if (this.motion && !['0\x03', '1\x03'].includes(value)) {
        this.fault = new Error('Machine paused, unloaded, cancelled or reported an unknown state. Job will not resume.');
        this.cancelled = true;
        this.pending?.reject(this.fault);
        void this.stop().catch(() => {});
      }
      return;
    }
    for (const byte of bytes) {
      if (byte === 3) {
        const text = new TextDecoder('ascii').decode(new Uint8Array(this.buffer)); this.buffer = [];
        const pending = this.pending; this.pending = null;
        pending?.resolve(text);
      } else this.buffer.push(byte);
      if (this.buffer.length > 256) { this.pending?.reject(new Error('Malformed reply')); this.buffer = []; }
    }
  }
  write(bytes, stop = false) {
    const task = this.tail.then(async () => {
      if (!this.connected || (!stop && (this.cancelled || this.fault))) throw new Error('Session ended. Reconnect explicitly.');
      await this.data.writeValueWithResponse(new Uint8Array(bytes));
    });
    this.tail = task.catch(() => {});
    return timeout(task, 4000, 'Bluetooth write timed out; delivery is uncertain.');
  }
  async query(bytes) {
    if (this.pending) throw new Error('A query is already pending.');
    if (this.buffer.length) throw new Error('Unframed reply; reconnect before continuing.');
    let resolve, reject;
    const response = new Promise((a, b) => {resolve = a; reject = b;});
    // Attach immediately: disconnect may reject while a write is pending.
    response.catch(() => {});
    this.pending = {resolve, reject};
    try { await this.write(bytes); return await timeout(response, 4000, 'No reply. Reconnect; query was not retried.'); }
    finally { this.pending = null; }
  }
  async ready(afterWrite = false) {
    if (afterWrite) await delay(500); // upstream FIRST_POLL: do not accept pre-consumption Ready
    const deadline = Date.now() + 30000;
    do {
      if (this.cancelled || this.fault) throw this.fault || new Error('Cancelled');
      const status = await this.query([27, 5]);
      if (status === '0') return;
      if (!afterWrite || status !== '1') throw new Error(`Machine is not ready (status ${JSON.stringify(status)}). Nothing resumes automatically.`);
      await delay(400);
    } while (Date.now() < deadline);
    throw new Error('Machine stayed busy; stopping the test.');
  }
  async penCheck() {
    const tools = await this.query([27, 21]);
    if (!/^ 7, [0-8]$/.test(tools)) throw new Error('Holder 1 must report Sketch Pen (code 7). Check the tool adapter.');
  }
  async runTest(plan, confirmed) {
    if (!confirmed || !plan.testEligible || plan.mode !== 'pen' || !this.model || !this.connected || this.running || this.cancelled) throw new Error('Confirm the loaded pen, mat and scrap after a successful connection.');
    // Independent contract check; preview editing or arbitrary input cannot broaden milestone 1.
    if (JSON.stringify(plan.paths) !== JSON.stringify([[[10,10],[30,10]],[[70,50],[90,50]]])) throw new Error('Only the original two-stroke test is enabled.');
    this.completed = false; this.running = true; this.motion = false; this.stopPromise = null; this.fault = null;
    try {
      await this.ready(); await this.penCheck();
      for (const step of plan.steps) {
        if (this.cancelled) throw new Error('Cancelled');
        await this.ready();
        this.notify(step.title);
        if (step.kind === 'units') {
          const reply = await this.query(encoder.encode('U\x03'));
          const match = /^\s*(\d+),(\d+)\s*$/.exec(reply);
          if (!match || +match[1] !== plan.expectedUnits[0] || +match[2] !== plan.expectedUnits[1]) throw new Error('Loaded mat does not report the expected 15 × 15 in unit window.');
        } else {
          for (const bytes of step.writes) {
            if (new TextDecoder().decode(new Uint8Array(bytes)).split('\x03').some(c => c.startsWith('D'))) await this.penCheck();
            if (this.cancelled) throw new Error('Cancelled');
            this.motion = true;
            await this.write(bytes);
          }
          await this.ready(true);
        }
      }
      this.motion = false;
      this.completed = true;
      this.notify('Test finished. Measure both strokes: 20 mm each. The diagonal must have no ink.');
    } catch (error) {
      this.cancelled = true;
      if (this.motion) {
        try { await this.stop(); } catch { /* stop reports uncertainty; never retry motion */ }
      }
      throw error;
    } finally {
      // Every run, including a successful run, consumes the session. No replay or resume.
      this.running = false;
      this.device?.gatt.disconnect(); this.connected = false; this.model = null;
      if (this.completed) this.notify('Test finished. Measure both strokes: 20 mm each; the diagonal must have no ink. Reconnect for another test.');
    }
  }
  async stop() {
    this.cancelled = true;
    if (this.stopPromise) return this.stopPromise;
    if (!this.motion) return;
    this.pending?.reject(new Error('Cancelled')); this.pending = null;
    this.stopPromise = (async () => {
      try {
        await timeout(this.tail, 2000, 'Prior write still pending');
        await this.write([27, 9], true); await delay(300); await this.write([27, 9], true);
        this.notify('Cancel commands acknowledged. Confirm the machine stopped; unload before reconnecting.');
      } catch (error) {
        this.notify('Stop could not be confirmed. Motion may continue: use the machine controls.');
        throw error;
      }
    })();
    return this.stopPromise;
  }
  async disconnect() {
    try { if (this.motion) await this.stop(); }
    finally { this.device?.gatt.disconnect(); this.connected = false; this.model = null; this.cancelled = true; }
  }
}
