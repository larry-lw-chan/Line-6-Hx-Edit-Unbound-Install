'use strict';
// setValues (a version's knobs written back after a model switch): one undo step around the writes, the writes inside
// it with flags 0, then a refresh write of each for HX Edit's views; nothing written when one value does not fit.
const assert = require('node:assert/strict');
const {installTargetBinding: install, targetBindingGuards: guards} = require('../../frontend/ui/target_binding.js');
const memory = new Map(), text = new Map(), native = new Map();
let address = 0x20000000;
const calls = [];
class Pointer {
  constructor(value) { this.value = Number(value); }
  add(n) { return new Pointer(this.value + n); }
  isNull() { return this.value === 0; }
  equals(other) { return this.value === other.value; }
  readU32() { return Number(memory.get(this.value) || 0) >>> 0; }
  readS32() { return this.readU32() | 0; }
  readU8() { return this.readU32() & 255; }
  writeU32(value) { memory.set(this.value, value); return this; }
  writeS32(value) { memory.set(this.value, value); return this; }
  writeU8(value) { memory.set(this.value, value); return this; }
  readPointer() { return new Pointer(this.readU32()); }
  readFloat() { return Number(memory.get(this.value) || 0); }
  writeFloat(value) { memory.set(this.value, value); }
  writeByteArray(bytes) { for (let i = 0; i < bytes.length; i++) memory.set(this.value + i, bytes[i]); }
  readUtf8String(length) { return text.get(this.value).slice(0, length); }
  readByteArray(size) { return Uint8Array.from(Buffer.from(guards[(this.value - 0x400000).toString(16)] || '00'.repeat(size), 'hex')).buffer; }
}
const p = value => new Pointer(value);
function alloc(size) { const result = p(address); address += size + 32; return result; }
function utf8(value) { const result = alloc(value.length + 1); text.set(result.value, value); return result; }
function putString(object, value) {
  const rep = alloc(20), data = utf8(value);
  object.add(4).writeU32(rep.value); rep.add(4).writeU32(value.length); rep.add(16).writeU32(data.value);
}
function getString(object) { const rep = object.add(4).readPointer(); return rep.add(16).readPointer().readUtf8String(rep.add(4).readU32()); }
const TYPES = {Drive: 8, Bass: 8, Polarity: 11, '@enabled': 11, Index: 5};
function putValue(pointer, key, value) {
  if (typeof value === 'string') { pointer.writeU32(10); const object = alloc(8); putString(object, value); pointer.add(8).writeU32(object.value); return; }
  pointer.writeU32(TYPES[key] || 8);
  pointer.add(8).writeU32(typeof value === 'boolean' ? (value ? 1 : 0) : value);
}
function getValue(pointer) {
  const type = pointer.readU32();
  if (type === 10) return getString(pointer.add(8).readPointer());
  if (type === 11) return pointer.add(8).readU8() !== 0;
  return pointer.add(8).readFloat();
}
global.Process = {arch: 'ia32', pointerSize: 4, mainModule: {base: p(0x400000)}, getCurrentThreadId: () => 42};
global.Memory = {alloc, allocUtf8String: utf8};
global.NativeFunction = function (at) { assert.ok(native.has(at.value - 0x400000), (at.value - 0x400000).toString(16)); return native.get(at.value - 0x400000); };
const editor = alloc(0x300), table = 0xd63dfc;
editor.writeU32(table);
p(table + 0x7c).writeU32(0x9178c0); p(table + 0x88).writeU32(0x904f50); p(table + 0xdc).writeU32(0x91aaf0);
p(table + 0xd4).writeU32(0x400000 + 0x4ffa80); p(table + 0xd8).writeU32(0x400000 + 0x5044b0);
const block = {'@model': 'HD2_AmpNAMLite16', Index: 29, Drive: 0.5, Bass: 0.5, Polarity: false, '@enabled': true};
native.set(0x1a6ac0, (out, source) => { out.writeU32(10); const object = alloc(8); putString(object, text.get(source.value)); out.add(8).writeU32(object.value); return out; });
native.set(0x1a1b30, value => { value.writeU32(9); });
native.set(0x23cb50, (_model, out) => out);
native.set(0x504f50, (_editor, dsp, name, key, out) => {
  const parameter = getValue(key);
  if (dsp !== 0 || getValue(name) !== 'block3' || !Object.hasOwn(block, parameter)) return -1;
  putValue(out, parameter, block[parameter]); return 0;
});
native.set(0x5178c0, (_editor, dsp, name, key, value, flags) => {
  const parameter = getValue(key);
  calls.push(['write', parameter, getValue(value), flags >>> 0]);
  block[parameter] = getValue(value); return 0;
});
native.set(0x4ffa80, (_editor, flags) => { calls.push(['open', flags >>> 0]); return 0; });
native.set(0x5044b0, (_editor, outcome) => { calls.push(['close', outcome]); return 0; });

const api = install();
assert.deepEqual(api.setValues(editor, 0, 'block3', {Drive: 1, Bass: 0.04, Polarity: true}), ['Drive', 'Bass', 'Polarity']);
assert.deepEqual(calls, [
  ['open', 0x80000000],
  ['write', 'Drive', 1, 0], ['write', 'Bass', 0.04, 0], ['write', 'Polarity', true, 0],
  ['close', 0],
  ['write', 'Drive', 1, 0x40000000], ['write', 'Bass', 0.04, 0x40000000], ['write', 'Polarity', true, 0x40000000]]);
assert.equal(block.Drive, 1); assert.equal(block.Bass, 0.04); assert.equal(block.Polarity, true);
assert.equal(block.Index, 29, 'the slot is never written');

// nothing at all when a value does not fit its stored type, the slot, a model or a place
calls.length = 0;
assert.throws(() => api.setValues(editor, 0, 'block3', {Drive: 0.7, '@enabled': 3}), /does not fit/);
for (const bad of [{Index: 30}, {'@model': 'HD2_AmpNAMLite'}, {'@position': 2}]) {
  assert.throws(() => api.setValues(editor, 0, 'block3', bad), /unsupported values write/);
}
assert.throws(() => api.setValues(editor, 0, 'split', {Drive: 0.7}), /unsupported values write/);
assert.deepEqual(calls, []);
assert.equal(block.Drive, 1);
assert.deepEqual(api.setValues(editor, 0, 'block3', {}), []);
assert.deepEqual(calls, []);
console.log('ok');
