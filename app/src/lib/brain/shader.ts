/** Most groups the shader can switch on and off at once. */
export const MAX_GROUPS = 12;

export const VERTEX = `
attribute vec3 a, b, col, sm;
attribute float born;
attribute vec4 look; // size, kind (0 paragraph, 1 note, 2 mist), a random number, group
uniform float t, time, focal, aspect, dist, sweep, px, reveal, solid, clock, grow, ripe, calm, searching;
uniform mediump float line;
uniform vec2 rot, off;
uniform vec3 target;
uniform float on[${MAX_GROUPS}];
varying vec4 c;
varying float soft;
vec3 turn(vec3 p) {
  float x = p.x * cos(rot.x) + p.z * sin(rot.x), z = -p.x * sin(rot.x) + p.z * cos(rot.x);
  return vec3(x, p.y * cos(rot.y) - z * sin(rot.y), p.y * sin(rot.y) + z * cos(rot.y));
}
void main() {
  // From one shape to the next, with a twist on the way.
  float k = clamp(t * 1.7 - look.z * .7, 0., 1.);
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
  p *= grow * (1. + (1. - here) * .9);
  p += .006 * grow * sin(time * .7 + look.z * 40. + p.yzx * 5.);
  vec3 q = turn(p - target);
  float d = dist - q.z, act = 0.;
  for (int i = 0; i < ${MAX_GROUPS}; i++) if (abs(float(i) - look.w) < .5) act = on[i];
  gl_Position = d < .06 ? vec4(9., 9., 9., 1.) : vec4(q.x * focal / aspect + off.x * d, q.y * focal + off.y * d, 0., d);
  float blur = clamp(abs(d - dist) / dist - .42, 0., 1.);
  float hit = exp(-pow((p.x / max(grow, .1) - sweep) * 7., 2.)) * searching;
  float twinkle = .78 + .22 * sin(time * 1.6 + look.z * 90.);
  float near = smoothstep(-.15 * grow, .55 * grow, q.z + turn(target).z);
  float mist = step(1.5, look.y), note = step(.5, look.y) * (1. - mist);
  float s = look.x * px * (mist > .5 ? 1. : 1. + blur * 3.2 + hit * .9) / d;
  soft = mist > .5 ? 2. : clamp(blur * 1.6, 0., 1.);
  float al = mist > .5 ? .05 : (note > .5 ? 1. : .8) * twinkle * mix(1., .05 + .95 * near, solid) / (1. + blur * blur * 9.);
  al *= mix(mist > .5 ? 0. : .2, 1., act) * reveal * here * (1. + fresh * .8);
  s *= (1. + fresh * .5 * (1. - mist)) * (mist > .5 ? grow : 1. + max(0., 1. - grow) * .9);
  vec3 color = mix(mix(vec3(.5), col, act), vec3(1.), note * .35 + hit * .6 * (1. - mist));
  c = vec4(color * (1. + hit * 1.5 * (1. - mist)), al);
  if (line > .5) c = vec4(col, (.11 * near + .01) * mix(.22, 1., solid) * mix(.05, 1., act) * reveal * (1. - w) * here * here * here + hit * .25 * act * here);
  gl_PointSize = clamp(s, 1., mist > .5 ? 720. : 70.);
}`;

export const FRAGMENT = `
precision mediump float;
varying vec4 c;
varying float soft;
uniform mediump float line;
void main() {
  if (line > .5) { gl_FragColor = vec4(c.rgb * c.a, 1.); return; }
  float r = length(gl_PointCoord - .5) * 2.;
  if (r > 1.) discard;
  float g;
  if (soft > 1.5) { g = 1. - r; g *= g; }
  else {
    float core = smoothstep(.42, .12, r), halo = pow(1. - r, 3.) * .55, disk = smoothstep(1., .82, r) * .45;
    g = mix(core + halo, disk, soft);
  }
  vec3 k = c.rgb;
  if (soft < .5) k = mix(k, vec3(1.), smoothstep(.3, 0., r) * .55);
  gl_FragColor = vec4(k * c.a * g, 1.);
}`;
