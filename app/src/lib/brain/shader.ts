/** Most regions and brains the shader can hold. Together they stay below what the weakest phone allows. */
export const MAX_GROUPS = 64;
export const MAX_BODIES = 16;

const TURN = `
uniform vec2 rot, off;
uniform float focal, aspect;
vec3 turn(vec3 p) {
  float x = p.x * cos(rot.x) + p.z * sin(rot.x), z = -p.x * sin(rot.x) + p.z * cos(rot.x);
  return vec3(x, p.y * cos(rot.y) - z * sin(rot.y), p.y * sin(rot.y) + z * cos(rot.y));
}`;

export const VERTEX = `
attribute vec3 a, b, col, tint, sm, root; // root: the note a paragraph belongs to
attribute float born, body, hot;
attribute vec4 look; // size, kind (0 paragraph, 1 note, 2 mist), a random number, group
uniform float dist, sweep, px, reveal, clock, calm, searching, alone, seek, close, poke;
uniform mediump float time;
uniform vec4 ripple; // where it starts, how long ago
uniform vec2 mouse;
uniform mediump float line;
uniform vec3 target;
uniform float on[${MAX_GROUPS}];
uniform vec4 home[${MAX_BODIES}]; // its middle, how big it is
uniform vec4 state[${MAX_BODIES}]; // folds, brain or another shape, the way from one shape to the next, how bright
varying vec4 c;
varying float soft;
varying vec3 fine; // how much of the detail shows, its size in pixels, a random number
${TURN}
void main() {
  vec4 h = home[int(body + .5)], s4 = state[int(body + .5)];
  float grow = h.w, ripe = s4.x, solid = s4.y, act = on[int(look.w + .5)];
  // From one shape to the next, with a twist on the way.
  float k = clamp(s4.z * 1.7 - look.z * .7, 0., 1.);
  k = k * k * (3. - 2. * k);
  vec3 p = mix(a, b, k);
  float w = sin(k * 3.1416), turned = w * 1.5;
  p.xz = mat2(cos(turned), -sin(turned), sin(turned), cos(turned)) * p.xz;
  p *= 1. + w * .35 * (look.z - .3);
  p = mix(p, sm, solid * (1. - ripe) * (1. - w));
  // New things fly in from outside and glow for a moment.
  float since = clock - born, here = clamp(since * 26., 0., 1.);
  here = mix(here * here * (3. - 2. * here), step(born, clock), calm);
  float fresh = here * (1. - clamp(since * 8., 0., 1.)) * (1. - calm);
  // It breathes: a slow swell that runs from the back to the front.
  p *= grow * (1. + (1. - here) * .9 + .008 * sin(time * .9 + p.x * 1.6 + body * 2.));
  p += .006 * grow * sin(time * .7 + look.z * 40. + p.yzx * 5.);
  float mist = step(1.5, look.y), note = step(.5, look.y) * (1. - mist), lit = hot * seek;
  // Close by, the paragraphs leave their place in the shape and circle their note.
  vec3 heart = root * grow;
  float nest = close * (1. - note) * (1. - mist) * smoothstep(1.7 * dist, .8 * dist, length(heart + h.xyz - target));
  float way = time * (.25 + .5 * fract(look.z * 7.3)) + look.z * 61., lean = look.z * 43.;
  p = mix(p, heart + vec3(cos(way), sin(way) * cos(lean), sin(way) * sin(lean)) * (.02 + .026 * fract(look.z * 13.7)) * mix(.6, 1., min(1., grow)), nest);
  vec3 q = turn(p + h.xyz - target);
  float d = dist - q.z;
  gl_Position = d < .06 ? vec4(9., 9., 9., 1.) : vec4(q.x * focal / aspect + off.x * d, q.y * focal + off.y * d, 0., d);
  // The dots give way to the pointer and light up around it.
  vec2 gap = (gl_Position.xy / max(d, .06) - mouse) * vec2(aspect, 1.);
  float felt = exp(-dot(gap, gap) * 90.) * poke * (1. - mist);
  gl_Position.xy += normalize(gap + .0001) * vec2(1. / aspect, 1.) * felt * .014 * (1. - note) * d;
  float wave = exp(-pow((length(p + h.xyz - ripple.xyz) - ripple.w * 1.5) * 11., 2.)) * max(0., 1. - ripple.w / 1.4) * (1. - mist);
  float hit = exp(-pow((p.x / max(grow, .1) - sweep) * 7., 2.)) * searching;
  float twinkle = .78 + .22 * sin(time * 1.6 + look.z * 90.);
  // From afar the back of a brain is dark. Close by only what lies well behind the place one looks at.
  float near = mix(smoothstep(-.15 * grow, .55 * grow, turn(p).z), .2 + .8 * smoothstep(-1.1 * dist, -.1 * dist, q.z), close);
  // Paragraphs stay fine points however near they are. A note grows, and shows more of itself instead of a bigger blob.
  float s = look.x * px * (1. + (hit * .9 + lit * .5 + felt * .7 + wave * .8) * (1. - mist)) / (mist > .5 ? d : note > .5 ? max(d, .3) : max(d, 2.1));
  soft = mist > .5 ? 2. : 0.;
  float al = mist > .5 ? .05 : (note > .5 ? 1. : .8) * twinkle * mix(1., .05 + .95 * near, max(solid, close * .8) * (1. - lit));
  al *= (1. - close * mist * .85) * (1. - close * .25 * (1. - note) * (1. - nest)) * smoothstep(.05, .22, d) * (1. + felt * 1.2 + wave * 1.6);
  al *= mix(mist > .5 ? 0. : .2, 1., act) * reveal * here * (1. + fresh * .8) * s4.w * mix(1., .13, seek * (1. - hot));
  // Small ones far away keep their light instead of flickering between pixels.
  s *= (1. + fresh * .5 * (1. - mist)) * (mist > .5 ? grow : 1. + max(0., 1. - grow) * .9);
  vec3 base = mix(tint, col, alone);
  vec3 color = mix(mix(vec3(.5), base, act), vec3(1.), note * .35 + (hit * .6 + lit * .3 + felt * .35 + wave * .5) * (1. - mist));
  c = vec4(color * (1. + hit * 1.5 * (1. - mist)), al);
  if (line > .5) c = vec4(base, ((.11 * near + .01) * mix(.22, 1., solid) * mix(.05, 1., act) * mix(1., .1, seek * (1. - hot)) + hit * .25 * act + lit * .16 + wave * .3 + felt * .1) * reveal * (1. - w) * here * here * here * s4.w);
  float shows = note * smoothstep(15., 30., s / max(px, .5)) * (1. - step(.5, line));
  s *= 1. + shows * .9;
  gl_PointSize = clamp(s, 1., mist > .5 ? 720. : 150. * max(px, 1.));
  fine = vec3(shows, gl_PointSize, look.z);
}`;

export const FRAGMENT = `
precision mediump float;
varying vec4 c;
varying float soft;
varying vec3 fine;
uniform mediump float line, time;
void main() {
  if (line > .5) { gl_FragColor = vec4(c.rgb * c.a, 1.); return; }
  float r = length(gl_PointCoord - .5) * 2.;
  if (r > 1.) discard;
  float g;
  vec3 k = c.rgb;
  if (soft > 1.5) { g = 1. - r; g *= g; }
  else {
    float core = smoothstep(.42, .12, r) + pow(1. - r, 3.) * .55;
    k = mix(k, vec3(1.), smoothstep(.3, 0., r) * .55);
    if (fine.x > .01) {
      // A small heart, a thin ring with a moon on it, and an outer ring in pieces that turns the other way.
      vec2 at = gl_PointCoord - .5;
      float edge = 2.4 / fine.y, a = atan(at.y, at.x), turnBy = time * (.25 + fine.z * .5) + fine.z * 40.;
      float heart = smoothstep(.15 + edge, .15 - edge, r) + exp(-r * 9.) * .8;
      float inner = smoothstep(edge * 1.3, 0., abs(r - .46)) * .5;
      float parts = 3. + floor(fine.z * 5.);
      float outer = smoothstep(edge * 1.3, 0., abs(r - .8)) * smoothstep(.12, .2, abs(fract((a - turnBy) / 6.2832 * parts) - .5)) * .55;
      float ticks = smoothstep(edge * 2., 0., abs(r - .92)) * step(.86, fract(a / 6.2832 * 24. + turnBy * .3)) * .35;
      vec2 moon = vec2(cos(turnBy * 2.6), sin(turnBy * 2.6)) * .23;
      float m = length(at - moon) * 2.;
      float full = heart + inner + outer + ticks + smoothstep(.055 + edge, .055 - edge, m) + exp(-m * 26.) * .5;
      core = mix(core, full, fine.x);
      k = mix(k, mix(c.rgb, vec3(1.), smoothstep(.2, 0., r) * .8), fine.x);
    }
    g = core;
  }
  gl_FragColor = vec4(k * c.a * g, 1.);
}`;

/** The stars far behind, and the sparks that run along the links. */
export const SPARK_VERTEX = `
attribute vec4 p; // place, size
attribute vec3 light;
uniform float star, dist, px, time;
uniform vec3 target;
varying vec3 l;
${TURN}
void main() {
  vec3 q = turn(star > .5 ? p.xyz : p.xyz - target);
  float d = star > .5 ? -q.z : dist - q.z;
  gl_Position = d < .06 ? vec4(9., 9., 9., 1.) : vec4(q.x * focal / aspect + off.x * d * (star > .5 ? .3 : 1.), q.y * focal + off.y * d * (star > .5 ? .3 : 1.), 0., d);
  l = light * (star > .5 ? .75 + .25 * sin(time * .8 + p.x * 90. + p.y * 50.) : 1.);
  gl_PointSize = clamp(p.w * px / (star > .5 ? 1. : d), 1., 40.);
}`;

export const SPARK_FRAGMENT = `
precision mediump float;
varying vec3 l;
void main() {
  float r = length(gl_PointCoord - .5) * 2.;
  if (r > 1.) discard;
  gl_FragColor = vec4(l * (smoothstep(.4, .1, r) + pow(1. - r, 2.) * .5), 1.);
}`;
