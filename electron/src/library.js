'use strict';

// The Workbench's files inside the app: the library's NAM captures and pictures, the preset JSON, and Helix HLX/HLS/HLB
// containers. Electron's dialogs pick the files and this process talks to the backend (workbench_demo.py --electron):
// the page never reads a file itself. Free of Electron imports so node --test can drive it with fakes.

const fsp = require('node:fs/promises');
const path = require('node:path');

const MAX_IMPORT_BYTES = 64 * 1024 * 1024;
const MAX_HELIX_BYTES = 16 * 1024 * 1024;
const MAX_NAM_FOLDER_FILES = 2000;
const PICTURE_SIZE = 256;          // a library picture is a PNG of at most this many pixels (workbench's own rule)

function notice(text) {
  return [{ type: 'notice', text }];
}

function messagesFrom(value) {
  return Array.isArray(value) ? value : notice('Réponse inattendue du serveur local du Workbench.');
}

function attachmentName(header) {
  const match = /filename="?([^";]+)"?/i.exec(header || '');
  return match ? match[1] : null;
}

/**
 * @param {{dialog: object, nativeImage: object, baseUrl: string, window?: object, fetchImpl?: Function}} options
 */
function createLibrary({ dialog, nativeImage, baseUrl, window = null, fetchImpl = (...args) => fetch(...args) }) {
  const url = route => new URL(route, baseUrl).href;

  const postJson = async (route, body) => {
    const response = await fetchImpl(url(route), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return messagesFrom(await response.json().catch(() => null));
  };

  const postBytes = async (route, data) => {
    const response = await fetchImpl(url(route), {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: data,
    });
    return messagesFrom(await response.json().catch(() => null));
  };

  const open = async options => {
    const picked = await dialog.showOpenDialog(window, options);
    return picked.canceled || !picked.filePaths.length ? null : picked.filePaths;
  };

  const save = async options => {
    const picked = await dialog.showSaveDialog(window, options);
    return picked.canceled || !picked.filePath ? null : picked.filePath;
  };

  const collectNam = async (folder, found = [], limit = MAX_NAM_FOLDER_FILES) => {
    let entries;
    try {
      entries = await fsp.readdir(folder, { withFileTypes: true });
    } catch (error) {
      return found;
    }
    entries.sort((a, b) => a.name.localeCompare(b.name));
    for (const entry of entries) {
      if (found.length >= limit) break;
      const full = path.join(folder, entry.name);
      if (entry.isDirectory()) await collectNam(full, found, limit);
      else if (entry.isFile() && entry.name.toLowerCase().endsWith('.nam')) found.push(full);
    }
    return found;
  };

  const uploadNamFiles = async filePaths => {
    const messages = [];
    for (const file of filePaths) {
      const name = path.basename(file);
      try {
        const stat = await fsp.stat(file);
        if (!stat.isFile() || stat.size === 0) {
          messages.push(...notice(`${name} : fichier vide ou illisible.`));
          continue;
        }
        if (stat.size > MAX_IMPORT_BYTES) {
          messages.push(...notice(`${name} : fichier trop volumineux pour être importé.`));
          continue;
        }
        messages.push(...await postBytes(`/api/library/import?name=${encodeURIComponent(name)}`, await fsp.readFile(file)));
      } catch (error) {
        messages.push(...notice(`${name} : ${error.message}`));
      }
    }
    return messages;
  };

  const importNam = async () => {
    const files = await open({
      title: 'Import NAM captures',
      properties: ['openFile', 'multiSelections'],
      filters: [{ name: 'NAM captures', extensions: ['nam'] }],
    });
    return files ? uploadNamFiles(files) : [];
  };

  const importNamFolder = async () => {
    const folders = await open({
      title: 'Import every .nam file in this folder and its subfolders',
      properties: ['openDirectory'],
    });
    if (!folders) return [];
    const files = await collectNam(folders[0]);
    if (!files.length) return notice('Ce dossier ne contient aucun fichier .nam.');
    return uploadNamFiles(files);
  };

  const importPicture = async id => {
    const files = await open({
      title: 'Choose a picture',
      properties: ['openFile'],
      filters: [{ name: 'Pictures', extensions: ['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp'] }],
    });
    if (!files) return [];
    const image = nativeImage.createFromPath(files[0]);
    if (image.isEmpty()) return notice('Cette image n’a pas pu être lue.');
    const { width, height } = image.getSize();
    const scale = Math.min(1, PICTURE_SIZE / Math.max(width, height));
    const small = scale < 1
      ? image.resize({
        width: Math.max(1, Math.round(width * scale)),
        height: Math.max(1, Math.round(height * scale)),
        quality: 'best',
      })
      : image;
    return postJson('/api/library/picture', { id, data: small.toPNG().toString('base64') });
  };

  const exportCapture = async id => {
    if (!/^[0-9a-f]{64}$/.test(String(id || ''))) return notice('Cette capture ne peut pas être exportée.');
    const response = await fetchImpl(url(`/api/library/${id}.nam`));
    if (!response.ok) return notice('Export de la capture impossible.');
    const data = Buffer.from(await response.arrayBuffer());
    const target = await save({
      title: 'Export the capture',
      defaultPath: attachmentName(response.headers && response.headers.get('content-disposition')) || 'hx-demo-capture.nam',
      filters: [{ name: 'NAM capture', extensions: ['nam'] }],
    });
    if (!target) return [];
    await fsp.writeFile(target, data);
    return notice('Capture exportée.');
  };

  const openNative = async () => {
    const files = await open({
      title: 'Open a Helix file',
      properties: ['openFile'],
      filters: [{ name: 'Helix preset, setlist or bundle', extensions: ['hlx', 'hls', 'hlb'] }],
    });
    if (!files) return [];
    const data = await fsp.readFile(files[0]);
    if (!data.length || data.length > MAX_HELIX_BYTES) return notice('Conteneur Helix invalide ou trop volumineux.');
    return postBytes(`/api/native/import?name=${encodeURIComponent(path.basename(files[0]))}`, data);
  };

  const importJson = async () => {
    const files = await open({
      title: 'Import a preset JSON',
      properties: ['openFile'],
      filters: [{ name: 'HX Edit Unbound preset JSON', extensions: ['json'] }],
    });
    if (!files) return [];
    let document;
    try {
      document = JSON.parse(await fsp.readFile(files[0], 'utf8'));
    } catch (error) {
      return notice('Import refusé : le fichier JSON est invalide.');
    }
    const messages = await postJson('/api/preset', document);
    if (messages.some(message => message && message.type === 'notice')) return messages;
    return [...messages, ...notice('Preset JSON chargé en mémoire dans la démo.')];
  };

  const exportPreset = async () => {
    const response = await fetchImpl(url('/api/preset.json'));
    if (!response.ok) return notice('Export du preset impossible.');
    const data = Buffer.from(await response.arrayBuffer());
    const target = await save({
      title: 'Export the preset as JSON',
      defaultPath: attachmentName(response.headers && response.headers.get('content-disposition')) || 'hx-edit-unbound-demo.json',
      filters: [{ name: 'HX Edit Unbound preset JSON', extensions: ['json'] }],
    });
    if (!target) return [];
    await fsp.writeFile(target, data);
    return notice('Preset JSON exporté; aucune donnée n’est envoyée au Floor.');
  };

  const exportHls = async () => {
    const response = await fetchImpl(url('/api/native/export.hls'));
    if (!response.ok) return messagesFrom(await response.json().catch(() => null));
    const data = Buffer.from(await response.arrayBuffer());
    const target = await save({
      title: 'Export HX Unbound HLS',
      defaultPath: attachmentName(response.headers && response.headers.get('content-disposition')) || 'hx-edit-unbound-demo.hls',
      filters: [{ name: 'Helix setlist or bundle', extensions: ['hls', 'hlb'] }],
    });
    if (!target) return [];
    await fsp.writeFile(target, data);
    return notice('Fichier Helix exporté.');
  };

  /** The library's and the page's own "choose" requests: the app's dialogs, never the page's. */
  const choose = async choice => {
    if (!choice || typeof choice !== 'object') return notice('Choix de fichier invalide.');
    switch (choice.kind) {
      case 'nam': return importNam();
      case 'namFolder': return importNamFolder();
      case 'picture': return importPicture(choice.id);
      case 'export': return exportCapture(choice.id);
      default: return notice('Choix de fichier indisponible dans cette vue.');
    }
  };

  return {
    choose, collectNam, exportCapture, exportHls, exportPreset, importJson, importNam, importNamFolder, importPicture,
    openNative, uploadNamFiles,
  };
}

module.exports = { MAX_HELIX_BYTES, MAX_IMPORT_BYTES, MAX_NAM_FOLDER_FILES, PICTURE_SIZE, attachmentName, createLibrary, messagesFrom, notice };
