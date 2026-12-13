/**
 * WebGL context-loss breadcrumb for the desktop body (body/renderer_guard.py reads it).
 *
 * avatar.js reloads the page when the drawing context is lost (a full recovery: all state lives in Python). The reload
 * erases everything the page knew, so Python would never learn WHY the body blinked. This module leaves one line in
 * sessionStorage (it survives `location.reload()`) before that reload; the shell's liveness probe reads and clears it.
 * It decides nothing and changes no behaviour: a capture listener on `window` sees the canvas's `webglcontextlost`
 * (the event does not bubble, but it does pass the capture phase of its ancestors).
 */
const KEY = 'lucy.gl_lost';

window.addEventListener('webglcontextlost', () => {
  try {
    const prev = JSON.parse(sessionStorage.getItem(KEY) || '{}');
    sessionStorage.setItem(KEY, JSON.stringify({ t: Date.now(), n: (Number(prev.n) || 0) + 1 }));
  } catch (e) { /* storage unavailable: the reload still recovers her, Python just cannot name the cause */ }
}, true);
