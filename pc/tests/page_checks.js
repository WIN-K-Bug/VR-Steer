// Runs inside web/index.html. Finds inputs that could stay on by themselves.
(async () => {
  const el = k => document.querySelector(`[data-pedal=${k}],[data-gear=${k}]`), out = {};
  const pointer = (k, type, id, up = .9) => {
    const r = el(k).getBoundingClientRect(), across = rot % 180 !== 0;
    const at = { 0: [.5, 1 - up], 90: [up, .5], 180: [.5, up], 270: [1 - up, .5] }[rot];
    el(k).dispatchEvent(new PointerEvent(type, { pointerId: id, pointerType: 'touch', bubbles: true,
      clientX: r.x + r.width * at[0], clientY: r.y + r.height * at[1] }));
  };
  // `on` is every finger still on the glass, by the control it started on.
  const touch = (k, type, on) => el(k).dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true,
    touches: on.map((o, i) => new Touch({ identifier: i, target: el(o) })) }));
  const press = (k, id, on) => { pointer(k, 'pointerdown', id); touch(k, 'touchstart', on); };
  const lift = (k, id, on) => { pointer(k, 'pointerup', id); touch(k, 'touchend', on); };
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const check = (name, test) => { letGo(); try { out[name] = test() === true; } catch (e) { out[name] = String(e); } letGo(); };
  $('#start').hidden = true;

  check('a pedal follows the finger and lets go', () => {
    press('brake', 1, ['brake']); const on = state.brake > .5; lift('brake', 1, []); return on && state.brake === 0; });
  // From here on, the phone never reports finger 1 lifting.
  check('touching the throttle frees a stuck brake', () => {
    press('brake', 1, ['brake']); press('accel', 2, ['accel']); return state.brake === 0 && state.accel > .5; });
  check('tapping a stuck brake frees it', () => {
    press('brake', 1, ['brake']); press('brake', 3, ['brake']); lift('brake', 3, []); return state.brake === 0; });
  check('a stuck gear button frees too', () => {
    press('up', 1, ['up']); press('accel', 2, ['accel']); return state.up === false; });
  check('the system taking the touch lets go', () => {
    press('brake', 1, ['brake']); touch('brake', 'touchcancel', []); return state.brake === 0; });
  check('Control Center or a call lets go', () => {
    press('brake', 1, ['brake']); dispatchEvent(new Event('blur')); return state.brake === 0; });
  check('opening settings lets go', () => {
    press('accel', 1, ['accel']); $('#open').dispatchEvent(new PointerEvent('pointerdown')); $('#open').dispatchEvent(new PointerEvent('pointerup'));
    const ok = state.accel === 0 && !$('#settings').hidden; $('#settings').hidden = true; return ok; });
  check('braking does not lift the throttle', () => {
    press('accel', 1, ['accel']); press('brake', 2, ['accel', 'brake']); lift('brake', 2, ['accel']); return state.accel > .5 && state.brake === 0; });
  check('a second finger brushing a pedal does not lift it', () => {
    press('accel', 1, ['accel']); press('accel', 4, ['accel', 'accel']); lift('accel', 4, ['accel']); return state.accel > .5; });
  check('a pedal without a size gives a number', () => {
    $('#drive').hidden = true; pointer('brake', 'pointerdown', 1); const v = state.brake; $('#drive').hidden = false; return Number.isFinite(v); });
  check('a broken tilt reading is ignored', () => {
    steer(20); const before = state.steering; steer(NaN); onTilt({ beta: undefined }); return before !== 0 && state.steering === before; });
  check('leaving the page goes straight ahead', () => {
    steer(30); goNeutral(); return state.steering === 0; });

  // A tilt sensor that stops reporting must not leave the car turning.
  DeviceOrientationEvent.requestPermission ??= async () => 'granted';
  Object.defineProperty(document, 'hidden', { value: false, configurable: true });
  started = true; attempt++; lastPong = performance.now() + 1e6;
  onTilt({ beta: 30 });
  out['tilt steers'] = state.steering !== 0;
  await wait(2300);
  out['a dead tilt sensor goes straight ahead'] = state.steering === 0;
  started = false;

  const pre = document.createElement('pre');
  pre.id = 'results'; pre.textContent = JSON.stringify(out);
  document.body.append(pre);
})();
