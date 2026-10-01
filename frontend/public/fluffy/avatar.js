/* Fluffy agent avatar helper (no dependencies)
 *
 *   const avatar = new FluffyAvatar(document.querySelector('#agent'), { path: 'webp', ext: 'webp' });
 *   avatar.set('thinking');          // stay in this state
 *   avatar.flash('thumbs_up', 2500); // play a state, then return to idle
 */
class FluffyAvatar {
  constructor(img, { path = 'webp', ext = 'webp', idle = 'idle', preload = true } = {}) {
    this.img = img; this.path = path; this.ext = ext; this.idle = idle; this.timer = null;
    this.states = ['idle','talking','wave','wink','happy','thumbs_up','cuddle','celebrate','dance','thinking','idea',
      'confused','cool','work','coffee_break','sleep','read','search','point','hello','shy','excited','angry'];
    if (preload) this.states.forEach(s => { const i = new Image(); i.src = this.url(s); });
    this.set(idle);
  }
  url(state) { return `${this.path}/${state}.${this.ext}`; }
  set(state) { clearTimeout(this.timer); this.state = state; this.img.src = this.url(state); }
  flash(state, ms = 2500) { this.set(state); this.timer = setTimeout(() => this.set(this.idle), ms); }
}
