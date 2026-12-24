'use strict';

// The Workbench page's host inside the desktop app: the same window.chrome.webview the page gets from HX Edit's pane
// on Windows and from workbench_demo.py's own script in a browser (offline_page). Here it is wired to the local
// backend's HTTP API (workbench_demo.py --electron) and to the app's native dialogs (hx:choose -> frontend/src/main.js).

/**
 * @param {{baseUrl: string, invoke: (channel: string, payload: unknown) => Promise<unknown>, fetchImpl?: Function}} options
 */
function createBridge({ baseUrl, invoke, fetchImpl = (...args) => fetch(...args) }) {
  const listeners = new Set();
  let actionQueue = Promise.resolve();
  const url = route => new URL(route, baseUrl).href;

  const deliver = messages => {
    for (const data of Array.isArray(messages) ? messages : []) {
      // The demo's other page: the Focus view (/focus) from the Workbench's Editor | Focus switch, and back.
      if (data && data.type === 'demoNavigate' && typeof data.href === 'string' && typeof window !== 'undefined' && window.location) {
        window.location.assign(url(data.href));
        continue;
      }
      if (data && data.type === 'state' && typeof window !== 'undefined') window.__demoState = data.state;
      for (const callback of Array.from(listeners)) {
        try {
          callback({ data });
        } catch (error) {
          console.error(error);
        }
      }
    }
    return messages;
  };

  const notice = text => [{ type: 'notice', text }];

  const postJson = async (route, body) => {
    const response = await fetchImpl(url(route), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return deliver(await response.json());
  };

  // One request at a time, in order, as the browser demo's bridge did: a drag's begin/move/end must not overtake.
  const action = request => {
    actionQueue = actionQueue
      .catch(() => {})
      .then(() => postJson('/api/action', request))
      .catch(() => deliver(notice('The local Workbench server is not responding.')));
    return actionQueue;
  };

  const webview = {
    addEventListener(type, callback) {
      if (type === 'message' && typeof callback === 'function') listeners.add(callback);
    },
    removeEventListener(type, callback) {
      if (type === 'message') listeners.delete(callback);
    },
    postMessage(raw) {
      let request;
      try {
        request = typeof raw === 'string' ? JSON.parse(raw) : raw;
      } catch (error) {
        return;
      }
      if (!request || typeof request.name !== 'string') return;
      if (request.name === 'choose') {
        // The library's file and folder dialogs are the app's own (frontend/src/main.js).
        Promise.resolve()
          .then(() => invoke('hx:choose', request.value))
          .then(messages => { if (messages) deliver(messages); })
          .catch(error => deliver(notice(`Could not choose a file: ${error.message}`)));
        return;
      }
      action(request);
    },
  };

  // workbench.html asks for its boot state once it has loaded: the demo session's catalog, preset, library, look...
  const boot = () => fetchImpl(url('/api/boot'))
    .then(response => response.json())
    .then(deliver)
    .catch(() => deliver(notice('The local Workbench server is not responding.')));

  return { action, boot, deliver, webview };
}

module.exports = { createBridge };
