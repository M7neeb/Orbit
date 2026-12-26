/** The living brains: draws the dots, moves the camera, labels things and reports what was tapped. */
import { folds, localDay, size, Timeline, volume, type BrainData, type Moment } from './growth';
import { Layout, type Dot } from './layout';
import { colorOf, regionLooks, type Look } from './looks';
import { FRAGMENT, MAX_BODIES, MAX_GROUPS, SPARK_FRAGMENT, SPARK_VERTEX, VERTEX } from './shader';
import type { ShapeName } from './shapes';
import { among, arrange, placeAt, REACH, type Space } from './space';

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
export type Options = { onReport: (r: Report) => void; onPick: (id: string | null) => void; onEnter: (body: string | null) => void; onMoved: (away: boolean) => void };

const MIST = 7, FOCAL = 2, TAU = Math.PI * 2;
const FONT = '"Geist Variable", "Segoe UI", system-ui, sans-serif';
const TURN: Record<ShapeName, [number, number]> = { brain: [-0.2, 0.1], planet: [0, 0.16], galaxy: [0, 0.75], hole: [0, 0.28] };

const hash = (text: string) => {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  h = Math.imul(h ^ (h >>> 15), 2246822507);
  return ((h ^ (h >>> 13)) >>> 0) / 4294967296;
};
/** One brain in the picture. */
type Ball = {
  id: string; name: string; look: Look; shape: ShapeName;
  layout: Layout; from: Layout | null; morph: number;
  /** Its dots by their number in the whole picture, notes first. */
  dots: number[]; groups: number[];
  wantSize: number; grow: number; wantFolds: number; ripe: number; solid: number; act: number;
  at: [number, number, number]; depth: number;
};
type Spark = { link: number; at: number; speed: number; back: boolean };
const SPARKS = 70, STARS = 700, NAMED = 14;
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
  /** Places of all dots, three numbers each: before and after a change of shape, in the young brain, and of the note they belong to. */
  private balls: Ball[] = [];
  private ballOf = new Uint8Array(0);
  private inBall = new Int32Array(0);
  private kept = new Map<string, Layout>();
  private looks: Look[] = [];
  private space: Space = { spots: [], ring: 0, reach: 1 };
  /** The brain that is open, or null for all of them. */
  private open: string | null = null;
  private turned = 0;
  private swing = 0;
  private alone = 1;
  private anchor = [0, 0, 0];
  private overBall = -1;
  private hot = new Float32Array(0);
  private found: number[] | null = null;
  private seek = 0;
  private wantSeek = 0;
  private close = 0;
  private mouse: [number, number] = [9, 9];
  private poke = 0;
  private wantPoke = 0;
  private ripple = [0, 0, 0, 9];
  private sparks: Spark[] = [];
  private program1: WebGLProgram | null = null;
  private program2: WebGLProgram | null = null;
  private uniforms2: Record<string, WebGLUniformLocation | null> = {};
  private stars: WebGLBuffer | null = null;
  private sparkBuffer: WebGLBuffer | null = null;

  private readonly cam = { yaw: -0.2, pitch: 0.12, dist: 3.75, x: 0, y: 0, z: 0 };
  private readonly to = { ...this.cam };
  private readonly off = { x: 0, y: 0 };
  private frameAt: Frame = { x: 0, y: 0, far: 3.75, left: 0, right: 0, top: 0, bottom: 0 };
  private on: number[] = Array(MAX_GROUPS).fill(1);
  private onNow: number[] = Array(MAX_GROUPS).fill(1);
  private age = 1;
  private clock = 0.95;
  private arriving = 0;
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
  private second = false;
  private away = false;
  private flareUntil = 0;
  private middle: [number, number] | null = null;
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
    const before = new Set(this.dotList.map((d) => d.key)), first = this.data === null, shape = this.ball?.shape;
    const pickedId = this.idOf(this.picked), foundIds = this.found?.map((i) => this.idOf(i)), usedIds = this.used.map((i) => this.idOf(i));
    this.data = data;
    this.timeline = new Timeline(data, localDay());
    this.looks = regionLooks(data);
    if (this.open !== null && !data.bodies.some((b) => b.id === this.open)) this.open = null;
    this.build(first ? null : before);
    this.picked = pickedId ? this.index.get(pickedId) ?? -1 : -1;
    this.hover = -1;
    this.found = foundIds ? foundIds.map((id) => (id ? this.index.get(id) : undefined)).filter((i): i is number => i !== undefined) : null;
    this.used = usedIds.map((id) => (id ? this.index.get(id) : undefined)).filter((i): i is number => i !== undefined);
    if (!this.playing) this.setAge(1);
    if (first) {
      for (const b of this.balls) [b.grow, b.ripe] = [this.drawn(b), b.wantFolds];
      this.alone = this.focus < 0 ? 0 : 1;
      [this.to.yaw, this.to.pitch] = this.facing();
      this.home();
      Object.assign(this.cam, this.to);
    }
    if (this.ball && !first && shape !== this.ball.shape) {
      [this.to.yaw, this.to.pitch] = this.facing();
      this.home();
    }
    this.light();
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
    const each = line.bodiesAt(this.age);
    this.balls.forEach((b, i) => {
      const v = volume(each[i]);
      b.wantSize = size(v);
      b.wantFolds = folds(v);
    });
    if (this.focus >= 0 && this.balls.length > 1) this.now = { ...this.now, ...each[this.focus] };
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

  /** Flies into a brain, or back out to all of them. */
  enter(id: string | null): void {
    if (id === this.open) return;
    this.open = id;
    this.picked = this.hover = this.overBall = -1;
    this.found = null;
    this.light();
    [this.to.yaw, this.to.pitch] = this.facing();
    this.home();
    this.touched = this.time;
    const f = this.focus;
    if (f >= 0) this.ripple = [...this.balls[f].at, 0];
    if (this.data) this.setAge(this.age);
  }

  /** The number of the brain the camera is at. With only one there is nothing to choose. */
  private get focus(): number { return this.balls.length === 1 ? 0 : this.open === null ? -1 : this.balls.findIndex((b) => b.id === this.open); }
  private get ball(): Ball | null { return this.balls[this.focus] ?? null; }
  private facing(): [number, number] { return this.ball ? TURN[this.ball.shape] : [0, 0.6]; }
  /** How big a brain is drawn. Among others every shape takes the same room. */
  private drawn(b: Ball): number { return this.focus >= 0 ? b.wantSize : (among(b.wantSize) * 1.1) / REACH[b.shape]; }

  /** These notes light up and everything else steps back. Null ends it. */
  find(ids: string[] | null): void {
    this.found = ids && ids.map((id) => this.index.get(id)).filter((i): i is number => i !== undefined);
    this.light();
  }

  /** What is lit: the note that is picked or pointed at with its links, or what was searched for. */
  private light(): void {
    const at = this.picked >= 0 ? this.picked : this.focus >= 0 && !this.found ? this.hover : -1;
    const lit = at >= 0 ? [at, ...(this.links.get(at) ?? [])] : this.found;
    this.wantSeek = !lit ? 0 : this.picked >= 0 || this.found ? 1 : 0.6;
    if (!lit) return;
    this.hot.fill(0);
    for (const i of lit) this.hot[i] = 1;
    this.fill('hot', this.hot);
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
    // The notes behind an answer shine while it is written and a while after it, not for ever.
    if (work.working) this.flareUntil = Infinity;
    else if (this.working) this.flareUntil = this.started + 9;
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
    if (i >= 0 && this.balls[this.ballOf[i]].id !== this.open && this.balls.length > 1) {
      this.enter(this.balls[this.ballOf[i]].id);
      this.options.onEnter(this.open);
    }
    this.choose(i);
  }

  private choose(i: number): void {
    this.picked = i;
    this.light();
    if (i < 0) { this.home(); return; }
    this.fly(this.at(i), this.nearFrom() * 0.6);
    this.ripple = [...this.at(i), 0];
  }

  /** For tests: what is on screen right now. */
  state() {
    const b = this.ball ?? this.balls[0];
    return { age: this.age, dots: this.dots, notes: this.notes, links: this.shownLinks(), grow: b?.grow ?? 0, shape: b?.shape ?? 'brain', morph: b?.morph ?? 1, zoomed: this.zoomed(this.cam.dist), used: this.used.length, playing: this.playing,
      bodies: this.balls.length, open: this.ball?.id ?? null, lit: this.wantSeek ? this.hot.reduce((sum, v) => sum + v, 0) : 0 };
  }
  /** For tests: where a brain is in the window. */
  whereBody(id: string): [number, number] | null {
    const b = this.balls.find((o) => o.id === id), s = b ? this.project(b.at) : null;
    return s ? [s[0], s[1]] : null;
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
    const kind: number[] = dots.map(() => 1), roots = dots.map((_, i) => i), moments: number[] = Array.from(line.born);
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
        roots.push(p.node);
        moments.push(p.at);
      }
    }
    // Soft mist in the colour of each region; it comes with the region's first note.
    const solid = dots.length;
    const members: number[][] = data.groups.map(() => []);
    for (let n = 0; n < this.notes; n++) members[dots[n].group].push(n);
    data.groups.forEach((g, i) => {
      const own = members[i];
      if (!own?.length || i >= MAX_GROUPS) return;
      const first = own.reduce((low, n) => Math.min(low, line.born[n]), 1);
      for (let k = 0; k < Math.min(MIST, own.length); k++) {
        dots.push({ key: `${g.id}~${k}`, group: i });
        kind.push(2);
        roots.push(dots.length - 1);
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

    this.roots = roots;
    this.hot = new Float32Array(this.dots);
    this.settle();
    this.upload(kind);
  }

  private roots: number[] = [];

  /** Gives every brain its own dots, its shape and its place among the others. */
  private settle(): void {
    const data = this.data!, bodies = data.bodies.slice(0, MAX_BODIES), old = new Map(this.balls.map((b) => [b.id, b]));
    const number = new Map(bodies.map((b, i) => [b.id, i])), home = data.groups.map((g) => number.get(g.body) ?? 0);
    const dots: number[][] = bodies.map(() => []);
    this.ballOf = new Uint8Array(this.dots);
    this.inBall = new Int32Array(this.dots);
    this.dotList.forEach((d, i) => {
      const b = this.ballOf[i] = home[d.group];
      this.inBall[i] = dots[b].push(i) - 1;
    });
    const layouts = new Map<string, Layout>();
    this.balls = bodies.map((b, n): Ball => {
      const groups = data.groups.map((_, g) => g).filter((g) => home[g] === n), slot = new Map(groups.map((g, i) => [g, i]));
      const own: Dot[] = dots[n].map((i) => ({ key: this.dotList[i].key, group: slot.get(this.dotList[i].group)! }));
      const notes = dots[n].filter((i) => i < this.notes).length, links = new Map<number, number[]>();
      for (let i = 0; i < notes; i++) {
        const near = this.links.get(dots[n][i])?.filter((j) => this.ballOf[j] === n);
        if (near?.length) links.set(i, near.map((j) => this.inBall[j]));
      }
      const was = old.get(b.id), place = (shape: ShapeName) => {
        const key = `${b.id} ${shape}`, layout = this.kept.get(key) ?? new Layout(shape, this.cortex);
        layout.place(own, groups.length, notes, links);
        layouts.set(key, layout);
        return layout;
      };
      const layout = place(b.shape), changed = was && was.shape !== b.shape && !this.still;
      return {
        id: b.id, name: b.name, look: colorOf(b.color), shape: b.shape, layout, from: changed ? place(was.shape) : null, morph: changed ? 0 : 1, dots: dots[n], groups,
        wantSize: was?.wantSize ?? 0.1, grow: was?.grow ?? 0.02, wantFolds: was?.wantFolds ?? 0, ripe: was?.ripe ?? 0, solid: was?.solid ?? (b.shape === 'brain' ? 1 : 0), act: was?.act ?? 0,
        at: was?.at ?? [0, 0, 0], depth: 0,
      };
    });
    this.kept = layouts;
    this.space = arrange(bodies.map((b) => size(volume(b.totals))));
    this.balls.forEach((b, i) => { b.at = placeAt(this.space.spots[i], this.turned); });
    const links = this.timeline!.links.length;
    this.sparks = this.still || this.low ? [] : Array.from({ length: Math.min(SPARKS, links) }, () => ({ link: Math.floor(Math.random() * links), at: Math.random(), speed: 0.12 + Math.random() * 0.3, back: Math.random() < 0.5 }));
  }

  private kinds: number[] = [];

  private program(): void {
    const gl = this.gl;
    if (!gl) return;
    const make = (...sources: [string, string]) => {
      const program = gl.createProgram();
      sources.forEach((source, i) => {
        const shader = gl.createShader(i ? gl.FRAGMENT_SHADER : gl.VERTEX_SHADER)!;
        gl.shaderSource(shader, source);
        gl.compileShader(shader);
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(shader) ?? 'shader');
        gl.attachShader(program, shader);
      });
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(gl.getProgramInfoLog(program) ?? 'program');
      return program;
    };
    const program = this.program1 = make(VERTEX, FRAGMENT), second = this.program2 = make(SPARK_VERTEX, SPARK_FRAGMENT);
    this.uniforms2 = Object.fromEntries(['star', 'dist', 'px', 'time', 'target', 'rot', 'off', 'focal', 'aspect'].map((n) => [n, gl.getUniformLocation(second, n)]));
    this.stars = gl.createBuffer();
    this.sparkBuffer = gl.createBuffer();
    const sky = new Float32Array(STARS * 7);
    for (let i = 0; i < STARS; i++) {
      const r = (n: number) => hash(`star ${i} ${n}`), up = r(1) * 2 - 1, a = r(2) * TAU, flat = Math.sqrt(1 - up * up), light = 0.1 + r(3) ** 4 * 0.42;
      sky.set([flat * Math.cos(a), up, flat * Math.sin(a), 1.4 + r(4) ** 6 * 2.6, light * 0.92, light * 0.97, light], i * 7);
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, this.stars);
    gl.bufferData(gl.ARRAY_BUFFER, sky, gl.STATIC_DRAW);
    gl.useProgram(program);
    this.uniforms = {};
    for (const name of ['time', 'focal', 'aspect', 'dist', 'sweep', 'px', 'line', 'reveal', 'clock', 'calm', 'searching', 'rot', 'off', 'target', 'on', 'home', 'state', 'alone', 'seek', 'close', 'poke', 'mouse', 'ripple']) {
      this.uniforms[name] = gl.getUniformLocation(program, name);
    }
    this.buffers = {};
    for (const [name, count] of [['a', 3], ['b', 3], ['sm', 3], ['root', 3], ['col', 3], ['tint', 3], ['born', 1], ['body', 1], ['hot', 1], ['look', 4]] as const) {
      this.buffers[name] = gl.createBuffer();
      this.places[name] = [gl.getAttribLocation(program, name), count];
    }
    this.sparkPlaces = [gl.getAttribLocation(second, 'p'), gl.getAttribLocation(second, 'light')];
    this.lines = gl.createBuffer();
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    gl.clearColor(0, 0, 0, 1);
  }

  private places: Record<string, [number, number]> = {};
  private sparkPlaces: [number, number] = [0, 0];

  private fill(name: string, data: Float32Array): void {
    if (!this.gl || this.lost) return;
    this.gl.bindBuffer(this.gl.ARRAY_BUFFER, this.buffers[name]);
    this.gl.bufferData(this.gl.ARRAY_BUFFER, data, this.gl.DYNAMIC_DRAW);
  }

  private upload(kinds?: number[]): void {
    if (kinds) this.kinds = kinds;
    const gl = this.gl;
    if (!gl || this.lost) return;
    const [a, b, sm, root] = [0, 0, 0, 0].map(() => new Float32Array(this.dots * 3));
    for (const ball of this.balls) {
      const to = ball.layout.points, from = (ball.from ?? ball.layout).points, young = ball.shape === 'brain' ? 1 - ball.wantFolds : 0;
      ball.dots.forEach((i, n) => {
        const r = this.inBall[this.roots[i]] * 6;
        for (let k = 0; k < 3; k++) {
          a[i * 3 + k] = from[n * 6 + k];
          b[i * 3 + k] = to[n * 6 + k];
          sm[i * 3 + k] = to[n * 6 + 3 + k];
          root[i * 3 + k] = to[r + k] * (1 - young) + to[r + 3 + k] * young;
        }
      });
    }
    this.fill('a', a); this.fill('b', b); this.fill('sm', sm); this.fill('root', root);
    if (!kinds) return;
    // Few dots are drawn stronger, so a young brain is small but not faint.
    const strong = Math.max(1, Math.min(1.8, (24_000 / Math.max(1, this.dots)) ** 0.33));
    const color = new Float32Array(this.dots * 3), tint = new Float32Array(this.dots * 3), look = new Float32Array(this.dots * 4);
    this.dotList.forEach((d, i) => {
      const r = hash(d.key), r2 = hash(d.key + '#'), shade = 0.75 + r2 * 0.35;
      const whole = this.balls[this.ballOf[i]].look.rgb;
      this.looks[d.group].rgb.forEach((v, k) => {
        color[i * 3 + k] = v * shade;
        tint[i * 3 + k] = (whole[k] * 0.62 + v * 0.38) * shade;
      });
      // A note with many links is a bigger dot.
      const weight = Math.min(1, (this.links.get(i)?.length ?? 0) / 12), kind = this.kinds[i];
      look.set([kind === 2 ? 900 + r * 350 : kind ? 24 + Math.max(r2 ** 5 * 0.4, weight) * 46 : (8 + r * 6) * strong, kind, r, d.group], i * 4);
    });
    this.fill('col', color);
    this.fill('tint', tint);
    this.fill('body', Float32Array.from(this.ballOf));
    this.fill('hot', this.hot);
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

  private base(): number {
    const b = this.ball, f = this.frameAt;
    if (b) return f.far * (b.shape === 'brain' ? 1 : 1.2) * (0.5 + 0.5 * Math.min(1.4, b.wantSize));
    // All of them have to fit into the part of the window that is free.
    const wide = Math.max(0.3, (f.right - f.left) / this.width || 1), tall = Math.max(0.36, (f.bottom - f.top) / this.height || 1), middle = Math.max(1, ...this.space.spots.map((s) => (s.ring ? 0 : s.radius)));
    return Math.max(((this.space.reach + 0.15) * FOCAL) / (this.width / this.height) / wide, (Math.max(middle, this.space.reach * 0.55) * 1.2 * FOCAL) / tall, 3) * 1.12;
  }
  private nearFrom(): number { return this.base() * 0.66; }
  private zoomed(dist: number): boolean { return dist < this.nearFrom(); }
  private home(): void { Object.assign(this.to, { x: 0, y: 0, z: 0, dist: this.base() }); }
  private fly(p: number[], dist: number): void {
    const from = this.ball?.at ?? [0, 0, 0];
    Object.assign(this.to, { x: p[0] - from[0], y: p[1] - from[1], z: p[2] - from[2], dist });
    this.touched = this.time;
  }

  /** From a step on the screen, in units at the distance of the target, to one in space. The third is towards the viewer. */
  private along(x: number, y: number, q: number): [number, number, number] {
    const { yaw, pitch } = this.cam, z = q * Math.cos(pitch) - y * Math.sin(pitch);
    return [x * Math.cos(yaw) - z * Math.sin(yaw), y * Math.cos(pitch) + q * Math.sin(pitch), x * Math.sin(yaw) + z * Math.cos(yaw)];
  }
  private shift(x: number, y: number, q = 0): void {
    const step = this.along(x, y, q), far = Math.hypot(this.to.x + step[0], this.to.y + step[1], this.to.z + step[2]);
    // The picture cannot be lost: it ends a little outside of the brain.
    const b = this.ball, most = (b ? b.wantSize * REACH[b.shape] : this.space.reach) * 1.15 + 0.1, k = Math.min(1, most / far);
    [this.to.x, this.to.y, this.to.z] = [(this.to.x + step[0]) * k, (this.to.y + step[1]) * k, (this.to.z + step[2]) * k];
    this.touched = this.time;
  }
  /** Moves the picture by pixels. */
  private slide(dx: number, dy: number): void {
    const unit = (2 * this.cam.dist) / FOCAL / this.height;
    this.shift(-dx * unit, dy * unit);
  }
  /** Back to the whole of what is open. */
  reset(): void { this.choose(-1); [this.to.yaw, this.to.pitch] = this.facing(); }

  /** Zooms so that what is at x, y stays there. */
  private zoomAt(k: number, x: number, y: number): void {
    const before = this.to.dist, open = this.open, ax = (x / this.width) * 2 - 1 - this.off.x, ay = 1 - (y / this.height) * 2 - this.off.y;
    // The way goes to the notes that lie under the pointer, not into the empty middle behind them.
    const under = k < 1 ? this.hover >= 0 ? this.hover : this.nearest(x, y, 150) : -1, s = under >= 0 ? this.project(this.at(under)) : null;
    this.zoom(k);
    const gone = (before - this.to.dist) / FOCAL;
    if (this.open === open && gone > 0) this.shift(ax * (this.width / this.height) * gone, ay * gone, s ? s[3] * Math.min(1, (1 - k) * 1.2) : 0);
  }

  private zoom(k: number): void {
    const want = this.to.dist * k, many = this.balls.length > 1;
    // In far enough opens the brain under the pointer, out far enough leaves it again.
    if (many && this.focus < 0 && k < 1 && want < this.base() * 0.72 && this.overBall >= 0) return this.through(this.balls[this.overBall].id);
    if (many && this.focus >= 0 && k > 1 && want > this.base() * 1.7) return this.through(null);
    this.to.dist = Math.max(this.base() * 0.075, Math.min(this.base() * 2.2, want));
    if (k > 1 && this.to.dist > this.base() * 0.8) { this.to.x *= 0.6; this.to.y *= 0.6; this.to.z *= 0.6; }
    this.touched = this.time;
  }
  private through(id: string | null): void {
    this.enter(id);
    this.options.onPick(null);
    this.options.onEnter(id);
  }

  /** Where a point of a brain is in space. */
  private place(b: Ball, p: ArrayLike<number>, at = 0): number[] {
    const young = b.shape === 'brain' ? 1 - b.ripe : 0;
    return [0, 1, 2].map((k) => (p[at + k] * (1 - young) + p[at + 3 + k] * young) * b.grow + b.at[k]);
  }
  private at(i: number): number[] {
    const b = this.balls[this.ballOf[i]];
    return this.place(b, b.layout.points, this.inBall[i] * 6);
  }

  /** Window position, distance and depth of a point. */
  private project(p: number[]): [number, number, number, number] | null {
    const c = this.cam, o = this.anchor, x = p[0] - o[0] - c.x, y = p[1] - o[1] - c.y, z = p[2] - o[2] - c.z;
    const X = x * Math.cos(c.yaw) + z * Math.sin(c.yaw), Z = -x * Math.sin(c.yaw) + z * Math.cos(c.yaw);
    const Y = y * Math.cos(c.pitch) - Z * Math.sin(c.pitch), Q = y * Math.sin(c.pitch) + Z * Math.cos(c.pitch), d = c.dist - Q;
    if (d < 0.1) return null;
    return [(1 + (X * FOCAL) / (this.width / this.height) / d + this.off.x) * this.width / 2, (1 - (Y * FOCAL) / d - this.off.y) * this.height / 2, d, Q];
  }

  private nearest(x: number, y: number, reach: number): number {
    let best = reach, found = -1;
    const f = this.focus;
    if (f < 0) return -1;
    for (let i = 0; i < this.notes; i++) {
      if (this.ballOf[i] !== f || !this.on[this.dotList[i].group] || this.timeline!.born[i] > this.age) continue;
      const s = this.project(this.at(i));
      // From afar the back of the brain is dark. Close by everything around the place one looks at is lit.
      if (!s || (this.zoomed(this.cam.dist) ? s[3] < -0.7 * this.cam.dist : s[3] - this.balls[f].depth < -0.35 * this.balls[f].grow)) continue;
      const d = Math.hypot(s[0] - x, s[1] - y);
      if (d < best) [best, found] = [d, i];
    }
    return found;
  }

  /** The brain under the pointer while all of them are shown, the nearest one first. */
  private ballAt(x: number, y: number, more = 0): number {
    if (this.focus >= 0) return -1;
    let best = -1, front = Infinity;
    this.balls.forEach((b, i) => {
      const s = this.project(b.at);
      if (s && s[2] < front && Math.hypot(s[0] - x, s[1] - y) < Math.max(26, this.wide(b, s[2])) + more) [best, front] = [i, s[2]];
    });
    return best;
  }
  /** Half the width of a brain on the screen. */
  private wide(b: Ball, far: number): number { return (this.drawn(b) * REACH[b.shape] * FOCAL * this.height) / 2 / far; }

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
      this.middle = null;
      this.second = e.button > 0 || e.shiftKey;
      this.feel(e);
    });
    add('pointermove', (e) => {
      if (!this.drag) {
        if (e.pointerType !== 'mouse') return;
        const before = this.hover;
        this.hover = this.nearest(e.clientX, e.clientY, 16);
        this.overBall = this.ballAt(e.clientX, e.clientY);
        this.canvas.style.cursor = this.hover >= 0 || this.overBall >= 0 ? 'pointer' : '';
        this.feel(e);
        if (this.hover !== before) this.light();
        return;
      }
      this.pointers.set(e.pointerId, [e.clientX, e.clientY]);
      this.touched = this.time;
      if (this.pointers.size > 1) {
        const [a, b] = [...this.pointers.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]), mid: [number, number] = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        if (this.middle) this.slide(mid[0] - this.middle[0], mid[1] - this.middle[1]);
        if (this.pinch && d) this.zoomAt(this.pinch / d, ...mid);
        [this.pinch, this.middle] = [d, mid];
        this.moved = 99;
        return;
      }
      const dx = e.clientX - this.drag[0], dy = e.clientY - this.drag[1];
      this.moved += Math.abs(dx) + Math.abs(dy);
      // From afar a drag turns it, close by it moves along it like a map. The other mouse button does the other thing.
      if (this.zoomed(this.to.dist) !== this.second) this.slide(dx, dy);
      else {
        this.to.yaw += dx * 0.006;
        this.to.pitch = Math.max(-1.4, Math.min(1.4, this.to.pitch + dy * 0.005));
      }
      this.drag = [e.clientX, e.clientY];
    });
    const up = (e: PointerEvent) => {
      this.pointers.delete(e.pointerId);
      if (e.type === 'pointerup' && this.moved < 6 && this.drag && !this.second) {
        const ball = this.ballAt(e.clientX, e.clientY, e.pointerType === 'mouse' ? 0 : 12);
        if (ball >= 0) this.through(this.balls[ball].id);
        else {
          const i = this.nearest(e.clientX, e.clientY, e.pointerType === 'mouse' ? 16 : 26);
          if (i >= 0) this.choose(i);
          else { this.picked = -1; this.light(); }
          this.options.onPick(this.idOf(i));
        }
      }
      if (e.pointerType !== 'mouse') this.wantPoke = 0;
      this.drag = this.pointers.size ? [...this.pointers.values()][0] : null;
    };
    add('pointerup', up);
    add('pointercancel', up);
    add('pointerleave', () => { this.hover = this.overBall = -1; this.wantPoke = 0; this.light(); });
    add('wheel', (e) => {
      e.preventDefault();
      this.zoomAt(Math.exp(e.deltaY * 0.0012), e.clientX, e.clientY);
    }, { passive: false });
    add('contextmenu', (e) => e.preventDefault());
    add('dblclick', (e) => {
      if (this.focus >= 0 && this.nearest(e.clientX, e.clientY, 16) < 0) this.zoomAt(0.45, e.clientX, e.clientY);
    });
    add('keydown', (e) => {
      const step = { ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] }[e.key], k = { '+': 0.8, '=': 0.8, '-': 1.25 }[e.key];
      if (e.ctrlKey || e.metaKey || e.altKey || !step && !k) return;
      e.preventDefault();
      if (step) this.slide(step[0], step[1]);
      if (k) this.zoom(k);
    });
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

  private feel(e: PointerEvent): void {
    this.mouse = [(e.clientX / this.width) * 2 - 1, 1 - (e.clientY / this.height) * 2];
    this.wantPoke = this.still ? 0 : 1;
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

    const open = this.ball, many = this.focus < 0;
    const away = this.zoomed(to.dist) || Math.hypot(to.x, to.y, to.z) > 0.12;
    if (away !== this.away) this.options.onMoved(this.away = away);
    if (!this.still && !this.drag && this.time - this.touched > 2.5 && !away) {
      if (many || open?.shape === 'brain') {
        const aim = many ? Math.sin(this.time * 0.1) * 0.22 : (this.width < 760 ? 0 : -0.1) + Math.sin(this.time * 0.22) * 0.42;
        to.yaw += (aim - to.yaw) * Math.min(1, dt * 0.5);
      } else to.yaw += dt * 0.1;
    }
    // They stand still under the pointer, or nobody could hit them.
    // A swing instead of a full round, so none of them ever hides another one.
    if (many && !this.still && this.overBall < 0) {
      this.swing += dt;
      this.turned = Math.sin(this.swing * 0.13) * 0.3;
    }
    for (const k of Object.keys(cam) as (keyof typeof cam)[]) cam[k] += (to[k] - cam[k]) * e;
    off.x += (this.frameAt.x - off.x) * e;
    off.y += (this.frameAt.y - off.y) * e;
    this.on.forEach((v, i) => { this.onNow[i] += (v - this.onNow[i]) * e; });
    if (this.playing) {
      this.setAge(Math.min(1, this.age + real / 11));
      if (this.age >= 1) this.pause();
    }
    this.balls.forEach((b, i) => {
      const quick = this.playing ? 1 : e;
      b.at = placeAt(this.space.spots[i], this.turned);
      b.morph = Math.min(1, b.morph + dt / 2.1);
      b.grow += (this.drawn(b) - b.grow) * quick;
      b.ripe += (b.wantFolds - b.ripe) * quick;
      b.solid += ((b.shape === 'brain' ? 1 : 0) - b.solid) * e;
      b.act += ((many ? (this.overBall < 0 || this.overBall === i ? 1 : 0.55) : b === open ? 1 : 0.1) - b.act) * e;
    });
    const aim = open?.at ?? [0, 0, 0];
    this.anchor = this.anchor.map((v, k) => v + (aim[k] - v) * e);
    this.alone += ((many ? 0 : 1) - this.alone) * e;
    this.seek += (this.wantSeek - this.seek) * Math.min(1, e * 2);
    this.poke += (this.wantPoke - this.poke) * e;
    const far = this.base(), t = Math.max(0, Math.min(1, (0.62 - cam.dist / far) / 0.34));
    this.close = many || this.age < 1 ? 0 : t * t * (3 - 2 * t);
    this.ripple[3] += dt;
    if (this.arriving > 0 && this.age >= 1 && !this.playing) {
      this.arriving -= dt / 3;
      this.clock = 1.2 - 0.25 * Math.max(0, this.arriving);
    }
    const lively = this.playing || this.arriving > 0;
    this.calm = lively ? 0 : this.calm + (1 - this.calm) * (this.still ? 1 : Math.min(1, dt * 4));
    this.flare += ((this.used.length && this.started < this.flareUntil ? 1 : 0) - this.flare) * e;
    this.searchNow += (this.searching - this.searchNow) * e;
    this.paint();
    if (this.data) this.label();
  };

  private paint(): void {
    const gl = this.gl, u = this.uniforms;
    if (!gl || this.lost) return;
    gl.clear(gl.COLOR_BUFFER_BIT);
    const px = (this.height * this.ratio) / 900, aspect = this.width / this.height, c = this.cam, o = this.anchor, reveal = this.still ? 1 : Math.min(1, this.started / 1.2);
    const camera = (where: Record<string, WebGLUniformLocation | null>) => {
      gl.uniform1f(where.time, this.time); gl.uniform1f(where.focal, FOCAL); gl.uniform1f(where.aspect, aspect); gl.uniform1f(where.dist, c.dist); gl.uniform1f(where.px, px);
      gl.uniform2f(where.rot, c.yaw, c.pitch);
      gl.uniform2f(where.off, this.off.x, this.off.y);
      gl.uniform3f(where.target, o[0] + c.x, o[1] + c.y, o[2] + c.z);
    };
    const use = (program: WebGLProgram | null, places: [number, number][]) => {
      for (let i = 0; i < 10; i++) if (places.some(([where]) => where === i)) gl.enableVertexAttribArray(i); else gl.disableVertexAttribArray(i);
      gl.useProgram(program);
    };
    const points = (buffer: WebGLBuffer | null, star: number, count: number) => {
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.vertexAttribPointer(this.sparkPlaces[0], 4, gl.FLOAT, false, 28, 0);
      gl.vertexAttribPointer(this.sparkPlaces[1], 3, gl.FLOAT, false, 28, 16);
      gl.uniform1f(this.uniforms2.star, star);
      gl.drawArrays(gl.POINTS, 0, count);
    };
    const sparks = this.sparkle();
    use(this.program2, this.sparkPlaces.map((p) => [p, 0]));
    camera(this.uniforms2);
    if (!this.low) points(this.stars, 1, STARS);
    if (!this.dots) return;
    if (sparks.length) {
      gl.bindBuffer(gl.ARRAY_BUFFER, this.sparkBuffer);
      gl.bufferData(gl.ARRAY_BUFFER, sparks, gl.DYNAMIC_DRAW);
      points(this.sparkBuffer, 0, sparks.length / 7);
    }
    use(this.program1, Object.values(this.places));
    for (const [name, [where, count]] of Object.entries(this.places)) {
      gl.bindBuffer(gl.ARRAY_BUFFER, this.buffers[name]);
      gl.vertexAttribPointer(where, count, gl.FLOAT, false, 0, 0);
    }
    camera(u);
    const set = (name: string, v: number) => gl.uniform1f(u[name], v);
    set('sweep', -1.5 + ((this.time * 0.55) % 1) * 3); set('searching', this.still ? 0 : this.searchNow); set('reveal', reveal);
    set('clock', this.clock); set('calm', this.calm); set('alone', this.alone); set('seek', this.seek); set('close', this.close); set('poke', this.poke);
    gl.uniform2f(u.mouse, ...this.mouse);
    gl.uniform4f(u.ripple, ...(this.ripple as [number, number, number, number]));
    gl.uniform1fv(u.on, this.onNow);
    const home = new Float32Array(MAX_BODIES * 4), state = new Float32Array(MAX_BODIES * 4);
    this.balls.forEach((b, i) => {
      home.set([...b.at, b.grow], i * 4);
      state.set([b.ripe, b.solid, b.morph, b.act], i * 4);
    });
    gl.uniform4fv(u.home, home);
    gl.uniform4fv(u.state, state);
    set('line', 1);
    const links = this.shownLinks();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.lines);
    if (links) gl.drawElements(gl.LINES, links * 2, gl.UNSIGNED_SHORT, 0);
    set('line', 0);
    gl.drawArrays(gl.POINTS, 0, this.dots);
  }

  /** Thoughts on their way: small lights that run along the links. */
  private sparkle(): Float32Array {
    const links = this.timeline?.links ?? [], shown = this.shownLinks(), step = Math.min(0.1, 1 / 60) * (this.searching ? 3 : 1);
    if (!shown || this.working && !this.searching || this.balls.some((b) => b.morph < 1)) return new Float32Array(0);
    const at = this.picked, near = at >= 0 ? this.links.get(at) ?? [] : [], out: number[] = [];
    for (const s of this.sparks) {
      s.at += s.speed * step;
      if (s.at >= 1 || s.link >= shown) Object.assign(s, { at: 0, link: Math.floor(Math.random() * shown), speed: 0.12 + Math.random() * 0.3 });
      let { a, b } = links[s.link];
      if (near.length) [a, b] = [at, near[s.link % near.length]];
      const ball = this.balls[this.ballOf[a]];
      if (!this.on[this.dotList[a].group] || !this.on[this.dotList[b].group] || ball.act < 0.3) continue;
      const from = this.at(s.back ? b : a), to = this.at(s.back ? a : b), rgb = this.looks[this.dotList[a].group].rgb, light = Math.sin(s.at * Math.PI) * 0.8 * ball.act * (near.length ? 1 : 1 - this.seek * 0.85);
      // A short tail behind each of them.
      for (let k = 0; k < 4; k++) {
        const t = Math.max(0, s.at - k * 0.018), l = light * (1 - k * 0.26);
        out.push(from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t, from[2] + (to[2] - from[2]) * t, k ? 9 - k : 15, (rgb[0] * 0.6 + 0.4) * l, (rgb[1] * 0.6 + 0.4) * l, (rgb[2] * 0.6 + 0.4) * l);
      }
    }
    return Float32Array.from(out);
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
    this.write(text, x, y - 5, '#fff');
    if (sub) {
      d.font = `400 13px ${FONT}`;
      this.write(sub, x, y + 13, color);
    }
    return w;
  }

  /** About how long the name of a note is on the screen. */
  private length(i: number): number { return 16 + Math.min(42, this.data!.nodes[i].title.length) * 7.2; }
  /** Words with a dark edge around the letters, so they stay readable on the light without a box. */
  private write(text: string, x: number, y: number, color: string): void {
    const d = this.draw;
    d.lineJoin = 'round'; d.lineWidth = 5; d.strokeStyle = 'rgba(0,0,0,.8)';
    d.strokeText(text, x, y);
    d.lineWidth = 1; d.fillStyle = color;
    d.fillText(text, x, y);
  }

  /** The ring the brains go around on, and what they are called. */
  private system(inside: (x: number, y: number) => boolean): void {
    const d = this.draw, there = 1 - this.alone, area = this.frameAt;
    if (there < 0.02) return;
    for (const [k, ring] of this.space.ring ? [[1, this.space.ring]] : []) {
      let last: [number, number, number, number] | null = null;
      for (let i = 0; i <= 120; i++) {
        const a = (i / 120) * TAU, s = this.project([Math.cos(a) * ring, 0, Math.sin(a) * ring]);
        if (s && last) {
          d.globalAlpha = there * k * (0.1 + 0.2 * Math.max(0, Math.min(1, (s[3] / ring + 1) / 2)));
          d.strokeStyle = '#cfd8e6';
          d.beginPath(); d.moveTo(last[0], last[1]); d.lineTo(s[0], s[1]); d.stroke();
        }
        last = s;
      }
    }
    if (area.quiet) return;
    const taken: [number, number][] = [], data = this.data!;
    this.balls.map((b, i) => ({ b, i, s: this.project(b.at) })).sort((x, y) => (x.s?.[2] ?? 0) - (y.s?.[2] ?? 0)).forEach(({ b, i, s }) => {
      if (!s) return;
      const count = b.groups.reduce((sum, g) => sum + (this.now.per[g] ?? data.groups[g].count), 0), x = s[0];
      let y = Math.min(area.bottom - 26, s[1] + this.wide(b, s[2]) * 0.72 + 30);
      while (taken.some(([a, c]) => Math.abs(a - x) < 110 && Math.abs(c - y) < 44)) y += 22;
      if (!inside(x, y)) return;
      taken.push([x, y]);
      d.globalAlpha = there * (this.overBall < 0 || this.overBall === i ? 1 : 0.5) * (1 - 0.5 * this.searchNow);
      d.textAlign = 'center';
      d.font = `600 16px ${FONT}`;
      this.write(b.name, x, y, '#fff');
      d.font = `400 13px ${FONT}`;
      this.write(count ? count.toLocaleString('en-GB') : 'Empty', x, y + 19, mixed(b.look.rgb));
      if (!count) { d.strokeStyle = b.look.css; d.beginPath(); d.arc(s[0], s[1], this.wide(b, s[2]) * 0.6, 0, TAU); d.stroke(); }
    });
  }

  private label(): void {
    const d = this.draw, data = this.data!, area = this.frameAt, small = this.width < 760;
    d.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    d.clearRect(0, 0, this.width, this.height);
    d.lineWidth = 1;
    for (const b of this.balls) b.depth = this.project(b.at)?.[3] ?? 0;
    const open = this.ball, settled = (!open ? 1 : open.morph > 0.93 ? Math.min(1, (open.morph - 0.93) * 15) : 0) * this.alone ** 3;
    const close = this.zoomed(this.cam.dist), midX = (1 + this.off.x) * this.width / 2, midY = (1 - this.off.y) * this.height / 2;
    const inside = (x: number, y: number) => x > area.left && x < area.right && y > area.top && y < area.bottom;
    this.system(inside);
    if (this.picked >= 0) this.ties(settled, small, inside);
    else if (close && open) this.noteNames(settled, midX, midY, small, inside);
    else if (open) {
      const points = open.layout.hubs.map((hub, n) => ({ g: open.groups[n], s: hub && this.now.per[open.groups[n]] ? this.project(this.place(open, hub)) : null }));
      for (const side of [-1, 1]) {
        let last = -99;
        points.filter((o) => o.s && (o.s[0] >= midX ? 1 : -1) === side).sort((a, b) => a.s![1] - b.s![1]).forEach(({ g, s }) => {
          const [x, y] = s!, group = data.groups[g], color = mixed(this.looks[g].rgb);
          const alpha = settled * (1 - this.seek * 0.75) * (this.on[g] ? 1 : 0.3) * (1 - 0.65 * this.searchNow) * Math.max(0, 1 - this.flare * 1.15);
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
    if (this.flare > 0.01) this.usedNotes(open ? settled : 1, inside);
    const at = this.picked >= 0 ? this.picked : this.hover;
    if (at >= 0 && at < this.notes) {
      const s = this.project(this.at(at)), node = data.nodes[at];
      if (s) {
        d.globalAlpha = 1; d.strokeStyle = '#fff';
        d.beginPath(); d.arc(s[0], s[1], 9, 0, TAU); d.stroke();
        const side = s[0] > this.width - 260 ? -1 : 1;
        d.beginPath(); d.moveTo(s[0] + side * 7, s[1] - 7); d.lineTo(s[0] + side * 24, s[1] - 24); d.stroke();
        const group = data.groups[this.dotList[at].group];
        const links = this.links.get(at)?.length ?? 0;
        d.strokeStyle = '#fff';
        this.tag(s[0] + side * 28, s[1] - 24, node.title, links ? `${group.name}, ${links} ${links === 1 ? 'link' : 'links'}` : group.name, mixed(this.looks[this.dotList[at].group].rgb), 1, side);
      }
    }
    d.globalAlpha = 1;
  }

  /** The links of the picked note as bent lines, with a light running out on each, and the names of the notes they lead to. */
  private ties(settled: number, small: boolean, inside: (x: number, y: number) => boolean): void {
    const d = this.draw, from = this.project(this.at(this.picked)), near = this.links.get(this.picked) ?? [], taken: number[][] = from ? [from, [from[0] + 14, from[1] - 24]] : [];
    if (!from) return;
    let named = 0;
    near.slice(0, 60).forEach((i, k) => {
      const s = this.project(this.at(i));
      if (!s || !this.on[this.dotList[i].group]) return;
      const dx = s[0] - from[0], dy = s[1] - from[1], bend = (k % 2 ? 1 : -1) * 0.16, cx = from[0] + dx / 2 - dy * bend, cy = from[1] + dy / 2 + dx * bend, css = this.looks[this.dotList[i].group].css;
      d.globalAlpha = settled * (near.length > 25 ? 0.3 : 0.6); d.strokeStyle = css; d.lineWidth = 1.2;
      d.beginPath(); d.moveTo(from[0], from[1]); d.quadraticCurveTo(cx, cy, s[0], s[1]); d.stroke();
      if (!this.still && k < 30) {
        const t = (this.time * 0.45 + k * 0.137) % 1, u = 1 - t;
        d.globalAlpha = settled * Math.sin(t * Math.PI); d.fillStyle = '#fff';
        d.beginPath(); d.arc(u * u * from[0] + 2 * u * t * cx + t * t * s[0], u * u * from[1] + 2 * u * t * cy + t * t * s[1], 2, 0, TAU); d.fill();
      }
      if (named >= (small ? 6 : NAMED) || !inside(s[0], s[1]) || !inside(s[0] + this.length(i), s[1]) || taken.some((b) => Math.abs(b[0] - s[0]) < 170 && Math.abs(b[1] - s[1]) < 24)) return;
      named++;
      taken.push(s);
      this.tag(s[0] + 14, s[1] - 2, this.data!.nodes[i].title, '', '#fff', settled * 0.95, 1);
    });
    d.lineWidth = 1;
  }

  private noteNames(settled: number, midX: number, midY: number, small: boolean, inside: (x: number, y: number) => boolean): void {
    const near: [number, number, [number, number, number, number]][] = [];
    for (let i = 0; i < this.notes; i++) {
      if (this.ballOf[i] !== this.focus || !this.on[this.dotList[i].group] || this.timeline!.born[i] > this.age || i === this.hover || this.flare > 0.1 && this.used.includes(i) || this.wantSeek && this.found && !this.hot[i]) continue;
      const s = this.project(this.at(i));
      if (s && inside(s[0], s[1]) && inside(s[0] + this.length(i), s[1]) && Math.abs(s[2] - this.cam.dist) < this.cam.dist * 0.5) {
        near.push([Math.abs(s[2] - this.cam.dist) * 300 + Math.hypot(s[0] - midX, s[1] - midY) * 0.5 - Math.min(160, (this.links.get(i)?.length ?? 0) * 8), i, s]);
      }
    }
    near.sort((a, b) => a[0] - b[0]);
    const taken = (this.flare > 0.1 ? this.used : []).map((i) => this.project(this.at(i))).filter((s) => s !== null), had = taken.length, d = this.draw;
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
    const d = this.draw, named: [number, number][] = [];
    this.used.forEach((i, k) => {
      const group = this.dotList[i].group, s = this.project(this.at(i));
      if (!this.on[group] || this.balls[this.ballOf[i]].act < 0.3 || !s || !inside(s[0], s[1])) return;
      const [x, y] = s, color = mixed(this.looks[group].rgb), pulse = this.still ? 0.4 : (this.time * 0.9 + k * 0.33) % 1;
      const glow = d.createRadialGradient(x, y, 0, x, y, 46);
      glow.addColorStop(0, color);
      glow.addColorStop(1, 'transparent');
      d.globalCompositeOperation = 'lighter'; d.globalAlpha = this.flare * 0.6 * settled; d.fillStyle = glow;
      d.fillRect(x - 46, y - 46, 92, 92);
      d.globalCompositeOperation = 'source-over'; d.strokeStyle = '#fff'; d.globalAlpha = this.flare * (1 - pulse) * 0.8;
      d.beginPath(); d.arc(x, y, 8 + pulse * 26, 0, TAU); d.stroke();
      if (this.width < 760 || named.length > 5 || named.some(([a, b]) => Math.abs(a - x) < 180 && Math.abs(b - y) < 24)) return;
      named.push([x, y]);
      this.tag(x - 16, y + 6, this.data!.nodes[i].title, '', '#fff', this.flare * settled, -1);
    });
  }
}
