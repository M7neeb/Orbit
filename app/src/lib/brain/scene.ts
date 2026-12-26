/** The living brain: draws the dots, moves the camera, labels things and reports what was tapped. */
import { folds, localDay, size, Timeline, volume, type BrainData, type Moment } from './growth';
import { Layout, type Dot } from './layout';
import { FRAGMENT, MAX_GROUPS, VERTEX } from './shader';
import type { ShapeName } from './shapes';

export const GROUP_LOOK: Record<string, { rgb: [number, number, number]; css: string }> = {
  chats: { rgb: [0.36, 0.6, 1], css: '#7fb0ff' },
  facts: { rgb: [1, 0.72, 0.26], css: '#ffd36b' },
  notes: { rgb: [0.2, 0.92, 0.6], css: '#54e3a6' },
  plans: { rgb: [1, 0.34, 0.24], css: '#ff7a66' },
  projects: { rgb: [1, 0.32, 0.68], css: '#ff74bd' },
};
const OTHER = { rgb: [0.25, 0.85, 1] as [number, number, number], css: '#62d9f5' };
export const lookOf = (group: string) => GROUP_LOOK[group] ?? OTHER;

export type Report = { age: number; day: string; playing: boolean; now: Moment };
export type Frame = {
  /** Where the middle of the brain sits, from -1 to 1. */
  x: number; y: number;
  /** Larger is further away. */
  far: number;
  /** Labels stay inside this part of the window, in pixels. */
  left: number; right: number; top: number; bottom: number;
  /** Rings without names, where there is no room for names. */
  quiet?: boolean;
  /** Another screen is in front, so half the pictures per second are enough. */
  behind?: boolean;
};
export type Options = { onReport: (r: Report) => void; onPick: (id: string | null) => void };

const MIST = 7, FOCAL = 2, TAU = Math.PI * 2;
const FONT = '"Geist Variable", "Segoe UI", system-ui, sans-serif';
const TURN: Record<ShapeName, [number, number]> = { brain: [-0.2, 0.1], planet: [0, 0.16], galaxy: [0, 0.75], hole: [0, 0.28] };

const hash = (text: string) => {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  h = Math.imul(h ^ (h >>> 15), 2246822507);
  return ((h ^ (h >>> 13)) >>> 0) / 4294967296;
};
const mixed = (rgb: number[]) => `rgb(${rgb.map((v) => Math.round(110 + v * 145)).join()})`;

export class Scene {
  private readonly gl: WebGLRenderingContext | null;
  private readonly draw: CanvasRenderingContext2D;
  private readonly still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  private uniforms: Record<string, WebGLUniformLocation | null> = {};
  private buffers: Record<string, WebGLBuffer | null> = {};
  private lines: WebGLBuffer | null = null;

  private data: BrainData | null = null;
  private timeline: Timeline | null = null;
  private notes = 0;
  private dots = 0;
  private dotList: Dot[] = [];
  private links = new Map<number, number[]>();
  private index = new Map<string, number>();
  private born = new Float32Array(0);
  /** Moments of the whole history; born differs while new things fly in. */
  private history = new Float32Array(0);
  private layouts = new Map<ShapeName, Layout>();
  private from: Layout | null = null;

  private readonly cam = { yaw: -0.2, pitch: 0.12, dist: 3.75, x: 0, y: 0, z: 0 };
  private readonly to = { ...this.cam };
  private readonly off = { x: 0, y: 0 };
  private frameAt: Frame = { x: 0, y: 0, far: 3.75, left: 0, right: 0, top: 0, bottom: 0 };
  private on: number[] = Array(MAX_GROUPS).fill(1);
  private onNow: number[] = Array(MAX_GROUPS).fill(1);
  private shape: ShapeName = 'brain';
  private morph = 1;
  private age = 1;
  private clock = 0.95;
  private arriving = 0;
  private wantSize = 0.1;
  private grow = 0.1;
  private wantFolds = 0;
  private ripe = 0;
  private solid = 1;
  private calm = 1;
  private playing = false;
  private now: Moment = { notes: 0, links: 0, parts: 0, per: [] };
  private used: number[] = [];
  private flare = 0;
  private searching = 0;
  private searchNow = 0;
  private working = false;
  private low = false;
  private hover = -1;
  private picked = -1;
  private width = 0;
  private height = 0;
  private ratio = 1;
  private time = 0;
  private started = 0;
  private was = performance.now();
  private touched = -9;
  private pointers = new Map<number, [number, number]>();
  private drag: [number, number] | null = null;
  private moved = 0;
  private pinch = 0;
  private request = 0;
  private lost = false;
  private readonly cleanup: (() => void)[] = [];

  constructor(private readonly canvas: HTMLCanvasElement, private readonly over: HTMLCanvasElement, private readonly cortex: Int16Array, private readonly options: Options) {
    this.gl = canvas.getContext('webgl', { alpha: false, antialias: false, powerPreference: 'low-power' });
    this.draw = over.getContext('2d')!;
    this.program();
    this.listen();
    this.resize();
    this.request = requestAnimationFrame(this.frame);
  }

  get supported(): boolean { return this.gl !== null; }

  destroy(): void {
    cancelAnimationFrame(this.request);
    for (const stop of this.cleanup) stop();
    this.gl?.getExtension('WEBGL_lose_context')?.loseContext();
  }

  // What to show ----------------------------------------------------------------------------------

  /** The first call builds the brain. Later calls let new things fly in and take deleted ones away. */
  setData(data: BrainData): void {
    const before = new Set(this.dotList.map((d) => d.key)), first = this.data === null;
    const pickedId = this.idOf(this.picked), usedIds = this.used.map((i) => this.idOf(i));
    this.data = data;
    this.timeline = new Timeline(data, localDay());
    this.build(first ? null : before);
    this.picked = pickedId ? this.index.get(pickedId) ?? -1 : -1;
    this.hover = -1;
    this.used = usedIds.map((id) => (id ? this.index.get(id) : undefined)).filter((i): i is number => i !== undefined);
    if (!this.playing) this.setAge(1);
    if (first) {
      this.grow = this.wantSize;
      this.ripe = this.wantFolds;
      this.home();
      Object.assign(this.cam, this.to);
    }
  }

  setAge(age: number): void {
    const line = this.timeline;
    if (!line) return;
    const near = this.zoomed(this.to.dist) && !this.playing;
    this.age = Math.max(0, Math.min(1, age));
    this.now = line.at(this.age);
    if (this.age < 1) {
      if (this.born !== this.history) {
        this.born = this.history;
        this.arriving = 0;
        this.fill('born', this.born);
      }
      this.clock = this.age * 0.9;
    } else if (this.arriving <= 0) this.clock = this.born === this.history ? 0.95 : 1.2;
    const v = volume(this.now);
    this.wantSize = size(v);
    this.wantFolds = folds(v);
    if (!near) this.to.dist = this.base();
    this.options.onReport({ age: this.age, day: line.dayAt(this.age), playing: this.playing, now: this.now });
  }

  play(): void {
    if (!this.timeline || this.still) return;
    this.arriving = 0;
    this.picked = -1;
    this.playing = true;
    this.home();
    this.setAge(this.age >= 1 ? 0 : this.age);
  }

  pause(): void {
    if (!this.playing) return;
    this.playing = false;
    this.setAge(this.age);
  }

  show(groups: Record<string, boolean>): void {
    this.data?.groups.forEach((g, i) => { this.on[i] = groups[g.id] === false ? 0 : 1; });
  }

  setShape(shape: ShapeName): void {
    if (shape === this.shape) return;
    this.from = this.layouts.get(this.shape) ?? null;
    this.shape = shape;
    this.morph = this.still || !this.from ? 1 : 0;
    this.picked = this.hover = -1;
    this.home();
    [this.to.yaw, this.to.pitch] = [shape === 'brain' ? TURN.brain[0] : this.to.yaw, TURN[shape][1]];
    this.upload();
  }

  setFrame(frame: Frame): void {
    const near = this.zoomed(this.to.dist);
    this.frameAt = frame;
    if (!near) this.to.dist = this.base();
    if (!this.started) [this.off.x, this.off.y] = [frame.x, frame.y];
  }

  /** searching: a wave of light runs through. used: these notes flare up. working: leave the graphics card to the model. */
  setWork(work: { searching: boolean; used: string[]; working: boolean }): void {
    this.searching = work.searching ? 1 : 0;
    this.used = work.used.map((id) => this.index.get(id)).filter((i): i is number => i !== undefined);
    this.working = work.working;
  }

  setLow(low: boolean): void {
    if (this.low === low) return;
    this.low = low;
    this.resize();
    if (this.data) this.build(null);
  }

  pick(id: string | null): void {
    const i = id ? this.index.get(id) ?? -1 : -1;
    this.picked = i;
    if (i < 0) this.home();
    else this.fly(this.at(i), this.nearFrom() * 0.6);
  }

  /** For tests: what is on screen right now. */
  state() {
    return { age: this.age, dots: this.dots, notes: this.notes, links: this.shownLinks(), grow: this.grow, shape: this.shape, morph: this.morph, zoomed: this.zoomed(this.cam.dist), used: this.used.length, playing: this.playing };
  }
  /** For tests: where a note is in the window. */
  where(id: string): [number, number] | null {
    const i = this.index.get(id), s = i === undefined ? null : this.project(this.at(i));
    return s ? [s[0], s[1]] : null;
  }

  // Dots ------------------------------------------------------------------------------------------

  private idOf(i: number): string | null { return i >= 0 ? this.data?.nodes[i]?.id ?? null : null; }

  private build(before: Set<string> | null): void {
    const data = this.data!, line = this.timeline!;
    const groups = new Map(data.groups.map((g, i) => [g.id, Math.min(i, MAX_GROUPS - 1)]));
    const dots: Dot[] = data.nodes.map((n) => ({ key: n.id, group: groups.get(n.group) ?? 0 }));
    const kind: number[] = dots.map(() => 1), moments: number[] = Array.from(line.born);
    this.notes = dots.length;
    this.index = new Map(data.nodes.map((n, i) => [n.id, i]));

    // One dot per paragraph until there are more than the screen can show.
    const small = this.width < 760, most = Math.max(2000, (small ? 17_000 : 38_000) / (this.low ? 4 : 1) - this.notes);
    const all = line.parts.reduce((sum, p) => sum + p.count, 0), share = Math.min(1, most / Math.max(1, all));
    const made = new Map<number, number>();
    for (const p of line.parts) {
      const exact = p.count * share, id = data.nodes[p.node].id;
      const n = Math.floor(exact) + (hash(`${id}@${p.at}`) < exact % 1 ? 1 : 0);
      for (let k = 0; k < n; k++) {
        const nth = made.get(p.node) ?? 0;
        made.set(p.node, nth + 1);
        dots.push({ key: `${id}/${nth}`, group: dots[p.node].group });
        kind.push(0);
        moments.push(p.at);
      }
    }
    // Soft mist in the colour of each region; it comes with the region's first note.
    const solid = dots.length;
    data.groups.forEach((g, i) => {
      const own = [...this.data!.nodes.keys()].filter((n) => dots[n].group === i);
      if (!own.length || i >= MAX_GROUPS) return;
      const first = own.reduce((low, n) => Math.min(low, line.born[n]), 1);
      for (let k = 0; k < Math.min(MIST, own.length); k++) {
        dots.push({ key: `${g.id}~${k}`, group: i });
        kind.push(2);
        moments.push(Math.min(0.99, first + 0.02));
      }
    });

    this.links = new Map();
    const join = (a: number, b: number) => { const l = this.links.get(a); if (l) l.push(b); else this.links.set(a, [b]); };
    for (const { a, b } of line.links) { join(a, b); join(b, a); }
    this.dotList = dots;
    this.dots = dots.length;

    const fresh = before ? dots.map((d, i) => i < solid && !before.has(d.key)) : null;
    const some = fresh?.some(Boolean) ?? false;
    this.arriving = some && !this.still ? 1 : 0;
    if (this.arriving) this.clock = 0.95;
    this.history = Float32Array.from(moments, (m) => m * 0.9);
    this.born = this.arriving ? this.history.map((m, i) => (fresh![i] ? 1 + hash(dots[i].key) * 0.05 : m)) : this.history;

    for (const layout of this.layouts.values()) layout.place(dots, data.groups.length, this.notes, this.links);
    this.from = null;
    this.morph = 1;
    this.upload(kind);
  }

  private layout(shape: ShapeName): Layout {
    let layout = this.layouts.get(shape);
    if (!layout) {
      layout = new Layout(shape, this.cortex);
      layout.place(this.dotList, this.data!.groups.length, this.notes, this.links);
      this.layouts.set(shape, layout);
    }
    return layout;
  }

  private kinds: number[] = [];

  private program(): void {
    const gl = this.gl;
    if (!gl) return;
    const program = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
      const shader = gl.createShader(type)!;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(shader) ?? 'shader');
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(gl.getProgramInfoLog(program) ?? 'program');
    gl.useProgram(program);
    this.uniforms = {};
    for (const name of ['t', 'time', 'focal', 'aspect', 'dist', 'sweep', 'px', 'line', 'reveal', 'solid', 'clock', 'grow', 'ripe', 'calm', 'searching', 'rot', 'off', 'target', 'on']) {
      this.uniforms[name] = gl.getUniformLocation(program, name);
    }
    this.buffers = {};
    for (const [name, count] of [['a', 3], ['b', 3], ['sm', 3], ['col', 3], ['born', 1], ['look', 4]] as const) {
      const where = gl.getAttribLocation(program, name);
      this.buffers[name] = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, this.buffers[name]);
      gl.enableVertexAttribArray(where);
      gl.vertexAttribPointer(where, count, gl.FLOAT, false, 0, 0);
    }
    this.lines = gl.createBuffer();
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    gl.clearColor(0, 0, 0, 1);
  }

  private fill(name: string, data: Float32Array): void {
    if (!this.gl || this.lost) return;
    this.gl.bindBuffer(this.gl.ARRAY_BUFFER, this.buffers[name]);
    this.gl.bufferData(this.gl.ARRAY_BUFFER, data, this.gl.DYNAMIC_DRAW);
  }

  private upload(kinds?: number[]): void {
    if (kinds) this.kinds = kinds;
    const layout = this.layout(this.shape), gl = this.gl;
    if (!gl || this.lost) return;
    const part = (l: Layout, start: number) => {
      const out = new Float32Array(this.dots * 3);
      for (let i = 0; i < this.dots; i++) for (let k = 0; k < 3; k++) out[i * 3 + k] = l.points[i * 6 + start + k];
      return out;
    };
    this.fill('a', part(this.from ?? layout, 0));
    this.fill('b', part(layout, 0));
    this.fill('sm', part(layout, 3));
    if (!kinds) return;
    // Few dots are drawn stronger, so a young brain is small but not faint.
    const strong = Math.max(1, Math.min(1.8, (24_000 / Math.max(1, this.dots)) ** 0.33));
    const color = new Float32Array(this.dots * 3), look = new Float32Array(this.dots * 4);
    this.dotList.forEach((d, i) => {
      const r = hash(d.key), r2 = hash(d.key + '#'), shade = 0.75 + r2 * 0.35;
      lookOf(this.data!.groups[d.group].id).rgb.forEach((v, k) => { color[i * 3 + k] = v * shade; });
      // A note with many links is a bigger dot.
      const weight = Math.min(1, (this.links.get(i)?.length ?? 0) / 12), kind = this.kinds[i];
      look.set([kind === 2 ? 900 + r * 350 : kind ? 24 + Math.max(r2 ** 5 * 0.4, weight) * 46 : (8 + r * 6) * strong, kind, r, d.group], i * 4);
    });
    this.fill('col', color);
    this.fill('look', look);
    this.fill('born', this.born);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.lines);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, Uint16Array.from(this.timeline!.links.flatMap((l) => [l.a, l.b])), gl.STATIC_DRAW);
  }

  private shownLinks(): number {
    const links = this.timeline?.links ?? [];
    let low = 0, high = links.length;
    while (low < high) {
      const mid = (low + high) >> 1;
      if (links[mid].at <= this.age) low = mid + 1;
      else high = mid;
    }
    return low;
  }

  // Camera ----------------------------------------------------------------------------------------

  private base(): number { return this.frameAt.far * (this.shape === 'brain' ? 1 : 1.2) * (0.5 + 0.5 * Math.min(1.4, this.wantSize)); }
  private nearFrom(): number { return this.base() * 0.66; }
  private zoomed(dist: number): boolean { return dist < this.nearFrom(); }
  private home(): void { Object.assign(this.to, { x: 0, y: 0, z: 0, dist: this.base() }); }
  private fly(p: number[], dist: number): void { Object.assign(this.to, { x: p[0], y: p[1], z: p[2], dist }); this.touched = this.time; }

  private zoom(k: number): void {
    this.to.dist = Math.max(this.base() * 0.18, Math.min(this.base() * 2.2, this.to.dist * k));
    if (this.to.dist > this.base() * 0.8) { this.to.x *= 0.6; this.to.y *= 0.6; this.to.z *= 0.6; }
    this.touched = this.time;
  }

  private place(p: ArrayLike<number>, at = 0): number[] {
    const young = this.shape === 'brain' ? 1 - this.ripe : 0;
    return [0, 1, 2].map((k) => (p[at + k] * (1 - young) + p[at + 3 + k] * young) * this.grow);
  }
  private at(i: number): number[] { return this.place(this.layout(this.shape).points, i * 6); }

  /** Window position, distance and depth of a point. */
  private project(p: number[]): [number, number, number, number] | null {
    const c = this.cam, x = p[0] - c.x, y = p[1] - c.y, z = p[2] - c.z;
    const X = x * Math.cos(c.yaw) + z * Math.sin(c.yaw), Z = -x * Math.sin(c.yaw) + z * Math.cos(c.yaw);
    const Y = y * Math.cos(c.pitch) - Z * Math.sin(c.pitch), Q = y * Math.sin(c.pitch) + Z * Math.cos(c.pitch), d = c.dist - Q;
    if (d < 0.1) return null;
    return [(1 + (X * FOCAL) / (this.width / this.height) / d + this.off.x) * this.width / 2, (1 - (Y * FOCAL) / d - this.off.y) * this.height / 2, d, Q];
  }

  private nearest(x: number, y: number, reach: number): number {
    let best = reach, found = -1;
    for (let i = 0; i < this.notes; i++) {
      if (!this.on[this.dotList[i].group] || this.timeline!.born[i] > this.age) continue;
      const s = this.project(this.at(i));
      if (!s || s[3] < -0.35 * this.grow) continue;
      const d = Math.hypot(s[0] - x, s[1] - y);
      if (d < best) [best, found] = [d, i];
    }
    return found;
  }

  // Input -----------------------------------------------------------------------------------------

  private listen(): void {
    const add = <K extends keyof HTMLElementEventMap>(name: K, run: (e: HTMLElementEventMap[K]) => void, options?: AddEventListenerOptions) => {
      this.canvas.addEventListener(name, run as EventListener, options);
      this.cleanup.push(() => this.canvas.removeEventListener(name, run as EventListener));
    };
    add('pointerdown', (e) => {
      this.canvas.setPointerCapture(e.pointerId);
      this.pointers.set(e.pointerId, [e.clientX, e.clientY]);
      this.drag = [e.clientX, e.clientY];
      this.moved = this.pinch = 0;
    });
    add('pointermove', (e) => {
      if (!this.drag) {
        this.hover = e.pointerType === 'mouse' ? this.nearest(e.clientX, e.clientY, 16) : -1;
        this.canvas.style.cursor = this.hover >= 0 ? 'pointer' : '';
        return;
      }
      this.pointers.set(e.pointerId, [e.clientX, e.clientY]);
      this.touched = this.time;
      if (this.pointers.size > 1) {
        const [a, b] = [...this.pointers.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
        if (this.pinch && d) this.zoom(this.pinch / d);
        this.pinch = d;
        this.moved = 99;
        return;
      }
      const dx = e.clientX - this.drag[0], dy = e.clientY - this.drag[1];
      this.moved += Math.abs(dx) + Math.abs(dy);
      this.to.yaw += dx * 0.006;
      this.to.pitch = Math.max(-1.4, Math.min(1.4, this.to.pitch + dy * 0.005));
      this.drag = [e.clientX, e.clientY];
    });
    const up = (e: PointerEvent) => {
      this.pointers.delete(e.pointerId);
      if (e.type === 'pointerup' && this.moved < 6 && this.drag) {
        const i = this.nearest(e.clientX, e.clientY, e.pointerType === 'mouse' ? 16 : 26);
        this.picked = i;
        if (i >= 0) this.fly(this.at(i), this.nearFrom() * 0.6);
        else if (this.zoomed(this.cam.dist)) this.home();
        this.options.onPick(this.idOf(i));
      }
      this.drag = this.pointers.size ? [...this.pointers.values()][0] : null;
    };
    add('pointerup', up);
    add('pointercancel', up);
    add('pointerleave', () => { this.hover = -1; });
    add('wheel', (e) => {
      e.preventDefault();
      if (e.deltaY < 0 && this.hover >= 0) {
        const p = this.at(this.hover);
        this.to.x += (p[0] - this.to.x) * 0.35;
        this.to.y += (p[1] - this.to.y) * 0.35;
        this.to.z += (p[2] - this.to.z) * 0.35;
      }
      this.zoom(Math.exp(e.deltaY * 0.0012));
    }, { passive: false });
    // The model can push the picture off the graphics card. Everything is set up again when it comes back.
    add('webglcontextlost' as keyof HTMLElementEventMap, (e) => { e.preventDefault(); this.lost = true; });
    add('webglcontextrestored' as keyof HTMLElementEventMap, () => {
      this.lost = false;
      this.program();
      this.resize();
      if (this.data) this.upload(this.kinds);
    });
    const resize = () => this.resize();
    addEventListener('resize', resize);
    this.cleanup.push(() => removeEventListener('resize', resize));
  }

  private resize(): void {
    this.width = innerWidth;
    this.height = innerHeight;
    this.ratio = this.low ? 1 : Math.min(devicePixelRatio || 1, this.width < 760 ? 2 : 1.5);
    for (const c of [this.canvas, this.over]) {
      c.width = Math.round(this.width * this.ratio);
      c.height = Math.round(this.height * this.ratio);
    }
    this.gl?.viewport(0, 0, this.canvas.width, this.canvas.height);
  }

  // Every frame -----------------------------------------------------------------------------------

  private frame = (now: number): void => {
    this.request = requestAnimationFrame(this.frame);
    if (document.hidden) { this.was = now; return; }
    const resting = this.frameAt.behind && Math.abs(this.off.x - this.frameAt.x) + Math.abs(this.off.y - this.frameAt.y) < 0.01;
    if ((this.working || this.low || resting) && now - this.was < 31) return;
    const real = Math.min(0.5, (now - this.was) / 1000), dt = Math.min(0.1, real);
    this.was = now;
    this.time += this.still ? 0 : dt;
    this.started += dt;
    const e = this.still ? 1 : 1 - Math.exp(-dt * 3.2);
    const { cam, to, off } = this;

    if (!this.still && !this.drag && this.time - this.touched > 2.5 && !this.zoomed(cam.dist)) {
      if (this.shape === 'brain') {
        const aim = (this.width < 760 ? 0 : -0.1) + Math.sin(this.time * 0.22) * 0.42;
        to.yaw += (aim - to.yaw) * Math.min(1, dt * 0.5);
      } else to.yaw += dt * 0.1;
    }
    for (const k of Object.keys(cam) as (keyof typeof cam)[]) cam[k] += (to[k] - cam[k]) * e;
    off.x += (this.frameAt.x - off.x) * e;
    off.y += (this.frameAt.y - off.y) * e;
    this.on.forEach((v, i) => { this.onNow[i] += (v - this.onNow[i]) * e; });
    this.morph = Math.min(1, this.morph + dt / 2.1);
    if (this.playing) {
      this.setAge(Math.min(1, this.age + real / 11));
      [this.grow, this.ripe] = [this.wantSize, this.wantFolds];
      if (this.age >= 1) this.pause();
    } else {
      this.grow += (this.wantSize - this.grow) * e;
      this.ripe += (this.wantFolds - this.ripe) * e;
    }
    if (this.arriving > 0 && this.age >= 1 && !this.playing) {
      this.arriving -= dt / 3;
      this.clock = 1.2 - 0.25 * Math.max(0, this.arriving);
    }
    const lively = this.playing || this.arriving > 0;
    this.calm = lively ? 0 : this.calm + (1 - this.calm) * (this.still ? 1 : Math.min(1, dt * 4));
    this.flare += ((this.used.length ? 1 : 0) - this.flare) * e;
    this.searchNow += (this.searching - this.searchNow) * e;
    this.solid += ((this.shape === 'brain' ? 1 : 0) - this.solid) * e;
    this.paint();
    if (this.data) this.label();
  };

  private paint(): void {
    const gl = this.gl, u = this.uniforms;
    if (!gl || this.lost) return;
    gl.clear(gl.COLOR_BUFFER_BIT);
    if (!this.dots) return;
    const set = (name: string, v: number) => gl.uniform1f(u[name], v);
    set('t', this.morph); set('time', this.time); set('focal', FOCAL); set('aspect', this.width / this.height); set('dist', this.cam.dist);
    set('sweep', -1.5 + ((this.time * 0.55) % 1) * 3); set('searching', this.still ? 0 : this.searchNow); set('px', (this.height * this.ratio) / 900);
    set('reveal', this.still ? 1 : Math.min(1, this.started / 1.2)); set('solid', this.solid); set('clock', this.clock);
    set('grow', this.grow); set('ripe', this.ripe); set('calm', this.calm);
    gl.uniform2f(u.rot, this.cam.yaw, this.cam.pitch);
    gl.uniform2f(u.off, this.off.x, this.off.y);
    gl.uniform3f(u.target, this.cam.x, this.cam.y, this.cam.z);
    gl.uniform1fv(u.on, this.onNow);
    set('line', 1);
    const links = this.shownLinks();
    if (links) gl.drawElements(gl.LINES, links * 2, gl.UNSIGNED_SHORT, 0);
    set('line', 0);
    gl.drawArrays(gl.POINTS, 0, this.dots);
  }

  // Labels ----------------------------------------------------------------------------------------

  private tag(x: number, y: number, text: string, sub: string, color: string, alpha: number, side: number): number {
    const d = this.draw;
    if (text.length > 42) text = text.slice(0, 40).trimEnd() + '…';
    d.globalAlpha = alpha;
    d.font = `400 13px ${FONT}`;
    let w = sub ? d.measureText(sub).width : 0;
    d.font = `500 14px ${FONT}`;
    w = Math.max(w, d.measureText(text).width);
    d.textAlign = side > 0 ? 'left' : 'right';
    d.fillStyle = 'rgba(0,0,0,.62)';
    d.fillRect(side > 0 ? x - 3 : x - w - 3, y - 20, w + 6, sub ? 39 : 20);
    d.fillStyle = '#fff';
    d.fillText(text, x, y - 5);
    if (sub) {
      d.font = `400 13px ${FONT}`;
      d.fillStyle = color;
      d.fillText(sub, x, y + 13);
    }
    return w;
  }

  private label(): void {
    const d = this.draw, data = this.data!, area = this.frameAt, small = this.width < 760;
    d.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    d.clearRect(0, 0, this.width, this.height);
    d.lineWidth = 1;
    const settled = this.morph > 0.93 ? Math.min(1, (this.morph - 0.93) * 15) : 0;
    if (!settled) return;
    const close = this.zoomed(this.cam.dist), midX = (1 + this.off.x) * this.width / 2, midY = (1 - this.off.y) * this.height / 2;
    const inside = (x: number, y: number) => x > area.left && x < area.right && y > area.top && y < area.bottom;
    if (close) this.noteNames(settled, midX, midY, small, inside);
    else {
      const points = this.layout(this.shape).hubs.map((hub, g) => ({ g, s: hub && this.now.per[g] ? this.project(this.place(hub)) : null }));
      for (const side of [-1, 1]) {
        let last = -99;
        points.filter((o) => o.s && (o.s[0] >= midX ? 1 : -1) === side).sort((a, b) => a.s![1] - b.s![1]).forEach(({ g, s }) => {
          const [x, y] = s!, group = data.groups[g], color = mixed(lookOf(group.id).rgb);
          const alpha = settled * (this.on[g] ? 1 : 0.3) * (1 - 0.65 * this.searchNow) * Math.max(0, 1 - this.flare * 1.15);
          let ly = Math.max(last + 48, y + (y < midY ? -34 : 34));
          if (alpha < 0.02 || !inside(x, ly)) return;
          last = ly;
          if (area.quiet) d.globalAlpha = alpha;
          else {
            const reach = small ? 20 : 46;
            d.font = `500 14px ${FONT}`;
            const room = d.measureText(group.name).width + 8;
            const end = side > 0 ? Math.min(x + reach, area.right - room) : Math.max(x - reach, area.left + room);
            const w = this.tag(end + side * 4, ly, group.name, small ? '' : this.now.per[g].toLocaleString('en-GB'), color, alpha, side);
            d.strokeStyle = 'rgba(255,255,255,.75)';
            d.beginPath();
            d.moveTo(x + side * 8, y + (ly - y) * 0.25);
            d.lineTo(x + (end - x) * 0.6, ly);
            d.lineTo(end + side * (w + 4), ly);
            d.stroke();
          }
          d.strokeStyle = color; d.fillStyle = '#000'; d.lineWidth = 2;
          d.beginPath(); d.arc(x, y, small ? 5 : 7, 0, TAU); d.fill(); d.stroke();
          d.lineWidth = 1; d.fillStyle = color;
          d.beginPath(); d.arc(x, y, 2.4, 0, TAU); d.fill();
        });
      }
    }
    if (this.flare > 0.01) this.usedNotes(settled, inside);
    const at = this.picked >= 0 ? this.picked : this.hover;
    if (at >= 0 && at < this.notes) {
      const s = this.project(this.at(at)), node = data.nodes[at];
      if (s) {
        d.globalAlpha = 1; d.strokeStyle = '#fff';
        d.beginPath(); d.arc(s[0], s[1], 9, 0, TAU); d.stroke();
        const side = s[0] > this.width - 260 ? -1 : 1;
        d.beginPath(); d.moveTo(s[0] + side * 7, s[1] - 7); d.lineTo(s[0] + side * 24, s[1] - 24); d.stroke();
        const group = data.groups[this.dotList[at].group];
        this.tag(s[0] + side * 28, s[1] - 24, node.title, group.name, mixed(lookOf(group.id).rgb), 1, side);
      }
    }
    d.globalAlpha = 1;
  }

  private noteNames(settled: number, midX: number, midY: number, small: boolean, inside: (x: number, y: number) => boolean): void {
    const near: [number, number, [number, number, number, number]][] = [];
    for (let i = 0; i < this.notes; i++) {
      if (!this.on[this.dotList[i].group] || this.timeline!.born[i] > this.age || i === this.picked || this.used.includes(i)) continue;
      const s = this.project(this.at(i));
      if (s && inside(s[0], s[1]) && Math.abs(s[2] - this.cam.dist) < this.cam.dist * 0.5) {
        near.push([Math.abs(s[2] - this.cam.dist) * 300 + Math.hypot(s[0] - midX, s[1] - midY) * 0.5, i, s]);
      }
    }
    near.sort((a, b) => a[0] - b[0]);
    const taken = this.used.map((i) => this.project(this.at(i))).filter((s) => s !== null), had = taken.length, d = this.draw;
    for (const [, i, s] of near.slice(0, 60)) {
      if (taken.length - had > (small ? 7 : 15)) break;
      if (taken.some((b) => Math.abs(b[0] - s[0]) < 190 && Math.abs(b[1] - s[1]) < 26)) continue;
      taken.push(s);
      const alpha = 0.9 * settled * Math.min(1, ((this.nearFrom() - this.cam.dist) / this.base()) * 8);
      d.globalAlpha = Math.max(0, alpha); d.strokeStyle = 'rgba(255,255,255,.4)';
      d.beginPath(); d.moveTo(s[0] + 4, s[1] - 4); d.lineTo(s[0] + 14, s[1] - 13); d.stroke();
      this.tag(s[0] + 16, s[1] - 6, this.data!.nodes[i].title, '', '#fff', Math.max(0, alpha), 1);
    }
  }

  private usedNotes(settled: number, inside: (x: number, y: number) => boolean): void {
    const d = this.draw;
    this.used.forEach((i, k) => {
      const group = this.dotList[i].group, s = this.project(this.at(i));
      if (!this.on[group] || !s || !inside(s[0], s[1])) return;
      const [x, y] = s, color = mixed(lookOf(this.data!.groups[group].id).rgb), pulse = this.still ? 0.4 : (this.time * 0.9 + k * 0.33) % 1;
      const glow = d.createRadialGradient(x, y, 0, x, y, 46);
      glow.addColorStop(0, color);
      glow.addColorStop(1, 'transparent');
      d.globalCompositeOperation = 'lighter'; d.globalAlpha = this.flare * 0.6 * settled; d.fillStyle = glow;
      d.fillRect(x - 46, y - 46, 92, 92);
      d.globalCompositeOperation = 'source-over'; d.strokeStyle = '#fff'; d.globalAlpha = this.flare * (1 - pulse) * 0.8;
      d.beginPath(); d.arc(x, y, 8 + pulse * 26, 0, TAU); d.stroke();
      if (this.width >= 760 && k < 6) this.tag(x - 16, y + 6, this.data!.nodes[i].title, '', '#fff', this.flare * settled, -1);
    });
  }
}
