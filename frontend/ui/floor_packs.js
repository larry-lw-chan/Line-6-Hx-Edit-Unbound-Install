// Floor look's Art packs: one component for every Floor look (the Workbench's, so Workbench, Classic+ and Rig on stage;
// Focus Mode's Change look; the classic Floor look page). Two parts, both drawn from one state (floor_send.packs_state):
//   ArtPacks(send, options)  the Art packs tab: one sentence on what HX Edit and the Floor show with the one button that
//                            fixes a difference, Show gear as, and every pack on this PC and on the Floor
//   FloorChip(send, options) one line at the right of the other tabs' row: up to date, look changed (Apply now), behind
// send(do, more) asks the page's host: "refresh", "send" and "apply" (each asked on the page first: HX Edit closes), "check",
// "use" {choice}, "artGet" {variant}, "artStop", "restarted" (the player turned the Floor off and on after a send). Every word is here (packsView); the host sends only facts.
(function () {
  const doc = typeof document !== 'undefined' ? document : window.document;
  const STYLE = `
  .apk { --ap-bg: var(--panel, #14161b); --ap-line: var(--line, #2a2e38); --ap-raise: var(--raise, #1c1f26); --ap-ink: var(--ink, #eceef2);
         --ap-dim: var(--dim, #8d93a0); --ap-faint: #5a606c; --ap-u: 176 112 224; --ap-ok: #57c98a; --ap-wait: #f0c94a;
         display: grid; gap: 14px; align-content: start; min-width: 0; color: var(--ap-ink); line-height: 1.45; container-type: inline-size; }
  .apk button { font: inherit; color: inherit; cursor: pointer; }
  .apk .ap-card { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 18px; align-items: center; padding: 14px 16px; border-radius: 12px;
                  background: linear-gradient(90deg, rgb(var(--ap-u) / .12), rgb(var(--ap-u) / .03)); border: 1px solid rgb(var(--ap-u) / .38); }
  .apk .ap-card.calm { background: var(--ap-bg); border-color: var(--ap-line); }
  .apk .ap-card h3 { margin: 0; font-size: 15.5px; font-weight: 600; line-height: 1.3; }
  .apk .ap-card p { margin: 0; color: var(--ap-dim); grid-column: 1; }
  .apk .ap-card p b { color: var(--ap-ink); font-weight: 600; }
  .apk .ap-act { grid-row: 1 / span 3; grid-column: 2; display: grid; gap: 5px; justify-items: end; }
  .apk .ap-pair { display: flex; gap: 8px; flex-wrap: wrap; }
  .apk .ap-act small { color: var(--ap-dim); font-size: 11.5px; white-space: nowrap; }
  .apk .ap-note { color: var(--ap-dim); font-size: 12px; grid-column: 1; }
  .apk .ap-note.ap-restart { color: var(--ap-ink); } .apk .ap-restart .ap-link { font-size: 12px; margin-left: 8px; }
  .apk .ap-btn { height: 30px; padding: 0 13px; border-radius: 8px; background: var(--ap-raise); border: 1px solid var(--ap-line); white-space: nowrap; }
  .apk .ap-btn.sm { height: 26px; padding: 0 10px; font-size: 12px; }
  .apk .ap-btn.ap-pri { background: rgb(var(--ap-u) / .22); border-color: rgb(var(--ap-u) / .6); }
  .apk .ap-btn.ap-ghost { background: none; color: var(--ap-dim); }
  .apk .ap-btn:disabled, .apk .btn:disabled { opacity: .45; cursor: default; }
  .apk .ap-choice { display: flex; align-items: center; gap: 8px 12px; flex-wrap: wrap; }
  .apk .ap-choice > span { color: var(--ap-dim); }
  .apk .ap-seg { display: flex; flex-wrap: wrap; background: #0e1014; border: 1px solid var(--ap-line); padding: 3px; border-radius: 9px; }
  .apk .ap-seg button { height: 26px; padding: 0 11px; border-radius: 6px; color: var(--ap-dim); background: none; border: 0; white-space: nowrap; }
  .apk .ap-seg button:hover { color: var(--ap-ink); }
  .apk .ap-seg button.on { background: var(--raise2, #252933); color: var(--ap-ink); }
  .apk .ap-choice .ap-hint { color: var(--ap-dim); font-size: 12px; flex-basis: 100%; }
  .apk .ap-table { border: 1px solid var(--ap-line); border-radius: 12px; overflow: hidden; background: var(--ap-bg); }
  .apk .ap-row { display: grid; grid-template-columns: minmax(230px, 1.25fr) minmax(0, .9fr) minmax(0, 1.25fr); align-items: stretch; border-top: 1px solid var(--ap-line); min-height: 58px; }
  .apk .ap-row.head { min-height: 32px; border-top: 0; background: #101216; color: var(--ap-dim); font-size: 11px; letter-spacing: .06em; text-transform: uppercase; }
  .apk .ap-row.head small { text-transform: none; letter-spacing: 0; color: var(--ap-faint); margin-left: 6px; font-size: 11.5px; }
  .apk .ap-row > div { padding: 8px 14px; min-width: 0; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .apk .ap-row > div + div { border-left: 1px solid var(--ap-line); }
  .apk .ap-pack { display: grid !important; grid-template-columns: 64px minmax(0, 1fr); gap: 0 12px; }
  .apk .ap-pack b { font-weight: 600; } .apk .ap-pack small { display: block; color: var(--ap-dim); font-size: 12px; line-height: 1.35; }
  .apk .ap-th { width: 64px; height: 40px; border-radius: 7px; border: 1px solid var(--ap-line); display: flex; align-items: end; justify-content: center; gap: 3px; padding: 5px; overflow: hidden; }
  .apk .ap-th i { display: block; width: 13px; border-radius: 2px 2px 1px 1px; }
  .apk .ap-th.ap-r3d { background: linear-gradient(#20242c, #0e1014); } .apk .ap-th.ap-r3d i { background: #d9b23c; height: 17px; } .apk .ap-th.ap-r3d i + i { background: #4a8f5d; height: 21px; } .apk .ap-th.ap-r3d i + i + i { background: #555b68; height: 14px; }
  .apk .ap-th.ap-real { background: linear-gradient(#2a2420, #100e0c); } .apk .ap-th.ap-real i { background: #c9a227; height: 17px; box-shadow: inset 0 -5px #0008; } .apk .ap-th.ap-real i + i { background: #2f7a4a; height: 21px; } .apk .ap-th.ap-real i + i + i { background: #1b1b1d; height: 14px; border: 1px solid #666; }
  .apk .ap-th.ap-cap { background: linear-gradient(#1d2230, #0e1014); } .apk .ap-th.ap-cap i { background: #7b8496; height: 19px; width: 19px; } .apk .ap-th.ap-cap i + i { background: #a98b5a; }
  .apk .ap-th.ap-scn { background: linear-gradient(#f0603a 0%, #7d2a55 55%, #140a18 100%); }
  .apk .ap-tag { font-size: 10px; letter-spacing: .05em; text-transform: uppercase; padding: 0 6px; border-radius: 4px; border: 1px solid rgb(var(--ap-u) / .6); color: #d7b6f2; margin-left: 8px; vertical-align: 1px; white-space: nowrap; }
  .apk .ap-st { display: inline-block; min-width: 0; line-height: 1.45; padding-left: 14px; text-indent: -14px; }
  .apk .ap-st::before { content: ''; display: inline-block; width: 7px; height: 7px; margin-right: 7px; vertical-align: 1px; box-sizing: border-box; border-radius: 50%; background: var(--ap-faint); }
  .apk .ap-st.ok::before { background: var(--ap-ok); } .apk .ap-st.wait::before { background: var(--ap-wait); }
  .apk .ap-st.none::before { background: none; border: 1px solid var(--ap-faint); } .apk .ap-st.none, .apk .ap-st.off { color: var(--ap-dim); }
  .apk .ap-st > span { white-space: nowrap; margin-right: 7px; } .apk .ap-st small { color: var(--ap-dim); font-size: 12px; }
  .apk .ap-st .ap-warn { color: var(--ap-wait); display: block; text-indent: 0; }
  .apk .ap-st .ap-quiet { color: var(--ap-dim); display: block; text-indent: 0; font-size: 12px; }
  .apk .ap-st .ap-quiet .ap-link { font-size: 12px; margin-left: 6px; }
  .apk .ap-grp { border-top: 1px solid var(--ap-line); padding: 9px 14px 3px; color: var(--ap-faint); font-size: 11px; letter-spacing: .06em; text-transform: uppercase; }
  .apk .ap-grp + .ap-row { border-top: 0; }
  .apk .ap-sp { flex: 1; }
  .apk .ap-bar { flex: 1 1 80px; height: 5px; border-radius: 3px; background: rgb(0 0 0 / .5); overflow: hidden; }
  .apk .ap-bar i { display: block; height: 100%; background: rgb(var(--ap-u)); }
  .apk .ap-cell-head { display: none; color: var(--ap-faint); font-size: 11px; letter-spacing: .05em; text-transform: uppercase; width: 100%; }
  .apk .ap-foot { color: var(--ap-faint); font-size: 12px; display: flex; gap: 6px 14px; flex-wrap: wrap; align-items: center; }
  .apk .ap-link { background: none; border: 0; padding: 0; color: var(--ap-dim); text-decoration: underline; text-underline-offset: 3px; }
  .apk .ap-link:hover { color: var(--ap-ink); }
  .apk .ap-sheet { border: 1px solid var(--ap-line); border-radius: 12px; background: var(--ap-bg); padding: 12px 16px; display: grid; gap: 8px; }
  .apk .ap-sheet h4 { margin: 0; font-size: 14px; font-weight: 600; display: flex; align-items: center; }
  .apk .ap-sheet dl { margin: 0; display: grid; grid-template-columns: minmax(150px, auto) minmax(0, 1fr); gap: 6px 14px; }
  .apk .ap-sheet dt { color: var(--ap-dim); } .apk .ap-sheet dd { margin: 0; }
  @container (max-width: 620px) {
    .apk .ap-card { grid-template-columns: minmax(0, 1fr); } .apk .ap-act { grid-row: auto; grid-column: 1; justify-items: start; }
    .apk .ap-row { grid-template-columns: minmax(0, 1fr); } .apk .ap-row.head { display: none; }
    .apk .ap-row > div + div { border-left: 0; padding-top: 0; } .apk .ap-row > div:first-child { padding-bottom: 6px; }
    .apk .ap-cell-head { display: block; }
    .apk .ap-sheet dl { grid-template-columns: minmax(0, 1fr); gap: 2px 0; } .apk .ap-sheet dd { margin-bottom: 6px; }
  }
  .fchip { display: inline-flex; align-items: center; gap: 8px; height: 28px; padding: 0 5px 0 11px; border-radius: 14px; border: 1px solid var(--line, #2a2e38);
           background: var(--panel, #14161b); color: var(--dim, #8d93a0); font-size: 12px; white-space: nowrap; min-width: 0; overflow: hidden; flex: 0 1 auto; }
  .fchip.plain { padding-right: 11px; }
  .fchip > i { width: 7px; height: 7px; border-radius: 50%; background: #57c98a; flex: none; }
  .fchip.wait > i { background: #f0c94a; } .fchip.off > i { background: #5a606c; }
  .fchip b { font-weight: 400; color: var(--ink, #eceef2); }
  .fchip > span { overflow: hidden; text-overflow: ellipsis; min-width: 0; }
  .fchip button { height: 20px; padding: 0 9px; border-radius: 10px; background: rgb(176 112 224 / .2); border: 1px solid rgb(176 112 224 / .55);
                  color: var(--ink, #eceef2); font: inherit; font-size: 11.5px; cursor: pointer; flex: none; }
  .fchip button.ap-ghost { background: none; border-color: var(--line, #2a2e38); color: var(--dim, #8d93a0); }
  .fchip button.fchip-link { background: none; border: 0; padding: 0 6px 0 0; color: var(--dim, #8d93a0); text-decoration: underline; text-underline-offset: 3px; }
  .fchip[hidden] { display: none; }
  .ap-tabdot { display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: #f0c94a; margin-left: 7px; vertical-align: 2px; }`;

  function style() {
    if (!doc || (doc.getElementById && doc.getElementById('apk-style'))) return;
    const s = doc.createElement('style');
    s.id = 'apk-style';
    s.textContent = STYLE;
    doc.head.append(s);
  }

  // ---- the words ---------------------------------------------------------------------------------------------------
  const CHOICES = [['helix-3d', 'Helix names · 3D'], ['real-3d', 'Real names · 3D'], ['real-named', 'Real gear · with logos'], ['real-plain', 'Real gear · plain']];
  const GEAR = {named: 'Real gear · with logos', plain: 'Real gear · plain', '3d': '3D renders'};
  const PACKS = {
    'real-named': ['Real gear · with logos', '270 photos of the real amps and pedals, brand names on', 'ap-real'],
    'real-plain': ['Real gear · plain', 'The same photos without logos', 'ap-real'],
    '3d': ['3D renders', 'Every Helix model. Fills in where a pack has no photo', 'ap-r3d'],
    'capture-set': ['Gear art for captures', ' amps, cabs and pedals to give your NAM captures', 'ap-cap'],
    scenes: ['Scenes', 'The backgrounds behind the gear', 'ap-scn'],
  };
  // The table's sections (a row's "group"): what each pack's pictures are for. More capture packs later are rows of "captures".
  const GROUPS = {helix: 'For Helix models', captures: 'For your NAM captures', backgrounds: 'Backgrounds'};
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  // (a send's time, from what it writes: floor_send.send_minutes, rounded up to 5)
  const sendTime = min => (min ? 'About ' + min + ' min · ' : '') + 'HX Edit closes meanwhile';
  const mb = bytes => Math.round((bytes || 0) / 1e6);
  const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many || one + 's');
  const list = items => items.length < 2 ? items.join('') : items.slice(0, -1).join(', ') + ' and ' + items[items.length - 1];
  const slotWords = slots => (slots.length === 1 ? 'Slot ' : 'Slots ') + list(slots.length > 6 ? slots.slice(0, 6).concat([(slots.length - 6) + ' more']) : slots);
  function when(at) {
    // a reading's time (seconds) or a send's ("2026-12-02T20:15:00"): "today at 14:02" / "2 Dec at 14:02"
    const d = typeof at === 'number' ? new Date(at * 1000) : at ? new Date(String(at)) : null;
    if (!d || isNaN(d)) return '';
    const now = new Date(), hm = String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
    const today = d.toDateString() === now.toDateString();
    return (today ? 'today' : d.getDate() + ' ' + MONTHS[d.getMonth()]) + ' at ' + hm;
  }
  const day = at => { const w = when(at); return w.replace(/ at .*$/, ''); };

  // Where the Floor column's facts come from, in a few words (its head, and the end of the calm sentence)
  function provenance(f) {
    if (!f) return '';
    if (f.source === 'read' && f.read_at) return (f.fresh ? 'read from the Floor ' : 'last read from the Floor ') + when(f.read_at) + (f.fresh ? '' : ', before this start');
    if (f.source === 'record' && f.from_floor) return 'as last read from the Floor' + (f.sent_read_at ? ' ' + when(f.sent_read_at) : '');
    if (f.source === 'record') return 'as last sent from this PC' + (f.sent_at ? ' on ' + day(f.sent_at) : '');
    if (f.source === 'unknown') return 'pictures found, sender unknown';
    return '';
  }

  // The view of a state: every word, each button's ask. local: this page's own {confirm, sheet, changed, applyAsk}.
  function packsView(s, local) {
    s = s || {}; local = local || {};
    const rows = s.rows || [], f = s.floor || {}, h = s.headline || {key: 'reading'}, art = s.art || null;
    const choice = s.choice || 'helix-3d', want = choice === 'real-named' ? 'named' : choice === 'real-plain' ? 'plain' : null;
    const sends = s.sends || {}, row = id => rows.find(r => r.id === id) || {};
    const mineCount = (row('capture-set').mine || {}).count || 0;      // (this PC's NAM captures)
    const downloading = !!(art && art.running);
    const canSend = !!s.can_send;
    const canRead = !!(s.connection && s.connection.can_read);
    // (without the full-size capture pictures a send waits: it never sends the small icons instead)
    const capReady = s.captures_ready !== false;
    const send = {do: 'confirm', label: 'Update your Floor', sub: capReady ? sendTime(sends.minutes) : 'Download Gear art for captures first', disabled: !canSend || !capReady};
    const what = () => {
      const o = sends.overlay, parts = [o ? GEAR[o.variant] + (o.count ? ' (' + o.count + ' pictures)' : '') : '3D renders'];
      if (sends.captures) parts.push(plural(sends.captures, 'capture picture'));
      if (sends.scenes) parts.push(plural(sends.scenes, 'scene'));
      return list(parts);
    };
    const missing = () => {
      const bits = [];
      if (h.set) bits.push(h.set.older ? 'the new capture picture set' : 'the other ' + plural(h.set.of - h.set.floor, 'capture picture'));
      else if ((h.slots || []).length) bits.push(plural(h.slots.length, 'capture picture'));
      if (h.scenes) bits.push(plural(h.scenes, 'new scene'));
      return bits;
    };
    let card;
    switch (h.key) {
      case 'reading':
        card = {calm: true, title: 'Reading what is on your Floor…', line: ''}; break;
      case 'error':
        card = {calm: true, title: 'Art packs could not read the pictures on this PC.', line: h.message || ''}; break;
      case 'no-tools':
        card = {calm: true, title: 'HX Edit Unbound can’t reach your Floor from this PC.',
                line: 'The tools that talk to the Floor are missing here. Floor connection says what to do.',
                quiet: {do: 'sheet', label: 'Floor connection…'}}; break;
      case 'unsupported':
        card = {calm: true, title: 'Your Floor’s firmware doesn’t support Art packs.',
                line: 'HX Unbound found your Floor, but its firmware can’t say which pictures it has. Build a new HX Unbound firmware with the firmware builder and flash it as before; then HX Edit reads your Floor each time it starts.',
                quiet: {do: 'sheet', label: 'Floor connection…'}}; break;
      case 'not-connected':
        card = {calm: true, title: 'Your Floor wasn’t connected when HX Edit Unbound started.',
                line: 'It reads the Floor at every start, while HX Edit isn’t holding its USB link. Turn the Floor on and plug it in, then check again.' +
                      (h.record ? ' Below is what this PC last sent.' : ''),
                quiet: {do: 'check', label: 'Check the Floor now', disabled: !canRead}}; break;
      case 'never-read':
        card = {calm: true, title: 'HX Edit hasn’t read your Floor yet.',
                line: 'It reads the Floor at every start, while HX Edit isn’t holding its USB link.',
                quiet: s.connection && s.connection.can_read === false ? {do: 'sheet', label: 'Floor connection…'} : {do: 'check', label: 'Check the Floor now', disabled: !canRead}}; break;
      case 'partial':
        card = {title: 'A send to your Floor stopped part way.', line: 'It picks up where it left off. Until it finishes, your Floor shows no gear pictures.',
                primary: {do: 'confirm', label: 'Resume', sub: capReady ? 'HX Edit closes meanwhile' : 'Download Gear art for captures first', disabled: !canSend || !capReady}}; break;
      case 'need-download': {
        const p = row('real-' + h.variant).pc || {};
        card = {title: 'You chose ' + GEAR[h.variant] + ', but its pictures aren’t on this PC.',
                line: 'Until then HX Edit and your Floor show 3D renders under real names. Download the pack (' + mb(p.size || 246e6) + ' MB), then update your Floor.',
                primary: downloading ? {do: 'artStop', label: 'Stop download', sub: p.state === 'unpacking' ? 'Unpacking…' : 'Downloading ' + mb(p.done) + ' of ' + mb(p.total) + ' MB'}
                                     : {do: 'artGet', variant: h.variant, label: 'Download ' + GEAR[h.variant], sub: mb(p.size || 246e6) + ' MB from HX Unbound Art'}};
        break;
      }
      case 'need-captures': {
        const p = row('capture-set').pc || {};
        card = {title: 'Gear art for captures isn’t on this PC.',
                line: 'Your Floor shows each NAM capture with one of its full-size pictures. Without them HX Edit would send the small icons, blown up, so a send waits for them. Download it (' + mb(p.size || 36e6) + ' MB), then update your Floor.',
                primary: downloading ? {do: 'artStop', label: 'Stop download', sub: p.state === 'unpacking' ? 'Unpacking…' : 'Downloading ' + mb(p.done) + ' of ' + mb(p.total) + ' MB'}
                                     : {do: 'artGet', variant: 'captures', label: 'Download Gear art for captures', sub: mb(p.size || 36e6) + ' MB from HX Edit Unbound'}};
        break;
      }
      case 'unknown':
        card = f.store === null
          ? {title: 'HX Edit can’t tell what’s on your Floor.',
             line: 'Your Floor answered, but it keeps no record of its packs and its pictures couldn’t be read. One send puts this PC’s choice on it, and from then on HX Edit knows.',
             primary: Object.assign({}, send, {label: 'Send to your Floor'})}
          : {title: 'Your Floor has pictures HX Edit didn’t send.',
             line: 'They came from another PC or an older version, so HX Edit can’t tell which packs they are. One send puts this PC’s choice on it, and from then on HX Edit knows.',
             primary: Object.assign({}, send, {label: 'Send to your Floor'})}; break;
      case 'no-store':
        card = {title: 'Your Floor has no pictures yet.',
                line: 'One send puts every gear picture, capture picture and scene on it. After that, a background change takes seconds.',
                primary: Object.assign({}, send, {label: 'Send to your Floor'})}; break;
      case 'floor-ahead':
        card = {title: 'Your Floor shows real gear. HX Edit shows 3D renders.',
                line: 'Show gear as is ' + (CHOICES.find(c => c[0] === choice) || ['', ''])[1] + '. Switch HX Edit to ' + GEAR[h.floor] + ', or put 3D renders back on the Floor.',
                primary: {do: 'use', choice: 'real-' + h.floor, label: 'Use real gear in HX Edit'},
                quiet: {do: 'confirm', label: 'Put 3D renders on the Floor', disabled: !canSend}}; break;
      case 'gear-behind': {
        const more = missing();
        card = {title: h.floor === '3d' ? 'HX Edit shows real gear. Your Floor still shows 3D renders.' : 'HX Edit shows ' + GEAR[h.now] + '. Your Floor shows ' + GEAR[h.floor] + '.',
                line: 'Show gear as is ' + GEAR[h.now] + ', so both should show it. The pack is on this PC but not on the Floor yet.' + (more.length ? ' ' + list(more) + ' go with it.' : ''),
                primary: send};
        break;
      }
      case 'set-missing': {
        // (a Floor sent before the whole capture picture set: one send puts all of it there, then a capture needs only a look)
        const older = (h.slots || []).length;
        card = {title: h.older ? 'Your Floor has an older set of capture pictures.' : 'Your Floor has ' + h.floor + ' of the ' + h.of + ' capture pictures.',
                line: 'Update your Floor once to put all ' + h.of + ' there. After that, a new capture only ever needs Apply now, in seconds.' +
                      (older ? ' ' + (older === mineCount && older > 1 ? 'All ' + older + ' capture slots' : slotWords(h.slots)) +
                               ' get the new pictures with it.' : '') +
                      (h.scenes ? ' ' + plural(h.scenes, 'new scene') + ' go with it.' : ''),
                primary: Object.assign({}, send, {label: 'Update your Floor once'})};
        break;
      }
      case 'needs-send': {
        // (the Floor's own answer to a look: the picture isn't there. Said once, calmly: one send, never a warning)
        const slots = h.slots || [];
        card = {calm: true, title: (slots.length ? slotWords(slots) + (slots.length === 1 ? '’s picture isn’t' : '’ pictures aren’t') : 'A capture picture isn’t') + ' on your Floor.',
                line: 'Apply now can only link pictures your Floor holds. One Update your Floor puts ' + (slots.length === 1 ? 'it' : 'them') + ' there; until then the slot keeps its picture.',
                quiet: Object.assign({}, send)};
        break;
      }
      case 'pictures-behind': {
        // (a slot whose picture differs from this PC's: an older picture on the Floor, or a capture given a new one here)
        const slots = h.slots || [], all = mineCount;
        const older = slots.length ? 'older capture pictures' : '', scenes = h.scenes ? plural(h.scenes, 'new scene') : '';
        card = {title: older && scenes ? 'Your Floor has older capture pictures and is missing ' + scenes + '.'
                                       : older ? 'Your Floor has older capture pictures.' : 'Your Floor is missing ' + scenes + '.',
                line: (slots.length ? (slots.length === all && all > 1 ? 'All ' + all + ' capture slots show'
                                       : slots.length === 1 ? 'Slot ' + slots[0] + ' shows'
                                       : 'Slots ' + list(slots.length > 6 ? slots.slice(0, 6).concat([(slots.length - 6) + ' more']) : slots) + ' show') +
                                      ' a different picture than this PC’s.' : '') +
                      (h.scenes ? (slots.length ? ' ' : '') + 'New scenes came with this version of HX Edit Unbound.' : ''),
                primary: send};
        break;
      }
      case 'names':
        card = {calm: true, title: 'Your Floor was built with ' + (h.floor === 'real' ? 'real' : 'Helix') + ' names.',
                line: 'HX Edit shows ' + (h.floor === 'real' ? 'Helix' : 'real') + ' names. The Floor can’t switch its names yet: they come with the firmware build. The pictures are the same on both.'}; break;
      default: {
        // (a Floor with the whole capture picture set holds all of them; one from before the set, just this PC's captures')
        const set = row('capture-set').floor || {};
        const n = set.state === 'on' && set.count ? set.count : mineCount, sc = (row('scenes').pc || {}).count || 0, where = provenance(f);
        // (a capture whose picture the Floor holds goes there by itself at close: every picture is there, nothing to do)
        card = {calm: true, title: (h.links || []).length ? 'Your Floor has every picture HX Edit shows.' : 'HX Edit and your Floor show the same pictures.',
                line: (want ? GEAR[want] : '3D renders') + ', ' + plural(n, 'capture picture') + ' and ' + plural(sc, 'scene') + '.' + (where ? ' ' + where[0].toUpperCase() + where.slice(1) + '.' : ''),
                quiet: {do: 'confirm', label: 'Send everything again', disabled: !canSend}};
      }
    }
    // (a finished send the Floor shows only after a restart: said calmly until it restarts, or the player says they did)
    if (s.restart) card.restart = {text: 'Restart your Floor to see the new pictures: turn it off and on once.', link: {do: 'restarted', label: 'Done'}};
    if ((s.notes || []).includes('names')) card.note = 'Your Floor was built with ' + (f.names === 'real' ? 'real' : 'Helix') + ' names. It can’t switch them yet.';
    if (local.applyAsk) {
      card = {title: 'Apply now?', confirm: true,
              line: 'HX Edit closes for a few seconds while your Floor takes the look, then opens again by itself.',
              line2: 'Save your preset first.',
              primary: {do: 'apply', label: 'Close HX Edit and apply'}, quiet: {do: 'cancel', label: 'Not now'}};
    }
    if (local.confirm) {
      card = {title: 'Update your Floor?', confirm: true,
              line: what() + ' go to the Floor. It takes ' + (sends.minutes ? 'about ' + sends.minutes + ' minutes' : 'a while') + ', because the Floor’s USB link is slow. Until it finishes, the Floor shows no gear pictures. When it’s done, turn your Floor off and on to see them.',
              line2: 'HX Edit has to close while it runs, and opens again by itself. Save your preset first.',
              primary: {do: 'send', label: 'Close HX Edit and send'}, quiet: {do: 'cancel', label: 'Not now'}};
    }

    // Show gear as: four choices, one setting (the names and the pictures together)
    const picked = local.choice || choice;          // (a click shows at once; the launcher's state follows)
    const choiceView = {options: CHOICES.map(([id, label]) => ({id, label, on: id === picked})),
                        hint: local.changed ? 'HX Edit shows the new names and pictures the next time it starts.' : 'One choice for names and pictures, in HX Edit and on the Floor.'};

    // The table
    const floorHead = provenance(f);
    const tableRows = rows.map(r => {
      const [title, words, thumb] = PACKS[r.id] || [r.id, '', 'ap-r3d'];
      const blurb = r.id === 'capture-set' ? (r.count || 108) + words : words;
      const tag = r.kind === 'gear' && r.in_use ? (r.pc && r.pc.state === 'not-downloaded' ? 'In use · not downloaded' : 'In use') : '';
      return {id: r.id, group: GROUPS[r.group] || '', title, blurb, thumb, tag, pc: pcCell(r), floor: floorCell(r, f, {canSend, capReady})};
    });
    return {card, choice: choiceView, rows: tableRows, floorHead,
            foot: 'Real gear comes from HX Unbound Art, Gear art for captures from HX Edit Unbound. Nothing downloads until you ask.',
            check: {do: 'check', label: 'Check the Floor again', disabled: !canRead},
            sheet: local.sheet ? sheetView(s) : null, busy: downloading};
  }

  const variantOf = r => r.id === 'capture-set' ? 'captures' : r.id.slice(5);     // (artGet: "named", "plain" or "captures")
  function pcCell(r) {
    const p = r.pc || {};
    switch (p.state) {
      case 'built-in': return {tone: 'ok', text: r.id === 'scenes' ? p.count + ' built in' : 'Built in'};
      case 'count': return {tone: p.count ? 'ok' : 'none', text: plural(p.count || 0, 'picture')};
      case 'installed': return {tone: 'ok', text: 'Installed', small: (p.date ? ' · ' + day(p.date + 'T12:00:00') : '') + ' · ' + mb(p.size) + ' MB'};
      case 'downloading': return {tone: 'wait', text: 'Downloading', small: mb(p.done) + ' of ' + mb(p.total) + ' MB', bar: p.total ? p.done / p.total : 0,
                                  action: {do: 'artStop', label: 'Stop', ghost: true}};
      case 'unpacking': return {tone: 'wait', text: 'Unpacking…'};
      case 'failed': return {tone: 'wait', text: 'Download didn’t finish.', small: p.error ? ' ' + p.error : '', action: {do: 'artGet', variant: variantOf(r), label: 'Try again'}};
      case 'not-downloaded': return {tone: r.id === 'capture-set' && r.in_use ? 'wait' : 'none', text: 'Not downloaded',
                                     small: ' · ' + mb(p.size) + ' MB', action: {do: 'artGet', variant: variantOf(r), label: 'Download'}};
      default: return {tone: 'none', text: ''};
    }
  }

  // This PC's NAM captures, after a capture pack's own words in its Floor cell: how many are linked, and what is left
  // (amber, on a line of its own, with its button). A capture whose picture the Floor holds is not left: its link goes
  // with the look at close (or the next start), so it is a quiet line with "or now", never amber. {small, warn, note,
  // link, action} or null.
  const goesWords = sl => (sl.length === 1 ? 'slot ' + sl[0] + '’s picture goes' : plural(sl.length, 'capture') + '’ pictures go') + ' to the Floor when you close HX Edit';
  function mineWords(m, o) {
    const n = (m && m.count) || 0;
    if (!n || !m.state || m.state === 'partial') return null;
    if (m.state === 'unknown') return m.why === 'no-art' ? {small: ' · can’t compare your captures here'} : null;
    const which = sl => sl.length === 1 ? 'slot ' + sl[0] : plural(sl.length, 'capture');
    const pictures = sl => sl.length === 1 ? 'slot ' + sl[0] + '’s picture' : plural(sl.length, 'capture') + '’ pictures';
    const linked = k => k === n ? (n === 1 ? ' · your capture linked' : ' · all ' + n + ' of your captures linked')
                                : k > 0 ? ' · ' + k + ' of your ' + plural(n, 'capture') + ' linked' : '';
    const update = {do: 'confirm', label: 'Update your Floor', disabled: !o.canSend || !o.capReady};
    const needs = m.needs_send || [], slots = m.slots || [], links = m.links || [];
    if (needs.length) return {small: linked(n - needs.length), warn: pictures(needs) + ' not on the Floor yet', action: update};
    if (slots.length) return {small: linked(n - slots.length - links.length), warn: which(slots) + ' changed', action: update};
    if (links.length) return {small: ' · ' + plural(n, 'capture'), note: goesWords(links), link: {do: 'applyAsk', label: 'or now', disabled: !o.canSend}};
    return {small: linked(n)};
  }

  function floorCell(r, f, o) {
    let c = r.floor || {};
    const grey = c.stale ? 'off' : null;
    // (a picture of the set the Floor said it lacks: the set is not all there, whatever was read; how much is, not known.
    // floor_send.packs_state decides it: set_short)
    if (r.kind === 'set' && c.state === 'on' && (r.mine || {}).set_short) c = Object.assign({}, c, {state: 'not-on', have: null, of: r.count || c.count});
    o = o || {};
    switch (c.state) {
      case 'on':
        if (r.kind === 'set') {
          const m = mineWords(r.mine, o) || {};
          return {tone: grey || (m.warn ? 'wait' : 'ok'), text: (c.count || '') + ' on the Floor', small: m.small, warn: m.warn, note: m.note, link: m.link, action: m.action};
        }
        if (r.id === 'scenes') return {tone: grey || 'ok', text: (c.count || '') + ' on the Floor'};
        if (r.id === '3d') return {tone: grey || 'ok', text: 'On the Floor', small: c.showing ? ' · showing now' : ' · fills in the gaps'};
        return {tone: grey || 'ok', text: 'On the Floor', small: (c.count ? ' · ' + c.count + ' pictures' : '') + ' · showing now'};
      case 'not-on':
        if (r.kind === 'set' && c.of && c.have === null) {
          // (the Floor said a picture is not on it: it lacks part of the set, how much is not known here)
          const m = mineWords(r.mine, o) || {};
          return {tone: grey || 'wait', text: 'Not all ' + c.of + ' on the Floor', small: m.small, warn: m.warn,
                  action: m.action || {do: 'confirm', label: 'Update your Floor', disabled: !o.canSend || !o.capReady}};
        }
        if (r.kind === 'set' && c.of) return {tone: grey || 'wait', text: (c.have || 0) + ' of ' + c.of + ' on the Floor',
                                              small: c.older ? ' · an older set · Update your Floor once' : ' · Update your Floor once to add the rest',
                                              action: {do: 'confirm', label: 'Update your Floor', disabled: !o.canSend || !o.capReady}};
        if (r.id === 'scenes' && c.new) return {tone: grey || 'wait', text: plural(c.new, 'new scene'), small: ' · not on the Floor yet'};
        return r.in_use ? {tone: grey || 'wait', text: 'Not on the Floor'} : {tone: 'none', text: 'Not on the Floor'};
      case 'partial': return {tone: grey || 'wait', text: 'Part way', small: ' · the send stopped'};
      case 'unknown':
        return f.source === 'unknown' ? {tone: 'none', text: 'Can’t tell', small: ' · sent from another PC or an older version'}
                                      : {tone: 'none', text: 'Not read yet'};
      default: return {tone: 'none', text: ''};
    }
  }

  const VIA = {identify: ' its identify query', emmc: ' through its memory'};
  function firmwareWords(fw) {
    // what the last reading said of the firmware (artPacks null: the Floor tools here are too old to say)
    if (!fw) return 'Not read yet.';
    if (fw.artPacks === false) return 'Without Art packs. Build a new HX Unbound firmware with the firmware builder and flash it as before.';
    if (fw.artPacks !== true) return 'Can’t tell: the Floor tools here are older than Art packs. Run setup.ps1 again.';
    return 'HX Unbound' + (fw.version ? ' release ' + fw.version : '') + ', with Art packs' +
           (fw.names ? ' · built with ' + (fw.names === 'real' ? 'real' : 'Helix') + ' names' : '') + '.';
  }

  function sheetView(s) {
    const c = s.connection || {}, last = c.last;
    const why = {'not-connected': 'the Floor wasn’t connected', unsupported: 'its firmware doesn’t support Art packs',
                 busy: 'HX Edit had the link', error: 'the Floor didn’t answer'};
    return {title: 'Floor connection', items: [
      ['Floor tools', c.tools ? 'Found.' : 'Not found. Run setup.ps1 again: it puts hx-unbound-floor next to this editor.'],
      ['USB packages', c.usb ? 'Found.' : 'Missing. Run setup.ps1 again.'],
      ['Line 6 HX Edit 3.82', c.hx_edit ? 'Found.' : 'Not found. Install it from Line 6.'],
      ['Firmware’s .live.json', c.live ? 'Found.' : 'Not found. It’s the small “.live.json” file the firmware builder gave you with your firmware (its “Developer file (.live.json)”). Only sending needs it, not reading; Update your Floor asks for it.'],
      ['Floor firmware', firmwareWords(c.firmware)],
      ['Last reading', !last ? 'None yet.' : when(last.at)[0].toUpperCase() + when(last.at).slice(1) + (last.why ? ' · ' + (why[last.why] || 'it failed') + '.' : ' · the Floor answered' + (VIA[last.via] || '') + '.')],
    ]};
  }

  // Which chip line, from the same state
  function chipView(s, local) {
    const c = s && s.chip;
    if (!c) return null;
    local = local || {};
    if (local.applyAsk) return {tone: 'wait', lead: 'HX Edit closes for a few seconds', rest: '', actions: [{do: 'apply', label: 'Apply now'}, {do: 'cancel', label: 'Not now', ghost: true}]};
    const what = () => {
      const bits = [];
      if ((c.slots || []).length) bits.push(plural(c.slots.length, 'capture picture'));
      if (c.scenes) bits.push(plural(c.scenes, 'new scene'));
      if (c.why === 'set-missing' && c.set) return c.set.older ? 'an older capture picture set' : 'the other ' + plural(c.set.of - c.set.floor, 'capture picture');
      return {'need-download': 'pack not downloaded', 'need-captures': 'Gear art for captures not downloaded', unknown: 'can’t tell what’s on it', 'no-store': 'no pictures yet',
              'floor-ahead': 'it shows real gear', 'gear-behind': 'gear pictures'}[c.why] || list(bits) || 'pictures';
    };
    switch (c.key) {
      case 'look': return c.first
        // (a record rebuilt from the Floor's manifest: HX Edit does not know the Floor's look, so it goes only when asked)
        ? {tone: 'wait', lead: 'Floor’s look not known here', rest: ' · Apply now sends this one', actions: [{do: 'applyAsk', label: 'Apply now', disabled: !(s && s.can_send)}]}
        : {tone: 'wait', lead: 'Look changed', rest: ' · goes to the Floor when you close', actions: [{do: 'applyAsk', label: 'Apply now', disabled: !(s && s.can_send)}]};
      case 'linking': {
        const sl = c.links || [];
        return {tone: 'ok', lead: '', rest: goesWords(sl).replace(/^s/, 'S').replace(' when you close HX Edit', ' when you close'),
                actions: [{do: 'applyAsk', label: 'or now', link: true, disabled: !(s && s.can_send)}]};
      }
      case 'behind': return {tone: 'wait', lead: 'Floor is behind', rest: ' · ' + what(), actions: [{do: 'packs', label: 'Art packs'}]};
      case 'stopped': return {tone: 'wait', lead: 'Send stopped', rest: '', actions: [{do: 'packs', label: 'Resume'}]};
      case 'needs-send': return {tone: 'wait', lead: '', rest: ((c.slots || []).length ? (c.slots.length === 1 ? 'Slot ' + c.slots[0] + '’s picture' : plural(c.slots.length, 'capture') + '’ pictures') : 'A capture picture') + ' not on the Floor yet', actions: [{do: 'packs', label: 'Art packs', ghost: true}]};
      case 'not-connected': return {tone: 'off', lead: '', rest: 'Floor not connected'};
      case 'unsupported': return {tone: 'off', lead: '', rest: 'Floor firmware without Art packs'};
      case 'never-read': return {tone: 'off', lead: '', rest: 'Floor not read yet'};
      default: return s.restart ? {tone: 'ok', lead: 'Restart your Floor', rest: ' to see the new pictures'}
                                : {tone: 'ok', lead: 'Floor up to date', rest: c.source === 'record' ? (c.from_floor ? ' · as last read' : ' · as last sent') : ''};
    }
  }
  const tabDot = s => !!(s && s.chip && ['behind', 'stopped'].includes(s.chip.key));

  // ---- drawing -----------------------------------------------------------------------------------------------------
  function make(tag, cls, text) {
    const n = doc.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }
  function status(tone, text, small, warn) {
    const st = make('span', 'ap-st ' + (tone || 'none'));
    st.append(make('span', '', text));
    if (small || warn) {
      const words = make('small', '', small || '');
      if (warn) words.append(make('span', 'ap-warn', warn));
      st.append(words);
    }
    return st;
  }

  function ArtPacks(send, options) {
    options = options || {};
    style();
    const el = make('div', 'apk');
    const local = {confirm: false, applyAsk: false, sheet: false, changed: false, choice: null};
    const btn = (a, primary) => {
      const cls = options.button ? options.button + (primary ? ' pri' : '') : 'ap-btn' + (primary ? ' ap-pri' : '') + (a.ghost || primary === false ? ' ap-ghost' : '');
      const b = make('button', cls, a.label);
      if (options.button && primary) b.style.setProperty('--c', '176 112 224');
      b.disabled = !!a.disabled;
      b.onclick = () => act(a);
      return b;
    };
    function act(a) {
      if (a.do === 'confirm') { local.confirm = true; local.applyAsk = false; draw(); return; }
      if (a.do === 'applyAsk') { local.applyAsk = true; local.confirm = false; draw(); return; }
      if (a.do === 'cancel') { local.confirm = local.applyAsk = false; draw(); return; }
      if (a.do === 'apply') { local.applyAsk = false; draw(); send('apply'); return; }
      if (a.do === 'sheet') { local.sheet = !local.sheet; draw(); return; }
      if (a.do === 'send') { local.confirm = false; draw(); send('send'); return; }
      if (a.do === 'use') { local.changed = true; local.choice = a.choice; draw(); send('use', {choice: a.choice}); return; }
      if (a.do === 'artGet') { send('artGet', {variant: a.variant}); return; }
      send(a.do);
    }
    const api = {el, state: null};
    function draw() {
      const v = packsView(api.state || null, local), parts = [];
      // the one sentence and its one button
      const card = make('div', 'ap-card' + (v.card.calm ? ' calm' : ''));
      card.append(make('h3', '', v.card.title));
      if (v.card.line) card.append(make('p', '', v.card.line));
      if (v.card.line2) card.append(make('p', '', v.card.line2));
      if (v.card.restart) {
        const note = make('div', 'ap-note ap-restart', v.card.restart.text), done = make('button', 'ap-link', v.card.restart.link.label);
        done.onclick = () => act(v.card.restart.link);
        note.append(done);
        card.append(note);
      }
      if (v.card.note) card.append(make('div', 'ap-note', v.card.note));
      if (v.card.primary || v.card.quiet) {
        const box = make('div', 'ap-act');
        if (v.card.confirm) {
          const row = make('div', 'ap-pair');
          row.append(btn(v.card.quiet, false), btn(v.card.primary, true));
          box.append(row);
        } else {
          if (v.card.primary) box.append(btn(v.card.primary, true));
          if (v.card.primary && v.card.primary.sub) box.append(make('small', '', v.card.primary.sub));
          if (v.card.quiet) box.append(btn(Object.assign({ghost: true}, v.card.quiet), false));
        }
        card.append(box);
      }
      parts.push(card);
      // Show gear as
      const choice = make('div', 'ap-choice'), seg = make('div', 'ap-seg');
      seg.setAttribute('role', 'radiogroup');
      for (const o of v.choice.options) {
        const b = make('button', o.on ? 'on' : '', o.label);
        b.setAttribute('aria-checked', String(o.on)); b.setAttribute('role', 'radio');
        b.onclick = () => { if (!o.on) act({do: 'use', choice: o.id}); };
        seg.append(b);
      }
      choice.append(make('span', '', 'Show gear as'), seg, make('span', 'ap-hint', v.choice.hint));
      parts.push(choice);
      // every pack, on this PC and on the Floor
      if (v.rows.length) {
        const table = make('div', 'ap-table'), head = make('div', 'ap-row head');
        const fh = make('div', '', 'On your Floor');
        if (v.floorHead) fh.append(make('small', '', v.floorHead));
        head.append(make('div', '', 'Pack'), make('div', '', 'On this PC'), fh);
        table.append(head);
        let group = null;
        for (const r of v.rows) {
          if (r.group && r.group !== group) { group = r.group; table.append(make('div', 'ap-grp', group)); }
          const row = make('div', 'ap-row'), pack = make('div', 'ap-pack'), th = make('span', 'ap-th ' + r.thumb), words = make('span');
          if (r.thumb !== 'ap-scn') th.append(make('i'), make('i'), make('i'));
          const name = make('b', '', r.title);
          words.append(name);
          if (r.tag) words.append(make('span', 'ap-tag', r.tag));
          words.append(make('small', '', r.blurb));
          pack.append(th, words);
          const pc = make('div'), fl = make('div');
          pc.append(make('span', 'ap-cell-head', 'On this PC'), status(r.pc.tone, r.pc.text, r.pc.small));
          if (r.pc.bar !== undefined) { const bar = make('span', 'ap-bar'), fill = make('i'); fill.style.setProperty('width', Math.round(100 * r.pc.bar) + '%'); bar.append(fill); pc.append(bar); }
          if (r.pc.action) { pc.append(make('span', 'ap-sp')); pc.append(btn(Object.assign({}, r.pc.action), r.pc.action.ghost ? false : undefined)); }
          const st = status(r.floor.tone, r.floor.text, r.floor.small, r.floor.warn);
          if (r.floor.note) {                     // (a quiet line: what happens by itself, and "or now")
            const quiet = make('small', 'ap-quiet', r.floor.note);
            if (r.floor.link) { const link = make('button', 'ap-link', r.floor.link.label); link.disabled = !!r.floor.link.disabled; link.onclick = () => act(r.floor.link); quiet.append(link); }
            st.append(quiet);
          }
          fl.append(make('span', 'ap-cell-head', 'On your Floor'), st);
          if (r.floor.action) { fl.append(make('span', 'ap-sp')); fl.append(btn(Object.assign({}, r.floor.action), r.floor.action.ghost ? false : undefined)); }
          row.append(pack, pc, fl);
          table.append(row);
        }
        parts.push(table);
      }
      // the foot: where packs come from; reading the Floor again; what the connection needs
      const foot = make('div', 'ap-foot'), check = make('button', 'ap-link', v.check.label), conn = make('button', 'ap-link', 'Floor connection…');
      check.disabled = v.check.disabled; check.onclick = () => act(v.check);
      conn.onclick = () => act({do: 'sheet'});
      foot.append(make('span', '', v.foot), make('span', 'ap-sp'), check, conn);
      parts.push(foot);
      if (v.sheet) {
        const sheet = make('div', 'ap-sheet'), h = make('h4', '', v.sheet.title), dl = make('dl'), close = make('button', 'ap-link', 'Close');
        close.onclick = () => act({do: 'sheet'});
        h.append(make('span', 'ap-sp'), close);
        for (const [k, w] of v.sheet.items) dl.append(make('dt', '', k), make('dd', '', w));
        sheet.append(h, dl);
        parts.push(sheet);
      }
      el.replaceChildren(...parts);
    }
    api.set = state => {
      if (state && api.state && state.choice !== api.state.choice) local.changed = true;
      if (state && state.choice === local.choice) local.choice = null;
      api.state = state || null; draw();
    };
    api.refresh = () => send('refresh');
    draw();
    send('refresh');
    return api;
  }

  function FloorChip(send, options) {
    options = options || {};
    style();
    const el = make('span', 'fchip');
    const local = {applyAsk: false};
    const api = {el, state: null};
    function draw() {
      const v = chipView(api.state, local);
      el.hidden = !v;
      if (!v) { el.replaceChildren(); el.className = 'fchip'; return; }
      el.className = 'fchip ' + v.tone + ((v.actions || []).length ? '' : ' plain');
      const words = make('span');
      if (v.lead) words.append(make('b', '', v.lead));
      if (v.rest) words.append(make('span', '', v.rest));
      const kids = [make('i'), words];
      for (const a of v.actions || []) {
        const b = make('button', a.link ? 'fchip-link' : a.ghost ? 'ap-ghost' : '', a.label);
        b.disabled = !!a.disabled;
        b.onclick = () => {
          if (a.do === 'applyAsk') { local.applyAsk = true; draw(); return; }
          if (a.do === 'cancel') { local.applyAsk = false; draw(); return; }
          if (a.do === 'packs') { if (options.openPacks) options.openPacks(); return; }
          if (a.do === 'apply') { local.applyAsk = false; draw(); }
          send(a.do);
        };
        kids.push(b);
      }
      el.replaceChildren(...kids);
    }
    api.set = state => { api.state = state || null; local.applyAsk = local.applyAsk && !!(state && state.chip && ['look', 'linking'].includes(state.chip.key)); draw(); };
    draw();
    return api;
  }

  const out = {packsView, chipView, tabDot, ArtPacks, FloorChip};
  if (typeof window !== 'undefined') window.FloorPacks = out;
  if (typeof module !== 'undefined' && module.exports) module.exports = out;
})();
