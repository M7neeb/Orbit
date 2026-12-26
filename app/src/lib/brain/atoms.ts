/** Up close every note is an atom: a proton or neutron for each paragraph, and an electron on its way for each link. */

export type Seen = { i: number; x: number; y: number; z: number; far: number; size: number; parts: number; links: number; rgb: number[]; seed: number; light: number };

export const MATTER_VERTEX = `
attribute vec4 p; // place seen from the camera, size
attribute vec4 light; // colour, kind: 0 light, 1 a solid ball
uniform vec2 off;
uniform float focal, aspect, high;
varying vec4 l;
varying float wide;
void main() {
  float d = -p.z;
  gl_Position = d < 1e-4 ? vec4(9., 9., 9., 1.) : vec4(p.x * focal / aspect + off.x * d, p.y * focal + off.y * d, 0., d);
  wide = p.w * focal * high / max(d, 1e-4);
  gl_PointSize = clamp(wide, 1.5, 900.);
  l = light;
}`;

export const MATTER_FRAGMENT = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec4 l;
varying float wide;
uniform float time, line;
float grain(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
void main() {
  if (line > .5) { gl_FragColor = vec4(l.rgb, 0.); return; }
  vec2 at = gl_PointCoord * 2. - 1.;
  float r = length(at);
  if (r > 1.) discard;
  if (l.a < .5) { gl_FragColor = vec4(l.rgb * (smoothstep(.36, .06, r) + pow(1. - r, 3.) * .5), 0.); return; }
  // A ball with light from above, a bright rim and a soft skin.
  vec3 n = vec3(at.x, -at.y, sqrt(1. - r * r));
  float lit = max(0., dot(n, normalize(vec3(-.45, .65, .6)))), rim = pow(1. - n.z, 2.4), edge = smoothstep(1., 1. - 3. / max(wide, 4.), r);
  vec3 c = l.rgb * (.12 + lit * .85) + mix(l.rgb, vec3(1.), .35) * rim * .75 + vec3(1.) * pow(max(0., dot(reflect(vec3(0., 0., -1.), n), normalize(vec3(-.45, .65, .6)))), 26.) * .55;
  // Closer still there are three quarks in it, held together by threads that never rest.
  float inner = smoothstep(46., 120., wide);
  if (inner > 0.) {
    float seed = fract(l.r * 7.1 + l.g * 3.7 + l.b * 1.3) * 6.28;
    vec3 glow = vec3(0.);
    vec2 q0 = vec2(0.);
    for (int k = 0; k < 4; k++) {
      float f = mod(float(k), 3.), a = seed + f * 2.0944 + time * .9 + sin(time * 1.7 + f * 2.) * .5;
      vec2 q = vec2(cos(a), sin(a)) * (.42 + .08 * sin(time * 2.3 + f * 4.));
      if (k < 3) {
        vec3 tone = f < .5 ? vec3(1., .36, .3) : f < 1.5 ? vec3(.4, 1., .55) : vec3(.42, .6, 1.);
        glow += tone * (exp(-length(at - q) * 15.) * 1. + exp(-length(at - q) * 5.) * .07);
      }
      if (k > 0) {
        vec2 ab = q - q0;
        float t = clamp(dot(at - q0, ab) / dot(ab, ab), 0., 1.), w = sin(t * 26. - time * 9. + f) * .035 * sin(t * 3.14);
        float gap = length(at - q0 - ab * t + normalize(vec2(-ab.y, ab.x)) * w);
        glow += vec3(1., .92, .75) * exp(-gap * 60.) * .32;
      }
      q0 = q;
    }
    c = mix(c, c * .2 + glow, inner);
  }
  gl_FragColor = vec4(c, 1.) * edge * 1.;
}`;

const TAU = Math.PI * 2;
/** How many electrons fit on each shell. */
const SHELLS = [2, 6, 8];
const MOST_LINKS = 16, MOST_PARTS = 34;

/** Where the nucleons sit: packed around the middle, the first one in it. */
const PACKED = Array.from({ length: MOST_PARTS }, (_, i) => {
  if (!i) return [0, 0, 0];
  const r = Math.cbrt(i) * 0.92, y = 1 - (2 * ((i * 0.618034) % 1)), a = i * 2.39996, s = Math.sqrt(Math.max(0, 1 - y * y));
  return [Math.cos(a) * s * r, y * r, Math.sin(a) * s * r];
});

/** A list of numbers for the graphics card that keeps its room from one picture to the next. */
export class Numbers {
  data = new Float32Array(1 << 14);
  length = 0;
  put(x: number, y: number, z: number, s: number, r: number, g: number, b: number, kind: number): void {
    if (this.length + 8 > this.data.length) {
      const more = new Float32Array(this.data.length * 2);
      more.set(this.data);
      this.data = more;
    }
    const d = this.data, n = this.length;
    d[n] = x; d[n + 1] = y; d[n + 2] = z; d[n + 3] = s; d[n + 4] = r; d[n + 5] = g; d[n + 6] = b; d[n + 7] = kind;
    this.length = n + 8;
  }
}

export class Matter {
  readonly solid = new Numbers();
  readonly light = new Numbers();
  readonly lines = new Numbers();
  clear(): void { this.solid.length = this.light.length = this.lines.length = 0; }

  /** One atom. All places are seen from the camera, so nothing gets lost when it is very near. */
  add(a: Seen, time: number, pixels: number, turn: (x: number, y: number, z: number) => number[]): void {
    const wide = (a.size / a.far) * pixels, rgb = a.rgb, l = a.light, R = a.size, n = Math.min(MOST_PARTS, Math.max(1, a.parts)), core = R * 0.052 * (n > 14 ? 0.86 : 1);
    const put = (list: Numbers, x: number, y: number, z: number, s: number, r: number, g: number, b: number, kind: number) => list.put(a.x + x, a.y + y, a.z + z, s, r, g, b, kind);
    // The glow of the nucleus and the faint cloud its electrons live in.
    put(this.light, 0, 0, 0, R * 1.05, rgb[0] * 0.13 * l, rgb[1] * 0.13 * l, rgb[2] * 0.13 * l, 0);
    put(this.light, 0, 0, 0, R * 2.3, rgb[0] * 0.035 * l, rgb[1] * 0.035 * l, rgb[2] * 0.035 * l, 0);
    const shown = wide < 14 ? Math.min(3, n) : wide < 40 ? Math.min(9, n) : n, balls: number[][] = [];
    for (let i = 0; i < shown; i++) {
      const p = PACKED[i], shake = 0.1 * Math.sin(time * 5 + i * 2.1 + a.seed * 40), q = turn(p[0] + shake, p[1] + 0.1 * Math.cos(time * 4.3 + i * 1.7), p[2]);
      balls.push([q[0] * core, q[1] * core, q[2] * core, i % 2]);
    }
    balls.sort((x, y) => x[2] - y[2]);
    // Protons have the colour of the folder, neutrons are pale.
    for (const [x, y, z, neutron] of balls) {
      const c = neutron ? [0.62, 0.68, 0.78] : [rgb[0] * 0.85 + 0.12, rgb[1] * 0.85 + 0.12, rgb[2] * 0.85 + 0.12];
      put(this.solid, x, y, z, core * 2.15, c[0] * l, c[1] * l, c[2] * l, 1);
    }
    let left = Math.min(MOST_LINKS, a.links);
    const steps = wide < 26 ? 18 : wide < 90 ? 36 : 72;
    for (let shell = 0; shell < SHELLS.length && left > 0; shell++) {
      const on = Math.min(SHELLS[shell], left), r = R * (0.42 + shell * 0.27);
      left -= on;
      for (let k = 0; k < on; k++) {
        const lean = (k / on) * Math.PI + a.seed * 9 + shell * 0.7, roll = a.seed * 20 + k * 1.3 + time * 0.05, way = time * (1.5 - shell * 0.34) * (k % 2 ? 1 : -1) + a.seed * 30 + k * 2.4;
        const cl = Math.cos(lean), sl = Math.sin(lean), cr = Math.cos(roll), sr = Math.sin(roll);
        const at = (t: number) => {
          const x = Math.cos(t) * r, y = Math.sin(t) * r * cl, z = Math.sin(t) * r * sl;
          return turn(x * cr - y * sr, x * sr + y * cr, z);
        };
        const dir = k % 2 ? -1 : 1;
        let was = at(way);
        for (let s = 1; s <= steps; s++) {
          // The path fades behind the electron like the tail of a comet.
          const next = at(way + (dir * s * TAU) / steps), glow = (0.055 + 0.6 * Math.exp((-s / steps) * 7)) * l;
          for (const q of [was, next]) put(this.lines, q[0], q[1], q[2], 1, (rgb[0] * 0.7 + 0.3) * glow, (rgb[1] * 0.7 + 0.3) * glow, (rgb[2] * 0.7 + 0.3) * glow, 0);
          was = next;
        }
        const e = at(way);
        put(this.light, e[0], e[1], e[2], R * 0.12, (rgb[0] * 0.4 + 0.6) * l, (rgb[1] * 0.4 + 0.6) * l, (rgb[2] * 0.4 + 0.6) * l, 0);
        put(this.light, e[0], e[1], e[2], R * 0.34, rgb[0] * 0.4 * l, rgb[1] * 0.4 * l, rgb[2] * 0.4 * l, 0);
      }
    }
  }
}
