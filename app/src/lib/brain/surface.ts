/** What a world looks like between its dots: land and sea, burning gas, dust and bent light, worked out for every pixel. */
import type { ShapeName } from './shapes';

export const SURFACE_VERTEX = `
attribute vec2 corner;
uniform vec4 rect; // the part of the window it can cover
uniform vec2 lens, off;
varying vec3 ray;
void main() {
  vec2 at = mix(rect.xy, rect.zw, corner);
  gl_Position = vec4(at, 0., 1.);
  ray = vec3((at - off) * lens, -1.);
}`;

const HEAD = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec3 ray;
uniform vec3 eye; // where the camera is, seen from the middle of the world and turned with it
uniform mat3 turnBack; // from the view to the world
uniform vec3 sun, own; // where the light comes from; its own colour
uniform float time, there, size, close, crown, dive, pixel, folds; // dive: how far down among the atoms; pixel: its width one step in front of the camera
uniform sampler2D map;
const float PI = 3.14159265;
float grain(vec3 p) { p = fract(p * .1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
float noise(vec3 p) {
  vec3 i = floor(p), f = p - i;
  f = f * f * (3. - 2. * f);
  return mix(mix(mix(grain(i), grain(i + vec3(1., 0., 0.)), f.x), mix(grain(i + vec3(0., 1., 0.)), grain(i + vec3(1., 1., 0.)), f.x), f.y),
             mix(mix(grain(i + vec3(0., 0., 1.)), grain(i + vec3(1., 0., 1.)), f.x), mix(grain(i + vec3(0., 1., 1.)), grain(i + vec3(1., 1., 1.)), f.x), f.y), f.z);
}
float cloud(vec3 p) {
  float s = 0., k = .5;
  for (int i = 0; i < OCTAVES; i++) { s += noise(p) * k; p = p * 2.07 + 3.1; k *= .5; }
  return s;
}
/* Where a ray meets a ball around the middle; below 0 it misses. */
vec2 meets(vec3 o, vec3 d, float r) {
  float b = dot(o, d), c = dot(o, o) - r * r, h = b * b - c;
  if (h < 0.) return vec2(-1.);
  h = sqrt(h);
  return vec2(-b - h, -b + h);
}
vec4 mapAt(vec3 p) { return texture2D(map, vec2(atan(p.z, p.x) / (2. * PI) + .5, acos(clamp(p.y, -1., 1.)) / PI)); }
/* Points spread evenly over a ball, like the seeds of a sunflower. Gives the nearest one: its place, and how far away it is.
   After Keinert and others, "Spherical Fibonacci Mapping", 2015. */
/* Mountains: noise folded at its middle, so it has sharp ridges. */
float ridges(vec3 p) {
  float s = 0., k = .55, was = 1.;
  for (int i = 0; i < OCTAVES; i++) { float n = 1. - abs(noise(p) * 2. - 1.); n *= n; s += n * k * was; was = clamp(n * 1.6, 0., 1.); p = p * 2.13 + 7.7; k *= .5; }
  return s;
}
/* The same colour further round the wheel. */
vec3 shifted(vec3 c, float by) {
  float co = cos(by), si = sin(by);
  vec3 k = vec3(.57735);
  return max(c * co + cross(k, c) * si + k * dot(k, c) * (1. - co), 0.);
}
/* The glow around a sun/* The glow around a sun, whatever its shape. */
vec3 corona(vec3 o, vec3 d, float r) {
  float t = max(0., -dot(o, d));
  vec3 p = o + d * t;
  float far = length(p) / r;
  if (far < .9) return vec3(0.);
  vec3 n = p / max(length(p), .001);
  float flame = .55 + .9 * noise(n * 5. + vec3(0., time * .12, 0.)) * noise(n * 13. - vec3(time * .2, 0., 0.)) + .35 * noise(n * 28.);
  return mix(own, vec3(1.), .3) * (exp(-(far - .9) * 7.) * .6 * flame + exp(-(far - .9) * 2.) * .15) * smoothstep(3.6, 1.6, far);
}`;

/** An earth of its own: every folder is a continent with its own landscape, in a deep sea, under moving clouds. */
const PLANET = `
float heightAt(vec3 p, float land) {
  float base = land - .5 + (cloud(p * 7. + 5.) - .47) * .2;
  if (base < -.05) return base;
  // The inland is flat country; the mountains stand in ranges.
  float flat_ = .1 * (1. - exp(-max(base, 0.) * 11.)) + min(base, 0.), range = smoothstep(.46, .72, noise(p * 3.1 + 17.) * .7 + cloud(p * 6.) * .4) * smoothstep(.02, .12, base);
  return flat_ + range * ridges(p * 6.5 + 3.) * .4 + (cloud(p * 46.) - .47) * .03;
}
float skyAt(vec3 p) {
  float drift = time * .008, c = cos(drift), s = sin(drift);
  p = vec3(p.x * c - p.z * s, p.y, p.x * s + p.z * c);
  vec3 bend = vec3(cloud(p * 2.3 + 9.), cloud(p * 2.3 + 31.), cloud(p * 2.3 + 57.)) - .47;
  return smoothstep(.47, .8, cloud(p * vec3(2.6, 4.2, 2.6) + bend * 2.6) + (cloud(p * 17. + bend * 5.) - .47) * .22);
}
vec4 world(vec3 o, vec3 d) {
  float R = size;
  vec2 hit = meets(o, d, R);
  float mid = max(0., -dot(o, d)), low = length(o + d * mid) / R;
  if (hit.x < 0.) {
    // Air: blue by day, red where the sun goes down.
    vec3 n = normalize(o + d * mid);
    float s = dot(n, sun), lit = smoothstep(-.4, .5, s), up = max(0., low - 1.);
    vec3 air = mix(vec3(1., .42, .16), vec3(.24, .56, 1.), smoothstep(-.2, .32, s));
    vec3 c = air * (exp(-up * 70.) * .95 + exp(-up * 15.) * .3) * lit;
    // Curtains of light over the poles.
    float curtain = smoothstep(.8, .9, abs(n.y)) * exp(-up * 26.) * smoothstep(0., .02, up);
    c += mix(vec3(.15, 1., .55), vec3(.85, .25, 1.), smoothstep(.0, .07, up)) * curtain * pow(noise(n * 24. + vec3(time * .25, 0., 0.)), 2.) * (1.1 - lit * .7);
    return vec4(c, 0.);
  }
  vec3 n = normalize(o + d * hit.x);
  float px = hit.x * pixel / R, view = max(0., dot(n, -d)), s = dot(n, sun);
  vec4 land = mapAt(n);
  float h = heightAt(n, land.a), ground = smoothstep(-.002, .003, h);
  // The slope, from the height a small step to two sides.
  float e = clamp(px * 1.6, .0012, .008);
  vec3 a = normalize(cross(n, vec3(.02, 1., .03))), b = cross(n, a);
  float ha = heightAt(normalize(n + a * e), land.a), hb = heightAt(normalize(n + b * e), land.a);
  vec3 up_ = normalize(n - (a * (ha - h) + b * (hb - h)) / e * .13 * ground);
  float day = smoothstep(-.1, .22, s), lamp = max(0., dot(up_, sun));
  vec3 tint = land.rgb, half_ = normalize(sun - d);

  // The sea, from the deep to the beach, with the sun on its waves.
  float deep = smoothstep(-.3, 0., h);
  vec3 sea = mix(vec3(.004, .03, .12), vec3(.012, .15, .36), deep);
  sea = mix(sea, vec3(.04, .52, .6), pow(deep, 7.));
  sea += vec3(.02, .06, .1) * (cloud(n * 26. + time * .03) - .47);
  vec3 wave = normalize(n + (vec3(noise(n * 150. + time * .5), noise(n * 150. + 40. - time * .4), noise(n * 150. + 80.)) - .5) * .055);
  float glint = pow(max(0., dot(wave, half_)), 160.) * 1.7 + pow(max(0., dot(n, half_)), 14.) * .13;
  vec3 water = sea * (.1 + 1.25 * max(0., s)) + vec3(1., .9, .72) * glint * day + vec3(.16, .36, .62) * pow(1. - view, 4.) * day * .8;

  // The land: woods and meadows in the colour of the folder, bare rock higher up, snow on the peaks.
  float wet = cloud(n * 11. + 20.), grainy = noise(n * 210.);
  vec3 wood = tint * tint * .3 + tint * .06, field = mix(tint, vec3(.72, .58, .3), .34) * .56, rock = mix(shifted(tint, .5) * .35, vec3(.3, .25, .22), .62);
  vec3 earth = mix(field, wood, smoothstep(.36, .6, wet)) * (.8 + .4 * grainy);
  earth = mix(earth, vec3(.8, .68, .42), smoothstep(.03, .004, h) * .8);
  earth = mix(earth, rock * (.7 + .6 * grainy), smoothstep(.14, .25, h));
  earth = mix(earth, vec3(.86, .92, 1.), smoothstep(.31, .4, h + (wet - .47) * .1));
  earth = mix(earth, vec3(.88, .94, 1.), smoothstep(.84, .92, abs(n.y) + (wet - .47) * .22));
  float river = smoothstep(.02, .006, abs(noise(n * 8. + (wet - .5) * 1.6) - .5)) * smoothstep(.012, .03, h) * smoothstep(.2, .1, h);
  earth = mix(earth, vec3(.03, .3, .46), river * .85);
  vec3 dry = earth * (.045 + 1.75 * lamp * day);
  vec3 c = mix(water, dry, ground);
  c += vec3(.75, .9, 1.) * smoothstep(.007, 0., abs(h + .005 + .003 * sin(time * .8 + wet * 60.))) * .3 * day;

  // Clouds, and their shadows on the ground.
  float shade = skyAt(normalize(n + sun * .022)), sky = skyAt(n), veil = 1. - .9 * close;
  c *= 1. - .55 * shade * day * veil;
  float fluff = clamp(.75 + (sky - shade) * 1.3, .35, 1.25);
  vec3 white = mix(vec3(1., .56, .34), vec3(1.), smoothstep(-.02, .3, s)) * fluff * (max(0., s) * 1.3 + .1 * day + .012);
  c = mix(c, white, sky * .93 * veil);

  // At night the towns shine, with roads between them.
  float night = 1. - smoothstep(-.18, .08, s), road = smoothstep(.05, .0, abs(noise(n * 34. + wet) - .5)) * .4 + smoothstep(.03, .0, abs(noise(n * 71.) - .5)) * .25;
  float town = smoothstep(.46, .8, noise(n * 19. + 8.)) * (.25 + 2.6 * pow(noise(n * 240.), 5.) * 4. + road);
  c += mix(vec3(1., .66, .28), tint, .22) * town * night * ground * smoothstep(.3, .16, h) * 1.5 * (1. - .7 * sky * veil);
  c += tint * .02 * night * ground;
  // Lightning now and then, deep in a cloud.
  float cell = grain(floor(n * 5.) + floor(time * 1.3)), bolt = step(.985, cell) * pow(fract(time * 1.3), .3) * step(.6, noise(vec3(time * 21., 0., 0.)));
  c += vec3(.6, .7, 1.) * bolt * sky * night * 1.6 * veil;

  c *= 1. - .62 * close;
  // Air between you and the ground.
  vec3 air = mix(vec3(1., .4, .15), vec3(.26, .56, 1.), smoothstep(-.12, .3, s));
  float haze = pow(1. - view, 3.2);
  c = mix(c, air * (day * .95 + .01), haze * .78 * smoothstep(-.3, .1, s));
  c += vec3(1., .33, .1) * exp(-pow((s - .02) * 9., 2.)) * .09;
  return vec4(c, 1.);
}`;

const RINGED = `
vec4 rings(vec3 o, vec3 d, float r, float from, float to_) {
  float t = -o.y / (abs(d.y) < 1e-4 ? 1e-4 : d.y);
  if (t < from || t > to_) return vec4(0.);
  vec3 p = o + d * t;
  float far = length(p.xz) / size;
  if (far < 1.1 || far > 2.02) return vec4(0.);
  float px = t * pixel / size / max(.08, abs(d.y)), fine = smoothstep(.006, .0015, px);
  // Hundreds of rings, wide ones and hair-thin ones.
  float wide_ = noise(vec3(far * 9., 5., 0.)), mid = noise(vec3(far * 43., 9., 0.)), thin = noise(vec3(far * 170., 3., 0.)), hair = mix(.5, noise(vec3(far * 620., 1., 0.)), fine);
  float dense = clamp(.18 + wide_ * .5 + (mid - .5) * .9 + (thin - .5) * .7 + (hair - .5) * .5, 0., 1.);
  dense *= smoothstep(1.12, 1.19, far) * smoothstep(1.99, 1.95, far) * (1. - .97 * smoothstep(.036, .026, abs(far - 1.6))) * (1. - .9 * smoothstep(.007, .003, abs(far - 1.86)));
  dense *= mix(1., .35 + 1.5 * pow(noise(vec3(p.x, p.z, 0.) / size * 330.), 2.), close);
  vec2 dark = meets(p, sun, r);
  float light = dark.y > 0. && dark.x > 0. ? .035 : 1.;
  vec3 tone = mix(mix(vec3(1., .82, .6), own, .4), mix(shifted(own, 1.1), vec3(.75, .82, 1.), .55), smoothstep(.3, .7, wide_ * .6 + mid * .4));
  // Light that shines through the thin parts.
  float glow = .55 + .5 * pow(max(0., dot(d, sun)), 3.);
  return vec4(tone * (.35 + .8 * dense) * light * glow * 1.25, 1.) * min(1., dense * .92);
}
vec4 world(vec3 o, vec3 d) {
  float R = size * .86;
  vec2 hit = meets(o, d, R);
  vec4 back = rings(o, d, R, 0., 1e5);
  float mid = max(0., -dot(o, d)), low = length(o + d * mid) / R;
  if (hit.x < 0.) {
    float lit = smoothstep(-.4, .6, dot(normalize(o + d * mid), sun));
    return back + vec4(mix(own, vec3(1., .85, .7), .4) * (exp(-(low - 1.) * 60.) * .8 + exp(-(low - 1.) * 14.) * .2) * lit, 0.) * (1. - back.a);
  }
  vec3 p = normalize(o + d * hit.x);
  float view = max(0., dot(p, -d));
  // Winds that run past each other. Where they meet they curl.
  float lane = p.y * 8., speed = sin(lane * 1.9 + 1.) * .035, a = time * speed, c = cos(a), s = sin(a);
  vec3 q = vec3(p.x * c - p.z * s, p.y, p.x * s + p.z * c);
  vec3 bend = vec3(cloud(q * vec3(3., 8., 3.)), cloud(q * vec3(3., 8., 3.) + 20.), cloud(q * vec3(3., 8., 3.) + 40.)) - .47;
  vec3 curl = vec3(cloud(q * vec3(8., 22., 8.) + bend * 5.), cloud(q * vec3(8., 22., 8.) + bend * 5. + 30.), 0.) - .47;
  float flow = p.y + bend.y * .13 + curl.y * .055, streak = cloud(q * vec3(5., 60., 5.) + bend * 7. + curl * 5.);
  // The great storm turns the bands around itself.
  vec3 eyeOf = normalize(vec3(.62, -.3, .74));
  vec2 st = vec2(dot(q - eyeOf, normalize(vec3(-eyeOf.z, 0., eyeOf.x))), (q.y - eyeOf.y) * 1.7);
  float storm = length(st) + curl.x * .03, in_ = smoothstep(.26, .17, storm) * step(0., dot(q, eyeOf));
  float spiral = sin(storm * 74. - atan(st.y, st.x) * 2. + time * .3 + curl.y * 9.);
  float band = sin(flow * 21.) * .5 + sin(flow * 47. + 1.7) * .3 + sin(flow * 9. + .6) * .35;
  vec3 tint = mapAt(normalize(q + vec3(0., bend.y * .2, 0.))).rgb, cream = mix(vec3(1., .88, .7), tint, .22), rust = mix(shifted(tint, -.8), vec3(.6, .24, .12), .45), cool = mix(shifted(tint, .9), vec3(.3, .45, .7), .35);
  vec3 color = mix(tint * .55, cream, smoothstep(-.2, .7, band));
  color = mix(color, rust * .8, smoothstep(.1, -.7, band) * .85);
  color = mix(color, cool * .75, smoothstep(.55, .95, abs(p.y) + bend.x * .3) * .8);
  color *= .72 + .62 * streak;
  color = mix(color, cream * 1.1, smoothstep(.57, .72, streak) * .4);
  color = mix(color, mix(vec3(.95, .36, .16), shifted(own, -.5), .3) * (.7 + .3 * spiral) + cream * smoothstep(.05, .0, storm) * .4, in_ * .92);
  color = mix(color, cream, smoothstep(.03, .0, abs(storm - .235)) * step(0., dot(q, eyeOf)) * .5);
  float under = 1., up = -p.y * R / (abs(sun.y) < 1e-3 ? 1e-3 : sun.y);
  if (up > 0.) { float at = length((p * R + sun * up).xz) / size; under = 1. - (.35 + .5 * noise(vec3(at * 43., 9., 0.))) * smoothstep(1.12, 1.18, at) * smoothstep(1.99, 1.94, at); }
  float ds = dot(p, sun), day = smoothstep(-.12, .3, ds) * max(.05, .25 + ds) * under;
  color = color * color * 1.2 * (day * 1.25 + .012) * (.35 + .65 * pow(view, .55));
  color += mix(own, vec3(1., .8, .6), .5) * pow(1. - view, 3.5) * smoothstep(-.2, .4, ds) * .55;
  color *= 1. - .6 * close;
  vec4 front = rings(o, d, R, 0., hit.x);
  return vec4(color * (1. - front.a) + front.rgb, 1.);
}`;

const STAR = `
vec3 fire(float heat, vec3 tint) {
  vec3 c = mix(vec3(.16, .012, .0) + tint * .02, vec3(1., .24, .03), smoothstep(.1, .45, heat));
  c = mix(c, vec3(1.5, .72, .16), smoothstep(.4, .68, heat));
  return mix(mix(c, tint * (.3 + heat * 1.4), .3), vec3(2.1, 1.75, 1.2), smoothstep(.68, 1., heat));
}
vec4 world(vec3 o, vec3 d) {
  float R = size * .94;
  vec2 hit = meets(o, d, R);
  float mid = max(0., -dot(o, d));
  vec3 m = o + d * mid, side = normalize(m);
  float low = length(m) / R;
  if (hit.x < 0.) {
    // Flames that stand off the edge and fall back in bows.
    float up = low - 1., tongue = cloud(vec3(side * 5.5) + vec3(0., 0., time * .07)), lick = cloud(side * 17. + vec3(up * 9. - time * .5, 0., 0.) + tongue * 3.);
    float reach = .03 + .42 * pow(max(0., tongue - .34) * 1.9, 2.2), flame = smoothstep(reach, reach * .1, up) * smoothstep(.25, .75, lick);
    vec3 c = fire(.35 + .55 * flame, own) * flame * 1.1;
    float rays = .6 + .8 * noise(side * 9. + time * .05) * noise(side * 23. - time * .08);
    c += mix(vec3(1., .42, .1), own, .35) * (exp(-up * 9.) * .55 + exp(-up * 2.6) * .16 * rays) * smoothstep(2.4, .4, up);
    return vec4(c, 0.);
  }
  vec3 p = normalize(o + d * hit.x), tint = mapAt(p).rgb;
  float view = max(0., dot(p, -d));
  vec3 bend = vec3(cloud(p * 3.4 + time * .04), cloud(p * 3.4 + 20. - time * .03), cloud(p * 3.4 + 40.)) - .47;
  float big = cloud(p * 4.2 + bend * 3.2 + time * .02), thread = ridges(p * 9. + bend * 5. - time * .05), cells = noise(p * 58. + bend * 11. + time * .4), tiny = noise(p * 150. - time * .7);
  float heat = big * .62 + thread * .42 + cells * .16 + tiny * .08 - .13;
  // Dark spots with threads that run into them.
  float spot = smoothstep(.36, .27, cloud(p * 2.7 + 40.));
  heat -= spot * (.42 + .1 * cells);
  vec3 color = fire(clamp(heat * 1.12, 0., 1.1), tint) * (.5 + .5 * pow(view, .4));
  color += mix(vec3(1., .5, .14), own, .3) * pow(1. - view, 2.4) * 1.1;
  return vec4(color * (1. - .66 * close), 1.);
}`;

/** Light that passes a black hole is bent, so the disc behind it shows above and below. */
const HOLE = `
vec4 world(vec3 o, vec3 d) {
  float unit = size * .4; // the edge nothing comes back from
  vec3 p = o / unit, v = d;
  float start = dot(p, v);
  vec2 field = meets(p, v, 7.);
  if (field.y < 0.) return vec4(0.);
  p += v * max(0., field.x);
  vec3 around = cross(p, v);
  float h2 = dot(around, around), cover = 0.;
  vec3 light = vec3(0.);
  float far = length(p);
  for (int i = 0; i < STEPS; i++) {
    float go = clamp((far - .85) * .19, .025, .5);
    vec3 was = p;
    v += -1.5 * h2 * p / pow(far, 5.) * go;
    p += v * go;
    far = length(p);
    if (was.y * p.y < 0.) {
      vec3 at = mix(was, p, was.y / (was.y - p.y));
      float r = length(at.xz);
      if (r > 1.5 && r < 5.1) {
        float a = atan(at.z, at.x), swirl = a + time * 1.9 / pow(r, 1.5) + 5.5 / r;
        float streak = cloud(vec3(cos(swirl) * r * .7, sin(swirl) * r * .7, r * 3.4)) * 1.15 + noise(vec3(r * 15., cos(swirl) * 2., sin(swirl) * 2.)) * .35;
        float dense = smoothstep(1.5, 1.9, r) * smoothstep(5.1, 2.6, r) * smoothstep(.28, .85, streak);
        // The side that turns towards you is brighter.
        float toward = dot(normalize(vec3(at.z, 0., -at.x)), -normalize(v)), boost = pow(1. + .52 * toward / sqrt(r), 3.);
        vec3 heat = mix(vec3(1.35, 1.15, .95), vec3(1.2, .55, .14), smoothstep(1.55, 2.4, r));
        heat = mix(heat, mix(vec3(.95, .2, .16), own, .35), smoothstep(2.1, 3.4, r));
        heat = mix(heat, mix(vec3(.36, .16, .9), own, .3), smoothstep(3.2, 4.6, r));
        light += heat * dense * boost * .74 * (1. - .82 * close) * (1. - cover);
        cover += dense * .55 * (1. - cover);
      }
    }
    if (far < 1.) { cover = 1.; break; }
    if (far > 7.2 && dot(p, v) > 0.) break;
  }
  // The ring of light that went around it.
  float ring = sqrt(h2);
  light += vec3(1.2, .82, .5) * exp(-abs(ring - 2.62) * 16.) * .3 * (1. - .7 * close);
  return vec4(light, max(cover, smoothstep(2.65, 2.5, ring)));
}`;

const GALAXY = `
vec4 world(vec3 o, vec3 d) {
  vec3 light = vec3(0.);
  // A few layers above each other, so the arms have depth.
  for (int k = 0; k < 3; k++) {
    float level = (float(k) - 1.) * .035 * size, t = (level - o.y) / (abs(d.y) < 1e-4 ? 1e-4 : d.y);
    vec3 p = o + d * t;
    float r = length(p.xz) / size;
    if (t < 0. || r > 2.25) continue;
    float along = (r - .16) / 1.6, a = atan(p.z, p.x) - along * 4.6;
    vec3 q = vec3(p.x, p.z, float(k) * .3) / size;
    float bend = cloud(q * 2.6 + 2.), dust = cloud(q * 7. + bend * 3.), fine = ridges(q * 6. + bend * 2.);
    float arm = pow(.5 + .5 * cos(3. * a + (bend - .47) * 3.2), 2.2), lane = smoothstep(.5, .72, dust) * smoothstep(.12, .4, r) * arm;
    float fade = exp(-r * 1.2) * smoothstep(2.2, 1.2, r), slant = min(1.8, 1. / (.35 + abs(d.y)));
    vec3 gold = vec3(1., .72, .38), blue = mix(vec3(.25, .48, 1.), own, .3), violet = mix(vec3(.62, .28, 1.), shifted(own, 1.2), .3);
    vec3 tone = mix(gold, blue, smoothstep(.12, .75, r));
    tone = mix(tone, violet, smoothstep(.4, .7, bend) * smoothstep(.4, 1., r) * .8);
    vec3 c = tone * fade * slant * (arm * (.3 + 1.6 * fine) + .1);
    // Pink clouds in which new stars are born, and brown dust in front of the light.
    c += vec3(1., .2, .46) * smoothstep(.56, .78, cloud(q * 12. + 60.)) * arm * fade * 1.9;
    c *= 1. - vec3(.55, .74, .88) * lane;
    float stars = pow(noise(vec3(q.xy * 190., float(k))), 13.) * 9. + pow(noise(vec3(q.xy * 430., 7. + float(k))), 15.) * 11.;
    c += mix(vec3(.65, .8, 1.), vec3(1., .85, .6), noise(vec3(q.xy * 60., 3.))) * stars * (arm + .15) * fade * slant;
    light += c * .34 * (1. - .82 * close);
  }
  float near = length(o + d * max(0., -dot(o, d))) / size;
  light += vec3(1., .78, .5) * (exp(-near * 10.) * .95 + exp(-near * 4.) * .2) * (1. - .92 * close);
  return vec4(light, 0.);
}`;

/** The brain itself: its outline comes from the same folds the notes lie on, the furrows are cut in here. */
const BRAIN = `
float furrows(vec3 p) {
  vec3 bend = vec3(noise(p * 3.1 + 3.), noise(p * 3.1 + 23.), noise(p * 3.1 + 43.)) - .5, q = p * 6.4 + bend * 3.2;
  float one = abs(noise(q) - .5) * 2., two = abs(noise(q * 1.9 + 11.) - .5) * 2.;
  return smoothstep(0., .3, one) * .62 + smoothstep(0., .4, two) * .38;
}
float part(vec3 p, vec3 at, vec3 r) { vec3 q = (p - at) / r; float k = length(q); return (k - 1.) * min(r.x, min(r.y, r.z)); }
float shape(vec3 p) {
  vec3 q = p - vec3(0., .1, 0.);
  float far = length(q), R = mapAt(q / max(far, .001)).a * 1.4;
  float cut_ = exp(-pow(p.z / .035, 2.)) * smoothstep(-.35, .25, p.y) * .13;
  float big = (far - R + .02 + cut_ + (1. - furrows(p)) * .1 * folds) * .62;
  vec3 s = vec3(p.xy, abs(p.z));
  float small = part(s, vec3(-.68, -.56, .2), vec3(.41, .27, .34)) * .8 + abs(sin(s.y * 62. + sin(s.x * 7.) * 1.6)) * .014 * folds;
  float t = clamp((-.42 - p.y) / .56, 0., 1.);
  float stem = max(length(p.xz - vec2(-.2 - .1 * t - .1 * t * t, 0.)) - (.15 - .065 * t), abs(p.y + .62) - .34) * .8;
  return min(big, min(small, stem));
}
vec4 world(vec3 o, vec3 d) {
  vec3 p = o / size;
  vec2 field = meets(p, d, 1.42);
  if (field.y < 0.) return vec4(0.);
  float t = max(0., field.x), near = 9., h = 1.;
  for (int i = 0; i < MARCH; i++) {
    h = shape(p + d * t);
    near = min(near, h / max(.2, 1.));
    if (h < .0016 || t > field.y) break;
    t += h;
  }
  if (h > .01) return vec4(mix(own, vec3(.7, .8, 1.), .4) * exp(-near * 34.) * .22 * folds, 0.);
  p += d * t;
  vec2 e = vec2(.0045, -.0045);
  vec3 n = normalize(e.xyy * shape(p + e.xyy) + e.yyx * shape(p + e.yyx) + e.yxy * shape(p + e.yxy) + e.xxx * shape(p + e.xxx));
  vec3 q = normalize(p - vec3(0., .1, 0.)), tint = mapAt(q).rgb;
  float f = mix(1., furrows(p), folds), view = max(0., dot(n, -d)), lamp = max(0., dot(n, sun)), wrap = max(0., dot(n, sun) * .6 + .4);
  // Warm, moist and a little see-through: light goes in and comes out softer.
  vec3 skin = mix(tint, vec3(1., .72, .66), .24), deepC = shifted(tint, -.45) * .5;
  vec3 c = mix(deepC, skin, smoothstep(.1, .9, f)) * (.04 + .46 * wrap * wrap + .28 * lamp);
  c *= .3 + .7 * smoothstep(.0, .55, f);
  // Fine veins.
  float vein = smoothstep(.035, .0, abs(noise(p * 9. + noise(p * 17.) * .8) - .5));
  c = mix(c, shifted(tint, -.9) * .32 * (.2 + lamp), vein * .35);
  c += vec3(1., .95, .9) * (pow(max(0., dot(reflect(d, n), sun)), 38.) * .55 + pow(max(0., dot(reflect(d, n), normalize(vec3(-sun.x, .3, sun.z)))), 12.) * .07);
  c += mix(tint, shifted(tint, .8), .5) * pow(1. - view, 3.) * .75;
  // Thoughts glow in the furrows and run on through them.
  float run = pow(.5 + .5 * sin(noise(p * 3.2) * 17. + p.x * 4. - time * 1.5), 9.), pulse = smoothstep(.42, .02, f);
  c += mix(shifted(tint, .35), vec3(1.), .22) * pulse * (.1 + 1.7 * run);
  return vec4(c * (1. - .72 * close), 1.);
}`;

/** Two strands around each other with steps between them, shiny like glass. */
const DNA = `
vec2 shape(vec3 p) {
  float a = p.y * 4.75, c = cos(a), s = sin(a);
  vec2 q = vec2(p.x * c + p.z * s, p.z * c - p.x * s);
  float strand = (min(length(q - vec2(.46, 0.)), length(q + vec2(.46, 0.))) - .062) * .42;
  float at = clamp(floor(p.y / .0696 + .5), -23., 23.) * .0696, b = at * 4.75, cb = cos(b), sb = sin(b);
  vec3 r = vec3(p.x * cb + p.z * sb, p.y - at, p.z * cb - p.x * sb);
  float step_ = max(length(r.yz) - .017 - .008 * smoothstep(.06, .0, abs(abs(r.x) - .23)), abs(r.x) - .45) * .8;
  float end_ = (abs(p.y) - 1.6);
  strand = max(strand, end_);
  return strand < step_ ? vec2(strand, 0.) : vec2(step_, r.x < 0. ? 1. : 2.);
}
vec4 world(vec3 o, vec3 d) {
  vec3 p = o / size;
  float k = dot(d.xz, d.xz), b = dot(p.xz, d.xz), c0 = dot(p.xz, p.xz) - .3, h0 = b * b - k * c0;
  if (h0 < 0.) return vec4(0.);
  float t = max(0., (-b - sqrt(h0)) / k), end_ = (-b + sqrt(h0)) / k, near = 9.;
  vec2 h = vec2(1.);
  for (int i = 0; i < MARCH; i++) {
    h = shape(p + d * t);
    near = min(near, h.x);
    if (h.x < .001 || t > end_) break;
    t += h.x;
  }
  vec3 there_ = p + d * t;
  if (h.x > .006) return vec4(mix(own, vec3(.6, .7, 1.), .4) * exp(-near * 44.) * .16, 0.);
  p = there_;
  vec2 e = vec2(.002, -.002);
  vec3 n = normalize(e.xyy * shape(p + e.xyy).x + e.yyx * shape(p + e.yyx).x + e.yxy * shape(p + e.yxy).x + e.xxx * shape(p + e.xxx).x);
  vec3 tint = texture2D(map, vec2(.5, clamp(p.y / 3.2 + .5, 0., 1.))).rgb;
  float pair = grain(vec3(floor(p.y / .0696 + .5), 3., 5.));
  vec3 base = h.y < .5 ? tint : h.y < 1.5 ? (pair < .5 ? vec3(1., .32, .3) : vec3(.3, .62, 1.)) : (pair < .5 ? vec3(1., .8, .26) : vec3(.36, .95, .55));
  float lamp = max(0., dot(n, sun)), view = max(0., dot(n, -d)), wrap = max(0., dot(n, sun) * .5 + .5);
  vec3 c = base * (.05 + .5 * wrap * wrap + .35 * lamp);
  // Small beads wind along the strands.
  if (h.y < .5) c *= .74 + .5 * smoothstep(.3, .7, noise(p * 42.)) + .16 * sin(p.y * 190. + atan(p.z, p.x) * 3.);
  c += vec3(1.) * pow(max(0., dot(reflect(d, n), sun)), 60.) * .9 + mix(base, vec3(1.), .3) * pow(1. - view, 3.) * .7;
  float run = pow(.5 + .5 * sin(p.y * 5. - time * 1.6), 14.);
  c += base * run * .8;
  return vec4(c * (1. - .7 * close) * (.45 + .55 * smoothstep(-.6, .5, dot(p - o / size, d) < 0. ? 1. : -dot(p, d))), 1.);
}`;

/** Trunk, branches and roots with bark on them. The leaves are the notes. */
const TREE = `
float stick(vec3 p, vec3 a, vec3 b, float ra, float rb) { vec3 pa = p - a, ba = b - a; float t = clamp(dot(pa, ba) / dot(ba, ba), 0., 1.); return length(pa - ba * t) - mix(ra, rb, t); }
float join_(float a, float b, float k) { float h = clamp(.5 + .5 * (b - a) / k, 0., 1.); return mix(b, a, h) - k * h * (1. - h); }
float shape(vec3 p) {
  float s = stick(p, vec3(0., -1.1, 0.), vec3(.03, -.15, 0.), .15, .085);
  for (int i = 0; i < 13; i++) {
    float n = float(i), a = n * 2.39996, up = 1. - n / 13., far = .35 + .5 * sqrt(1. - up * up * .8);
    vec3 end_ = vec3(cos(a) * far, .05 + up * .85, sin(a) * far), half_ = vec3(end_.x * .4, (end_.y - .25) * .5 + .1, end_.z * .4);
    s = join_(s, min(stick(p, vec3(.02, -.25, 0.), half_, .05, .032), stick(p, half_, end_, .032, .009)), .05);
  }
  for (int i = 0; i < 7; i++) {
    float n = float(i), a = n * .9 + .3 * sin(n * 5.);
    s = join_(s, stick(p, vec3(0., -1.02, 0.), vec3(cos(a + .4) * .82, -1.27, sin(a + .4) * .82), .07, .012), .07);
  }
  return s;
}
vec4 world(vec3 o, vec3 d) {
  vec3 p = o / size;
  vec2 field = meets(p, d, 1.5);
  if (field.y < 0.) return vec4(0.);
  float t = max(0., field.x), h = 1., near = 9.;
  for (int i = 0; i < MARCH; i++) { h = shape(p + d * t); near = min(near, h); if (h < .0015 || t > field.y) break; t += h * .85; }
  if (h > .008) return vec4(vec3(1., .62, .3) * exp(-near * 26.) * .1, 0.);
  p += d * t;
  vec2 e = vec2(.003, -.003);
  vec3 n = normalize(e.xyy * shape(p + e.xyy) + e.yyx * shape(p + e.yyx) + e.yxy * shape(p + e.yxy) + e.xxx * shape(p + e.xxx));
  float bark = ridges(vec3(p.x * 13., p.y * 3.4, p.z * 13.)), lamp = max(0., dot(normalize(n + (bark - .4) * .35), sun)), view = max(0., dot(n, -d));
  vec3 c = mix(vec3(.13, .06, .03), vec3(.62, .36, .18), bark) * (.08 + 1.15 * lamp);
  c = mix(c, vec3(.24, .5, .12) * (.1 + lamp), smoothstep(.45, .7, cloud(p * 5.)) * smoothstep(-.2, .6, n.x) * .5);
  // Sap that rises like light.
  c += mix(vec3(1., .66, .24), own, .4) * pow(.5 + .5 * sin(p.y * 7. - time * 1.4 + bark * 3.), 12.) * smoothstep(.35, .1, bark) * 1.3;
  c += mix(own, vec3(1., .8, .6), .5) * pow(1. - view, 3.) * .3;
  return vec4(c * (1. - .7 * close), 1.);
}`;

/** The sky behind everything: thin clouds of colour between the stars. */
const SKY = `
vec4 world(vec3 o, vec3 d) {
  vec3 bend = vec3(cloud(d * 1.7 + 4.), cloud(d * 1.7 + 24.), cloud(d * 1.7 + 44.)) - .47;
  float one = smoothstep(.42, .82, cloud(d * 2.3 + bend * 3.)), two = smoothstep(.44, .84, cloud(d * 2.9 + bend * 2.2 + 70.)), dark = smoothstep(.3, .7, cloud(d * 5. + bend * 2. + 15.));
  vec3 c = vec3(.09, .16, .5) * one + vec3(.42, .08, .36) * two * .8 + vec3(.02, .24, .3) * one * two * 1.4;
  c *= dark * .3;
  // Far stars, one in a few cells of a grid, each a round point.
  for (int k = 0; k < 2; k++) {
    vec3 q = d * (k == 0 ? 70. : 150.), cell = floor(q);
    float one_ = grain(cell + float(k) * 9.), two_ = grain(cell.zxy + 5.);
    float gap = length(q - cell - .3 - .4 * vec3(two_, one_, grain(cell.yzx)));
    c += mix(vec3(.6, .76, 1.), vec3(1., .8, .56), two_) * step(k == 0 ? .95 : .92, one_) * smoothstep(.12, .0, gap) * (k == 0 ? .75 : .4);
  }
  return vec4(c, 0.);
}`;

const NOTHING = `vec4 world(vec3 o, vec3 d) { return vec4(0.); }`;
const FOOT = `
void main() {
  vec3 d = normalize(turnBack * ray);
  vec4 c = world(eye, d);
  if (crown > 0.) c.rgb += corona(eye, d, crown) * (1. - c.a);
  gl_FragColor = vec4(max(c.rgb, 0.) * .74 * (1. - .93 * dive), c.a) * there;
}`;

export type SurfaceName = ShapeName | 'sky' | 'none';
const KINDS: Record<SurfaceName, string> = { planet: PLANET, ringed: RINGED, star: STAR, hole: HOLE, galaxy: GALAXY, brain: BRAIN, dna: DNA, tree: TREE, sky: SKY, none: NOTHING };
/** How far the picture of a world reaches, measured like REACH. */
export const COVER: Record<ShapeName, number> = { planet: 1.4, ringed: 2.04, star: 3.4, hole: 2.9, galaxy: 2.3, brain: 1.5, dna: 1.75, tree: 1.6 };
export const surface = (shape: SurfaceName, plain: boolean) => `#define OCTAVES ${plain ? 4 : 6}\n#define STEPS ${plain ? 60 : 120}\n#define MARCH ${plain ? 48 : 96}\n${HEAD}${KINDS[shape]}${FOOT}`;
