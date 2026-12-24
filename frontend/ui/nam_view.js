'use strict';

// Is the User IR name HX Edit shows (`name`) the one an upload was staged with (`staged`)? HX Edit stores a character
// outside printable ASCII as "?": a name staged with one, an en dash say, is still ours (live check 2026-11-24 10:43;
// staged names are plain ASCII since: nam_convert ascii_name). A "~" too, the mark nam_convert.keep_end leaves where a
// long name lost its middle: "Octavo by~Charm Audio octa L16" came back as "Octavo by?Charm Audio octa L16" and the
// Light version's upload was never confirmed (Floor, 2026-11-28 22:23). HX Edit keeps 31 characters of a longer name.
function irNameMatches(name, staged) {
  if (typeof name !== 'string' || !name || !staged) return false;
  const plain = String(staged).replace(/[^\x20-\x7d]/g, '?');
  return [String(staged), plain].some(wanted => name === wanted || (name.length >= 31 && wanted.startsWith(name)));
}

// HX Edit 3.82 x86, verified by the launcher before these offsets are used.
// Read HX Edit's in-memory edit buffer (SF variant tree) without native calls.
// Layout from the Helix Floor library contribution (PR #4), pinned to HX Edit 3.82 x86.
function readPresetTree(root, lenient = false) {
  const limits = { nodes: 512, properties: 512, array: 2048, depth: 24, string: 8192 };
  let budget = 30000;
  const fail = reason => { throw new Error(reason); };
  const present = p => (p.isNull() ? fail('missing-memory') : p);
  const spend = () => { if (--budget < 0) fail('value-budget'); };
  function put(object, key, value) {
    if (typeof key !== 'string' || !key || Object.hasOwn(object, key)) fail('invalid-key');
    Object.defineProperty(object, key, { value, enumerable: true, writable: true, configurable: true });
  }
  function bounds(rep, begin, end, maximum) {
    const first = rep.add(begin).readU32(), last = rep.add(end).readU32();
    if (last < first || first > 8192 || last - first > maximum) fail('invalid-bounds');
    return [first, last];
  }
  function tree(first, left, right, visit) {
    const pending = [first], seen = new Set();
    while (pending.length) {
      const node = pending.pop();
      if (node.isNull()) continue;
      if (seen.has(node.toString()) || seen.size >= limits.nodes) fail('invalid-tree');
      seen.add(node.toString());
      spend();
      visit(node);
      pending.push(node.add(left).readPointer(), node.add(right).readPointer());
    }
  }
  function value(p, depth = 0) {
    present(p);
    spend();
    if (depth > limits.depth) fail('value-depth');
    const tag = p.readU32(), v = p.add(8);
    if (tag === 4) return v.readS32();
    if (tag === 5) return v.readU32();
    if (tag === 8) return v.readFloat();
    if (tag === 9) return v.readU32() === 0 ? null : lenient ? {unread: 9} : fail('opaque-pointer');
    if (tag === 11) return v.readU8() === 1;
    if (tag === 10) {
      const rep = present(v.readPointer()).add(4).readPointer();
      if (rep.isNull()) return '';
      const length = rep.add(4).readU32();
      if (length > limits.string) fail('string-budget');
      return length ? present(rep.add(16).readPointer()).readUtf8String(length) : '';
    }
    if (tag === 12) {
      const rep = present(v.readPointer());
      const [first, last] = bounds(rep, 16, 20, limits.array);
      const data = rep.add(8).readPointer(), out = [];
      for (let i = first; i < last; i++) out.push(value(present(data).add(i * 16), depth + 1));
      return out;
    }
    if (tag === 13) {
      const out = {};
      tree(present(v.readPointer()).add(4).readPointer(), 40, 44,
        node => put(out, value(node.add(8), depth + 1), value(node.add(24), depth + 1)));
      return out;
    }
    // Unknown values are never silently dropped, except for the advisory preset record (lenient),
    // which only looks for IR slot numbers and marks what it could not read.
    if (lenient) return {unread: tag};
    fail('unsupported-variant-' + tag);
  }
  function properties(array) {
    const [first, last] = bounds(array, 20, 24, limits.properties);
    const data = array.add(12).readPointer(), out = {};
    for (let i = first; i < last; i++) {
      const pair = present(present(data).add(i * 4).readPointer());
      put(out, value(pair), value(pair.add(16)));
    }
    return out;
  }
  function nodes(offset) {
    const out = {};
    tree(root.add(offset + 4).readPointer(), 68, 72, node => put(out, value(node.add(8)), properties(node.add(24))));
    return out;
  }
  return { global: properties(root.add(24)), globalNodes: nodes(68), dsp0: nodes(76), dsp1: nodes(84) };
}

// Every IR slot the current preset references, or a reason it cannot be known.
// irParameters maps each model symbol to its ir_select parameters ([] = no IR).
function presetIrSlots(tree, irParameters) {
  const record = value => value !== null && typeof value === 'object' && !Array.isArray(value);
  const scalar = value => value === null || ['boolean', 'number', 'string'].includes(typeof value);
  const slots = new Set();
  if (Object.entries(tree.global).some(([key, value]) => !key.startsWith('@') || !scalar(value))) {
    return { reason: 'unsupported-global-properties' };
  }
  if (!Object.keys(tree.dsp0).length) return { reason: 'empty-signal-flow' };
  for (const dsp of ['dsp0', 'dsp1']) {
    for (const node of Object.values(tree[dsp])) {
      const model = record(node) ? node['@model'] : undefined;
      if (typeof model !== 'string' || model.startsWith('HelixPlugin_')) return { reason: 'unknown-block' };
      const parameters = irParameters[model] ?? irParameters[model.replace(/(Mono|Stereo)$/, '')];
      if (!parameters) return { reason: 'unknown-model' };
      for (const parameter of parameters) {
        const slot = node[parameter];
        if (!Number.isInteger(slot) || slot < 1 || slot > 128) return { reason: 'invalid-slot-value' };
        slots.add(slot);
      }
      // Controller or snapshot assignments would appear as nested values here.
      if (Object.values(node).some(value => !scalar(value))) return { reason: 'unsupported-block-value' };
    }
  }
  const snapshotKeys = new Set(['@name', '@tempo', '@valid', '@custom_name', '@ledcolor', '@pedalstate']);
  const metadata = new Set(['global', 'variax', 'dt0', 'dt1', 'dtdual', 'powercab0', 'powercab1', 'powercabdual', 'footswitch']);
  // Snapshot-controlled parameters (controllers.dsp0.block0.Bass = {@value, …}): an IR parameter's
  // values are slots too; anything shaped otherwise fails closed.
  function snapshotSlots(controllers) {
    for (const [dsp, blocks] of Object.entries(controllers)) {
      if (!['dsp0', 'dsp1'].includes(dsp) || !record(blocks)) return 'unsupported-snapshot-values';
      for (const [name, controlled] of Object.entries(blocks)) {
        const node = tree[dsp][name];
        if (!record(controlled) || !record(node)) return 'unsupported-snapshot-values';
        const parameters = irParameters[node['@model']] ?? irParameters[node['@model'].replace(/(Mono|Stereo)$/, '')];
        for (const [parameter, control] of Object.entries(controlled)) {
          if (!parameters.includes(parameter)) continue;
          const slot = record(control) ? control['@value'] : control;
          if (!Number.isInteger(slot) || slot < 1 || slot > 128) return 'invalid-slot-value';
          slots.add(slot);
        }
      }
    }
    return null;
  }
  for (const [name, node] of Object.entries(tree.globalNodes)) {
    if (!record(node)) return { reason: 'unsupported-global-node' };
    if (/^snapshot\d$/.test(name)) {
      for (const [key, value] of Object.entries(node)) {
        if (key === 'controllers' && record(value)) {
          const failed = snapshotSlots(value);
          if (failed) return { reason: failed };
        } else if (snapshotKeys.has(key) ? !scalar(value) : key !== 'blocks' || !record(value)) {
          return { reason: `unsupported-snapshot-values (${key})` };
        }
      }
    } else if (Object.keys(node).length && (!metadata.has(name) || Object.values(node).some(value => !scalar(value)))) {
      return { reason: 'unsupported-global-node' };
    }
  }
  return { slots };
}

// The IR slots a preset uses, for the record of opened presets (the warning before a Clear):
// every IR parameter of every known IR block, and snapshot values of those parameters. Anything
// else is skipped, not refused; the Clear protection of the current preset keeps presetIrSlots.
function presetIrSlotsLenient(tree, irParameters, last = 127) {
  // (last: the highest slot counted; 127 for the record of what each preset uses, 128 for a Clear's check)
  const record = value => value !== null && typeof value === 'object' && !Array.isArray(value);
  const slotOf = value => { const slot = record(value) ? value['@value'] : value; return Number.isInteger(slot) && slot >= 1 && slot <= last ? slot : null; };
  const parametersOf = node => {
    const model = record(node) ? node['@model'] : undefined;
    return typeof model === 'string' ? irParameters[model] ?? irParameters[model.replace(/(Mono|Stereo)$/, '')] ?? [] : [];
  };
  const slots = new Set();
  for (const dsp of ['dsp0', 'dsp1']) {
    for (const node of Object.values(record(tree[dsp]) ? tree[dsp] : {})) {
      for (const parameter of parametersOf(node)) { const slot = slotOf(node[parameter]); if (slot) slots.add(slot); }
    }
  }
  for (const [name, node] of Object.entries(record(tree.globalNodes) ? tree.globalNodes : {})) {
    if (!/^snapshot\d+$/.test(name) || !record(node) || !record(node.controllers)) continue;
    for (const [dsp, blocks] of Object.entries(node.controllers)) {
      if (!['dsp0', 'dsp1'].includes(dsp) || !record(blocks)) continue;
      for (const [block, controlled] of Object.entries(blocks)) {
        if (!record(controlled)) continue;
        const parameters = parametersOf(record(tree[dsp]) ? tree[dsp][block] : undefined);
        for (const [parameter, control] of Object.entries(controlled)) {
          if (!parameters.includes(parameter)) continue;
          const slot = slotOf(control); if (slot) slots.add(slot);
        }
      }
    }
  }
  return { slots };
}

// How many times the loaded preset uses this IR slot outside one block (dsp 'dsp0' | 'dsp1', block its key; null: none
// left out): the other blocks' IR parameters and the snapshot values of their IR parameters, read as
// presetIrSlotsLenient reads them. A version swapped into the slot the selected block plays (tone_view versionSlotPlan)
// would leave such a block silent: it plays another block type.
function slotRefsBeside(tree, irParameters, slot, dsp, block) {
  const record = value => value !== null && typeof value === 'object' && !Array.isArray(value);
  const slotOf = value => { const found = record(value) ? value['@value'] : value; return Number.isInteger(found) ? found : null; };
  const parametersOf = node => {
    const model = record(node) ? node['@model'] : undefined;
    return typeof model === 'string' ? irParameters[model] ?? irParameters[model.replace(/(Mono|Stereo)$/, '')] ?? [] : [];
  };
  const skipped = (where, name) => where === dsp && name === block;
  let count = 0;
  for (const where of ['dsp0', 'dsp1']) {
    for (const [name, node] of Object.entries(record(tree[where]) ? tree[where] : {})) {
      if (skipped(where, name)) continue;
      for (const parameter of parametersOf(node)) if (slotOf(node[parameter]) === slot) count++;
    }
  }
  for (const [name, node] of Object.entries(record(tree.globalNodes) ? tree.globalNodes : {})) {
    if (!/^snapshot\d+$/.test(name) || !record(node) || !record(node.controllers)) continue;
    for (const [where, blocks] of Object.entries(node.controllers)) {
      if (!['dsp0', 'dsp1'].includes(where) || !record(blocks)) continue;
      for (const [key, controlled] of Object.entries(blocks)) {
        if (skipped(where, key) || !record(controlled)) continue;
        const parameters = parametersOf(record(tree[where]) ? tree[where][key] : undefined);
        for (const [parameter, control] of Object.entries(controlled)) if (parameters.includes(parameter) && slotOf(control) === slot) count++;
      }
    }
  }
  return count;
}

// Version slots at save time (Nick, 2026-11-30): Put on block never overwrites the slot a block plays, so a discarded
// preset still finds what it saved. A preset's round runs from its load or save to the next: saved, the slots it used
// then; filled, the slots Put on block of a version filled since ([[slot, {id, version}]]). When it ends:
// save: the filled slots the saved preset no longer uses, and the slots it used before that now hold another version of
//   a capture it plays (now: the saved preset's slots), are cleared;
// discard (another preset loaded, unsaved): the filled slots neither the saved preset nor the one loaded now uses.
// Only when the slot still holds that (holders: nam_view slotHolder, read back) and nothing else is known to use it
// (users: slotUsers; another opened preset, an HX Edit favorite); unknown or still being checked is kept. Never 128.
// {clear: [{slot, version}], keep: [{slot, version, why: 'checking' | 'unknown' | 'used' | 'favorite', users?}]}
function versionRoundPlan(state) {
  const now = new Set(state.now || []), saved = new Set(state.saved || []), filled = new Map(state.filled || []);
  const holder = slot => (state.holders || {})[slot] || null;
  const playing = new Set([...now].map(holder).filter(Boolean).map(h => h.id));
  const candidates = new Set();
  for (const [slot, put] of filled) {
    if (now.has(slot) || (state.kind === 'discard' && saved.has(slot))) continue;
    const h = holder(slot);
    if (h && put && h.id === put.id && (h.version || null) === (put.version || null)) candidates.add(slot);
  }
  if (state.kind === 'save') for (const slot of saved) {
    const h = holder(slot);
    if (!now.has(slot) && !filled.has(slot) && h && playing.has(h.id)) candidates.add(slot);   // another version of it now
  }
  const clear = [], keep = [];
  for (const slot of [...candidates].filter(s => Number.isInteger(s) && s >= 1 && s <= 127).sort((a, b) => a - b)) {
    const h = holder(slot), version = h.version || 'original', users = (state.users || {})[slot];
    if (!h.checked) keep.push({slot, version, why: 'checking'});
    else if (!users || users.state !== 'known') keep.push({slot, version, why: 'unknown', users: users && users.preset ? [users.preset] : []});
    else if (users.presets.length) keep.push({slot, version, why: 'used', users: users.presets.slice(0, 20)});
    else if (users.favorites > 0) keep.push({slot, version, why: 'favorite'});
    else clear.push({slot, version});
  }
  return {clear, keep};
}

// What the page says about it ('' when nothing was cleared or kept): "Saved. Slot 127 (the original) was cleared:
// nothing else uses it." / "Slot 34 (Light, not saved) was cleared." / "Slot 11 (the original) was kept: 012 Clean
// uses it."
function versionRoundWords(kind, plan) {
  const name = version => ({original: 'the original', pedal: 'Pedal', light16: 'Light', light14: 'Lighter'})[version] || 'a version';
  const and = items => items.length > 1 ? items.slice(0, -1).join(', ') + ' and ' + items[items.length - 1] : items[0];
  const of = items => (items.length > 1 ? 'Slots ' : 'Slot ') + and(items.map(i => i.slot + ' (' + name(i.version) + (kind === 'discard' ? ', not saved' : '') + ')'));
  const parts = [];
  if (plan.clear.length) parts.push(of(plan.clear) + (plan.clear.length > 1 ? ' were' : ' was') + ' cleared' +
    (kind === 'save' ? ': nothing else uses ' + (plan.clear.length > 1 ? 'them.' : 'it.') : '.'));
  for (const why of ['used', 'favorite', 'unknown', 'checking']) {
    const kept = plan.keep.filter(k => k.why === why);
    if (!kept.length) continue;
    const it = kept.length > 1 ? 'them' : 'it', users = [...new Set(kept.flatMap(k => k.users || []))];
    const reason = why === 'used' ? (users.length ? users[0] + (users.length > 1 ? ' and ' + (users.length - 1) + ' more' : '') + ' ' + (users.length > 1 ? 'use ' : 'uses ') + it : 'another preset uses ' + it)
      : why === 'favorite' ? 'an HX Edit favorite plays ' + it
      : why === 'unknown' ? (users.length ? 'could not tell whether ' + users[0] + ' uses ' + it : 'could not tell which presets use ' + it)
      : (kept.length > 1 ? 'they are' : 'it is') + ' still being checked';
    parts.push(of(kept) + (kept.length > 1 ? ' were' : ' was') + ' kept: ' + reason + '.');
  }
  return parts.length ? (kind === 'save' ? 'Saved. ' : '') + parts.join(' ') : '';
}

function previewSlotUnused(preset, slot) {
  // A preview is owned by its session, but another block or snapshot can still
  // reference it. Ownership alone never authorizes destroying its samples.
  return Number.isInteger(slot) && slot >= 1 && slot <= 128 &&
    preset?.slots instanceof Set && !preset.slots.has(slot);
}

function friendlyNamCaption(slot, original, physicalName, title, room = 21) {
  if (!Number.isInteger(slot) || slot < 1 || slot > 128 ||
      typeof original !== 'string' || typeof physicalName !== 'string' || !physicalName ||
      typeof title !== 'string' || !title) return original;
  // Always lead with the User IR slot number: the friendly name alone does not say which slot
  // the block uses, and the same capture can be installed in more than one.
  let prefix = `${slot}: `;
  if (original !== '' && original !== physicalName) {
    const match = original.match(/^(\d+:\s*)(.*)$/);
    if (!match || Number(match[1].split(':')[0]) !== slot || match[2] !== physicalName) return original;
    prefix = match[1];
  }
  // The Model control is right-aligned and shows only the end of a long caption, which cut the
  // slot number and the start of the name off. Library names read "tone title – profile name":
  // prefer the profile name, which tells one tone's captures apart, then shorten from the end.
  // The control's font is proportional, so the room is estimated in rough glyph widths rather
  // than characters: on the Floor "16: EVH 5150III® 100S ste…" fitted while the equally long
  // "9: FNDR BFDRI VB Clean BA…" lost its first characters.
  // room: 21 by default; less when the Model lock's padlock sits left of the caption.
  const wide = text => {
    let total = 0;
    for (const ch of text) {
      total += /[MW]/.test(ch) ? 1.5 : /[mw]/.test(ch) ? 1.4 : /[A-HK-LN-VX-Z]/.test(ch) ? 1.25 :
        /[IJijl1.,:;' |!]/.test(ch) ? 0.55 : /[a-z]/.test(ch) ? 0.95 : /[ -~]/.test(ch) ? 1.0 : 1.3;
    }
    return total;
  };
  let name = title;
  if (wide(prefix + name) > room) {
    const profile = name.split(' – ').pop().trim();
    if (profile) name = profile;
    if (wide(prefix + name) > room) {
      const kept = [...name];
      while (kept.length > 1 && wide(prefix + kept.join('').trimEnd() + '…') > room) kept.pop();
      name = kept.join('').trimEnd() + '…';
    }
  }
  const result = prefix + name;
  let bytes = 0;
  for (const ch of result) {
    const code = ch.codePointAt(0);
    bytes += code <= 0x7f ? 1 : code <= 0x7ff ? 2 : code <= 0xffff ? 3 : 4;
  }
  return bytes <= 255 && !result.includes('\0') ? result : original;
}

function installNamView(profiles, savedSidebarWidth = 0, irParameters = {}, profile = {}) {
  const base = Process.mainModule.base;
  const address = rva => base.add(rva);
  const method = (rva, type, args) => new NativeFunction(address(rva), type, ['pointer', ...args], 'thiscall');
  const findWidget = method(0x3b7ae0, 'pointer', ['uint', 'int']);
  const setVisible = method(0x3bcff0, 'void', ['int', 'int']);
  const setEnabled = method(0x3b7940, 'void', ['int', 'int']);
  const redraw = method(0x3baa40, 'void', []);
  const getRadioButton = method(0x389f30, 'pointer', ['uint']);
  const isVisible = method(0x3ba100, 'uint8', ['int']);
  const getParent = method(0x3b8790, 'pointer', []);
  const getValue = method(0x3b8f20, 'int', []);
  const setValue = method(0x3bcb20, 'void', ['int', 'int', 'int']);
  const handleModelEvent = method(0x26b690, 'void', ['uint', 'pointer', 'pointer']);
  const appendRow = method(0x380940, 'void', ['int', 'pointer', 'pointer', 'int', 'int', 'int', 'int', 'int']);
  const getSelectedRows = method(0x3808a0, 'uint', ['pointer', 'uint']);
  const selectRow = method(0x3821d0, 'void', ['int', 'int', 'int', 'int']);
  const clearSelection = method(0x37f690, 'void', ['int', 'int']);
  const clearRows = method(0x37f5b0, 'void', ['int']);
  const refreshIrSelection = method(0x20df60, 'void', []);
  const copyIr = method(0x20afb0, 'void', []);
  const pasteIr = method(0x20b7c0, 'void', ['pointer', 'int']);
  const importIr = method(0x20b4b0, 'void', []);
  const exportIr = method(0x20b080, 'void', []);
  const clearIr = method(0x20aef0, 'void', []);
  const clearIrSlots = method(0x3da2b0, 'void', ['pointer']);
  const rebuildModelMenu = method(0x26e680, 'void', []);
  const configureTab = method(0x1f77e0, 'void', ['int', 'int']);
  const layoutTab = method(0x1f7460, 'void', []);
  const getAnchor = method(0x3b7f30, 'int', ['int']);
  const setAnchor = method(0x3bbef0, 'void', ['int', 'int', 'int']);
  const widgetOrigin = method(0x3b7e00, 'pointer', ['pointer']);
  const libraryViews = [0x70727677, 0x69727677, 0x66767677, 0x6e616d76]; // prvw, irvw, fvvw, namv
  const namListId = 0x6e6c7374; // nlst
  const buttonIds = { copy: 0x6e636f70, paste: 0x6e706173, import: 0x6e696d70,
    export: 0x6e657870, clear: 0x6e636c72 };
  const selectedRow = Memory.alloc(Process.pointerSize);
  const pending = new Map();
  let slots = [];
  let namList = NULL;
  let namPanel = NULL;
  let irController = NULL;
  let activeModel = NULL;
  let audition = null;
  let buttons = {};
  let tab = 0;
  let libraryRoot = NULL;
  let sidebarSink = null, sidebarChildReady = false, sidebarChildFailed = false, sidebarHost = NULL, sidebarPumping = false;
  const sidebarActions = [];
  const sidebarPoint = Memory.alloc(8);
  let libraryOpener = null, allCapturesButton = NULL;
  let libraryUiThread = 0, discoveryLocked = false, discoveryStatus = 'inactive';
  let discoveryChecked = 0, discoveryTotal = 0, discoveryCountedAt = -1;
  // slot -> {name, contentId}: what each permanent slot held when this PC last read it back
  // (contentId null: something that is not a library capture). Seeded from the supervisor's
  // file, kept current here, and used only while the device still shows the same slot name.
  // It names and pictures a slot at once; it is never proof of the content (R8, review
  // 2026-11-27): another tool may have replaced a capture under the same name while this
  // editor was closed or the Floor disconnected. verifiedCaptureSlot reads such a slot back
  // before Use on Floor trusts it, and checkAllSlots (the explicit Check) ignores this memory.
  const rememberedSlots = new Map();
  for (const entry of Array.isArray(profile.rememberedSlots) ? profile.rememberedSlots : []) {
    if (Array.isArray(entry) && Number.isInteger(entry[0]) && entry[0] >= 1 && entry[0] <= 127 &&
        typeof entry[1] === 'string' && entry[1] &&
        (entry[2] === null || (typeof entry[2] === 'string' && /^[0-9a-f]{64}$/.test(entry[2])))) {
      rememberedSlots.set(entry[0], {name: entry[1], contentId: entry[2]});
    }
  }
  // slot -> the slot's own name, read on the UI thread whenever the slot check takes a snapshot.
  // The check's change signature (readCString(256)) is the name followed by whatever bytes come
  // after it in the row; it is stable within a session but not a name. In the first Candidate62
  // session that made 25 of 27 "names" too long to store, and none comparable on the next launch.
  const slotNames = new Map();
  function forgetRememberedSlot(slot) {
    if (rememberedSlots.delete(slot)) send({type: 'slotMemory', slot, forget: true});
  }
  let exportPending = false, workflowBusy = false;
  let discoveryPause = null, discoveryControls = null, libraryInputDepth = 0, libraryBrowsing = false;
  const slotLedger = typeof createLibrarySlotLedger === 'function' ? createLibrarySlotLedger() : null;
  let inventoryDirty = false, inventoryState = 'unverified', inventoryFlushing = false, inventoryRetryAt = 0;
  let payloadMetadata = profile.payloadMetadata || {};
  let payloadRevision = 0;
  let displayRefreshing = false, lastModelAlias = null;

  // Proven Candidate53 text-only ABI. Guard the call-site but do not attach
  // inside the formatter: it already has an entry/onLeave interceptor below.
  const displaySite = address(0x26bfed);
  const displayBytes = [0x8b,0x8b,0x44,0x01,0x00,0x00,0x8d,0x95,0xf0,0xfe,0xff,0xff];
  if (!displayBytes.every((value, index) => displaySite.add(index).readU8() === value)) {
    throw new Error('The NAM display formatter does not match the reviewed HX Edit build.');
  }

  function libraryReady() {
    return libraryUiThread !== 0 && Process.getCurrentThreadId() === libraryUiThread;
  }

  function emitInventory() {
    if (slotLedger) send({ type: 'floorInventory', epoch: slotLedger.epoch(), state: inventoryState,
      entries: slotLedger.displayEntries(), verified: slotLedger.confirmedEntries(), remembered: slotLedger.recalledSlots() });
  }

  function slotCheckTrace(why, resumed) {
    // Where the slot check's pause is lifted or kept while a session is open (why: slot-changed, workflow-ended,
    // library-shown / -hidden): with the Library flag and the workflow flag it was decided on. At most a few lines per
    // slot written or cleared.
    send({type: 'toneTrace', reason: 'slot-check', stage: resumed === true ? 'resumed' : resumed === false ? 'held' : why,
          why, library: libraryBrowsing, workflow: workflowBusy});
  }

  function requestLibraryVerification() {
    discoveryControls?.requestVerification({allowWhileBrowsing:true});
  }

  function slotsChanged(slots) {
    // Exact native destinations only. Slot128 is preview storage, not a
    // permanent-library change; the coordinator filters it out.
    discoveryControls?.slotsChanged(slots);
  }

  // The capture TONE3000's Load on Floor has just written, by slot (M1, live 2026-11-26 10:30): until the slot check
  // reads the slot back, the slot has no library capture, and the tile, the strip and the chain named it "IR slot 29"
  // or by its raw IR name ("MTCH HD30 II Edge FAT CA 914439"), without its picture. Named and pictured as the library
  // has it (tone_preview kept_capture) while the slot holds what was written (its raw name the one registered then);
  // the slot check's own answer comes first once it has one.
  const slotNotes = new Map();          // slot -> {raw, name, icon, gear, instrument}
  function notedCapture(slot) {
    const note = slotNotes.get(slot);
    if (!note) return null;
    if (!Object.hasOwn(profiles, slot) || profiles[slot] !== note.raw) { slotNotes.delete(slot); return null; }
    return note;
  }
  function noteCapture(slot, capture) {
    if (!Number.isInteger(slot) || slot < 1 || slot >= AUDITION_SLOT || !capture || typeof capture !== 'object') return false;
    const name = typeof capture.name === 'string' ? capture.name.trim().slice(0, 96) : '';
    if (!name || !Object.hasOwn(profiles, slot)) return false;
    const icon = typeof capture.icon === 'string' && /^[A-Za-z0-9_.-]{1,64}$/.test(capture.icon) ? capture.icon : '';
    slotNotes.set(slot, {raw: profiles[slot], name, icon, gear: typeof capture.gear === 'string' ? capture.gear.slice(0, 32) : '',
                         instrument: ['guitar', 'bass', 'any'].includes(capture.instrument) ? capture.instrument : 'guitar'});
    return true;
  }

  function profileLabel(slot) {
    const content = slotLedger?.contentFor(slot);
    return content && payloadMetadata[content]?.name || notedCapture(slot)?.name || profiles[slot];
  }

  // --- Model caption width -------------------------------------------------------------------
  // With the NAM categories a padlock sits at a fixed place left of the Model value, and the
  // value text, right-aligned, must end before it. Its width is measured rather than estimated:
  // HX Edit draws it in Roboto at 12 px, one to one with widget units (Floor, November 13:
  // GDI widths matched the screen within a few pixels), and it ends 12 units left of the value
  // menu's right edge. The caption is shortened until it fits the space up to the padlock.
  let captionGdi = null, captionReports = 12;
  function captionWidth(text) {
    try {
      if (!captionGdi) {
        const g = Process.getModuleByName('gdi32.dll'), f = (n, r, a) => new NativeFunction(g.getExportByName(n), r, a, 'stdcall');
        const dc = f('CreateCompatibleDC', 'pointer', ['pointer'])(NULL);
        const font = f('CreateFontW', 'pointer', ['int','int','int','int','int','uint','uint','uint','uint','uint','uint','uint','uint','pointer'])(
          -12, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, Memory.allocUtf16String('Roboto'));
        if (dc.isNull() || font.isNull()) return null;
        f('SelectObject', 'pointer', ['pointer','pointer'])(dc, font);
        captionGdi = {dc, extent: f('GetTextExtentPoint32W', 'int', ['pointer','pointer','int','pointer']), size: Memory.alloc(8)};
      }
      const wide = Memory.allocUtf16String(text);
      if (!captionGdi.extent(captionGdi.dc, wide, text.length, captionGdi.size)) return null;
      return captionGdi.size.readS32();
    } catch (_) { return null; }
  }
  function captionSpace(slider, menu) {
    // Widget units between the padlock (plus a small gap) and the end of the caption; null when
    // no padlock is shown (a plain NAM A2 Lite block, or no NAM categories).
    // Whichever padlock is shown: asking the lock state here was a moment early right after a
    // capture pick (the block had not reported its new capture yet) and gave the full width.
    if (!profile.namCategory || !modelLockQuery) return null;
    const button = Object.keys(LOCK_BUTTONS).map(name => lockButton(slider, name))
      .find(candidate => candidate && isVisible(candidate, 0));
    if (!button) return null;
    const value = box(menu), padlock = box(button);
    const space = (value.x + value.w - 12) - (padlock.x + padlock.w + 4);
    return space > 40 && space < 600 ? space : null;
  }

  function refreshDisplayedModelName() {
    if (displayRefreshing || !hasActiveModel()) return;
    displayRefreshing = true;
    try {
      const slider = activeModel;
      const label = slider.add(0x7c).readPointer(), format = slider.add(0x98).readPointer();
      if (label.isNull() || format.isNull()) return;
      const labelText = label.add(0x7c).readPointer(), displayType = format.add(0x10).readPointer();
      if (labelText.isNull() || displayType.isNull() || labelText.readCString() !== 'Model' ||
          displayType.readCString() !== 'ir_select') return;
      const slot = getValue(slider) + 1, list = irList();
      if (!Number.isInteger(slot) || slot < 1 || slot > 128 || list.isNull()) return;
      const row = getIrRow(list, slot - 1);
      if (row.isNull() || !row.add(0x10c).readU32()) return;
      const physicalName = row.readCString(), title = profileLabel(slot);
      const menu = slider.add(0x144).readPointer();
      if (menu.isNull()) return;
      const table = menu.readPointer(), setter = table.add(0x1b8).readPointer(), getter = table.add(0x1bc).readPointer();
      const end = base.add(Process.mainModule.size);
      if ([setter, getter].some(fn => fn.compare(base) < 0 || fn.compare(end) >= 0)) return;
      const readText = new NativeFunction(getter, 'pointer', ['pointer'], 'thiscall');
      const text = readText(menu);
      if (text.isNull()) return;
      const original = text.readCString(), previous = lastModelAlias;
      const source = previous && previous.menu.equals(menu) && previous.slot === slot &&
        previous.physicalName === physicalName && previous.text === original ? previous.source : original;
      let replacement = friendlyNamCaption(slot, source, physicalName, title || physicalName);
      const space = captionSpace(slider, menu);
      if (space !== null) {
        // Shorten until the measured caption ends before the padlock ("127: NAM AC Deluxe Re…"
        // ran under it when only estimated). Without a measurement, two glyphs fewer.
        for (let room = 21; room >= 6; room--) {
          const candidate = friendlyNamCaption(slot, source, physicalName, title || physicalName, room);
          const width = captionWidth(candidate);
          if (width === null) { replacement = friendlyNamCaption(slot, source, physicalName, title || physicalName, 19); break; }
          replacement = candidate;
          if (width <= space) break;
        }
        if (captionReports-- > 0) send({type: 'toneTrace', reason: 'caption-fit', text: replacement, width: captionWidth(replacement), space, original});
      }
      if (replacement === original) return;
      const setText = new NativeFunction(setter, 'void', ['pointer', 'pointer', 'int'], 'thiscall');
      setText(menu, Memory.allocUtf8String(replacement), 0);
      lastModelAlias = {menu, slot, physicalName, source, text:replacement};
      // Lay the value out again for the new text. After a capture pick HX Edit had placed the
      // long native name and kept its position for the shorter caption, which then started about
      // ten units further left, under the padlock (Floor, November 13). Re-applying the menu's own
      // right anchor with a layout pass places it from the right edge again.
      try { setAnchor(menu, 1, getAnchor(menu, 1), 1); } catch (_) { /* drawn as before */ }
      redraw(menu);
    } catch (error) {
      send({type:'toneTrace', phase:'model-display-refresh-skipped', reason:String(error)});
    } finally { displayRefreshing = false; }
  }

  function flushInventoryPresentation() {
    if (!inventoryDirty || inventoryFlushing || Date.now() < inventoryRetryAt || !libraryReady() || irController.isNull() ||
        discoveryLocked || exportPending || workflowBusy || audition ||
        !namImportController.isNull() || toneImport) return;
    const list = irList(), manager = irController.add(0x270).readPointer();
    if (list.isNull() || manager.isNull() || manager.add(0x40).readU8() !== 0) {
      // Preserve the dirty commit while native storage is unavailable/busy.
      // Only the UI wake reads these pointers; timer-side retries are bounded.
      inventoryRetryAt = Date.now() + 1000;
      return;
    }
    inventoryFlushing = true;
    try {
      inventoryRetryAt = 0;
      inventoryDirty = false;
      if (profile.nativeDiscovery && slotLedger) {
        const display = new Set(slotLedger.displayEntries().map(([slot]) => slot));
        for (const slot of Object.keys(profiles).map(Number)) {
          if (!display.has(slot) && !slotLedger.importCurrent(slot)) delete profiles[slot];
        }
        if (!list.isNull()) for (const [slot] of slotLedger.displayEntries()) {
          const row = getIrRow(list, slot - 1);
          if (!row.isNull() && row.add(0x10c).readU32()) profiles[slot] = row.readUtf8String();
        }
      }
      renderProfiles();
      if (hasActiveModel()) rebuildModelMenu(activeModel);
      refreshDisplayedModelName();
      send({type:'floorInventoryPresentation',epoch:slotLedger?.epoch() || 0,
        profileRows:slots.length,displayedSlots:slotLedger?.displayEntries().length || 0,
        verifiedSlots:slotLedger?.entries().length || 0,nativeListReady:!namList.isNull(),
        nativeListHandle:namList.toString(),selectedTab:tab,
        listVisible:!namList.isNull() && !!isVisible(namList,1),uiThreadReady:true});
    } finally { inventoryFlushing = false; }
  }

  function needsInventoryPresentation() {
    // Timer-side scheduling only: cached state, no native widget access.
    return inventoryDirty && !inventoryFlushing && Date.now() >= inventoryRetryAt && !irController.isNull() && !discoveryLocked && !exportPending &&
      !workflowBusy && !audition && namImportController.isNull() && !toneImport;
  }

  const discoveryCount = method(0x379fb0, 'uint', []);
  const discoverySubmit = method(0x3f5f40, 'void', ['pointer', 'pointer', 'uint8']);
  const discoveryString = method(0x1a1640, 'pointer', ['pointer', 'int']);
  const discoveryStringDestroy = method(0x1a0120, 'void', []);

  function discoverySnapshot(revision) {
    if (!libraryReady()) return gate('library-not-ready');
    if (irController.isNull()) return gate('no-ir-controller');
    if (discoveryLocked || exportPending || workflowBusy || audition || !namImportController.isNull() || toneImport) {
      return gate([discoveryLocked && 'locked', exportPending && 'export-pending', workflowBusy && 'workflow-busy',
        audition && 'audition', !namImportController.isNull() && 'import', toneImport && 'tone-import'].filter(Boolean).join(','));
    }
    flushInventoryPresentation();
    const list = irList(), manager = irController.add(0x270).readPointer();
    if (list.isNull() || manager.isNull()) return gate('no-ir-list');
    if (discoveryCount(list) !== 128) return gate('ir-list-rows-' + discoveryCount(list));
    if (manager.add(0x40).readU8() !== 0) return gate('ir-manager-busy');
    const device = manager.add(0x44).readU32();
    if (device !== 0x210001) return gate('device-' + device.toString(16));
    gate('');
    const occupied = [], names = [];
    let excluded = 0;
    for (let i = 0; i < 127; i++) {
      const row = getIrRow(list, i);
      if (row.isNull()) return null;
      if (!row.add(0x10c).readU32()) { slotNames.delete(i + 1); continue; }
      if (row.add(0x114).readU32() & 0x10) { excluded++; continue; }
      occupied.push(i + 1); names.push([i + 1, row.readCString(256)]);
      try { slotNames.set(i + 1, row.readUtf8String()); } catch (_) { slotNames.delete(i + 1); }
    }
    return { device, revision, identity: irController + ':' + manager, slots: occupied,
      excluded, signature: JSON.stringify(names), slotSignatures: names, busy: false };
  }

  // Which gate keeps the slot check waiting (trace only, on change): the check stalled for good
  // after IR list drags on the Floor (November 18) with nothing in the trace to say why.
  let snapshotGate = '';
  function gate(reason) {
    if (reason !== snapshotGate) {
      snapshotGate = reason;
      if (typeof send === 'function') send({type: 'slotVerificationEvent', stage: 'snapshot-gate', reason: reason || 'open', slot: null});
    }
    return null;
  }
  function exportDiscoverySlot(request, expected, observeSubmission) {
    if (typeof observeSubmission !== 'function') return false;
    const current = discoverySnapshot(expected.revision);
    if (!current || current.busy || current.identity !== expected.identity ||
        current.signature !== expected.signature || !current.slots.includes(request.slot) ||
        current.device !== request.device || current.revision !== request.revision ||
        typeof request.path !== 'string' || !/^[A-Za-z]:\\[^\0]+\.wav$/i.test(request.path)) return false;
    const index = Memory.alloc(4); index.writeU32(request.slot - 1);
    const path = Memory.alloc(8), text = Memory.allocUtf8String(request.path);
    function vector(vtable, data) {
      const result = Memory.alloc(24);
      result.writePointer(address(vtable)); result.add(4).writeU32(1);
      result.add(8).writePointer(data); result.add(12).writeU32(1);
      result.add(16).writeU32(0); result.add(20).writeU32(1);
      return result;
    }
    discoveryString(path, text, 1);
    try {
      const indices = vector(0x8bb0dc, index), paths = vector(0x8b42ac, path);
      const manager = irController.add(0x270).readPointer();
      return observeSubmission(request, manager, [indices, paths],
        () => discoverySubmit(manager, indices, paths, 0)) === true;
    } finally { discoveryStringDestroy(path); }
  }

  // HXCustomTab lays tabs out by its own visual index, not by X or radio index.
  // Show NAM before Favorites; native tab indexes and controllers stay unchanged.
  function orderTabs() {
    const radio = findWidget(libraryRoot, 0x6c627462, 1); // lbtb
    if (radio.isNull() || !radio.readPointer().equals(address(0x915358))) return;
    const favorites = getRadioButton(radio, 2);
    const nam = getRadioButton(radio, 3);
    if ([favorites, nam].some(tab => tab.isNull() || !tab.readPointer().equals(address(0x8c35a0)))) return;
    if (nam.add(0x218).readS32() === 2 && favorites.add(0x218).readS32() === 3) return;
    for (const [tab, index] of [[favorites, 3], [nam, 2]]) {
      configureTab(tab, 1, index);
      layoutTab(tab);
    }
    redraw(radio);
  }

  // Drag the boundary between the librarian and the editor. main.xml starts at
  // the saved width; this only moves the native anchors and normal relayout.
  const sidebarIds = { library: 0x6c697677, editor: 0x65647677 }; // livw, edvw
  const sidebarLimits = { minimum: 220, maximum: 600, editor: 640, grip: 4 };
  const origin = Memory.alloc(8);
  const clientRect = Memory.alloc(16);
  const winApi = (name, type, args) => new NativeFunction(user32.getExportByName(name), type, args, 'stdcall');
  const getClientRect = winApi('GetClientRect', 'int', ['pointer', 'pointer']);
  const getAncestor = winApi('GetAncestor', 'pointer', ['pointer', 'uint']);
  const getCursorPos = winApi('GetCursorPos', 'int', ['pointer']);
  const screenToClient = winApi('ScreenToClient', 'int', ['pointer', 'pointer']);
  const cursorPoint = Memory.alloc(8);
  const getWindowOwner = winApi('GetWindowThreadProcessId', 'uint', ['pointer', 'pointer']);
  const getWindowRelative = winApi('GetWindow', 'pointer', ['pointer', 'uint']);
  const windowOwner = Memory.alloc(4);
  const setCapture = winApi('SetCapture', 'pointer', ['pointer']);
  const getCapture = winApi('GetCapture', 'pointer', []);
  const releaseCapture = winApi('ReleaseCapture', 'int', []);
  const setCursor = winApi('SetCursor', 'pointer', ['pointer']);
  const resizeCursor = winApi('LoadCursorW', 'pointer', ['pointer', 'pointer'])(NULL, ptr(32644)); // IDC_SIZEWE
  let sidebarWidth = savedSidebarWidth;
  let drag = null;

  function canonical(widget) {
    // Some widgets hand their geometry to a proxy widget.
    for (let depth = 0; depth < 8 && !widget.isNull(); depth++) {
      const geometry = widget.add(0x54).readPointer();
      if (geometry.isNull()) return NULL;
      const proxy = geometry.add(0xb4).readPointer();
      if (proxy.isNull()) return widget;
      widget = proxy;
    }
    return NULL;
  }

  function box(widget) {
    const geometry = widget.add(0x54).readPointer();
    const x = geometry.add(4).readS32();
    const y = geometry.add(8).readS32();
    return { x, y, w: geometry.add(0xc).readS32() - x, h: geometry.add(0x10).readS32() - y };
  }

  function sidebar() {
    for (let widget = canonical(libraryRoot), depth = 0; !widget.isNull() && depth < 8; depth++) {
      const library = canonical(findWidget(widget, sidebarIds.library, 0));
      const editor = canonical(findWidget(widget, sidebarIds.editor, 0));
      if (!library.isNull() && !editor.isNull()) {
        if (!isVisible(library, 1)) return null;
        return { library, editor, parent: box(widget), side: box(library) };
      }
      widget = canonical(getParent(widget));
    }
    return null;
  }

  function resizeSidebar(view, width) {
    const maximum = Math.min(sidebarLimits.maximum, view.parent.w - view.side.x - sidebarLimits.editor);
    if (maximum < sidebarLimits.minimum) return;
    width = Math.max(sidebarLimits.minimum, Math.min(maximum, Math.round(width)));
    if (view.side.w === width && getAnchor(view.editor, 3) === view.side.x + width) return;
    setAnchor(view.library, 1, view.parent.w - view.side.x - width, 1);
    setAnchor(view.editor, 3, view.side.x + width, 1);
  }

  // Keep the chosen width after window resizes and the librarian show/hide button.
  function syncSidebar() {
    if (!sidebarWidth || drag) return;
    const view = sidebar();
    if (view) resizeSidebar(view, sidebarWidth);
  }

  function sidebarEdge(hwnd, x, y) {
    const view = sidebar();
    if (!view || !getAncestor(hwnd, 2).equals(hwnd) || !getClientRect(hwnd, clientRect) ||
        clientRect.add(8).readS32() < view.parent.w) return null; // the main editor window only
    widgetOrigin(view.library, origin);
    const left = origin.readS32();
    const top = origin.add(4).readS32();
    const near = Math.abs(x - (left + view.side.w)) <= sidebarLimits.grip && y >= top && y < top + view.side.h;
    return near ? { view, left } : null;
  }

  // --- Drop from the NAM tab onto the signal chain -------------------------------------------
  // The chain is drawn in two panels, one per DSP path (editor.xml sf0x / sf1x). A capture
  // dropped inside one is put on the block under the pointer: a plain click there selects it
  // as the user's own click would, then the NAM tab's Use/Load runs on that block. Anywhere
  // else nothing is clicked, so a drop can never press a button such as Save.
  const chainIds = [0x73663078, 0x73663178]; // sf0x, sf1x
  const chainPoint = Memory.alloc(8);
  const postMessage = winApi('PostMessageW', 'int', ['pointer', 'uint', 'pointer', 'pointer']);
  const redrawWindow = winApi('RedrawWindow', 'int', ['pointer', 'pointer', 'pointer', 'uint']);
  // HX Edit's status strip (res/main.xml "stbw": My Account, the device, updates): its colour as main.xml gives it
  // (0xFF1D1D1D) and the panes' dark gray (menu_dark.js MENU_DARK.bar, #14161B), and where the panel keeps it.
  const STRIP_STOCK = 0xff1d1d1d, STRIP_DARK = 0xff14161b;
  // (the panel keeps the word as 0xAABBGGRR: written as 0xff14161b it showed (27, 22, 20), red and blue swapped, live
  // 2026-11-25 22:28:25; the gray as stored is 0xff1b1614)
  const abgr = argb => ((argb & 0xff00ff00) | ((argb & 0xff) << 16) | ((argb >>> 16) & 0xff)) >>> 0;
  // Which match is the strip's colour, the same every run: the word at offset 24 (where the live run of 1309bfc found
  // it, 2026-11-25 22:28:25, and wrote the colour that showed), else the only word, else (no word at all) the only
  // four-float form; null otherwise. (9525aed's run found two matches, 22:45:09, and changed nothing.) Pure.
  const stripPick = hits => {
    const words = hits.filter(h => h.kind === 'argb'), floats = hits.filter(h => h.kind === 'float');
    return words.find(h => h.offset === 24) || (words.length === 1 ? words[0] : null) ||
           (!words.length && floats.length === 1 ? floats[0] : null);
  };
  // Whether the strip shows the colour wanted on screen: pixels read along it ([[r, g, b] | null], null: unread),
  // each within 3 of the wanted gray (argb). true / false with three or more read, else null (cannot tell). Pure.
  const stripPixels = (pixels, want) => {
    const read = pixels.filter(Array.isArray);
    if (read.length < 3) return null;
    const rgb = [(want >>> 16) & 0xff, (want >>> 8) & 0xff, want & 0xff];
    return read.filter(p => p.every((v, k) => Math.abs(v - rgb[k]) <= 3)).length >= 3;
  };
  let stripAt;                 // undefined: not looked for yet; null: not found; {at, kind, widget} once found
  let stripRedraws = 0;        // repaints asked for while the colour was right but the screen was not (at most 3)
  // HX Edit's strip repainted by its own widget redraw, then the window painted now. On HX Edit's UI thread.
  function stripRepaint(strip) {
    redraw(strip);
    if (!sidebarHost.isNull()) redrawWindow(getAncestor(sidebarHost, 2), NULL, NULL, 0x0001 | 0x0080 | 0x0100);   // GA_ROOT; INVALIDATE|ALLCHILDREN|UPDATENOW
  }
  // What the screen shows along the strip: five pixels near its bottom edge, from the window's own picture (GetPixel
  // on its DC). {painted: true|false|null, rgb: the first pixel read, or null}.
  let stripGdi = null;
  const stripPoint = Memory.alloc(8);
  function stripOnScreen(strip, want) {
    try {
      if (sidebarHost.isNull()) return {painted: null, rgb: null};
      if (!stripGdi) {
        const g = Process.getModuleByName('gdi32.dll');
        stripGdi = {getDC: winApi('GetDC', 'pointer', ['pointer']), releaseDC: winApi('ReleaseDC', 'int', ['pointer', 'pointer']),
                    getPixel: new NativeFunction(g.getExportByName('GetPixel'), 'uint32', ['pointer', 'int', 'int'], 'stdcall')};
      }
      const geometry = strip.add(0x54).readPointer();
      const w = geometry.add(12).readS32() - geometry.add(4).readS32(), h = geometry.add(16).readS32() - geometry.add(8).readS32();
      if (w < 40 || h < 6) return {painted: null, rgb: null};
      widgetOrigin(strip, stripPoint);
      const x = stripPoint.readS32(), y = stripPoint.add(4).readS32() + h - 3;
      const dc = stripGdi.getDC(sidebarHost);
      if (dc.isNull()) return {painted: null, rgb: null};
      const pixels = [];
      try {
        for (const f of [0.05, 0.25, 0.5, 0.75, 0.95]) {
          const c = stripGdi.getPixel(dc, x + Math.floor(w * f), y);
          pixels.push(c === 0xffffffff ? null : [c & 0xff, (c >>> 8) & 0xff, (c >>> 16) & 0xff]);   // COLORREF 0x00BBGGRR
        }
      } finally { stripGdi.releaseDC(sidebarHost, dc); }
      return {painted: stripPixels(pixels, want), rgb: pixels.find(Array.isArray) || null};
    } catch (_) { return {painted: null, rgb: null}; }
  }
  // The strip's colour as it stands: 'dark', 'stock', or 'other' (neither gray). Reads only.
  const stripShade = s => {
    if (s.kind === 'argb') { const word = s.at.readU32(); return word === abgr(STRIP_DARK) ? 'dark' : word === STRIP_STOCK ? 'stock' : 'other'; }
    const rgb = [0, 4, 8].map(k => Math.round(s.at.add(k).readFloat() * 255));
    const is = c => rgb[0] === ((c >>> 16) & 0xff) && rgb[1] === ((c >>> 8) & 0xff) && rgb[2] === (c & 0xff);
    return is(STRIP_DARK) ? 'dark' : is(STRIP_STOCK) ? 'stock' : 'other';
  };
  let pendingDrop = null;

  let chainCache = {at: 0, boxes: []};
  function chainBoxes(fresh = false) {
    // The layout pump runs after every message: look the panels up at most twice a second.
    const now = Date.now();
    if (!fresh && now - chainCache.at < 500) return chainCache.boxes;
    chainCache = {at: now, boxes: findChain()};
    return chainCache.boxes;
  }

  function findChain() {
    const view = sidebar();
    if (!view) return [];
    const boxes = [];
    for (const id of chainIds) {
      const panel = canonical(findWidget(view.editor, id, 1));
      if (panel.isNull() || !isVisible(panel, 1)) continue;
      widgetOrigin(panel, chainPoint);
      const size = box(panel);
      if (size.w > 0 && size.h > 0) boxes.push({x: chainPoint.readS32(), y: chainPoint.add(4).readS32(), w: size.w, h: size.h});
    }
    return boxes;
  }

  function inChain(x, y) {
    return chainBoxes(true).some(area => x >= area.x && x < area.x + area.w && y >= area.y && y < area.y + area.h);
  }

  function clickChain(x, y) {
    // x, y: the main window's client coordinates (the NAM tab is a child of that window).
    if (sidebarHost.isNull() || !Number.isInteger(x) || !Number.isInteger(y) || !inChain(x, y)) return false;
    const at = ptr(((y & 0xffff) << 16 | (x & 0xffff)) >>> 0);
    pendingDrop = {x, y, posted: Date.now(), clicked: 0};
    postMessage(sidebarHost, 0x200, NULL, at);          // WM_MOUSEMOVE
    postMessage(sidebarHost, 0x201, ptr(1), at);        // WM_LBUTTONDOWN, MK_LBUTTON
    postMessage(sidebarHost, 0x202, NULL, at);          // WM_LBUTTONUP
    return true;
  }

  // --- A NAM slot chosen in HX Edit's own IR list ----------------------------------------------
  // Dragging a slot from the IR list (or double-clicking it) gives the block an IR model. For a
  // slot that holds a NAM capture that block would play the capture's data as an impulse, so a
  // press on such a row is remembered for a few seconds: if the selected block then plays that
  // slot as an IR, tone_view turns it into a NAM block on the same slot (irPick / clearIrPick).
  const irPoint = Memory.alloc(8);
  let irPick = null;
  function inIrList(hwnd, x, y) {
    const list = irList();
    if (list.isNull() || !isVisible(list, 1) || !getAncestor(hwnd, 2).equals(hwnd)) return false;
    widgetOrigin(list, irPoint);
    const left = irPoint.readS32(), top = irPoint.add(4).readS32(), size = box(list);
    return x >= left && x < left + size.w && y >= top && y < top + size.h;
  }
  function noteIrPick() {
    // After HX Edit handled the press: the row it selected.
    const list = irList();
    if (list.isNull() || !getSelectedRows(list, selectedRow, 1)) return;
    const slot = selectedRow.readPointer().add(0x100).readS32() + 1;
    irPick = Object.hasOwn(profiles, slot) && slot >= 1 && slot < AUDITION_SLOT ? {slot, at: Date.now()} : null;
  }

  function libraryWindow() {
    const hwnd = getActiveWindow(), view = sidebar();
    if (!view || hwnd.isNull() || !getAncestor(hwnd, 2).equals(hwnd) || !getClientRect(hwnd, clientRect)) return NULL;
    windowOwner.writeU32(0); getWindowOwner(hwnd, windowOwner);
    if (windowOwner.readU32() !== Process.id || clientRect.add(8).readS32() < view.parent.w ||
        clientRect.add(12).readS32() < view.side.y + view.side.h) return NULL;
    return hwnd;
  }

  // Local child-pane geometry only: never exports a slot or touches the device.
  function sidebarPresentation() {
    if (!libraryReady()) return null;
    const view = sidebar();
    if (!view || namPanel.isNull() || sidebarHost.isNull()) return {visible:false};
    const visible = tab === 3 && !!isVisible(namPanel, 1);
    if (!visible) return {visible:false};
    if (sidebarChildReady || sidebarChildFailed) {
      for (const widget of [namList, findWidget(namPanel, 0x6e626172, 1),
          findWidget(namPanel, 0x6e6d7367, 1), allCapturesButton]) {
        if (!widget.isNull() && isVisible(widget, 0)) setVisible(widget, 0, 1);
      }
      const error = findWidget(namPanel, 0x6e657272, 1); // nerr
      if (!error.isNull() && !!isVisible(error,0) !== sidebarChildFailed) setVisible(error,Number(sidebarChildFailed),1);
    }
    if (discoveryStatus === 'verifying' && discoveryCountedAt !== discoveryChecked) {
      // Permanent slots that hold something: what this pass has to read. Counted once per step.
      discoveryCountedAt = discoveryChecked;
      const list = irList();
      let total = 0;
      if (!list.isNull()) for (let slot = 1; slot < AUDITION_SLOT; slot++) {
        const row = getIrRow(list, slot - 1);
        if (!row.isNull() && row.add(0x10c).readU32()) total++;
      }
      discoveryTotal = total;
    }
    widgetOrigin(namPanel, sidebarPoint);
    const geometry = box(namPanel);
    return {visible:true, bounds:{x:sidebarPoint.readS32(), y:sidebarPoint.add(4).readS32(), w:geometry.w, h:geometry.h},
      sidebarWidth:view.side.w, resizeAvailable:true, busy:workflowBusy || discoveryLocked || exportPending,
      chain:chainBoxes(),
      targetReady:!!hasActiveModel(), discoveryStatus, discoveryChecked, discoveryTotal,
      slotEpoch:slotLedger?.epoch() || 0};
  }

  function pumpSidebarPresentation(hwnd = NULL) {
    if (!libraryReady() || sidebarPumping) return;
    sidebarPumping = true;
    try {
      if (!hwnd.isNull()) {
        const root = getAncestor(hwnd, 2), view = sidebar();
        windowOwner.writeU32(0);getWindowOwner(root, windowOwner);
        // (HX Edit's own main window has no owner; the start-up cover of window_keep.js, a window of this process of the
        // same size, is owned by it and must never be taken for it: the pane would follow the cover, J4)
        if (view && windowOwner.readU32() === Process.id && getWindowRelative(root, 4).isNull() && getClientRect(root, clientRect) &&
            clientRect.add(8).readS32() >= view.parent.w && clientRect.add(12).readS32() >= view.side.y + view.side.h)
          sidebarHost = root;
      }
      for (let i=0;i<8 && sidebarActions.length;i++) sidebarActions.shift()(sidebarHost);
      if (sidebarSink && !sidebarHost.isNull()) sidebarSink(sidebarPresentation(), sidebarHost);
    } finally { sidebarPumping = false; }
  }

  function endSidebarDrag(saveWidth = false) {
    const previous = drag;
    drag = null; // ReleaseCapture can synchronously notify native window code.
    if (!previous) return;
    if (getCapture().equals(previous.hwnd)) releaseCapture();
    if (saveWidth) {
      const view = sidebar();
      if (view) {
        sidebarWidth = view.side.w;
        send({ type: 'sidebarWidth', width: sidebarWidth });
      }
    }
  }

  Interceptor.attach(user32.getExportByName('DispatchMessageW'), {
    onEnter(args) {
      if (!libraryReady()) return;
      this.sidebarUi = true;
      const msg = args[0];
      const event = msg.add(4).readU32();
      this.event = event;
      // Only an actual native mouse/key dispatch can open the NAM tab for
      // verification. Constructor restoration and transfer progress also call
      // the tab function, and must never arm a scan by themselves.
      if ([0x100, 0x201, 0x202].includes(event)) {
        this.libraryInput = true;
        libraryInputDepth++;
      }
      const hwnd = msg.readPointer();
      this.sidebarHwnd = hwnd;
      if (drag) {
        // Capture/focus notifications may be sent directly to WindowProc and
        // never pass DispatchMessage. Check ownership on every UI message too.
        const cancelled = hwnd.equals(drag.hwnd) && ([0x215, 0x1f, 8, 2, 0x82].includes(event)
          || event === 6 && (msg.add(8).readU32() & 0xffff) === 0
          || event === 0x1c && msg.add(8).readU32() === 0);
        const released = event === 0x200 && (msg.add(8).readU32() & 1) === 0;
        if (cancelled || released || !getCapture().equals(drag.hwnd)) {
          endSidebarDrag();
          return;
        }
      }
      if (event !== 0x200 && event !== 0x201 && event !== 0x202 && event !== 0x203) return;
      const position = msg.add(12).readU32();
      const x = (position << 16) >> 16;
      const y = position >> 16;
      if (pendingDrop && !pendingDrop.clicked && event === 0x202 && hwnd.equals(sidebarHost) &&
          x === pendingDrop.x && y === pendingDrop.y) pendingDrop.clicked = Date.now();
      if (event === 0x201) { try { this.irPress = inIrList(hwnd, x, y); } catch (_) { this.irPress = false; } }
      if (drag) {
        if (!hwnd.equals(drag.hwnd)) return;
        msg.add(4).writeU32(0); // WM_NULL: the editor never sees the drag
        const view = sidebar();
        if (view) resizeSidebar(view, x - drag.left);
        if (event === 0x202) endSidebarDrag(true);
        setCursor(resizeCursor);
        return;
      }
      const edge = event === 0x202 ? null : sidebarEdge(hwnd, x, y);
      if (!edge) return;
      this.cursor = true;
      if (event === 0x201) {
        const captured = getCapture();
        if (!captured.isNull() && !captured.equals(hwnd)) return;
        setCapture(hwnd);
        if (!getCapture().equals(hwnd)) return;
        msg.add(4).writeU32(0);
        drag = { hwnd, left: edge.left };
      } else if (event === 0x203) {
        msg.add(4).writeU32(0);
        resizeSidebar(edge.view, sidebarLimits.minimum);
        sidebarWidth = sidebarLimits.minimum;
        send({ type: 'sidebarWidth', width: sidebarWidth });
      }
    },
    onLeave() {
      if (this.libraryInput) libraryInputDepth--;
      if (this.irPress) { try { noteIrPick(); } catch (_) { irPick = null; } }
      if (!this.sidebarUi) return;
      if (this.cursor) setCursor(resizeCursor);
      if (this.event === 5 || this.event === 0xf || this.event === 0x202) syncSidebar(); // size, paint, button up
      pumpSidebarPresentation(this.sidebarHwnd || NULL);
    },
  });

  function selectedSlot() {
    if (namList.isNull() || !getSelectedRows(namList, selectedRow, 1)) return 0;
    return selectedRow.readPointer().add(0x100).readS32() + 1;
  }

  function irList() {
    return irController.isNull() ? NULL : irController.add(0x3c).readPointer();
  }

  function hasProfile(list, slot) {
    if (list.isNull() || !Object.hasOwn(profiles, slot)) return false;
    if (profile.nativeDiscovery && slotLedger && !slotLedger.contentFor(slot) && !slotLedger.importCurrent(slot)) return false;
    const row = getIrRow(list, slot - 1);
    return !row.isNull() && !!row.add(0x10c).readU32() && row.readUtf8String() === profiles[slot];
  }

  function copiedSlot(list) {
    const start = irController.add(0x58).readU32();
    const end = irController.add(0x5c).readU32();
    const clipboard = irController.add(0x50).readPointer();
    if (end - start !== 1 || clipboard.isNull()) return 0;
    const slot = clipboard.add(start * 4).readU32() + 1;
    return hasProfile(list, slot) ? slot : 0;
  }

  function refreshButtons() {
    if (namPanel.isNull()) return;
    const list = irList();
    const selected = hasProfile(list, selectedSlot());
    const free = firstFreeSlot(list, 1) >= 0;
    const enabled = { copy: selected, paste: free && !!copiedSlot(list),
      import: free && namImportController.isNull(), export: selected, clear: selected };
    for (const [action, button] of Object.entries(buttons)) {
      if (!button.isNull()) setEnabled(button, Number(enabled[action]), 1);
    }
  }

  function selectStockRow(list, index) {
    clearSelection(list, 0, 0);
    selectRow(list, 1, index, 0, 0);
    refreshIrSelection(irController);
  }

  function runAction(action) {
    const list = irList();
    if (list.isNull()) return;
    if (action === 'import' || action === 'paste') {
      const target = firstFreeSlot(list, 1);
      if (target < 0) return;
      if (action === 'import') {
        if (!namImportController.isNull()) return;
        selectStockRow(list, target);
        namImportController = irController;
        importIr(irController);
      } else {
        const source = copiedSlot(list);
        if (!source) return;
        pending.set(target + 1, profiles[source]);
        pasteIr(irController, irController.add(0x48), target);
      }
    } else {
      const slot = selectedSlot();
      if (!hasProfile(list, slot)) return;
      selectStockRow(list, slot - 1);
      if (action === 'copy') copyIr(irController);
      if (action === 'export') exportIr(irController);
      if (action === 'clear') clearIr(irController);
    }
    refreshButtons();
  }

  function renderProfiles() {
    slots = Object.keys(profiles).map(Number).sort((a, b) => a - b);
    if (namList.isNull()) return;
    const previous = selectedSlot();
    clearRows(namList, 0);
    for (const slot of slots) {
      appendRow(namList, -1, Memory.allocUtf8String(profileLabel(slot)), NULL, 0, slot - 1, 1, 0, 0);
    }
    const message = findWidget(namPanel, 0x6e6d7367, 1); // nmsg
    if (!message.isNull()) setVisible(message, Number(slots.length === 0), 1);
    if (hasActiveModel()) syncSelection();
    else {
      const index = slots.indexOf(previous);
      if (index >= 0) selectRow(namList, 1, index, 0, 0);
    }
    redraw(namList);
    markIrRows();      // the slot check fills this table after HX Edit has filled the IR list
  }

  function refreshProfiles(controller) {
    if (!controller.equals(irController)) return;
    const list = irList();
    if (list.isNull()) return;
    let changed = false;
    for (const slot of new Set([...slots, ...pending.keys()])) {
      const row = getIrRow(list, slot - 1);
      if (row.isNull()) continue;
      const name = row.readUtf8String();
      if (!row.add(0x10c).readU32()) {
        if (slotLedger?.forget(slot)) emitInventory();
        if (Object.hasOwn(profiles, slot)) {
          delete profiles[slot];
          changed = true;
        }
        continue;
      }
      if (Object.hasOwn(profiles, slot) && profiles[slot] !== name) {
        if (slotLedger?.forget(slot)) emitInventory();
        delete profiles[slot]; changed = true;
      }
      const expected = pending.get(slot);
      if (expected && name && (name === expected || expected.startsWith(name) && name.length >= 31)) {
        pending.delete(slot);
        profiles[slot] = name;
        changed = true;
      }
    }
    if (changed) {
      renderProfiles();
      if (hasActiveModel()) rebuildModelMenu(activeModel);
    }
    markIrRows(list);
    refreshButtons();
  }

  // NAM capture slots in HX Edit's IR list (HX Unbound menu: "Mark NAM slots in the IR list"): their
  // number and name in violet, the NAM categories' colour. The IR list's class (vtable 0x91ebb4, mode
  // [list+0x1d4] = 1) paints its rows itself and draws no row pictures, so its text colour getter
  // 0x401ec0 (thiscall: out colour*, index; returns out) is hooked.
  // Drawing only; the same class paints the presets and favourites lists, so it checks for the IR list.
  const irMarkGuards = { '401ec0': '558bec538b5d0c568b750857538bf9c7' };
  const IR_MARK_RGB = [176, 128, 255];                       // violet, apart from the pink selection
  let irDots = profile.irDots !== false, irMarkSlots = new Set(), irMarksReady = false;
  let irColourOrder = null;                                  // [index of R, G, B] in a colour's bytes
  function irListRow(list, index) {
    // The NAM capture slot a painted row shows, or 0.
    if (!irDots || irMarkSlots.size === 0 || list.isNull() || !list.equals(irList()) || index < 0) return 0;
    const row = getIrRow(list, index);
    if (row.isNull() || !row.add(0x10c).readU32()) return 0;
    const slot = row.add(0x100).readS32() + 1;
    return irMarkSlots.has(slot) ? slot : 0;
  }
  function colourOrder(list) {
    // selected_text_color is 0xFFFFA6E6 in librarian.xml: its first byte says how colours are stored.
    if (!irColourOrder) irColourOrder = list.add(0x98).readU8() === 0xe6 ? [2, 1, 0] : [0, 1, 2];
    return irColourOrder;
  }
  function writeMarkColour(out, list) {
    const order = colourOrder(list);
    for (let channel = 0; channel < 3; channel++) out.add(order[channel]).writeU8(IR_MARK_RGB[channel]);
  }
  function installIrMarks() {
    try {
      for (const [rva, hex] of Object.entries(irMarkGuards)) {
        const bytes = new Uint8Array(address(parseInt(rva, 16)).readByteArray(hex.length / 2));
        if (Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('') !== hex) {
          send({type: 'toneTrace', reason: 'ir-marks', stage: 'guard-failed', at: rva});
          return;
        }
      }
      Interceptor.attach(address(0x401ec0), {
        onEnter(args) { this.list = this.context.ecx; this.out = args[0]; this.index = args[1].toInt32(); },
        onLeave() {
          try { if (irListRow(this.list, this.index)) writeMarkColour(this.out, this.list); } catch (_) { /* drawing only */ }
        },
      });
      irMarksReady = true;
    } catch (error) {
      send({type: 'toneTrace', reason: 'ir-marks', stage: 'skipped', error: String(error.message)});
    }
  }
  installIrMarks();
  function markIrRows(list = irList()) {
    // The slots to mark changed (or the list was shown): repaint the IR list.
    if (!irMarksReady) return;
    const next = new Set(irDots ? Object.keys(profiles).map(Number).filter(slot => slot >= 1 && slot < AUDITION_SLOT) : []);
    const same = next.size === irMarkSlots.size && [...next].every(slot => irMarkSlots.has(slot));
    irMarkSlots = next;
    if (!list.isNull() && !same) {
      redraw(list);
      send({type: 'toneTrace', reason: 'ir-marks', stage: 'marked', slots: next.size, on: irDots});
    }
  }

  function hasActiveModel() {
    // HX Edit caches the parameter widgets after detaching them from the editor.
    // A strict boolean: isVisible returns the native 0/1, and the sidebar bridge compares its
    // targetReady flag with true. The number made every Load/Use on Floor in the NAM tab
    // unavailable ("Select a NAM block…") while a NAM block was selected.
    return !activeModel.isNull() && !getParent(activeModel).isNull() && !!isVisible(activeModel, 1);
  }

  function setModelSlot(slot) {
    if (!hasActiveModel()) return false;
    const slider = activeModel;
    const value = slot - 1;
    if (value === getValue(slider)) return true;
    const popup = slider.add(0x144).readPointer();
    if (popup.isNull()) return false;
    // The native popup stores the slot before handing its change to Model. The Model lock
    // applies to the on-screen control only: this deliberate change always passes.
    modelLockOwn++;
    try {
      setValue(popup, value, 0, 0);
      handleModelEvent(slider, 0x21617663, popup, NULL); // cva!
    } finally { modelLockOwn--; }
    // The caption is refreshed by a hook on the Model's value setter, which Frida does not run
    // for a call made from inside another hook (previews apply from the message hook): the
    // preview's "128: …" caption stayed unshortened under the padlock. Refresh it here.
    try { syncSelection(); } catch (_) { /* presentation only */ }
    return true;
  }

  // --- Model lock ---------------------------------------------------------------------------
  // With the NAM categories, a block whose capture was picked from a category list (or that came
  // with a preset) keeps it until the user unlocks it with the padlock left of the Model value.
  // tone_view decides per block; modelLockQuery.state() answers 'locked', 'unlocked', 'plain'
  // (a plain NAM A2 Lite block: no padlock), 'none' (not a NAM block) or null when the Model
  // control on screen cannot be tied to a block yet (then nothing is changed), and
  // modelLockQuery.toggle() flips the cursor block. Locked means: the value children (slider,
  // number box, value menu) are disabled, so click, drag and stepper arrows do nothing
  // (BLOCK-ICON-RESEARCH.md Q3); the row itself stays enabled so its padlock can be clicked; a
  // double-click on the row is refused; and any value change a child still reports (mouse wheel,
  // keys) is turned into the child's own "set, not by the user" notice and the child put back.
  // Picks from the category list, the NAM tab and previews go through setModelSlot and pass.
  // The padlocks are two hidden push buttons that nam_catalog.patch_model_lock adds to every
  // parameter row (slider.xml); only a NAM block's Model row shows one.
  let modelLockQuery = null, modelLockOwn = 0, modelLockCheckAt = 0, modelLockReports = 20;
  let padlockPainted = '', padlockReshows = [];
  let captionRefit = false, rightClickOpen = false, rightClickUntil = 0;
  function openForRightClick() {
    try {
      if (!hasActiveModel()) return false;
      let opened = false;
      for (const offset of MODEL_VALUE_CHILDREN) {
        const child = activeModel.add(offset).readPointer();
        if (!child.isNull() && modelLockDisabled.has(child.toString())) { setEnabled(child, 1, 0); opened = true; }
      }
      if (opened) { rightClickOpen = true; rightClickUntil = Date.now() + 10000; }
      return opened;
    } catch (_) { return false; }
  }
  const modelLockDisabled = new Set();      // value children this code disabled (only these are re-enabled)
  const MODEL_VALUE_EVENTS = [0x21617663, 0x21766362, 0x21766365];   // cva! / bcv! / ecv!
  const MODEL_VALUE_CHILDREN = [0x13c, 0x140, 0x144];                // sldr, edit, menu
  const LOCK_BUTTONS = {locked: 0x6e6c6b64, unlocked: 0x6e756c6b};   // nlkd, nulk
  function modelLockTrace(stage, extra = {}) {
    if (modelLockReports-- > 0) send({type: 'toneTrace', reason: 'model-lock', stage, ...extra});
  }
  function modelLockState() {
    try { return modelLockQuery && hasActiveModel() ? modelLockQuery.state() : null; } catch (_) { return null; }
  }
  function lockButton(view, state) {
    const button = findWidget(view, LOCK_BUTTONS[state], 1);
    return button.isNull() ? null : button;
  }
  function applyModelLock(force = false) {
    if (!modelLockQuery) return;
    const now = Date.now();
    if (!force && now < modelLockCheckAt) return;
    modelLockCheckAt = now + 100;
    try {
      if (!hasActiveModel()) return;
      const view = activeModel, state = modelLockState();
      if (state === null) return;
      const locked = state === 'locked' && !rightClickOpen;
      for (const offset of MODEL_VALUE_CHILDREN) {
        const child = view.add(offset).readPointer();
        if (child.isNull()) continue;
        const key = child.toString(), enabled = child.add(0x54).readPointer().add(0x55).readU8() !== 0;
        if (locked && enabled) { setEnabled(child, 0, 1); modelLockDisabled.add(key); }
        else if (!locked && !enabled && modelLockDisabled.has(key)) { setEnabled(child, 1, 1); modelLockDisabled.delete(key); }
        else if (!locked) modelLockDisabled.delete(key);
      }
      for (const name of Object.keys(LOCK_BUTTONS)) {
        const button = lockButton(view, name);
        if (!button) { if (name === 'locked' && locked) modelLockTrace('padlock-missing'); continue; }
        const show = Number(state === name);
        if (Number(!!isVisible(button, 0)) !== show) {
          setVisible(button, show, 1);
          captionRefit = true;
          if (show) {
            padlockReshows = [now + 300, now + 1500, now + 4000];
            modelLockTrace(name);
          }
        }
        if (show) {
          // Shown while HX Edit is still starting, the padlock was not painted, though its widget
          // state matched a painted one byte for byte (seen on the Floor); the redraws asked for
          // then are lost. So hide and show it again when it moves, and a few times in the
          // seconds after it appears. A push button picks its image frame from its state, which
          // passing through disabled sets.
          const where = `${button}|${getParent(view)}|${JSON.stringify(box(button))}|${JSON.stringify(box(view))}`;
          const due = padlockReshows.length > 0 && now >= padlockReshows[0];
          if (where !== padlockPainted || due) {
            if (due) padlockReshows.shift();
            padlockPainted = where;
            setVisible(button, 0, 0);
            setVisible(button, 1, 0);
            setEnabled(button, 0, 0);
            setEnabled(button, 1, 1);
          }
        }
      }
      // The space for the caption changed with the padlock: fit it again.
      if (captionRefit) { captionRefit = false; refreshDisplayedModelName(); }
    } catch (error) { modelLockTrace('apply-skipped', {error: String(error.message)}); }
  }

  // A right click on a locked Model: its value controls take it as usual (HX Edit's own menu,
  // controller assignment), so they are enabled for it. Locked, they ignored right clicks, and the
  // menu's items too, since the menu belongs to the value control. They stay enabled until the
  // next left click (a choice, or a click elsewhere), Escape, or ten seconds; changes of the Model
  // value are refused throughout by the value-event guard.
  Interceptor.attach(user32.getExportByName('DispatchMessageW'), {
    onEnter(args) {
      if (!modelLockQuery) return;
      try {
        const msg = args[0], event = msg.add(4).readU32();
        if ((event === 0x204 || event === 0x205 || event === 0x206) && modelLockDisabled.size > 0) openForRightClick();
        if (rightClickOpen && (event === 0x202 || (event === 0x100 && msg.add(8).readU32() === 0x1b) ||
            Date.now() > rightClickUntil)) this.rightClickDone = true;
      } catch (_) { /* not a message this cares about */ }
    },
    onLeave() { if (this.rightClickDone) { rightClickOpen = false; applyModelLock(true); } },
  });

  Interceptor.attach(address(0x26c440), {                // the row's double-click / Enter: edit or popup
    onEnter() {
      if (!modelLockQuery || modelLockOwn || activeModel.isNull() || !this.context.ecx.equals(activeModel)) return;
      if (modelLockState() !== 'locked') return;
      // It starts by testing the row's enabled flag: report it disabled for this call only.
      const flag = activeModel.add(0x54).readPointer().add(0x55);
      this.flag = flag; this.value = flag.readU8();
      flag.writeU8(0);
    },
    onLeave() { if (this.flag) this.flag.writeU8(this.value); },
  });

  Interceptor.attach(address(0x26b690), {                // HXSliderParamView::onEvent
    onEnter(args) {
      if (!modelLockQuery || modelLockOwn || activeModel.isNull() || !this.context.ecx.equals(activeModel)) return;
      const event = args[0].toUInt32();
      if (!MODEL_VALUE_EVENTS.includes(event)) return;
      const view = this.context.ecx, sender = args[1];
      if (![0x13c, 0x140, 0x144].some(offset => view.add(offset).readPointer().equals(sender))) return;
      if (modelLockState() !== 'locked') return;
      args[0] = ptr(0x21707663);   // pva!: what the child sends when set by the program; the view ignores it
      this.revert = sender;
      if (event === 0x21617663) modelLockTrace('refused');
    },
    onLeave() {
      if (!this.revert) return;
      try {
        setValue(this.revert, getValue(activeModel), 0, 0);
        syncSelection();
      } catch (error) { modelLockTrace('revert-skipped', {error: String(error.message)}); }
    },
  });

  function syncSelection() {
    refreshDisplayedModelName();
    if (namList.isNull()) return;
    const row = hasActiveModel() ? slots.indexOf(getValue(activeModel) + 1) : -1;
    if (row < 0) clearSelection(namList, 0, 1);
    else selectRow(namList, 1, row, 0, 1);
    refreshButtons();
  }

  renderProfiles();

  Interceptor.attach(address(0x20c3f0), {
    onEnter() { libraryUiThread = Process.getCurrentThreadId(); this.controller = this.context.ecx; },
    onLeave() { refreshProfiles(this.controller); },
  });

  Interceptor.attach(address(0x214ee0), {
    onEnter() {
      if (!this.context.ecx.add(0x5c).readPointer().equals(irController)) return;
      if (irController.equals(namImportController)) namImportController = NULL;
      irController = NULL;
      libraryRoot = NULL;
    },
  });

  // Instantiate the same native list class and drawing mode as the IR pane.
  Interceptor.attach(address(0x422b10), {
    onEnter(args) {
      if (args[0].toUInt32() !== namListId) return;
      this.nam = true;
      args[0] = ptr(0x696c7374); // ilst
    },
    onLeave(result) {
      if (this.nam && !result.isNull()) result.add(0x54).readPointer().writeU32(namListId);
    },
  });

  Interceptor.attach(address(0x401500), {
    onEnter() {
      if (this.context.ecx.equals(namList)) {
        namList = NULL;
        namPanel = NULL;
        libraryRoot = NULL;
        buttons = {};
      }
    },
  });

  Interceptor.attach(address(0x1971e0), {
    onEnter(args) {
      // This call from the IR renderer formats the number from the row index.
      if (this.returnAddress.equals(address(0x401a9f)) && this.context.edi.equals(namList)) {
        args[2] = ptr(this.context.esi.add(0x100).readU32() + 1);
      }
    },
  });

  Interceptor.attach(address(0x3bd120), {
    onEnter(args) {
      const sender = this.context.ecx;
      const event = args[0].toUInt32();
      this.selection = event === 0x216c6273 && sender.equals(namList); // sbl!
      if (event === 0x2162705f) { // _pb!
        this.allCaptures = !allCapturesButton.isNull() && sender.equals(allCapturesButton);
        this.action = Object.keys(buttons).find(action => sender.equals(buttons[action]));
        if (modelLockQuery && hasActiveModel()) {
          this.lockClick = Object.keys(LOCK_BUTTONS).some(name => {
            const button = lockButton(activeModel, name);
            return !!button && sender.equals(button);
          });
        }
      }
    },
    onLeave() {
      if (this.lockClick) {
        try { modelLockQuery.toggle(); } catch (error) { modelLockTrace('toggle-skipped', {error: String(error.message)}); }
        applyModelLock(true);
        return;
      }
      if (this.allCaptures) {
        requestLibraryVerification();
        const window = libraryWindow();
        if (libraryOpener && !window.isNull()) libraryOpener(window);
        return;
      }
      if (this.action) runAction(this.action);
      if (!this.selection) return;
      refreshButtons();
      const slot = selectedSlot();
      if (slot && hasProfile(irList(), slot)) setModelSlot(slot);
    },
  });

  // The stock constructor binds exactly three controllers. Keep that binding while
  // allowing the same radio widget to select the fourth, independently managed view.
  Interceptor.attach(address(0x363f00), {
    onEnter() {
      if (!this.returnAddress.equals(address(0x214de1))) return;
      const radio = this.context.ecx.add(0x50).readPointer();
      if (radio.isNull()) return;
      if (getRadioButton(radio, 3).isNull()) return;
      const maximum = radio.add(0x54).readPointer().add(0x24);
      if (maximum.readS32() !== 3) return;
      this.maximum = maximum;
      maximum.writeS32(2);
    },
    onLeave() {
      if (this.maximum) this.maximum.writeS32(3);
    },
  });

  Interceptor.attach(address(0x2156a0), {
    onEnter(args) {
      libraryUiThread = Process.getCurrentThreadId();
      this.library = this.context.ecx.add(0x10).readPointer();
      irController = this.context.ecx.add(0x5c).readPointer();
      // The stock constructor replaces XML button IDs with generated IDs.
      // Native IR transactions request the IR tab to display their progress.
      // Keep the NAM tab when that request comes from the transfer dispatcher.
      if (tab === 3 && args[0].toUInt32() === 1 && this.returnAddress.equals(address(0x2153b4))) {
        args[0] = ptr(3);
      }
      this.tab = args[0].toUInt32();
      this.requestVerification = this.tab === 3 && tab !== 3 && libraryInputDepth > 0 &&
        !this.returnAddress.equals(address(0x2153b4));
      tab = this.tab;
    },
    onLeave() {
      if (this.library.isNull() || this.tab >= libraryViews.length) return;
      libraryRoot = this.library;
      allCapturesButton = findWidget(libraryRoot, 0x6e616c6c, 1); // nall
      orderTabs();
      for (const [index, id] of libraryViews.entries()) {
        const panel = findWidget(this.library, id, 1);
        if (!panel.isNull()) setVisible(panel, Number(this.tab === index), 1);
      }
      if (this.tab === 1) markIrRows();        // the IR tab: its dots beside the NAM capture slots
      if (this.tab !== 3) return;
      if (this.requestVerification) requestLibraryVerification();
      if (namList.isNull()) {
        namList = findWidget(this.library, namListId, 1);
        if (namList.isNull()) return;
        namPanel = findWidget(this.library, libraryViews[3], 1);
        buttons = Object.fromEntries(Object.entries(buttonIds)
          .map(([action, id]) => [action, findWidget(namPanel, id, 1)]));
        namList.add(0x1bc).writeS32(1); // single selection
        renderProfiles();
      }
      refreshProfiles(irController);
      if (hasActiveModel()) syncSelection();
      pumpSidebarPresentation();
    },
  });

  const constructing = new Map();
  const empty = Memory.allocUtf8String('No NAM profiles. Import one from NAM.');
  Interceptor.attach(address(0x26e680), {
    onEnter() {
      const slider = this.context.ecx;
      const label = slider.add(0x7c).readPointer();
      const format = slider.add(0x98).readPointer();
      if (label.isNull() || format.isNull()) return;
      const labelText = label.add(0x7c).readPointer();
      const displayType = format.add(0x10).readPointer();
      if (labelText.isNull() || displayType.isNull() || labelText.readCString() !== 'Model'
          || displayType.readCString() !== 'ir_select') return;
      this.model = slider;
      this.previous = constructing.get(this.threadId);
      constructing.set(this.threadId, { slider, menu: slider.add(0x144).readPointer(), count: 0 });
    },
    onLeave() {
      if (!this.model) return;
      if (this.previous) constructing.set(this.threadId, this.previous);
      else constructing.delete(this.threadId);
      activeModel = this.model;
      syncSelection();
      // The row was (re)built for a block: a padlock already flagged visible from the last block
      // is not painted on the new row, so show it again as on first appearance.
      padlockPainted = ''; padlockReshows = [Date.now() + 300, Date.now() + 1500, Date.now() + 4000];
      applyModelLock(true);
    },
  });

  Interceptor.attach(address(0x26aa10), {
    onEnter() {
      if (!this.context.ecx.equals(activeModel)) return;
      activeModel = NULL;
      syncSelection();
    },
  });

  // The parameter is detached on block changes and laid out on attachment.
  for (const [rva, byParent] of [[0x3baae0, true], [0x3b5e00, false]]) {
    Interceptor.attach(address(rva), {
      onEnter(args) {
        this.model = (byParent ? args[0] : this.context.ecx).equals(activeModel);
      },
      onLeave() {
        if (this.model) syncSelection();
      },
    });
  }

  Interceptor.attach(address(0x26b9b0), {
    onEnter() {
      this.model = this.context.ecx.equals(activeModel);
    },
    onLeave() {
      if (this.model) syncSelection();
    },
  });

  // Clear protection: the stock IR Clear and the NAM tab's Clear both queue
  // through the librarian here. Block slots the current preset still uses.
  const kernel32 = Process.getModuleByName('kernel32.dll');
  const waitForObject = new NativeFunction(kernel32.getExportByName('WaitForSingleObject'), 'uint32', ['pointer', 'uint32'], 'stdcall');
  const releaseMutex = new NativeFunction(kernel32.getExportByName('ReleaseMutex'), 'int', ['pointer'], 'stdcall');
  const editorVtable = address(0x963dfc);
  let presetEditor = NULL;
  let presetRevision = 0;
  let presetNotifying = 0;
  let trustedClear = false;

  Interceptor.attach(address(0x218a00), {
    onEnter(args) {
      const editor = this.context.ecx.add(0x34).readPointer();
      if (!editor.isNull() && editor.readPointer().equals(editorVtable)) presetEditor = editor;
      presetRevision++;
      presetNotifying++;
      try {
        const data = args[0].add(4).readPointer();
        const event = data.isNull() ? '' : data.add(0x10).readPointer().readUtf8String();
        if (presetUsageEvent.test(event)) schedulePresetUsage();
        if (event === 'EditBuffer_PresetSavedToDevice') {     // (version slots: what it saved, read once it settles)
          roundSavedAt = Date.now();
          if (roundSaveTimer !== null) clearTimeout(roundSaveTimer);
          roundSaveTimer = setTimeout(() => roundSaveRead(), 600);
        }
        if (/^EditBuffer_(?:DevicePresetChanged|PresetContentsWillChange|TargetDeviceChanged)$/.test(event)) lastPresetHeader = null;
        if (this.context.ecx.readPointer().equals(address(0x8d948c))) {   // HXModelSelectViewController
          favoriteController = this.context.ecx;
          if (favoriteEvent.test(event)) noteFavoriteEvent(event, notificationIndex(args[1]));
          else if (event === 'EditBuffer_HelixCursorChange') snapshotFavorites();
        }
      } catch (_) { /* an unreadable event name records nothing */ }
    },
    onLeave() {
      presetRevision++;
      presetNotifying--;
    },
  });

  function readCurrentPreset(lenient = false, raw = false) {
    const editor = presetEditor;
    if (editor.isNull() || !editor.readPointer().equals(editorVtable)) return { reason: 'editor-unavailable' };
    if (presetNotifying) return { reason: 'preset-changing' };
    const held = [];
    function lock(object) {
      // Try-lock only (timeout 0), in the editor's own order: edit buffer, then engine.
      if (!object.readPointer().equals(address(0x92dc4c))) throw new Error('unexpected-lock');
      const handle = object.add(4).readPointer().readPointer();
      const status = waitForObject(handle, 0);
      if (status === 0 || status === 0x80) held.push(handle);
      if (status !== 0) throw new Error('preset-busy');
    }
    try {
      lock(editor.add(0x134));
      const engine = editor.add(0x124).readPointer();
      lock(engine.add(0x18));
      const root = engine.add(0x30);
      if (root.add(4).readU32() !== 6) return { reason: 'unsupported-preset' };
      const revision = presetRevision;
      const first = readPresetTree(root, lenient), second = readPresetTree(root, lenient);
      if (JSON.stringify(first) !== JSON.stringify(second) || revision !== presetRevision) {
        return { reason: 'preset-changing' };
      }
      if (raw) return { tree: first };
      return lenient ? presetIrSlotsLenient(first, irParameters) : presetIrSlots(first, irParameters);
    } catch (error) {
      return { reason: String(error.message) };
    } finally {
      for (const handle of held.reverse()) releaseMutex(handle);
    }
  }

  // The IR slots the loaded preset uses, for a Clear (the Workbench's Floor slots and a preview's own clean-up):
  // the lenient reader with 128 counted. The strict presetIrSlots refuses whole preset shapes it does not know
  // ("unsupported-global-node", live checks 2026-11-24 10:43 and 11:47), so nothing could ever be cleared on them.
  // {slots: Set} or {reason}.
  function presetSlotsForClear() {
    const raw = readCurrentPreset(true, true);
    if (!raw?.tree) return {reason: String(raw?.reason || 'unreadable')};
    return presetIrSlotsLenient(raw.tree, irParameters, AUDITION_SLOT);
  }
  // 'used' | 'unused' | 'unknown' (the preset cannot be read right now: busy, changing, no editor).
  function presetSlotUse(slot) {
    const preset = presetSlotsForClear();
    if (!(preset?.slots instanceof Set)) return 'unknown';
    return preset.slots.has(slot) ? 'used' : 'unused';
  }

  // --- Which presets use each IR slot, learned as presets are opened ---
  // HX Edit keeps the loaded preset's header as the Floor sent it, packed as MessagePack, at
  // [[editor+0x140]+0x3c]: {0x66: n, 0x67: n, 0x68: {0x6b: setlist, 0x6c: preset, 0x6d: name, …}}
  // (Floor, November 14: 3 / 30 / "New Preset"). Each preset that loads or is saved is recorded
  // with the IR slots it uses (presetIrSlots), here and in floor-memory.json, so a Clear can say
  // which other presets use a slot. Only presets opened in this editor are known.
  const presetUsageEvent = /^EditBuffer_(?:DevicePresetChanged|PresetContentsWillChange|PresetContentsDidChange|PresetSavedToDevice|DevicePresetIrReport)$/;   // a load sends WillChange only (Floor, Nov 14); read 1.5 s later
  let lastPresetHeader = null;     // presetHeader's last good read, until the preset changes
  const presetUses = new Map();   // "setlist:preset" -> {setlist, preset, name, slots: number[] | null}
  for (const entry of Array.isArray(profile.presetUsage) ? profile.presetUsage : []) {
    if (Array.isArray(entry) && Number.isInteger(entry[0]) && Number.isInteger(entry[1]) && typeof entry[2] === 'string')
      presetUses.set(entry[0] + ':' + entry[1], {setlist: entry[0], preset: entry[1], name: entry[2],
        slots: Array.isArray(entry[3]) ? entry[3].filter(Number.isInteger) : null});
  }
  function unpackPresetHeader(bytes) {
    // Just enough MessagePack for the header: ints, short strings and the two maps. Anything else
    // before the three fields stops the read (null): an unknown layout records nothing.
    let at = 0;
    const next = () => {
      if (at >= bytes.length) throw new Error('short');
      const b = bytes[at++];
      if (b <= 0x7f) return b;
      if (b >= 0xe0) return b - 256;
      if ((b & 0xf0) === 0x80) return {map: b & 0x0f};
      if ((b & 0xe0) === 0xa0 || b === 0xd9) {
        const length = b === 0xd9 ? bytes[at++] : b & 0x1f, start = at;
        at += length;
        if (at > bytes.length) throw new Error('short');
        return {start, length};
      }
      if (b === 0xcc) return bytes[at++];
      if (b === 0xcd) { at += 2; return bytes[at - 2] << 8 | bytes[at - 1]; }
      if (b === 0xd0) { const v = bytes[at++]; return v > 127 ? v - 256 : v; }
      if (b === 0xc2 || b === 0xc3) return b === 0xc3;
      throw new Error('unsupported');
    };
    try {
      const top = next();
      if (!top || top.map === undefined) return null;
      for (let pair = 0; pair < top.map; pair++) {
        const key = next(), value = next();
        if (key !== 0x68) { if (typeof value === 'object') return null; continue; }
        if (!value || value.map === undefined) return null;
        const found = {};
        for (let inner = 0; inner < value.map && Object.keys(found).length < 3; inner++) {
          const field = next(), item = next();
          if (field === 0x6b || field === 0x6c) found[field] = item;
          else if (field === 0x6d) found[field] = item;
          else if (typeof item === 'object') return null;
        }
        const name = found[0x6d];
        if (!Number.isInteger(found[0x6b]) || !Number.isInteger(found[0x6c]) || !name || name.length === undefined) return null;
        if (found[0x6b] < 0 || found[0x6b] > 31 || found[0x6c] < 0 || found[0x6c] > 255 || name.length > 48) return null;
        return {setlist: found[0x6b], preset: found[0x6c], nameStart: name.start, nameLength: name.length};
      }
    } catch (_) { /* fall through */ }
    return null;
  }
  function currentPresetHeader() {
    const editor = presetEditor;
    if (editor.isNull() || !editor.readPointer().equals(editorVtable)) return null;
    const holder = editor.add(0x140).readPointer();
    const data = holder.isNull() ? NULL : holder.add(0x3c).readPointer();
    if (data.isNull()) return null;
    const bytes = new Uint8Array(data.readByteArray(128));
    const header = unpackPresetHeader(bytes);
    if (!header) return null;
    // The Floor's name field ends with a zero byte (11 bytes for "New Preset"), which the UTF-8
    // reader refuses: read up to it.
    let length = 0;
    while (length < header.nameLength && bytes[header.nameStart + length] !== 0) length++;
    const name = length ? data.add(header.nameStart).readUtf8String(length).trim() : '';
    return {setlist: header.setlist, preset: header.preset, name};
  }
  let presetUsageTimer = null, presetUsageTries = 0, presetUsageReports = 8;
  const presetUsageTrace = (stage, extra = {}) => { if (presetUsageReports-- > 0) send({type: 'presetUsage', stage, ...extra}); };
  function schedulePresetUsage() {
    if (presetUsageTimer !== null) clearTimeout(presetUsageTimer);
    presetUsageTries = 0;
    presetUsageTimer = setTimeout(recordPresetUsage, 1500);   // after the load has settled
  }
  function recordPresetUsage() {
    presetUsageTimer = null;
    let header = null, preset = null;
    try { header = currentPresetHeader(); preset = readCurrentPreset(true); }
    catch (error) { preset = {reason: String(error.message)}; presetUsageTrace('read-failed', {error: preset.reason}); }
    if (!header) {
      // Right after HX Edit starts, the header is not there yet for the first load: try again.
      if (presetUsageTries++ < 5) presetUsageTimer = setTimeout(recordPresetUsage, 1000);
      else presetUsageTrace('no-header', {editor: !presetEditor.isNull()});
      return;
    }
    if (['preset-changing', 'preset-busy'].includes(preset?.reason) && presetUsageTries++ < 5) {
      presetUsageTimer = setTimeout(recordPresetUsage, 1000);
      return;
    }
    // An empty preset uses no slot; a shape presetIrSlots does not read is unknown (null).
    const slots = preset?.slots instanceof Set ? [...preset.slots].filter(slot => slot >= 1 && slot <= 127).sort((a, b) => a - b) : null;
    const key = header.setlist + ':' + header.preset, previous = presetUses.get(key);
    // (the loaded preset unsaved still holds, as saved, the slots of its round: a version put on its block does not make
    // the slot it played look unused; live check 2026-11-30 18:11, "slot 127 · no presets" with Remove from Floor)
    const asSaved = slots !== null && versionRound && versionRound.key === key ? versionRound.saved : [];
    const entry = {setlist: header.setlist, preset: header.preset, name: header.name,
                   slots: slots === null ? null : [...new Set([...slots, ...asSaved])].sort((a, b) => a - b)};
    presetUses.set(key, entry);
    if (!previous || JSON.stringify(previous) !== JSON.stringify(entry))
      send({type: 'presetUsage', ...entry, reason: slots === null ? String(preset?.reason || 'unknown') : ''});
    if (slots !== null) { noteRound(key, slots); versionRound.live = slots; }
  }

  // --- Version slots at save time (versionRoundPlan): the loaded preset's round ---
  // versionRound: {key, saved: slots it used when loaded or last saved, filled: Map slot -> {id, version} (Put on block
  // of a version, since), since}. roundWork: a save or discard to settle on HX Edit's UI thread (runRoundWork).
  let versionRound = null, roundSavedAt = 0, roundSaveTimer = null, roundWork = null, namApi = null;
  function restoreSaved(round) {
    // The preset left unsaved keeps what it saved: its record (edits rewrote it) goes back to those slots.
    const entry = presetUses.get(round.key);
    if (!entry || JSON.stringify(entry.slots) === JSON.stringify(round.saved)) return;
    const back = {...entry, slots: [...round.saved]};
    presetUses.set(round.key, back);
    send({type: 'presetUsage', ...back, reason: ''});
  }
  function noteRound(key, slots) {
    // From each read of the loaded preset (recordPresetUsage): another preset loaded without a save ends the round as
    // a discard; a save is settled by its own read (roundSaveRead).
    if (versionRound && versionRound.key === key) return;            // an edit, or the same preset again
    const ended = versionRound;
    versionRound = {key, saved: [...slots], filled: new Map(), since: Date.now()};
    if (!ended) return;
    if (roundSavedAt > ended.since) return;                           // saved, then left: settled by the save
    restoreSaved(ended);
    if (ended.filled.size) roundWork = {kind: 'discard', saved: ended.saved, filled: [...ended.filled], now: [...slots],
                                        until: Date.now() + 20000, next: 0, asked: false};
  }
  function roundSaveRead(tries = 0) {
    // HX Edit saved the loaded preset (EditBuffer_PresetSavedToDevice): what it saved, read once the save settles.
    roundSaveTimer = null;
    let header = null, preset = null;
    try { header = currentPresetHeader(); preset = readCurrentPreset(true); } catch (_) { preset = null; }
    if (!header || !(preset?.slots instanceof Set)) {
      if (tries < 6) roundSaveTimer = setTimeout(() => roundSaveRead(tries + 1), 500);
      else send({type: 'versionRound', stage: 'save-unread'});
      return;
    }
    const key = header.setlist + ':' + header.preset, slots = [...preset.slots].filter(slot => slot >= 1 && slot <= 127).sort((a, b) => a - b);
    const ended = versionRound;
    versionRound = {key, saved: slots, live: slots, filled: new Map(), since: Date.now()};
    const entry = presetUses.get(key);
    if (entry && JSON.stringify(entry.slots) !== JSON.stringify(slots)) {
      presetUses.set(key, {...entry, slots: [...slots]});
      send({type: 'presetUsage', ...entry, slots: [...slots], reason: ''});
    }
    // (saved somewhere else, or a load came first: the old preset keeps its slots, and nothing is cleared)
    if (!ended || ended.key !== key) { if (ended) restoreSaved(ended); return; }
    roundWork = {kind: 'save', saved: ended.saved, filled: [...ended.filled], now: slots, until: Date.now() + 20000, next: 0, asked: false};
  }
  function runRoundWork() {
    // On HX Edit's UI thread: read who holds and uses each slot, wait (at most 20 s) for a read back or a busy
    // editor, then clear with HX Edit's own Clear (clearSlotsChecked) and say what happened.
    const work = roundWork, api = namApi;
    if (!work || !api || Date.now() < work.next) return;
    work.next = Date.now() + 500;
    const late = Date.now() > work.until;
    if (exportPending || discoveryLocked || workflowBusy || audition || !namImportController.isNull() || toneImport) {
      if (!late) return;
      roundWork = null; send({type: 'versionRound', stage: 'busy', kind: work.kind}); return;
    }
    const slots = [...new Set([...work.saved, ...work.filled.map(([slot]) => slot), ...work.now])].filter(s => s >= 1 && s <= 127);
    // Asked again (at most every 2 s) whenever no slot check is under way: a preset load resets the check and drops a
    // request made just before it (live check 2026-11-30 18:12, slot 29 kept as "checking" after a discard).
    const ask = !work.asked || (Date.now() >= work.askAt && discoveryControls?.checking?.() === false);
    const holders = {};
    for (const slot of slots) holders[slot] = api.slotHolder(slot, ask);
    if (ask) { work.asked = true; work.askAt = Date.now() + 2000; }
    const users = {};
    let plan = versionRoundPlan({...work, holders, users});
    if (plan.keep.some(k => k.why === 'checking') && !late) return;   // (read back first)
    for (const item of [...plan.clear, ...plan.keep]) users[item.slot] = api.slotUsers(item.slot);
    plan = versionRoundPlan({...work, holders, users});
    if (plan.keep.some(k => k.why === 'unknown' && ['no-header', 'preset-changing', 'preset-busy'].includes(users[k.slot]?.reason)) && !late) return;
    roundWork = null;
    if (plan.clear.length) {
      const result = api.clearSlotsChecked(plan.clear.map(item => item.slot));
      if (!result.cleared) plan = {clear: [], keep: [...plan.keep, ...plan.clear.map(item => ({...item, why: 'unknown'}))]};
    }
    const text = versionRoundWords(work.kind, plan);
    send({type: 'versionRound', stage: 'done', kind: work.kind, text, cleared: plan.clear.map(item => item.slot),
          kept: plan.keep.map(item => [item.slot, item.why])});
  }
  Interceptor.attach(user32.getExportByName('DispatchMessageW'), {
    onEnter() { if (roundWork) { try { runRoundWork(); } catch (error) { roundWork = null; send({type: 'versionRound', stage: 'failed', error: String(error.message)}); } } },
  });
  function presetLabel(entry, setlist) {
    return String(entry.preset).padStart(3, '0') + ' ' + (entry.name || '(no name)') +
      (setlist !== null && entry.setlist !== setlist ? ' (another setlist)' : '');
  }
  // Opened presets that use any of these slots, other than the one loaded now (checked live).
  function presetsUsing(slots, skipCurrent = true, header = undefined) {
    let current = header === undefined ? null : header;   // (header: the loaded preset's, when the caller has it)
    if (header === undefined) try { current = currentPresetHeader(); } catch (_) { current = null; }
    const users = [];
    const here = current ? current.setlist + ':' + current.preset : null;
    for (const [key, entry] of presetUses) {
      if (skipCurrent && key === here) {
        // (the loaded preset as saved, while a version plays on its block unsaved: what a Don't save goes back to)
        if (versionRound && versionRound.key === key &&
            versionRound.saved.some(slot => slots.includes(slot) && !(versionRound.live || []).includes(slot)))
          users.push({...entry, asSaved: true});
        continue;
      }
      if (Array.isArray(entry.slots) && entry.slots.some(slot => slots.includes(slot))) users.push(entry);
    }
    users.sort((a, b) => a.setlist - b.setlist || a.preset - b.preset);
    return users.map(entry => presetLabel(entry, current ? current.setlist : null) + (entry.asSaved ? ' (as saved)' : ''));
  }
  function favoritesNote(slots) {
    let count = 0;
    try { count = favoritesOnSlots(slots).length; } catch (_) { count = 0; }
    return count ? `\n\n${count === 1 ? 'Its HX Edit favorite' : count + ' HX Edit favorites'} on this capture will be removed too.` : '';
  }
  function confirmClearUsed(selected, users) {
    const listed = users.slice(0, 12).map(label => '  ' + label).join('\n') +
      (users.length > 12 ? `\n  …and ${users.length - 12} more` : '');
    const text = `User IR ${selected.join(', ')} ${selected.length === 1 ? 'is' : 'are'} used by ` +
      `${users.length === 1 ? 'a preset' : users.length + ' presets'} you have opened in this editor:\n\n${listed}\n\n` +
      `${users.length === 1 ? 'It' : 'They'} will lose this capture if you clear it. Presets not opened here are not checked.` +
      favoritesNote(selected) + `\n\nClear anyway?`;
    // MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2: No is the default.
    return messageBox(getActiveWindow(), Memory.allocUtf16String(text), Memory.allocUtf16String('IR slot in use'), 0x134) === 6;
  }

  // --- HX Edit favorites that play a NAM capture: removed with the capture's slot ---
  // HX Edit's favorites live on the Floor. This PC sees each one's name and model (model catalog
  // +0x30: FavoriteObj {vt 0x919304, id +4, name +8, ModelObj +0x10 with its id at +0x24}), not
  // the slot a NAM favorite plays. So the slot is noted, by name, when a favorite is saved or
  // replaced from a NAM block (Librarian_HelixFavoriteAdded / Changed carry its "index"), and a
  // Clear or Replace of that slot deletes those favorites the way HX Edit's own Clear… does
  // (0x3d9f30 on [controller+0xc]+0x104 with a list of favorite ids; 0x21b0b5). Favorites saved
  // before this, on another PC, or under a name used twice are never touched.
  const favoriteEvent = /^Librarian_Helix(?:Favorite(?:Added|Changed|Deleted|Renamed|Moved)|AllFavoritesDeleted)$/;
  const NAM_MODEL_IDS = new Set(['HD2_AmpNAMLite', 'HD2_DistNAMLite']);
  const favoriteSlots = new Map(Object.entries(profile.favoriteSlots && typeof profile.favoriteSlots === 'object' ?
    profile.favoriteSlots : {}).filter(([name, slot]) => name && Number.isInteger(slot) && slot >= 1 && slot <= 128));
  let favoriteCatalog = NULL, favoriteController = NULL, favoriteNames = null, favoritesReady = null, favoriteRevision = 0;
  const deleteFavorites = new NativeFunction(address(0x3d9f30), 'void', ['pointer', 'pointer'], 'thiscall');
  Interceptor.attach(address(0x3c24e0), { onEnter() { favoriteCatalog = this.context.ecx; } });   // the model catalog
  function favoritesGuarded() {
    if (favoritesReady === null) {
      const read = (rva, length) => Array.from(new Uint8Array(address(rva).readByteArray(length)), b => b.toString(16).padStart(2, '0')).join('');
      // HX Edit's own single-favorite Clear: [edi+8] -> 0x3cf540 (lea eax,[ecx+0x104]) -> 0x3d9f30.
      favoritesReady = read(0x3d9f30, 6) === '558bec6aff68' && read(0x3cf540, 7) === '8d8104010000c3' &&
        read(0x21b0b5, 14) === '8b4f088d45cc50e87f441b008bc8';
    }
    return favoritesReady;
  }
  function l6String(object) {
    const rep = object.add(4).readPointer();
    if (rep.isNull()) return '';
    const length = rep.add(4).readU32();
    return length > 0 && length < 256 ? rep.add(0x10).readPointer().readUtf8String(length) : '';
  }
  function favoritesList() {
    // [{id, name, model}] in HX Edit's order, or null when the list cannot be read as expected.
    // The catalog is a field of the model selector's owner (+0x17c, Floor, Nov 14); the
    // lookup hook only sees it once a block has been looked up since launch.
    const owner = favoriteController.isNull() ? NULL : favoriteController.add(0xc).readPointer();
    const catalog = owner.isNull() || owner.add(0x17c).readPointer().isNull() ? favoriteCatalog : owner.add(0x17c).readPointer();
    if (catalog.isNull()) return null;
    const data = catalog.add(0x38).readPointer(), first = catalog.add(0x40).readU32(), end = catalog.add(0x44).readU32();
    if (end < first || end - first > 512 || (data.isNull() && end > first)) return null;
    const list = [];
    for (let i = first; i < end; i++) {
      const favorite = data.add(4 * i).readPointer();
      if (favorite.isNull() || !favorite.readPointer().equals(address(0x919304))) return null;
      const model = favorite.add(0x10).readPointer();
      list.push({id: favorite.add(4).readU32(), name: l6String(favorite.add(8)), model: model.isNull() ? '' : l6String(model.add(0x24)), object: favorite});
    }
    return list;
  }
  function notificationIndex(dictionary) {
    // The "index" field of a notification's dictionary (variant tag 13: map nodes, key at +8,
    // value at +24, children at +40/+44), as native_export_observer reads IR notifications.
    if (dictionary.isNull() || dictionary.readU32() !== 13) return null;
    const rep = dictionary.add(8).readPointer();
    if (rep.isNull()) return null;
    const pending = [rep.add(4).readPointer()];
    for (let seen = 0; pending.length && seen < 64; seen++) {
      const node = pending.pop();
      if (node.isNull()) continue;
      const key = node.add(8);
      if (key.readU32() === 10 && l6String(key.add(8).readPointer()) === 'index') {
        const value = node.add(24), tag = value.readU32();
        return tag === 4 || tag === 5 ? value.add(8).readS32() : null;
      }
      pending.push(node.add(40).readPointer(), node.add(44).readPointer());
    }
    return null;
  }
  function rememberFavorite(name, slot) {
    if (favoriteSlots.get(name) === slot) return;
    if (slot === null) { if (!favoriteSlots.delete(name)) return; } else favoriteSlots.set(name, slot);
    favoriteRevision++;
    send({type: 'favoriteSlot', name, slot});
  }
  // favoriteChanges and favoritesPlaying decide; the rest reads and writes HX Edit (tested apart).
  function favoriteChanges(event, list, before, index, activeSlot, known) {
    // [[name, slot or null], …] for a favorite notification. list: [{id, name, model}] now,
    // before: the names at the last notification (or null), index: the notification's position,
    // activeSlot: the selected block's capture slot (or null), known: Map name -> slot.
    const changes = [], names = list.map(favorite => favorite.name);
    const favorite = Number.isInteger(index) ? list[index] || null : null;   // "index" is the position
    if (/Favorite(?:Added|Changed)$/.test(event) && favorite) {
      // Saved from the block on screen: its capture slot when that block is a NAM block.
      const slot = NAM_MODEL_IDS.has(favorite.model) && Number.isInteger(activeSlot) &&
        activeSlot >= 1 && activeSlot <= 128 ? activeSlot : null;   // 128: a preview
      changes.push([favorite.name, slot]);
    } else if (/FavoriteRenamed$/.test(event) && favorite && before && before[index] &&
               before[index] !== favorite.name && known.has(before[index])) {
      changes.push([favorite.name, known.get(before[index])], [before[index], null]);
    }
    for (const name of known.keys()) {
      if (!names.includes(name) && !changes.some(change => change[0] === name)) changes.push([name, null]);
    }
    return changes;
  }
  function favoritesPlaying(list, slots, known) {
    // The favorites known to play one of these slots: a NAM model and a name used once.
    const uses = new Map();
    for (const favorite of list) uses.set(favorite.name, (uses.get(favorite.name) || 0) + 1);
    return list.filter(favorite => NAM_MODEL_IDS.has(favorite.model) && uses.get(favorite.name) === 1 &&
      known.has(favorite.name) && slots.includes(known.get(favorite.name)));
  }
  function snapshotFavorites() {
    // The names before a rename (a Renamed notification carries only the new one).
    try { const list = favoritesList(); if (list) favoriteNames = list.map(favorite => favorite.name); } catch (_) { /* next time */ }
  }
  const pendingFavoriteNotes = [];
  function noteFavoriteEvent(event, index) {
    // HX Edit notifies, then reloads its favorites from the Floor (0x3c90c0): the list shows the
    // new state only then. tone_view flushes these from that reload; the timer is the fallback.
    // Each step is idempotent.
    const note = {event, index, timer: null};
    note.timer = setTimeout(() => {
      const at = pendingFavoriteNotes.indexOf(note);
      if (at < 0) return;
      pendingFavoriteNotes.splice(at, 1);
      noteFavoriteChange(event, index);
    }, 400);
    pendingFavoriteNotes.push(note);
  }
  function flushFavoriteNotes() {
    // From HX Edit's favorites reload (UI thread), before any list is rebuilt from it.
    for (const note of pendingFavoriteNotes.splice(0)) {
      clearTimeout(note.timer);
      noteFavoriteChange(note.event, note.index);
    }
  }
  function noteFavoriteChange(event, index) {
    try {
      const list = favoritesList();
      if (!list) return;
      const before = favoriteNames;
      favoriteNames = list.map(favorite => favorite.name);
      const activeSlot = hasActiveModel() ? getValue(activeModel) + 1 : null;
      for (const [name, slot] of favoriteChanges(event, list, before, index, activeSlot, favoriteSlots)) {
        rememberFavorite(name, slot);
      }
    } catch (error) {
      send({type: 'favoriteSlot', stage: 'note-failed', error: String(error.message)});
    }
  }
  function favoritesOnSlots(slots) {
    const list = favoritesList();
    return list ? favoritesPlaying(list, slots, favoriteSlots) : [];
  }
  function removeFavoritesOnSlots(slots) {
    // After a Clear (or a Replace) of these slots: delete their favorites, as Clear… would.
    try {
      if (!slots.length || !favoritesGuarded() || favoriteController.isNull()) return 0;
      const doomed = favoritesOnSlots(slots);
      if (!doomed.length) return 0;
      const owner = favoriteController.add(0xc).readPointer();
      if (owner.isNull()) return 0;
      const ids = Memory.alloc(4 * doomed.length);
      doomed.forEach((favorite, i) => ids.add(4 * i).writeU32(favorite.id));
      const list = Memory.alloc(0x18);         // {vt, grow, data, capacity, first, end}
      list.writePointer(address(0x8bb0dc)); list.add(4).writeU32(8); list.add(8).writePointer(ids);
      list.add(0xc).writeU32(doomed.length); list.add(0x10).writeU32(0); list.add(0x14).writeU32(doomed.length);
      deleteFavorites(owner.add(0x104), list);
      for (const favorite of doomed) rememberFavorite(favorite.name, null);
      send({type: 'favoritesRemoved', slots, count: doomed.length});
      return doomed.length;
    } catch (error) {
      send({type: 'favoritesRemoved', slots, count: 0, error: String(error.message)});
      return 0;
    }
  }

  function selectedClearSlots(vector) {
    if (vector.isNull() || !vector.readPointer().equals(address(0x8bb0dc))) return null;
    const begin = vector.add(16).readU32(), end = vector.add(20).readU32();
    const data = vector.add(8).readPointer();
    if (begin >= end || end - begin > 128 || data.isNull()) return null;
    const slots = [];
    for (let index = begin; index < end; index++) slots.push(data.add(index * 4).readU32() + 1);
    return slots;
  }

  const clearIrSlotsOriginal = new NativeFunction(address(0x3da2b0), 'void', ['pointer', 'pointer'], 'thiscall');
  function submitClear(librarian, vector, selected) {
    // Invalidate at the accepted submission boundary, before native async work
    // can make a receipt stale. Blocked Clear never changes the ledger.
    slotsChanged(selected || []);
    const result = clearIrSlotsOriginal(librarian, vector);
    removeFavoritesOnSlots(selected || []);   // HX Edit favorites on these slots go with them
    return result;
  }
  Interceptor.replace(address(0x3da2b0), new NativeCallback(function (librarian, vector) {
    if (trustedClear) return submitClear(librarian, vector, selectedClearSlots(vector));
    let text;
    try {
      const selected = selectedClearSlots(vector);
      const preset = readCurrentPreset();
      const used = selected && preset.slots ? selected.filter(slot => preset.slots.has(slot)) : [];
      if (selected && preset.slots && !used.length) {
        const users = presetsUsing(selected);
        if (users.length && !confirmClearUsed(selected, users)) return;   // the user kept the slot
        return submitClear(librarian, vector, selected);
      }
      text = used.length
        ? `User IR ${used.join(', ')} ${used.length === 1 ? 'is' : 'are'} used by the current preset.\n\n` +
          'Switch to a preset that does not use these slots, then try Clear again.'
        : `Could not check which IR slots the current preset uses (${selected ? preset.reason : 'unknown selection'}).\n\n` +
          'Wait for the preset to finish loading and try again.';
    } catch (error) {
      text = `Could not check the current preset (${error.message}).`;
    }
    messageBox(getActiveWindow(), Memory.allocUtf16String(text + ' Nothing was deleted.'),
      Memory.allocUtf16String('IR slot protection'), 0x30);
  }, 'void', ['pointer', 'pointer'], 'thiscall'));

  const arguments_ = ['pointer', 'int', 'pointer', 'int', 'int', 'int'];
  const append = new NativeFunction(address(0x3ac110), 'pointer', arguments_, 'thiscall');
  Interceptor.replace(address(0x3ac110), new NativeCallback(function (menu, index, label, id, options, disabled) {
    const state = constructing.get(this.threadId);
    if (!state || !menu.equals(state.menu)) return append(menu, index, label, id, options, disabled);
    const parts = label.readCString().match(/^(\d+): (.+)$/);
    if (parts && Object.hasOwn(profiles, parts[1]) && profiles[parts[1]] === parts[2]
        && hasProfile(irList(), Number(parts[1]))) {
      const friendly = profileLabel(Number(parts[1]));
      return append(menu, index, friendly === parts[2] ? label : Memory.allocUtf8String(`${parts[1]}: ${friendly}`), id, options, disabled);
    }
    if (parts && audition && audition.slider.equals(state.slider) && Number(parts[1]) === audition.slot
        && parts[2] === audition.name) return append(menu, index, label, id, options, disabled);
    if (slots.length === 0 && state.count++ === 0) {
      return append(menu, index, empty, id, options, 1);
    }
    return NULL;
  }, 'pointer', arguments_, 'thiscall'));

  return namApi = {
    refreshProfiles,
    setSidebarSink(callback) { sidebarSink = typeof callback === 'function' ? callback : null; },
    // Drop on the chain: clickChain posts the click (false outside the chain); dropState says
    // whether HX Edit has handled it yet ('pending', then 'clicked' with its time) and
    // whether a NAM block is selected now.
    clickChain,
    dropState() {
      if (!pendingDrop) return {state: 'none'};
      return {state: pendingDrop.clicked ? 'clicked' : 'pending', posted: pendingDrop.posted,
              clicked: pendingDrop.clicked, namBlock: hasActiveModel()};
    },
    endDrop() { pendingDrop = null; },
    // Whether an IR slot holds a NAM capture (what this tab lists), and a click on the chain where
    // the pointer is now (a drop that HX Edit's own drag delivered: the pointer is still there).
    isNamSlot(slot) { return Number.isInteger(slot) && Object.hasOwn(profiles, slot); },
    clickChainAtCursor() {
      if (sidebarHost.isNull() || !getCursorPos(cursorPoint) || !screenToClient(sidebarHost, cursorPoint)) return false;
      return clickChain(cursorPoint.readS32(), cursorPoint.add(4).readS32());
    },
    setIrDots(on) { irDots = on === true; irMarkSlots = new Set(['force']); markIrRows(); },
    // A NAM slot pressed in the IR list within the last ten seconds ({slot, at}), else null.
    irPick() { return irPick && Date.now() - irPick.at < 10000 ? irPick : null; },
    clearIrPick() { irPick = null; },
    // A drag of a capture that is on the Floor, run through HX Edit's own drop handling: its slot
    // counts as picked, so an IR block it makes becomes a NAM block (tone_view convertIrPick).
    setIrPick(slot) { irPick = Number.isInteger(slot) && Object.hasOwn(profiles, slot) ? {slot, at: Date.now()} : null; },
    // A widget of the editor's chain (for HX Edit's window object), or NULL.
    chainPanel() {
      const view = sidebar();
      return view ? canonical(findWidget(view.editor, chainIds[0], 1)) : NULL;
    },
    // Focus Mode: a DSP's chain panel in the window ({x, y, w, h}, or null when it is not showing), and a plain
    // click at a point of the chain, as the user's own click on a block (it selects the block; nothing else).
    // HX Edit's own edit panel (res/editor.xml "insp"): its tab row "emtb" (EDIT | BYPASS/CONTROLLER ASSIGN) and the two
    // views it switches, "etvw" (EDIT: the model list and the parameter pane PRVW) and "cavw" (the assign view). After
    // Focus Mode HX Edit was found on the assign tab (live 2026-11-25 14:05): no parameter pane, and its panel no
    // longer follows the selected block, which TONE3000 and the Library's Preview / Put on the Floor bind to.
    // HX Edit's status strip in the panes' dark gray while a pane covers HX Edit's screen, main.xml's own colour again
    // for Classic (U2, 2026-11-25: Nick, "does not match"). The panel ("stbw", under the window's root view "main") keeps
    // its colour in its own memory: looked for there once, as a whole 0xAARRGGBB word or as four floats (R, G, B, A),
    // and written only where it is found exactly once; otherwise nothing is written. On HX Edit's UI thread.
    // Looked at each time (focus_view keepStrip, about once a second, N1): the strip's widget is found again (one HX
    // Edit has built anew is searched again, never written through the old one), its colour read, and written only
    // when it is not the one wanted ({same: true} then: no write, no redraw). Returns {found, kind, offset, dark, was,
    // same} for the trace.
    statusStrip(dark) {
      let widget = this.chainPanel(), main = NULL;
      for (let depth = 0; depth < 14 && widget && !widget.isNull(); depth++) {
        const geometry = widget.add(0x54).readPointer();
        if (geometry.isNull()) break;
        if (geometry.readU32() === 0x6d61696e) { main = widget; break; }       // "main"
        widget = geometry.add(0x14).readPointer();
      }
      const strip = main.isNull() ? NULL : canonical(findWidget(main, 0x73746277, 1));   // "stbw"
      // (not built yet, or not reached from the chain yet: looked for again later; live 2026-11-25 21:50:28 the one
      // look at start-up found no "main" and the strip stayed stock, V1)
      if (strip.isNull()) return {found: false, why: main.isNull() ? 'no-main' : 'no-stbw', again: true};
      if (stripAt && !stripAt.widget.equals(strip)) stripAt = undefined;
      if (stripAt === undefined) {
        stripAt = null;
        // (either gray: a strip built anew while dark is found too)
        const hits = [], shades = [STRIP_STOCK, STRIP_DARK].map(c => [(c >>> 16) & 0xff, (c >>> 8) & 0xff, c & 0xff].map(v => v / 255));
        for (let offset = 0; offset < 0x400; offset += 4) {
          const at = strip.add(offset), word = at.readU32();
          if (word === STRIP_STOCK || word === abgr(STRIP_DARK)) hits.push({at, kind: 'argb', offset});
          else if (offset <= 0x3f0 && Math.abs(at.add(12).readFloat() - 1) < 0.002 &&
                   shades.some(rgb => rgb.every((v, k) => Math.abs(at.add(4 * k).readFloat() - v) < 0.002))) hits.push({at, kind: 'float', offset});
        }
        const seen = hits.map(h => h.kind + '@' + h.offset);        // (every match, for the trace)
        const chosen = stripPick(hits);
        if (!chosen) return {found: false, why: 'matches', matches: hits.length, at: seen};
        stripAt = {...chosen, seen, widget: strip};
      }
      if (!stripAt) return {found: false, why: 'not-found-before'};
      const was = stripShade(stripAt), want = dark ? 'dark' : 'stock', colour = dark ? STRIP_DARK : STRIP_STOCK;
      if (was === want) {
        // (the colour right but the screen not: repainted, at most three times until the next write; N1, live
        // 2026-11-26 11:30: the screen stayed one write behind)
        const shown = stripOnScreen(strip, colour);
        if (shown.painted !== false || stripRedraws >= 3) {
          if (shown.painted) stripRedraws = 0;
          return {found: true, kind: stripAt.kind, offset: stripAt.offset, dark: !!dark, same: true};
        }
        stripRedraws++;
        stripRepaint(strip);
        const after = stripOnScreen(strip, colour);
        return {found: true, kind: stripAt.kind, offset: stripAt.offset, dark: !!dark, same: true, redrawn: stripRedraws,
                painted: after.painted, rgb: after.rgb, before: shown.rgb};
      }
      // (neither gray any more: not the strip's colour now; searched again at the next look, nothing written)
      if (was === 'other') { stripAt = undefined; return {found: false, why: 'moved', again: true}; }
      if (stripAt.kind === 'argb') stripAt.at.writeU32(abgr(colour));
      else [(colour >>> 16) & 0xff, (colour >>> 8) & 0xff, colour & 0xff].forEach((c, k) => stripAt.at.add(4 * k).writeFloat(c / 255));
      stripRedraws = 0;
      stripRepaint(strip);
      const shown = stripOnScreen(strip, colour);
      return {found: true, kind: stripAt.kind, offset: stripAt.offset, dark: !!dark, was, at: stripAt.seen, painted: shown.painted, rgb: shown.rgb};
    },
    editPanelTab() {
      const view = sidebar();
      if (!view) return null;
      const insp = canonical(findWidget(view.editor, 0x696e7370, 1));                   // insp
      if (insp.isNull()) return null;
      const editView = canonical(findWidget(insp, 0x65747677, 1)), assignView = canonical(findWidget(insp, 0x63617677, 1));   // etvw, cavw
      let prvw = canonical(findWidget(insp, 0x50525657, 1));                            // PRVW, in the EDIT view
      if (prvw.isNull()) prvw = canonical(findWidget(view.editor, 0x50525657, 1));      // (as nav_banner dockPanel finds it)
      const flags = w => w.isNull() ? null : [!!isVisible(w, 0), !!isVisible(w, 1)];
      return {prvw: !prvw.isNull() && !!isVisible(prvw, 1), edit: !editView.isNull() && !!isVisible(editView, 1),
              assign: !assignView.isNull() && !!isVisible(assignView, 1),
              seen: {etvw: flags(editView), cavw: flags(assignView), prvw: flags(prvw)}};
    },
    // A click on HX Edit's own EDIT tab (the left half of "emtb"), posted as a chain click is. True when posted.
    showEditTab() {
      const view = sidebar();
      if (!view || sidebarHost.isNull()) return false;
      const insp = canonical(findWidget(view.editor, 0x696e7370, 1));
      const tabs = insp.isNull() ? NULL : canonical(findWidget(insp, 0x656d7462, 1));     // emtb
      if (tabs.isNull() || !isVisible(tabs, 1)) return false;
      widgetOrigin(tabs, chainPoint);
      const size = box(tabs);
      if (!(size.w > 0 && size.h > 0)) return false;
      const x = chainPoint.readS32() + Math.round(size.w / 4), y = chainPoint.add(4).readS32() + Math.round(size.h / 2);
      const at = ptr(((y & 0xffff) << 16 | (x & 0xffff)) >>> 0);
      postMessage(sidebarHost, 0x200, NULL, at);          // WM_MOUSEMOVE
      postMessage(sidebarHost, 0x201, ptr(1), at);        // WM_LBUTTONDOWN, MK_LBUTTON
      postMessage(sidebarHost, 0x202, NULL, at);          // WM_LBUTTONUP
      return true;
    },
    chainBox(dsp) {
      const view = sidebar();
      if (!view || !chainIds[dsp]) return null;
      const panel = canonical(findWidget(view.editor, chainIds[dsp], 1));
      if (panel.isNull() || !isVisible(panel, 1)) return null;
      widgetOrigin(panel, chainPoint);
      const size = box(panel);
      return size.w > 0 && size.h > 0 ? {x: chainPoint.readS32(), y: chainPoint.add(4).readS32(), w: size.w, h: size.h} : null;
    },
    clickChainPoint(x, y) {
      if (sidebarHost.isNull() || !Number.isInteger(x) || !Number.isInteger(y) || !inChain(x, y)) return false;
      const at = ptr(((y & 0xffff) << 16 | (x & 0xffff)) >>> 0);
      postMessage(sidebarHost, 0x200, NULL, at);          // WM_MOUSEMOVE
      postMessage(sidebarHost, 0x201, ptr(1), at);        // WM_LBUTTONDOWN, MK_LBUTTON
      postMessage(sidebarHost, 0x202, NULL, at);          // WM_LBUTTONUP
      return true;
    },
    // Main-window client coordinates of the pointer, or null.
    cursorInWindow() {
      if (sidebarHost.isNull() || !getCursorPos(cursorPoint) || !screenToClient(sidebarHost, cursorPoint)) return null;
      return {x: cursorPoint.readS32(), y: cursorPoint.add(4).readS32()};
    },
    setSidebarChildReady(value) { sidebarChildReady = value === true; sidebarChildFailed = !sidebarChildReady; },
    queueSidebarAction(callback) {
      if (typeof callback !== 'function' || sidebarActions.length >= 8) return false;
      sidebarActions.push(callback);
      if (!sidebarHost.isNull()) winApi('PostMessageW','int',['pointer','uint','pointer','pointer'])(sidebarHost,0,NULL,NULL);
      return true;
    },
    resizeSidebarFromChild(width) {
      if (!libraryReady() || !Number.isInteger(width) || width < 300 || width > 600) return false;
      const view = sidebar(); if (!view) return false;
      sidebarWidth=width;resizeSidebar(view,width);send({type:'sidebarWidth',width});return true;
    },
    openExpandedLibrary(window) { if (libraryOpener && !window.isNull()) libraryOpener(window); },
    setLibraryOpener(callback) { libraryOpener = typeof callback === 'function' ? callback : null; },
    libraryReady, discoverySnapshot, exportDiscoverySlot, profileLabel,
    flushInventoryPresentation, needsInventoryPresentation,
    slotEpoch: () => slotLedger?.epoch() || 0,
    plainIrs() {
      // The Floor's plain IRs as HX Edit's IR list has them: [{slot, name}] of the used rows, without the slots that
      // hold a capture (the NAM library's profiles and the slot check's record) and the audition slot. Read-only, the
      // rows read as the slot check reads them. (The Workbench's IRs drawer.)
      const list = irList(), result = [];
      if (list.isNull()) return result;
      const captureSlots = new Set(slotLedger ? [...slotLedger.entries()].map(([slot]) => slot) : []);
      for (let slot = 1; slot < AUDITION_SLOT; slot++) {
        if (Object.hasOwn(profiles, slot) || captureSlots.has(slot)) continue;
        const row = getIrRow(list, slot - 1);
        if (row.isNull()) break;
        if (!row.add(0x10c).readU32()) continue;
        let name = '';
        try { name = row.readUtf8String() || ''; } catch (_) { name = ''; }
        result.push({slot, name: name.slice(0, 64) || 'IR ' + slot});
      }
      return result;
    },
    otherCaptures() {
      // The slots that hold a capture the Workbench does not list as one of this PC's library (installedCaptures): one
      // the library does not have (a capture put on the Floor from elsewhere, an old TONE3000 one), or a library
      // capture's Pedal version. [{slot, name}] of the used rows, as plainIrs reads them. Without it the Floor slots
      // view called such slots free while Put on the Floor rightly passed over them (sweep 2026-11-24: 21, 23).
      const list = irList(), result = [];
      if (list.isNull()) return result;
      const listed = new Set(this.installedCaptures().map(capture => capture.slot));
      const ledger = new Map(slotLedger ? slotLedger.entries() : []);
      for (let slot = 1; slot < AUDITION_SLOT; slot++) {
        if (listed.has(slot) || !(Object.hasOwn(profiles, slot) || ledger.has(slot))) continue;
        const row = getIrRow(list, slot - 1);
        if (row.isNull()) break;
        if (!row.add(0x10c).readU32()) continue;
        let name = '';
        try { name = row.readUtf8String() || ''; } catch (_) { name = ''; }
        const known = payloadMetadata[ledger.get(slot)];
        result.push({slot, name: String((known && known.name) || profiles[slot] || name || 'Capture').slice(0, 64)});
      }
      return result;
    },
    versionCaptures() {
      // The verified slots holding a version of a library capture (Pedal, Light, Lighter): [{slot, id, name, gear, icon,
      // version}], for naming a block that plays one (installedCaptures leaves them out: no NAM A2 Lite capture to pick).
      const result = [];
      if (!slotLedger) return result;
      for (const [slot, contentId] of slotLedger.entries()) {
        const capture = payloadMetadata[contentId];
        if (!capture || slot === AUDITION_SLOT || !capture.version) continue;
        result.push({slot, id: typeof capture.id === 'string' ? capture.id : null, name: capture.name || profiles[slot] || 'Capture',
                     gear: capture.gear || '', icon: capture.icon || '', version: String(capture.version)});
      }
      return result.sort((a, b) => a.slot - b.slot);
    },
    installedCaptures() {
      // Captures of this PC's library that are on the Floor now, by verified slot: for the NAM
      // category's model list. [{slot, id, name, gear, icon}], lowest slot first (icon: capture_icons id; id: the library's).
      const result = [];
      if (!slotLedger) return result;
      for (const [slot, contentId] of slotLedger.entries()) {
        const capture = payloadMetadata[contentId];
        // A version (the NAM Pedal model) plays only in its own block: not offered under NAM A2 Lite rows.
        if (!capture || slot === AUDITION_SLOT || capture.version) continue;
        result.push({slot, id: typeof capture.id === 'string' ? capture.id : null, name: capture.name || profiles[slot] || 'Capture', gear: capture.gear || '', icon: capture.icon || '',
          instrument: ['guitar', 'bass', 'any'].includes(capture.instrument) ? capture.instrument : 'guitar'});
      }
      // (and a capture Load on Floor has just written, until the slot check has read its slot: noteCapture, M1)
      const read = new Set(slotLedger.entries().map(([slot]) => slot));
      let noted = false;
      for (const slot of [...slotNotes.keys()]) {
        const note = !read.has(slot) && notedCapture(slot);
        if (!note) continue;
        result.push({slot, id: null, name: note.name, gear: note.gear, icon: note.icon, instrument: note.instrument});
        noted = true;
      }
      if (noted) result.sort((a, b) => a.slot - b.slot);
      return result;
    },
    noteCapture,
    requestSlotCheck() { requestLibraryVerification(); },
    // The explicit Check (HX Unbound menu > Check Floor slots): every permanent slot is read back, whatever this PC
    // remembers about it. Slower than the automatic check (about half a second of HX Edit per slot), so only on request.
    checkAllSlots() { return discoveryControls?.requestVerification({allowWhileBrowsing:true, fresh:true}) === true; },
    // The slot check has completed (all slots, or all it could read) since proof was last discarded.
    slotCheckDone: () => inventoryState === 'verified' || inventoryState === 'partial',
    acceptRememberedSlot(slot) {
      // From the slot check's UI-thread tick, right after its snapshot. True: this slot needs
      // no read-back for display. The remembered capture is shown (slot number, name, picture)
      // but recalled, not verified: whatever depends on the content reads the slot first.
      const memory = rememberedSlots.get(slot), name = slotNames.get(slot);
      if (!memory || !slotLedger) return false;
      if (typeof name !== 'string' || !name || memory.name !== name) { forgetRememberedSlot(slot); return false; }
      if (memory.contentId === null) return true;
      if (!slotLedger.recall(slotLedger.epoch(), slot, memory.contentId)) return false;
      inventoryDirty = true;
      return true;
    },
    rememberSlot(slot, status, _signature, contentId) {
      // What a read-back found. No native access: this can run on Frida's message thread, so
      // the name is the one the last snapshot read.
      // A read that did not confirm the remembered capture (an IR, another capture, nothing
      // identified) leaves no trace of it: a matching read has already replaced the recalled
      // entry (recordVerifiedSlot runs first).
      if (slotLedger?.isRecalled(slot) && slotLedger.forget(slot)) { inventoryDirty = true; emitInventory(); }
      const name = slotNames.get(slot);
      if (!Number.isInteger(slot) || slot < 1 || slot > 127 || typeof name !== 'string' || !name ||
          name.length > 64) return;
      let entry = null;
      if (status === 'matched' && typeof contentId === 'string' && /^[0-9a-f]{64}$/.test(contentId)) entry = {name, contentId};
      else if (status === 'ir' || status === 'unmatched-nam') entry = {name, contentId: null};
      if (!entry) return;
      const previous = rememberedSlots.get(slot);
      if (previous && previous.name === entry.name && previous.contentId === entry.contentId) return;
      rememberedSlots.set(slot, entry);
      send({type: 'slotMemory', slot, name: entry.name, contentId: entry.contentId});
    },
    invalidateVerifiedSlots(preserveDisplay = true, changedSlots = null) {
      // A slot the device reports as changed, deleted or renamed is read back again.
      if (Array.isArray(changedSlots)) for (const slot of changedSlots) forgetRememberedSlot(slot);
      if (!slotLedger) return;
      if (Array.isArray(changedSlots)) slotLedger.invalidateSlots(changedSlots);
      else slotLedger.invalidate(preserveDisplay);
      inventoryState = preserveDisplay ? 'refreshing' : 'unverified';
      inventoryDirty = true; emitInventory();
    },
    forgetVerifiedSlot(slot) {
      if (slotLedger?.forget(slot, inventoryState === 'refreshing')) inventoryDirty = true;
    },
    recordVerifiedSlot(epoch, slot, contentId) {
      const accepted = slotLedger?.accept(epoch, slot, contentId) === true;
      if (accepted) inventoryDirty = true;
      return accepted;
    },
    setDiscoveryLocked(value) { discoveryLocked = value === true; },
    setExportPending(value) { exportPending = value === true; },
    inventoryBusy: () => exportPending || discoveryLocked,
    setWorkflowBusy(value) {
      const busy = value === true;
      const wasBusy = workflowBusy;
      if (busy && !workflowBusy && discoveryPause) discoveryPause();
      workflowBusy = busy;
      if (!busy && wasBusy) {
        const resumed = libraryBrowsing ? discoveryControls?.resumeRequestedVerification({allowWhileBrowsing:true}) === true : false;
        slotCheckTrace('workflow-ended', resumed);
      }
    },
    resumeLibraryCheck() {
      // A permanent slot changed (the slot check's invalidate, which pauses it again while a session is open): checked
      // again at once while the Library is shown and no load or preview workflow runs, the rule setWorkflowBusy(false)
      // follows. Put on the Floor ends its workflow before HX Edit has announced every change of the slot it wrote
      // (live sweep 2026-11-24 23:38:14: IR changed, renamed, then the profile registered, each after the
      // resume), so the check stayed paused until the Library was closed. A TONE3000 session (not the Library) and a
      // running load still pause it.
      const resumed = libraryBrowsing && !workflowBusy ? discoveryControls?.resumeRequestedVerification({allowWhileBrowsing:true}) === true : false;
      slotCheckTrace('slot-changed', resumed);
    },
    setDiscoveryPause(callback) { discoveryPause = typeof callback === 'function' ? callback : null; },
    setDiscoveryControls(controls) { discoveryControls = controls; },
    setBrowserSessionActive(value) {
      libraryBrowsing = false;
      discoveryControls?.setSessionActive(value === true);
    },
    setLibraryBrowsing(value) {
      if (libraryBrowsing === value) return;
      libraryBrowsing = value;
      slotCheckTrace('library-' + (value ? 'shown' : 'hidden'), null);
      if (value) requestLibraryVerification();
      else discoveryControls?.setSessionActive(true);
    },
    setDiscoveryStatus(value, checked) {
      discoveryStatus = value;
      // For the sidebar's "Checking Floor slots… 7 of 26": how many slots this pass has read,
      // out of the permanent slots that hold something. Presentation only.
      // (The total is counted in sidebarPresentation, on the UI thread: this setter can run on
      // Frida's message thread and must not read native lists.)
      discoveryChecked = Number.isInteger(checked) && checked >= 0 ? checked : 0;
      if (value === 'complete' || value === 'complete-partial') {
        slotLedger?.commitDisplay(); inventoryState = value === 'complete' ? 'verified' : 'partial';
        inventoryDirty = true; emitInventory();
      }
    },
    setPayloadMetadata(value) {
      payloadMetadata = value || {}; inventoryDirty = true; payloadRevision++;
    },
    // Counts metadata updates (a capture's type or name changed): the NAM block icons redraw.
    payloadRevision: () => payloadRevision,
    inventorySnapshot() {
      return { epoch: slotLedger?.epoch() || 0, state: inventoryState,
        entries: slotLedger?.displayEntries() || [], verified: slotLedger?.confirmedEntries() || [],
        remembered: slotLedger?.recalledSlots() || [] };
    },
    verifiedCaptureSlot(identity, requestedSlot, version, ask = true) {
      // version: a kept version of the capture ('pedal'); none = the original. A slot holding a version is never
      // the original's (the Pedal model in a NAM A2 Lite block is silent), and the other way round.
      // Only a slot read back on this connection counts (R8): a slot this PC merely remembers
      // holding the capture is read back first (that slot alone) and null returned meanwhile, so
      // Use on Floor says to wait and try again rather than select what may be another sound.
      if (!slotLedger || typeof identity !== 'string' || !/^[0-9a-f]{64}$/.test(identity)) return null;
      const list = irList();
      if (list.isNull()) return null;
      const recalled = [];
      for (const [slot, contentId] of slotLedger.entries()) {
        if (requestedSlot !== undefined && slot !== requestedSlot) continue;
        if (payloadMetadata[contentId]?.id !== identity || slot === AUDITION_SLOT) continue;
        if ((payloadMetadata[contentId].version || undefined) !== (version || undefined)) continue;
        // Current accepted epoch + the native occupied row, never display history.
        const row = getIrRow(list, slot - 1);
        if (row.isNull() || !row.add(0x10c).readU32()) continue;
        if (slotLedger.isRecalled(slot)) { recalled.push(slot); continue; }
        return slot;
      }
      // (ask: false while a caller waits for that read: each request restarts the slot check's 1.5 s settling, so asking
      // again on every poll kept it from ever reading; live check 2026-11-30 00:42)
      if (recalled.length && ask) discoveryControls?.requestVerification({allowWhileBrowsing:true, slots:recalled});
      return null;
    },
    // Put on block of a version filled this slot (version slots at save time: versionRoundPlan). Only while the loaded
    // preset's round is the one read: else it is not known which preset the slot was filled for, and it stays.
    noteVersionFill(slot, identity, version) {
      if (!Number.isInteger(slot) || slot < 1 || slot > 127 || typeof identity !== 'string' || !versionRound) return false;
      let header = null;
      try { header = currentPresetHeader(); } catch (_) { header = null; }
      header = header || lastPresetHeader;
      if (!header || header.setlist + ':' + header.preset !== versionRound.key) return false;
      versionRound.filled.set(slot, {id: identity, version: version || null});
      send({type: 'versionRound', stage: 'filled', slot, round: versionRound.filled.size});
      return true;
    },
    // The slots shown holding this version of a capture (version: none = the original), read back or only remembered:
    // Put on block waits for those to be read back (verifiedCaptureSlot) rather than put the version in another slot.
    shownCaptureSlots(identity, version) {
      if (!slotLedger) return [];
      return slotLedger.displayEntries().filter(([slot, content]) => slot !== AUDITION_SLOT && payloadMetadata[content]?.id === identity &&
        (payloadMetadata[content].version || undefined) === (version || undefined)).map(([slot]) => slot);
    },
    // What a slot holds, as the library knows it: {id, version (null: the original), checked} or null (empty, not a
    // library capture, or not known). checked: read back on this connection (R8); a remembered slot is read again.
    slotHolder(slot, ask = true) {
      if (!slotLedger || !Number.isInteger(slot) || slot < 1 || slot >= AUDITION_SLOT) return null;
      const list = irList();
      if (list.isNull()) return null;
      const row = getIrRow(list, slot - 1);
      if (row.isNull() || !row.add(0x10c).readU32()) return null;
      const content = slotLedger.contentFor(slot), shown = new Map(slotLedger.displayEntries()).get(slot);
      const capture = payloadMetadata[content || shown];
      if (!capture || typeof capture.id !== 'string') return null;
      const checked = !!content && !slotLedger.isRecalled(slot);
      // (any slot not read back on this connection, remembered or only shown: right after a preset load it is neither)
      if (!checked && ask) discoveryControls?.requestVerification({allowWhileBrowsing:true, slots:[slot]});
      return {id: capture.id, version: capture.version ? String(capture.version) : null, checked};
    },
    // Who else uses a slot, for a swap in place or a Remove from Floor: {state: 'known', presets: [labels], favorites: n,
    // beside: n} or {state: 'unknown', reason, preset?}. presets: the opened presets other than the loaded one that use
    // it (presetsUsing; only presets opened in this editor are known); beside: the loaded preset's uses of it outside
    // the block {dsp, block} (null: all of them); favorites: HX Edit favorites known to play it. Unknown: the loaded
    // preset cannot be read or named right now, or an opened preset was never read (its slots are not known).
    slotUsers(slot, place = null) {
      if (!Number.isInteger(slot) || slot < 1 || slot > AUDITION_SLOT) return {state: 'unknown', reason: 'bad-slot'};
      // (right after an edit, a model switch, the header can read as a shape refused for a moment: the last good one
      // stands in until the preset changes, as presetHeader does; live check 2026-11-30 00:33, "no-header")
      let header = null;
      try { header = currentPresetHeader(); } catch (_) { header = null; }
      if (header) lastPresetHeader = {setlist: header.setlist, preset: header.preset, name: header.name || ''};
      else header = lastPresetHeader;
      if (!header) return {state: 'unknown', reason: 'no-header'};
      const here = header.setlist + ':' + header.preset;
      for (const [key, entry] of presetUses) {
        if (key !== here && !Array.isArray(entry.slots)) return {state: 'unknown', reason: 'unread-preset', preset: presetLabel(entry, header.setlist)};
      }
      const raw = readCurrentPreset(true, true);
      if (!raw?.tree) return {state: 'unknown', reason: String(raw?.reason || 'unreadable')};
      let favorites = 0;
      try { favorites = favoritesOnSlots([slot]).length; } catch (_) { favorites = 0; }
      return {state: 'known', presets: presetsUsing([slot], true, header), favorites,
              beside: slotRefsBeside(raw.tree, irParameters, slot, place ? place.dsp : null, place ? place.block : null)};
    },
    modelSlot: () => hasActiveModel() ? getValue(activeModel) + 1 : null,
    // The loaded preset as the editor holds it ({global, dsp0, dsp1, snapshot0..7, controller, …}), or
    // {reason}. Read-only, try-locks only (Level presets compares snapshots with it).
    // (readCurrentPreset's raw read wraps the tree as {tree}: unwrapped here, as documented above. tone_view's
    // boundModel reads [`dsp${n}`][block]['@model'] from it, so the wrapped object made every library Use/Put
    // on the Floor fail with "Could not read the model of the selected block".)
    presetTree: () => { const read = readCurrentPreset(true, true); return read && read.tree ? read.tree : read; },
    // Right after an edit the header can read as a shape unpackPresetHeader refuses for a moment (Floor,
    // November 16: a save after Level's Apply found no header for 2 s): the last good one stands in until
    // the preset changes (a load clears it).
    presetHeader: () => {
      const header = currentPresetHeader();
      if (header) lastPresetHeader = {setlist: header.setlist, preset: header.preset, name: header.name || ''};
      return lastPresetHeader ? {...lastPresetHeader} : null;
    },
    // Focus Mode's preset list: the names in HX Edit's own Presets list (the setlist its sidebar shows), top to
    // bottom, or a word for why not. Read-only. The rows are read as the IR list's rows are, so the list must be
    // of the IR list's own class (the same vtable); anything else is left alone.
    presetNames() {
      if (libraryRoot.isNull() || irController.isNull()) return 'no-library';
      const list = findWidget(libraryRoot, 0x706c7374, 1), known = irList();   // plst
      if (list.isNull() || known.isNull()) return 'no-list';
      if (!list.readPointer().equals(known.readPointer())) return 'another-list-class';
      const count = discoveryCount(list);
      if (count < 1 || count > 128) return 'rows-' + count;
      const names = [];
      for (let index = 0; index < count; index++) {
        const row = getIrRow(list, index);
        if (row.isNull()) return 'no-row-' + index;
        try { names.push(row.readUtf8String()); } catch (_) { names.push(row.readCString(64)); }
      }
      return names;
    },
    favoriteSlot: name => favoriteSlots.has(name) ? favoriteSlots.get(name) : null,   // the slot a NAM favorite plays
    favoriteRevision: () => favoriteRevision,
    rememberFavoriteSlot(name, slot) {   // a favorite just saved from the Save As Favorite dialog
      if (typeof name === 'string' && name && Number.isInteger(slot) && slot >= 1 && slot <= 128) rememberFavorite(name, slot);
    },
    flushFavoriteNotes,
    favoriteObjects: () => { try { return (favoritesList() || []).map(favorite => favorite.object); } catch (_) { return []; } },
    nativeModel: () => hasActiveModel() ? activeModel : NULL,
    playPreview(transfer) {
      const name = this.previewName(transfer);
      if (!name || !hasActiveModel()) return false;
      audition = { slider: activeModel, slot: transfer.slot, name };
      rebuildModelMenu(activeModel);
      return setModelSlot(transfer.slot);
    },
    stopPreview() {
      if (!audition) return;
      audition = null;
      if (hasActiveModel()) rebuildModelMenu(activeModel);
    },
    abandonPreview() { audition = null; }, // bookkeeping only; retain device samples and settings
    freeSlots(excluded) {
      const list = irList();
      const free = [];
      if (list.isNull()) return free;
      for (let slot = 1; slot <= (profile.lastPermanentSlot || AUDITION_SLOT); slot++) {
        if (slot === excluded) continue;
        const row = getIrRow(list, slot - 1);
        if (!row.isNull() && !row.add(0x10c).readU32()) free.push(slot);
      }
      return free;
    },
    importPreview(source, slot, audition = false) {
      if (profile.strictPreview && ((audition && slot !== AUDITION_SLOT) ||
          (!audition && slot === AUDITION_SLOT))) {
        throw new Error('User IR 128 is reserved for previews. Install captures in slots 1–127.');
      }
      const list = irList();
      if (list.isNull()) throw new Error('Connect your Helix to audition a tone.');
      if (!namImportController.isNull()) throw new Error('Wait for the current NAM import to finish.');
      const transfer = { controller: irController, slot, source };
      if (!this.previewSlotEmpty(transfer)) throw new Error(`User IR ${slot} is no longer free.`);
      transfer.file = requestImport({ type: 'stageTone', file: source, audition }).file;
      toneImport = transfer;
      selectStockRow(list, slot - 1);
      namImportController = irController;
      importIr(irController);
      return transfer;
    },
    previewName(transfer) {
      if (!transfer.controller.equals(irController) || !transfer.name) return '';
      const list = irList();
      if (list.isNull()) return '';
      const row = getIrRow(list, transfer.slot - 1);
      if (row.isNull() || !row.add(0x10c).readU32()) return '';
      const name = row.readUtf8String();
      return irNameMatches(name, transfer.name) ? name : '';
    },
    importEvidence(transfer) {
      // What previewName compared, for the trace when HX Edit's import is not confirmed in time.
      const list = irList();
      const row = list.isNull() ? null : getIrRow(list, transfer.slot - 1);
      return {expected: transfer.name || null, sameController: transfer.controller.equals(irController),
              filled: !!(row && !row.isNull() && row.add(0x10c).readU32()),
              row: row && !row.isNull() ? row.readUtf8String() : null};
    },
    registerProfile(transfer) {
      const name = this.previewName(transfer);
      if (!name) return false;
      profiles[transfer.slot] = name;
      slotsChanged([transfer.slot]);
      slotLedger?.imported(transfer.slot);
      renderProfiles();
      if (hasActiveModel()) rebuildModelMenu(activeModel);
      return true;
    },
    setSlot: slot => setModelSlot(slot),
    setModelLockQuery(query) { modelLockQuery = query && typeof query.state === 'function' && typeof query.toggle === 'function' ? query : null; },
    applyModelLock: force => applyModelLock(force),
    selectProfile(transfer) {
      return !!this.previewName(transfer) && setModelSlot(transfer.slot);
    },
    canClearPreview(transfer) {
      return this.previewUse(transfer) === 'unused';
    },
    previewUse(transfer) {
      // Whether the current preset references this session's preview slot: 'unused' (safe to
      // clear), 'used', or 'unknown' when the slot is not ours by name or the preset cannot be
      // read right now (busy, changing). The same check as the Floor slots' Clear (presetSlotsForClear).
      if (!transfer || !Number.isInteger(transfer.slot) || !this.previewName(transfer)) return 'unknown';
      return presetSlotUse(transfer.slot);
    },
    // Whether the loaded preset uses this IR slot, by the Clear's check: 'used' | 'unused' | 'unknown'.
    slotUse: slot => Number.isInteger(slot) && slot >= 1 && slot <= AUDITION_SLOT ? presetSlotUse(slot) : 'unknown',
    releaseLeftoverPreview(name) {
      // A preview left in User IR 128 by a session that ended without cleanup, known only by
      // its slot name. Cleared once the current preset no longer references the slot.
      // 'gone': 128 no longer holds it; 'used' / 'unknown': not yet; 'cleared': clear submitted.
      if (typeof name !== 'string' || !name || this.slotName(AUDITION_SLOT) !== name) return 'gone';
      const use = presetSlotUse(AUDITION_SLOT);

      if (use !== 'unused') return use;
      return this.clearSlot(AUDITION_SLOT) ? 'cleared' : 'unknown';
    },
    clearPreview(transfer) {
      return this.canClearPreview(transfer) && this.clearSlot(transfer.slot);
    },
    slotName(slot) {
      const list = irList();
      const row = list.isNull() || !slot ? NULL : getIrRow(list, slot - 1);
      return row.isNull() || !row.add(0x10c).readU32() ? '' : row.readUtf8String();
    },
    slotEmpty(slot) {
      return this.previewSlotEmpty({ controller: irController, slot });
    },
    auditionSlot() {
      if (profile.strictPreview) return this.slotEmpty(AUDITION_SLOT) ? AUDITION_SLOT : 0;
      // 128 when free (imports leave it), else the highest free slot; 0 when every slot is taken
      for (let slot = AUDITION_SLOT; slot >= 1; slot--) if (this.slotEmpty(slot)) return slot;
      return 0;
    },
    usedSlots() {
      const list = irList();
      const used = [];
      if (list.isNull()) return used;
      for (let slot = 1; slot <= AUDITION_SLOT; slot++) {
        const row = getIrRow(list, slot - 1);
        if (!row.isNull() && row.add(0x10c).readU32()) used.push([slot, row.readUtf8String(), presetsUsing([slot], false)]);
      }
      return used;
    },
    clearSlot(slot) {
      // Our own audition (after Undo restored the block), or a slot the user chose to replace with one.
      const librarian = irController.isNull() ? NULL : irController.add(0x270).readPointer();
      if (librarian.isNull()) return false;
      // Same single-slot array passed by the stock Clear confirmation handler.
      const index = Memory.alloc(4);
      index.writeU32(slot - 1);
      const slots = Memory.alloc(24);
      slots.writePointer(address(0x8bb0dc));
      slots.add(4).writeU32(1);
      slots.add(8).writePointer(index);
      slots.add(12).writeU32(1);
      slots.add(16).writeU32(0);
      slots.add(20).writeU32(1);
      trustedClear = true; // (no "used by the current preset" check: the user chose this slot)
      try {
        clearIrSlots(librarian, slots);
      } finally {
        trustedClear = false;
      }
      return true;
    },
    clearSlotsChecked(slots) {
      // The Workbench's Floor slots (Batch 3): Clear, as HX Edit's own Clear of its IR list does it (the librarian's
      // clear 0x3da2b0 through submitClear, which also tells the slot check and removes the favorites on those slots),
      // with the same protection as that Clear: never a slot the loaded preset uses, nor while that cannot be read.
      // The Workbench has asked the player first. {cleared: slots} or {refused: 'bad' | 'not-ready' | 'unknown' | 'used'}.
      if (!Array.isArray(slots) || !slots.length || slots.length > AUDITION_SLOT || new Set(slots).size !== slots.length ||
          !slots.every(slot => Number.isInteger(slot) && slot >= 1 && slot <= AUDITION_SLOT)) return {refused: 'bad'};
      const librarian = irController.isNull() ? NULL : irController.add(0x270).readPointer();
      if (librarian.isNull()) return {refused: 'not-ready'};
      // (live check 2026-11-24 10:43: the strict reader refuses whole preset shapes it does not know,
      // "unsupported-global-node", so nothing could be cleared. The lenient one reads the blocks' IR slots and
      // snapshot-controlled ones of any preset; with 128 too. The Workbench also checks the blocks it reads itself.)
      const preset = presetSlotsForClear();
      if (!(preset?.slots instanceof Set)) return {refused: 'unknown', reason: preset?.reason || ''};
      const used = slots.filter(slot => preset.slots.has(slot));
      if (used.length) return {refused: 'used', slots: used};
      const sorted = [...slots].sort((a, b) => a - b), index = Memory.alloc(4 * sorted.length);
      sorted.forEach((slot, i) => index.add(4 * i).writeU32(slot - 1));
      // (the same vector as clearSlot's, of these slots: {vt, grow, data, capacity, first, end})
      const vector = Memory.alloc(24);
      vector.writePointer(address(0x8bb0dc)); vector.add(4).writeU32(1); vector.add(8).writePointer(index);
      vector.add(12).writeU32(sorted.length); vector.add(16).writeU32(0); vector.add(20).writeU32(sorted.length);
      submitClear(librarian, vector, sorted);
      return {cleared: sorted};
    },
    previewSlotEmpty(transfer) {
      if (!transfer.controller.equals(irController)) return false;
      const list = irList();
      if (list.isNull()) return false;
      const row = getIrRow(list, transfer.slot - 1);
      return !row.isNull() && !row.add(0x10c).readU32();
    },
    trackImport(first, count, imported) {
      slotsChanged(Array.from({length: count}, (_, index) => first + index));
      for (let slot = first; slot < first + count; slot++) pending.delete(slot);
      for (const [slot, name] of Object.entries(imported)) pending.set(Number(slot), name);
    },
  };
}
