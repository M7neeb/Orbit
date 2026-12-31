/** The living brains: draws the dots, moves the camera, labels things and reports what was tapped. */
import { folds, localDay, size, Timeline, volume, type BrainData, type Moment } from './growth';
import { Layout, type Dot } from './layout';
import { colorOf, regionLooks, type Look } from './looks';
import { Matter, MATTER_FRAGMENT, MATTER_VERTEX, type Seen } from './atoms';
import { Glow } from './glow';
import { FRAGMENT, MAX_BODIES, MAX_GROUPS, SPARK_FRAGMENT, SPARK_VERTEX, VERTEX, WIRE_FRAGMENT, WIRE_VERTEX } from './shader';
import { BALL, type ShapeName } from './shapes';
import { among, arrange, placeAt, REACH, type Space } from './space';
import { COVER, surface, SURFACE_VERTEX, type SurfaceName } from './surface';
import { outline, patches, upright } from './world';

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
const TURN: Record<ShapeName, [number, number]> = { brain: [-0.2, 0.1], planet: [0, 0.2], ringed: [0.3, 0.3], star: [0, 0.1], galaxy: [0, 0.75], hole: [0, 0.17], dna: [0, 0.12], tree: [0.2, 0.12] };
/** How far away the camera stands, compared with the brain. */
const VIEW: Record<ShapeName, number> = { brain: 1, planet: 1.04, ringed: 1.24, star: 1.2, galaxy: 1.2, hole: 1.24, dna: 1.25, tree: 1.2 };
/** On these every note lies on the ground, so close by the camera flies over it like over the earth. */
const GROUND: ShapeName[] = ['planet', 'star'];
/** This many notes at most are drawn as whole atoms at once. */
const ATOMS = 26;
/** So many links are drawn at most, and each bow has so many pieces. */
const WIRES = 3600, PIECES = 18;
type Skin = { key: string; texture: WebGLTexture | null };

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
  /** How far it has turned around itself. */
  spin: number; skin: Skin | null; earlier: Skin | null;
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
  private space: Space = { spots: [], reach: 1 };
  /** The brain that is open, or null for all of them. */
  private open: string | null = null;
  /** The time of the planets. It stands still while one is pointed at. */
  private turned = 0;
  private program3: WebGLProgram | null = null;
  private uniforms3: Record<string, WebGLUniformLocation | null> = {};
  private readonly painters = new Map<string, { program: WebGLProgram; where: Record<string, WebGLUniformLocation | null>; corner: number } | null>();
  private square: WebGLBuffer | null = null;
  private matter: WebGLBuffer | null = null;
  private nothing: WebGLTexture | null = null;
  private glow: Glow | null = null;
  private program4: WebGLProgram | null = null;
  private uniforms4: Record<string, WebGLUniformLocation | null> = {};
  private wirePlaces: [number, number, number] = [0, 0, 0];
  private wire: { form: WebGLBuffer | null; info: WebGLBuffer | null; ends: [number, number][]; count: number } = { form: null, info: null, ends: [], count: 0 };
  private atomFar = 0;
  private atoms: Seen[] = [];
  private readonly stuff = new Matter();
  private slip = [0, 0, 0];
  private fired = 0;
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
  private slow = false;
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
    this.slow = this.gl !== null && this.weak(this.gl);
    this.program();
    this.listen();
    this.resize();
    this.request = requestAnimationFrame(this.frame);
  }

  get supported(): boolean { return this.gl !== null; }

  /** Without a graphics card the processor would have to draw all of it. Then the lights are enough. */
  private weak(gl: WebGLRenderingContext): boolean {
    const info = gl.getExtension('WEBGL_debug_renderer_info');
    return /swiftshader|llvmpipe|software|basic render/i.test(String(info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : ''));
  }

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
        this.wireLight();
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
  enter(id: string | null, dist = 0): void {
    if (id === this.open) return;
    this.open = id;
    this.picked = this.hover = this.overBall = -1;
    this.found = null;
    this.light();
    [this.to.yaw, this.to.pitch] = this.facing();
    this.home();
    this.touched = this.time;
    const f = this.focus, aim = this.ball?.at ?? [0, 0, 0];
    // The new middle moves on while the camera is still on its way there.
    this.slip = this.anchor.map((v, k) => v - aim[k]);
    if (f >= 0) this.ripple = [...this.balls[f].at, 0];
    if (this.data) this.setAge(this.age);
    if (dist) this.to.dist = Math.min(dist, this.base() * 1.6);
  }

  /** The number of the brain the camera is at. With only one there is nothing to choose. */
  private get focus(): number { return this.balls.length === 1 ? 0 : this.open === null ? -1 : this.balls.findIndex((b) => b.id === this.open); }
  private get ball(): Ball | null { return this.balls[this.focus] ?? null; }
  private facing(): [number, number] { return this.ball ? TURN[this.ball.shape] : [0, 0.44]; }
  /** How big a brain is drawn. Among others every shape takes the same room. */
  private drawn(b: Ball): number {
    const spot = this.space.spots[this.balls.indexOf(b)];
    return this.balls.length === 1 || !spot ? b.wantSize : (spot.radius * Math.min(1, among(b.wantSize) / among(size(volume(this.data!.bodies.find((o) => o.id === b.id)?.totals ?? { notes: 0, links: 0, parts: 0 })))) * 1.08) / REACH[b.shape];
  }
  /** 0 while only the open brain is in the picture, 1 once its neighbours are. */
  private get wide_(): number { return this.balls.length < 2 ? 0 : this.focus < 0 ? 1 : Math.max(0, Math.min(1, (this.cam.dist / this.base() - 1.12) / 0.5)); }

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
    this.wireLight();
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
    this.fly(this.at(i), GROUND.includes(this.ball?.shape ?? 'brain') ? this.atomSize() * 9 : this.nearFrom() * 0.4);
    this.ripple = [...this.at(i), 0];
  }

  /** For tests: what is on screen right now. */
  state() {
    const b = this.ball ?? this.balls[0];
    return { age: this.age, dots: this.dots, notes: this.notes, links: this.shownLinks(), grow: b?.grow ?? 0, shape: b?.shape ?? 'brain', morph: b?.morph ?? 1, zoomed: this.zoomed(this.cam.dist), used: this.used.length, playing: this.playing,
      bodies: this.balls.length, open: this.ball?.id ?? null, lit: this.wantSeek ? this.hot.reduce((sum, v) => sum + v, 0) : 0 };
  }
  /** For tests: how far the camera is from the solid part of the open world, or null. */
  above(): number | null {
    const b = this.ball, r = b ? (BALL[b.shape] ?? 0) * b.grow : 0, eye = this.eye();
    return b && r ? Math.hypot(...eye.map((v, k) => v - b.at[k])) - r : null;
  }
  /** For tests: the surfaces that this graphics card cannot draw. */
  broken(): string[] { return this.gl ? ([...Object.keys(REACH), 'sky', 'none'] as SurfaceName[]).filter((kind) => this.painter(kind) === null) : []; }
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
    // Dust fills the shape out, so that a brain is a brain with few notes too. Worlds with a ground do not need it.
    const each = data.bodies.map(() => 0);
    for (const n of data.nodes) each[Math.max(0, data.bodies.findIndex((b) => b.id === data.groups[groups.get(n.group) ?? 0].body))]++;
    const free = Math.max(0, (small ? 14_000 : 34_000) / (this.low ? 5 : 1) - dots.length) / Math.max(1, data.bodies.length);
    data.bodies.forEach((b, n) => {
      if (['planet', 'star', 'ringed', 'dna'].includes(b.shape) || !each[n]) return;
      const own = data.groups.map((_, i) => i).filter((i) => data.groups[i].body === b.id), parts = line.data.nodes.filter((o) => data.groups[groups.get(o.group) ?? 0].body === b.id), want = Math.min(free, (b.shape === 'tree' ? 26_000 : b.shape === 'brain' ? 13_000 : 9_000) * Math.min(1, 0.25 + size(volume(b.totals))));
      for (const g of own) {
        const inGroup = parts.filter((o) => o.group === data.groups[g].id), start = data.nodes.reduce((low, o, i) => (o.group === data.groups[g].id ? Math.min(low, line.born[i]) : low), 1);
        for (let k = 0; k < Math.floor((want * inGroup.length) / each[n]); k++) {
          dots.push({ key: `${data.groups[g].id}^${k}`, group: g });
          kind.push(-1);
          roots.push(dots.length - 1);
          moments.push(Math.min(0.99, start + hash(`${k}^`) * 0.3 * (1 - start)));
        }
      }
    });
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
      this.atomsIn.set(b.id, Math.max(1, notes));
      const layout = place(b.shape), changed = was && was.shape !== b.shape && !this.still;
      return {
        id: b.id, name: b.name, look: colorOf(b.color), shape: b.shape, layout, from: changed ? place(was.shape) : null, morph: changed ? 0 : 1, dots: dots[n], groups,
        wantSize: was?.wantSize ?? 0.1, grow: was?.grow ?? 0.02, wantFolds: was?.wantFolds ?? 0, ripe: was?.ripe ?? 0, solid: was?.solid ?? (b.shape === 'brain' ? 1 : 0), act: was?.act ?? 0,
        at: was?.at ?? [0, 0, 0], depth: 0, spin: was?.spin ?? 0, skin: was && !changed ? was.skin : null, earlier: changed ? was.skin : null,
      };
    });
    this.kept = layouts;
    this.space = arrange(bodies.map((b) => size(volume(b.totals))));
    this.balls.forEach((b, i) => { b.at = placeAt(this.space.spots, i, this.turned); });
    for (const b of this.balls) this.dress(b);
    const links = this.timeline!.links.length;
    this.sparks = this.still || this.low ? [] : Array.from({ length: Math.min(SPARKS, links) }, () => ({ link: Math.floor(Math.random() * links), at: Math.random(), speed: 0.12 + Math.random() * 0.3, back: Math.random() < 0.5 }));
  }

  /** The map of colours and heights a surface is drawn from. */
  private dress(b: Ball): void {
    const gl = this.gl;
    if (!gl || this.lost || ['galaxy', 'hole', 'tree'].includes(b.shape)) return;
    const colors = b.groups.map((g) => this.looks[g].rgb as number[]), notes = b.dots.filter((i) => i < this.notes);
    const own = notes.map((i) => b.groups.indexOf(this.dotList[i].group)), key = JSON.stringify([b.shape, colors, b.shape === 'planet' ? b.layout.world?.continents : own.length]);
    if (b.skin?.key === key) return;
    const some = colors.length ? colors : [[1, 1, 1]], high = b.shape === 'planet' ? 128 : 64;
    const map = b.shape === 'planet' ? b.layout.world!.map(colors) : b.shape === 'dna' ? upright(b.layout.points, own, some, 1.6) : patches(b.layout.points, own, some);
    if (b.shape === 'brain') outline(map, this.cortex);
    const texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, b.shape === 'dna' ? 1 : high * 2, high, 0, gl.RGBA, gl.UNSIGNED_BYTE, map);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    if (b.skin) gl.deleteTexture(b.skin.texture);
    b.skin = { key, texture };
  }

  private kinds: number[] = [];

  private make(...sources: [string, string]): WebGLProgram {
      const gl = this.gl!, program = gl.createProgram();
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
  }

  /** The program for one kind of surface. It is only made when somebody chooses that shape. */
  private painter(kind: SurfaceName) {
    const plain = this.low || this.width < 760, key = `${kind} ${plain}`, known = this.painters.get(key);
    if (known !== undefined) return known;
    let made = null;
    try {
      const gl = this.gl!, program = this.make(SURFACE_VERTEX, surface(kind, plain));
      made = { program, corner: gl.getAttribLocation(program, 'corner'), where: Object.fromEntries(['rect', 'lens', 'off', 'eye', 'turnBack', 'sun', 'own', 'time', 'there', 'size', 'close', 'crown', 'dive', 'pixel', 'folds', 'map'].map((n) => [n, gl.getUniformLocation(program, n)])) };
    } catch (error) {
      // An old graphics card shows the dots without the ground.
      console.info('No surface for', kind, error);
    }
    this.painters.set(key, made);
    return made;
  }

  private program(): void {
    const gl = this.gl;
    if (!gl) return;
    const program = this.program1 = this.make(VERTEX, FRAGMENT), second = this.program2 = this.make(SPARK_VERTEX, SPARK_FRAGMENT), third = this.program3 = this.make(MATTER_VERTEX, MATTER_FRAGMENT);
    this.uniforms3 = Object.fromEntries(['off', 'focal', 'aspect', 'high', 'time', 'line', 'p', 'light'].map((n) => [n, gl.getUniformLocation(third, n)]));
    this.matterPlaces = [gl.getAttribLocation(third, 'p'), gl.getAttribLocation(third, 'light')];
    this.matter = gl.createBuffer();
    const fourth = this.program4 = this.make(WIRE_VERTEX, WIRE_FRAGMENT);
    this.uniforms4 = Object.fromEntries(['dist', 'time', 'clock', 'seek', 'close', 'strong', 'open_', 'target', 'home', 'state', 'ball', 'spin', 'rot', 'off', 'focal', 'aspect', 'px'].map((n) => [n, gl.getUniformLocation(fourth, n)]));
    this.wirePlaces = [gl.getAttribLocation(fourth, 'p'), gl.getAttribLocation(fourth, 'look'), gl.getAttribLocation(fourth, 'info')];
    this.wire = { form: gl.createBuffer(), info: gl.createBuffer(), ends: [], count: 0 };
    this.painters.clear();
    this.square = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.square);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
    try { this.glow = new Glow(gl, (...s) => this.make(...s), this.square); } catch (error) { this.glow = null; console.info('No glow', error); }
    this.nothing = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, this.nothing);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([128, 128, 128, 255]));
    this.uniforms2 = Object.fromEntries(['star', 'dist', 'px', 'time', 'target', 'rot', 'off', 'focal', 'aspect'].map((n) => [n, gl.getUniformLocation(second, n)]));
    this.stars = gl.createBuffer();
    this.sparkBuffer = gl.createBuffer();
    const sky = new Float32Array(STARS * 7);
    for (let i = 0; i < STARS; i++) {
      const r = (n: number) => hash(`star ${i} ${n}`), up = r(1) * 2 - 1, a = r(2) * TAU, flat = Math.sqrt(1 - up * up), light = 0.08 + r(3) ** 6 * 0.5;
      sky.set([flat * Math.cos(a), up, flat * Math.sin(a), 1.2 + r(4) ** 9 * 2.2, light * 0.92, light * 0.97, light], i * 7);
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, this.stars);
    gl.bufferData(gl.ARRAY_BUFFER, sky, gl.STATIC_DRAW);
    gl.useProgram(program);
    this.uniforms = {};
    for (const name of ['time', 'focal', 'aspect', 'dist', 'sweep', 'px', 'line', 'reveal', 'clock', 'calm', 'searching', 'rot', 'off', 'target', 'on', 'home', 'state', 'alone', 'seek', 'close', 'poke', 'mouse', 'ripple', 'unit', 'atom', 'ball', 'spin']) {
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
    // Light adds up (alpha 0), solid things cover what is behind them (alpha 1).
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.clearColor(0, 0, 0, 1);
  }

  private places: Record<string, [number, number]> = {};
  private sparkPlaces: [number, number] = [0, 0];
  private matterPlaces: [number, number] = [0, 0];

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
    this.span();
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
      look.set([kind === 2 ? 900 + r * 350 : kind < 0 ? 6.5 + r * 3.5 : kind ? 24 + Math.max(r2 ** 5 * 0.4, weight) * 46 : (8 + r * 6) * strong, kind, r, d.group], i * 4);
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

  /** Spans the links from note to note, in a bow over the ground of their world. */
  private span(): void {
    const gl = this.gl, links = this.timeline!.links;
    if (!gl || this.slow) return;
    const inside = links.filter((l) => this.ballOf[l.a] === this.ballOf[l.b]), step = Math.max(1, inside.length / (this.low || this.width < 760 ? WIRES / 3 : WIRES));
    const some = inside.filter((_, i) => Math.floor(i / step) !== Math.floor((i - 1) / step)), out = new Float32Array(some.length * PIECES * 2 * 8), at = [[0, 0, 0], [0, 0, 0]];
    let n = 0;
    for (const { a, b } of some) {
      const ball = this.balls[this.ballOf[a]], points = ball.layout.points, young = ball.shape === 'brain' ? 1 - ball.wantFolds : 0, high = ball.shape === 'brain' ? 0.1 : 0, round = ['planet', 'star', 'ringed', 'brain'].includes(ball.shape);
      [a, b].forEach((i, k) => { const r = this.inBall[i] * 6; for (let c = 0; c < 3; c++) at[k][c] = points[r + c] * (1 - young) + points[r + 3 + c] * young - (c === 1 ? high : 0); });
      const [p, q] = at, far = Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]), rp = Math.hypot(...p), rq = Math.hypot(...q), weak = 1 / Math.sqrt(1 + Math.max(this.links.get(a)!.length, this.links.get(b)!.length) / 25), rgb = this.looks[this.dotList[a].group].rgb.map((c) => c * weak * 1.25), other = this.looks[this.dotList[b].group].rgb.map((c) => c * weak * 1.25), start = hash(`${a}-${b}`), turn = Math.max(0.001, Math.min(3.05, Math.acos(Math.max(-1, Math.min(1, (p[0] * q[0] + p[1] * q[1] + p[2] * q[2]) / (rp * rq || 1))))));
      const place = (t: number) => {
        // Evenly around the ball, also for two notes that lie on opposite sides.
        const one = round ? Math.sin((1 - t) * turn) / Math.sin(turn) / rp : 1 - t, two = round ? Math.sin(t * turn) / Math.sin(turn) / rq : t;
        const v = p.map((c, k) => c * one + q[k] * two), l = Math.hypot(...v) || 1, bow = Math.sin(t * Math.PI);
        // Over a ball the way goes around it, through the open it only bends a little outwards.
        const r = round ? rp + (rq - rp) * t + bow * (0.012 + 0.09 * far) : l + bow * far * 0.07;
        return v.map((c, k) => (c / l) * r + (k === 1 ? high : 0));
      };
      let was = place(0);
      for (let k = 1; k <= PIECES; k++) {
        const next = place(k / PIECES);
        [[was, (k - 1) / PIECES], [next, k / PIECES]].forEach(([v, t]) => {
          const s = t as number;
          out.set([...(v as number[]), s, rgb[0] + (other[0] - rgb[0]) * s, rgb[1] + (other[1] - rgb[1]) * s, rgb[2] + (other[2] - rgb[2]) * s, start], n);
          n += 8;
        });
        was = next;
      }
    }
    this.wire.ends = some.map(({ a, b }) => [a, b]);
    this.wire.count = some.length * PIECES * 2;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.wire.form);
    gl.bufferData(gl.ARRAY_BUFFER, out, gl.STATIC_DRAW);
    this.wireLight();
  }
  private wireLight(): void {
    const gl = this.gl, { ends, info } = this.wire;
    if (!gl || this.lost || !ends.length) return;
    const out = new Float32Array(ends.length * PIECES * 2 * 3), at = this.picked >= 0 ? this.picked : -1;
    ends.forEach(([a, b], i) => {
      const lit = at >= 0 ? (a === at || b === at ? 1 : 0) : this.hot[a] && this.hot[b] ? 1 : 0, born = Math.max(this.born[a], this.born[b]), ball = this.ballOf[a];
      for (let k = 0; k < PIECES * 2; k++) out.set([ball, born, lit], (i * PIECES * 2 + k) * 3);
    });
    gl.bindBuffer(gl.ARRAY_BUFFER, info);
    gl.bufferData(gl.ARRAY_BUFFER, out, gl.DYNAMIC_DRAW);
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
    if (b) return f.far * VIEW[b.shape] * (this.balls.length === 1 ? 0.5 + 0.5 * Math.min(1.4, b.wantSize) : this.drawn(b));
    return this.whole();
  }
  /** From here everything is in the picture. */
  private whole(): number {
    const f = this.frameAt, key = [f.left, f.right, f.top, f.bottom, f.x, f.y, this.width, this.height, this.space.reach].join();
    if (this.fits.key === key) return this.fits.dist;
    const reach = this.space.reach, tilt = 0.44, wide = this.width / this.height, bottom = (f.bottom || this.height) - 34, top = f.top + 6;
    let dist = 1.5;
    // Further away until the largest orbit with everything on it lies in the free part of the window.
    for (let n = 0; n < 200; n++, dist *= 1.03) {
      let inside = dist > reach * Math.cos(tilt) + 0.3;
      for (let k = 0; k < 24 && inside; k++) {
        const a = (k / 24) * TAU, x = Math.cos(a) * reach, z = Math.sin(a) * reach, d = dist - z * Math.cos(tilt), X = (1 + (x * FOCAL) / wide / d + f.x) * this.width / 2, Y = (1 + (z * Math.sin(tilt) * FOCAL) / d - f.y) * this.height / 2;
        inside = X > f.left - 10 && X < (f.right || this.width) + 10 && Y > top && Y < bottom;
      }
      if (inside) break;
    }
    this.fits = { key, dist };
    return dist;
  }
  private aim = { ball: -1, until: 0 };
  private fits = { key: '', dist: 3 };
  private nearFrom(): number { return this.base() * 0.66; }
  private zoomed(dist: number): boolean { return dist < this.nearFrom(); }
  private home(): void { Object.assign(this.to, { x: 0, y: 0, z: 0, dist: this.base() }); }
  private fly(p: number[], dist: number): void {
    const from = this.ball?.at ?? [0, 0, 0];
    Object.assign(this.to, { x: p[0] - from[0], y: p[1] - from[1], z: p[2] - from[2], dist });
    this.touched = this.time;
    this.ground();
  }

  /** From a step on the screen, in units at the distance of the target, to one in space. The third is towards the viewer. */
  private along(x: number, y: number, q: number): [number, number, number] {
    const { yaw, pitch } = this.cam, z = q * Math.cos(pitch) - y * Math.sin(pitch);
    return [x * Math.cos(yaw) - z * Math.sin(yaw), y * Math.cos(pitch) + q * Math.sin(pitch), x * Math.sin(yaw) + z * Math.cos(yaw)];
  }
  private shift(x: number, y: number, q = 0): void {
    const step = this.along(x, y, q), far = Math.hypot(this.to.x + step[0], this.to.y + step[1], this.to.z + step[2]);
    // The picture cannot be lost: it ends a little outside of the brain.
    const b = this.ball, most = (b ? this.drawn(b) * REACH[b.shape] : this.space.reach) * 1.2, k = Math.min(1, most / far);
    [this.to.x, this.to.y, this.to.z] = [(this.to.x + step[0]) * k, (this.to.y + step[1]) * k, (this.to.z + step[2]) * k];
    this.touched = this.time;
    this.ground();
    this.outside();
  }
  /** Over a planet the camera looks down at the ground below it, a little ahead, so that the horizon comes into view. */
  private ground(): void {
    const b = this.ball, { to } = this;
    if (!b || !GROUND.includes(b.shape) || b.morph < 1 || !this.zoomed(to.dist)) return;
    const r = this.drawn(b) * 1.006, far = Math.hypot(to.x, to.y, to.z), front = this.along(0, 0, 1);
    let n = [to.x, to.y, to.z];
    // The first time the target leaves the middle for the ground, so the way to it gets shorter by as much.
    if (far < r * 0.6) {
      n = front.map((v, k) => v * r + n[k]);
      to.dist = Math.max(this.nearest_(), to.dist - r);
    }
    const l = Math.hypot(n[0], n[1], n[2]) || 1;
    [to.x, to.y, to.z] = n.map((v) => (v / l) * r);
    const yaw = Math.atan2(-n[0], n[2]), lean = 0.62 * Math.max(0, 1 - to.dist / (r * 1.1));
    to.yaw += Math.atan2(Math.sin(yaw - to.yaw), Math.cos(yaw - to.yaw));
    to.pitch = Math.asin(Math.max(-0.99, Math.min(0.99, n[1] / l))) - lean;
  }
  /** Half the width of an atom. With many notes they are smaller, so they do not run into each other. */
  private atomSize(): number {
    const b = this.ball;
    if (!b) return 0;
    const own = this.atomsIn.get(b.id) ?? 1;
    return b.grow * Math.min(0.06, 0.75 / Math.sqrt(own));
  }
  private atomsIn = new Map<string, number>();
  /** As close as one can get: then a single proton fills a good part of the window. */
  private nearest_(): number {
    const b = this.ball;
    // An empty brain has nothing to fly to.
    if (b && !b.dots.some((i) => i < this.notes)) return this.base() * 0.7;
    return Math.max(this.atomSize() * 0.34, 1e-4);
  }
  /** Keeps the camera out of the solid part of a world. */
  private outside(): void {
    const b = this.ball, r = b ? (BALL[b.shape] ?? 0) * this.drawn(b) * 1.03 : 0, { to } = this;
    if (!r) return;
    // The camera stands at the target and this far back towards the viewer.
    const c = Math.cos(to.pitch), back = [-Math.sin(to.yaw) * c, Math.sin(to.pitch), Math.cos(to.yaw) * c], along = to.x * back[0] + to.y * back[1] + to.z * back[2], gap = to.x ** 2 + to.y ** 2 + to.z ** 2 - along * along;
    if (gap < r * r) to.dist = Math.max(to.dist, Math.sqrt(r * r - gap) - along + this.nearest_() * 0.5);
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
    const under = k < 1 ? this.hover >= 0 ? this.hover : this.nearest(x, y, this.zoomed(before) ? 70 : 150) : -1, s = under >= 0 ? this.project(this.at(under)) : null;
    this.zoom(k);
    const gone = (before - this.to.dist) / FOCAL;
    if (this.open === open && gone > 0 && under >= 0 && this.zoomed(this.to.dist)) {
      // Close by the way leads straight to the note, so it ends in its atom and not beside it.
      const b = this.ball!, p = this.at(under), go = Math.min(1, (1 - k) * 1.5);
      [this.to.x, this.to.y, this.to.z] = [this.to.x, this.to.y, this.to.z].map((v, n) => v + (p[n] - b.at[n] - v) * go);
      this.ground();
      this.outside();
    } else if (this.open === open && gone > 0) this.shift(ax * (this.width / this.height) * gone, ay * gone, s ? s[3] * Math.min(1, (1 - k) * 1.2) : 0);
  }

  private zoom(k: number): void {
    const want = this.to.dist * k, many = this.balls.length > 1;
    // In far enough opens the brain under the pointer, out far enough leaves it again.
    // The brain one flies to moves to the middle and away from the pointer, but it stays the aim.
    if (this.overBall >= 0) this.aim = { ball: this.overBall, until: this.started + 1.5 };
    const aim = this.started < this.aim.until ? this.aim.ball : -1;
    if (many && this.focus < 0 && k < 1 && this.balls[aim]) {
      this.aim.until = this.started + 1.5;
      const b = this.balls[aim], go = Math.min(1, (1 - k) * 1.6);
      [this.to.x, this.to.y, this.to.z] = [this.to.x, this.to.y, this.to.z].map((v, n) => v + (b.at[n] - v) * go);
      if (want < this.frameAt.far * VIEW[b.shape] * this.drawn(b) * 2.4) return this.through(b.id, want);
    }
    // On the way out the moon comes into view, then the other planets, and at last everything.
    if (many && this.focus >= 0 && k > 1 && want > Math.max(this.base() * 1.7, this.whole() * 0.72)) return this.through(null);
    this.to.dist = Math.max(this.focus < 0 ? this.base() * 0.2 : this.nearest_(), Math.min(this.focus < 0 ? this.base() * 1.15 : Math.max(this.base() * 2.2, this.whole()), want));
    if (k > 1 && this.to.dist > this.base() * 0.8) { this.to.x *= 0.6; this.to.y *= 0.6; this.to.z *= 0.6; }
    this.touched = this.time;
    this.ground();
    this.outside();
  }
  private through(id: string | null, dist = 0): void {
    this.enter(id, dist);
    this.options.onPick(null);
    this.options.onEnter(id);
  }

  /** Where a point of a brain is in space. */
  private place(b: Ball, p: ArrayLike<number>, at = 0): number[] {
    const young = b.shape === 'brain' ? 1 - b.ripe : 0;
    const [x, y, z] = [0, 1, 2].map((k) => (p[at + k] * (1 - young) + p[at + 3 + k] * young) * b.grow), c = Math.cos(b.spin), s = Math.sin(b.spin);
    return [x * c + z * s + b.at[0], y + b.at[1], z * c - x * s + b.at[2]];
  }
  private at(i: number): number[] {
    const b = this.balls[this.ballOf[i]];
    return this.place(b, b.layout.points, this.inBall[i] * 6);
  }

  /** Whether the ground of its own world hides a place. */
  private behind(p: number[], b: Ball): boolean {
    const r = this.solid(b);
    if (!r) return false;
    const eye = this.eye(), to = p.map((v, k) => v - eye[k]), far = Math.hypot(to[0], to[1], to[2]), s = b.at.map((v, k) => v - eye[k]);
    const along = (s[0] * to[0] + s[1] * to[1] + s[2] * to[2]) / far, gap = s[0] ** 2 + s[1] ** 2 + s[2] ** 2 - along * along;
    return along > 0 && gap < r * r * 0.97 && along - Math.sqrt(r * r * 0.97 - gap) < far - r * 0.03;
  }
  private solid(b: Ball): number { return !this.slow && b.morph > 0.7 ? (BALL[b.shape] ?? 0) * b.grow : 0; }
  private eye(): number[] {
    const back = this.along(0, 0, this.cam.dist), c = this.cam, o = this.anchor;
    return [o[0] + c.x + back[0], o[1] + c.y + back[1], o[2] + c.z + back[2]];
  }
  /** The same place seen from the camera. */
  private seen(p: number[]): [number, number, number] {
    const c = this.cam, o = this.anchor, x = p[0] - o[0] - c.x, y = p[1] - o[1] - c.y, z = p[2] - o[2] - c.z, Z = -x * Math.sin(c.yaw) + z * Math.cos(c.yaw);
    return [x * Math.cos(c.yaw) + z * Math.sin(c.yaw), y * Math.cos(c.pitch) - Z * Math.sin(c.pitch), y * Math.sin(c.pitch) + Z * Math.cos(c.pitch) - c.dist];
  }

  /** Window position, distance and depth of a point. */
  private project(p: number[]): [number, number, number, number] | null {
    const c = this.cam, o = this.anchor, x = p[0] - o[0] - c.x, y = p[1] - o[1] - c.y, z = p[2] - o[2] - c.z;
    const X = x * Math.cos(c.yaw) + z * Math.sin(c.yaw), Z = -x * Math.sin(c.yaw) + z * Math.cos(c.yaw);
    const Y = y * Math.cos(c.pitch) - Z * Math.sin(c.pitch), Q = y * Math.sin(c.pitch) + Z * Math.cos(c.pitch), d = c.dist - Q;
    if (d < c.dist * 0.05) return null;
    return [(1 + (X * FOCAL) / (this.width / this.height) / d + this.off.x) * this.width / 2, (1 - (Y * FOCAL) / d - this.off.y) * this.height / 2, d, Q];
  }

  private nearest(x: number, y: number, reach: number): number {
    let best = reach, found = -1;
    const f = this.focus, atom = this.atomSize();
    if (f < 0) return -1;
    for (let i = 0; i < this.notes; i++) {
      if (this.ballOf[i] !== f || !this.on[this.dotList[i].group] || this.timeline!.born[i] > this.age) continue;
      const at = this.at(i), s = this.project(at);
      // From afar the back of the brain is dark. Close by everything around the place one looks at is lit.
      if (!s || (this.zoomed(this.cam.dist) ? s[3] < -0.7 * this.cam.dist : s[3] - this.balls[f].depth < -0.35 * this.balls[f].grow)) continue;
      // An atom that fills the window can be tapped anywhere.
      const d = Math.hypot(s[0] - x, s[1] - y) - Math.max(0, ((atom * FOCAL * this.height) / 2 / s[2]) * 0.8 - 12);
      if (d < best && !this.behind(at, this.balls[f])) [best, found] = [d, i];
    }
    return found;
  }

  /** The brain under the pointer while all of them are shown, the nearest one first. */
  private ballAt(x: number, y: number, more = 0): number {
    if (this.wide_ < 0.5) return -1;
    let best = -1, front = Infinity;
    this.balls.forEach((b, i) => {
      if (i === this.focus) return;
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
      for (const b of this.balls) { b.skin = b.earlier = null; this.dress(b); }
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
    if (!this.lost && !this.low && !this.slow) this.glow?.resize(this.canvas.width, this.canvas.height);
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
    if (!this.still && this.overBall < 0) this.turned += dt;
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
      b.at = placeAt(this.space.spots, i, this.turned);
      if (b !== open && this.overBall !== i && !this.still) b.spin += dt * 0.11;
      b.morph = Math.min(1, b.morph + dt / 2.1);
      b.grow += (this.drawn(b) - b.grow) * quick;
      b.ripe += (b.wantFolds - b.ripe) * quick;
      b.solid += ((b.shape === 'brain' ? 1 : 0) - b.solid) * e;
      b.act += ((many ? (this.overBall < 0 || this.overBall === i ? 1 : 0.6) : b === open ? 1 : this.wide_) - b.act) * e;
    });
    const aim = open?.at ?? [0, 0, 0];
    this.slip = this.slip.map((v) => v * (1 - e));
    this.anchor = aim.map((v, k) => v + this.slip[k]);
    // Now and then a thought starts somewhere and runs through the brain.
    if (!this.still && open?.shape === 'brain' && !this.working && this.time > this.fired) {
      this.fired = this.time + 2.2 + Math.random() * 3;
      const own = open.dots[Math.floor(Math.random() * Math.max(1, open.dots.length))];
      if (own !== undefined && own < this.notes && this.picked < 0) this.ripple = [...this.at(own), 0];
    }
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
    const glow = this.low || this.slow ? null : this.glow;
    if (glow) glow.begin(); else gl.viewport(0, 0, this.canvas.width, this.canvas.height);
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
    const sparks = this.sparkle(), belt = this.belt();
    use(this.program2, this.sparkPlaces.map((p) => [p, 0]));
    camera(this.uniforms2);
    if (!this.low) { if (!this.slow) this.sky(reveal); use(this.program2, this.sparkPlaces.map((p) => [p, 0])); camera(this.uniforms2); points(this.stars, 1, STARS); }
    if (!this.dots) { glow?.end(this.time, 0.7); return; }
    if (!this.slow) this.surfaces(reveal);
    use(this.program2, this.sparkPlaces.map((p) => [p, 0]));
    camera(this.uniforms2);
    if (belt.length) {
      gl.bindBuffer(gl.ARRAY_BUFFER, this.sparkBuffer);
      gl.bufferData(gl.ARRAY_BUFFER, belt, gl.DYNAMIC_DRAW);
      points(this.sparkBuffer, 0, belt.length / 7);
    }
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
    gl.uniform4fv(u.on, this.onNow);
    this.findAtoms();
    set('unit', this.balls.length > 1 ? 1 : 0); set('atom', this.atomFar);
    const home = new Float32Array(MAX_BODIES * 4), state = new Float32Array(MAX_BODIES * 4), solid = new Float32Array(MAX_BODIES * 4), spin = new Float32Array(MAX_BODIES);
    this.balls.forEach((b, i) => {
      solid.set([...this.seen(b.at), this.solid(b)], i * 4);
      spin[i] = b.spin;
      home.set([...b.at, b.grow], i * 4);
      state.set([b.ripe, b.solid, b.morph, b.act], i * 4);
    });
    gl.uniform4fv(u.home, home);
    gl.uniform4fv(u.ball, solid);
    gl.uniform4fv(u.spin, spin);
    gl.uniform4fv(u.state, state);
    if (this.slow) {
      set('line', 1);
      const links = this.shownLinks();
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.lines);
      if (links) gl.drawElements(gl.LINES, links * 2, gl.UNSIGNED_SHORT, 0);
    }
    set('line', 0);
    gl.drawArrays(gl.POINTS, 0, this.dots);
    if (this.wire.count) {
      const w = this.uniforms4;
      use(this.program4, this.wirePlaces.map((p) => [p, 0]));
      camera(w);
      gl.uniform4fv(w.home, home); gl.uniform4fv(w.state, state); gl.uniform4fv(w.ball, solid); gl.uniform4fv(w.spin, spin);
      gl.uniform4fv(w.open_, Float32Array.from({ length: MAX_BODIES }, (_, i) => (['planet', 'star', 'ringed', 'brain'].includes(this.balls[i]?.shape) ? 1 : 0)));
      gl.uniform1f(w.clock, this.clock); gl.uniform1f(w.seek, this.seek); gl.uniform1f(w.close, this.close);
      // With thousands of links each one is fainter, or they would run together into one light.
      gl.uniform1f(w.strong, reveal * Math.min(1.3, Math.max(0.3, (700 / this.wire.ends.length) ** 0.6)));
      gl.bindBuffer(gl.ARRAY_BUFFER, this.wire.form);
      gl.vertexAttribPointer(this.wirePlaces[0], 4, gl.FLOAT, false, 32, 0);
      gl.vertexAttribPointer(this.wirePlaces[1], 4, gl.FLOAT, false, 32, 16);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.wire.info);
      gl.vertexAttribPointer(this.wirePlaces[2], 3, gl.FLOAT, false, 0, 0);
      gl.drawArrays(gl.LINES, 0, this.wire.count);
    }
    this.drawAtoms(use, px);
    glow?.end(this.time, 0.55 - 0.34 * this.close);
  }

  private sky(reveal: number): void {
    const gl = this.gl!, painter = this.painter('sky');
    if (!painter) return;
    const u = painter.where;
    for (let n = 0; n < 10; n++) gl.disableVertexAttribArray(n);
    gl.useProgram(painter.program);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.square);
    gl.enableVertexAttribArray(painter.corner);
    gl.vertexAttribPointer(painter.corner, 2, gl.FLOAT, false, 0, 0);
    gl.uniform4f(u.rect, -1, -1, 1, 1);
    gl.uniform2f(u.lens, this.width / this.height / FOCAL, 1 / FOCAL);
    gl.uniform2f(u.off, 0, 0);
    gl.uniformMatrix3fv(u.turnBack, false, [...this.along(1, 0, 0), ...this.along(0, 1, 0), ...this.along(0, 0, 1)]);
    gl.uniform3f(u.eye, 0, 0, 0);
    gl.uniform1f(u.there, reveal * (1 - 0.6 * this.close)); gl.uniform1f(u.crown, 0); gl.uniform1f(u.dive, 0); gl.uniform1f(u.time, this.time);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.disableVertexAttribArray(painter.corner);
  }

  /** The ground, the gas and the light of each world, the furthest first. */
  private surfaces(reveal: number): void {
    const gl = this.gl!, aspect = this.width / this.height, c = this.cam, eye = this.eye();
    const suns = this.balls.filter((_, i) => this.space.spots[i]?.role === 'sun'), lamp = this.along(-0.7, 0.42, 0.58);
    const order = this.balls.map((b, i) => ({ b, i, s: this.seen(b.at) })).sort((x, y) => x.s[2] - y.s[2]);
    for (let n = 0; n < 10; n++) gl.disableVertexAttribArray(n);
    for (const { b, i, s } of order) {
      const crown = this.space.spots[i]?.role === 'sun' && b.shape !== 'star' ? b.grow * (BALL[b.shape] ?? 0.95) : 0;
      // While it changes its shape the old ground goes first, then the new one comes.
      const early = b.from !== null && b.morph < 0.45, shape = early ? b.from!.shape : b.shape, there = (early ? 1 - b.morph / 0.45 : b.from ? Math.max(0, (b.morph - 0.55) / 0.45) : 1) * reveal * (this.focus < 0 || i === this.focus ? 0.35 + 0.65 * b.act : this.wide_ * b.act);
      if (there < 0.01) continue;
      const r = Math.max(COVER[shape] * b.grow, crown * 3.7), d = -s[2];
      if (d < -r) continue;
      let rect = [-1, -1, 1, 1];
      if (d > r * 1.05) {
        const half = (r * FOCAL) / Math.sqrt(d * d - r * r), x = (s[0] * FOCAL) / aspect / d + this.off.x, y = (s[1] * FOCAL) / d + this.off.y, w = (half * 1.12) / aspect, h = half * 1.12;
        rect = [Math.max(-1, x - w), Math.max(-1, y - h), Math.min(1, x + w), Math.min(1, y + h)];
        if (rect[0] >= rect[2] || rect[1] >= rect[3]) continue;
      }
      const painter = this.painter(shape);
      if (!painter) continue;
      const u = painter.where, cs = Math.cos(b.spin), sn = Math.sin(b.spin), back = (v: number[]) => [v[0] * cs - v[2] * sn, v[1], v[0] * sn + v[2] * cs];
      const sun = suns.length && suns[0] !== b ? suns[0].at.map((v, k) => v - b.at[k]) : lamp, far = Math.hypot(...sun), light = sun.map((v, k) => (v / far) * (suns.length ? 0.8 : 1) + (suns.length ? lamp[k] * 0.45 : 0)), bright = Math.hypot(...light);
      gl.useProgram(painter.program);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.square);
      gl.enableVertexAttribArray(painter.corner);
      gl.vertexAttribPointer(painter.corner, 2, gl.FLOAT, false, 0, 0);
      gl.uniform4f(u.rect, rect[0], rect[1], rect[2], rect[3]);
      gl.uniform2f(u.lens, aspect / FOCAL, 1 / FOCAL);
      gl.uniform2f(u.off, this.off.x, this.off.y);
      gl.uniformMatrix3fv(u.turnBack, false, [...back(this.along(1, 0, 0)), ...back(this.along(0, 1, 0)), ...back(this.along(0, 0, 1))]);
      gl.uniform3fv(u.eye, back(eye.map((v, k) => v - b.at[k])));
      gl.uniform3fv(u.sun, back(light.map((v) => v / bright)));
      gl.uniform3fv(u.own, b.look.rgb);
      gl.uniform1f(u.time, this.time); gl.uniform1f(u.there, there); gl.uniform1f(u.size, b.grow); gl.uniform1f(u.crown, crown);
      gl.uniform1f(u.folds, 0.15 + 0.85 * b.ripe);
      gl.uniform1f(u.pixel, 2 / FOCAL / this.canvas.height);
      const deep = Math.max(0, Math.min(1, 1.5 - c.dist / Math.max(1e-4, this.atomSize() * 7)));
      gl.uniform1f(u.dive, i === this.focus ? deep * deep * (3 - 2 * deep) : 0);
      gl.uniform1f(u.close, i === this.focus ? Math.max(0, Math.min(1, 1.25 - c.dist / Math.max(0.01, b.grow))) : 0);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, (early ? b.earlier : b.skin)?.texture ?? this.nothing);
      gl.uniform1i(u.map, 0);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.disableVertexAttribArray(painter.corner);
    }
  }

  /** The notes right in front of the camera. */
  private findAtoms(): void {
    this.atoms = [];
    this.atomFar = 0;
    const b = this.ball, size = this.atomSize();
    if (!b || this.close < 0.02 || b.morph < 1 || this.age < 1) return;
    const pixels = (FOCAL * this.height) / 2, most = Math.min((size * pixels) / 30, this.cam.dist * 3), wide = this.width / this.height, near: Seen[] = [];
    for (const i of b.dots) {
      if (i >= this.notes) break;
      if (!this.on[this.dotList[i].group] || this.born[i] > this.clock) continue;
      const at = this.at(i), [x, y, z] = this.seen(at), far = -z;
      if (far < this.cam.dist * 0.05 || far > most || Math.abs(x) - size * 2 > (far * wide * 1.4) / FOCAL || Math.abs(y) - size * 2 > (far * 1.5) / FOCAL || this.behind(at, b)) continue;
      const parts = this.data!.nodes[i].parts.reduce((sum, p) => sum + p[1], 0), links = this.links.get(i)?.length ?? 0;
      near.push({ i, x, y, z, far, size: size * (0.75 + 0.5 * Math.min(1, links / 14)), parts, links, rgb: this.looks[this.dotList[i].group].rgb, seed: hash(this.dotList[i].key), light: 1 });
    }
    near.sort((x, y) => x.far - y.far);
    const count = this.low ? 8 : this.width < 760 ? 14 : ATOMS;
    this.atomFar = (near.length > count ? near[count].far : most) * Math.min(1, this.close * 1.6);
    for (const a of near.slice(0, count)) {
      const t = Math.max(0, Math.min(1, (a.far / this.atomFar - 0.62) / 0.38));
      a.light = (1 - t * t * (3 - 2 * t)) * Math.min(1, a.far / this.cam.dist / 0.25) * (this.seek > 0.05 && !this.hot[a.i] ? 1 - 0.8 * this.seek : 1);
      if (a.light > 0.01) this.atoms.unshift(a);
    }
  }

  private drawAtoms(use: (program: WebGLProgram | null, places: [number, number][]) => void, px: number): void {
    if (!this.atoms.length) return;
    const gl = this.gl!, u = this.uniforms3, c = this.cam, matter = this.stuff;
    matter.clear();
    const turn = (x: number, y: number, z: number) => {
      const X = x * Math.cos(c.yaw) + z * Math.sin(c.yaw), Z = -x * Math.sin(c.yaw) + z * Math.cos(c.yaw);
      return [X, y * Math.cos(c.pitch) - Z * Math.sin(c.pitch), y * Math.sin(c.pitch) + Z * Math.cos(c.pitch)];
    };
    for (const a of this.atoms) matter.add(a, this.time, (FOCAL * this.height) / 2, turn);
    use(this.program3, this.matterPlaces.map((p) => [p, 0]));
    gl.uniform2f(u.off, this.off.x, this.off.y);
    gl.uniform1f(u.focal, FOCAL); gl.uniform1f(u.aspect, this.width / this.height); gl.uniform1f(u.time, this.time);
    gl.uniform1f(u.high, (this.height * this.ratio) / 2);
    gl.lineWidth(Math.max(1, px));
    for (const [list, how] of [[matter.lines, gl.LINES], [matter.solid, gl.POINTS], [matter.light, gl.POINTS]] as const) {
      gl.uniform1f(u.line, how === gl.LINES ? 1 : 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.matter);
      gl.bufferData(gl.ARRAY_BUFFER, list.data.subarray(0, list.length), gl.DYNAMIC_DRAW);
      gl.vertexAttribPointer(this.matterPlaces[0], 4, gl.FLOAT, false, 32, 0);
      gl.vertexAttribPointer(this.matterPlaces[1], 4, gl.FLOAT, false, 32, 16);
      gl.drawArrays(how, 0, list.length / 8);
    }
  }

  /** Dust and rocks that go around with the planets, and now and then a comet. */
  private belt(): Float32Array {
    const there = this.wide_ * (this.low || this.slow ? 0 : 1), reach = this.space.reach;
    if (there < 0.05 || this.balls.length < 4) return new Float32Array(0);
    const rocks = this.width < 760 ? 420 : 1100, tail = 46, out = new Float32Array((rocks + tail) * 7), size = this.cam.dist * 0.9;
    for (let i = 0; i < rocks; i++) {
      const one = hash(`rock ${i}`), two = hash(`rock ${i}~`), three = hash(`~rock ${i}`), outer = i % 4 === 0;
      const r = outer ? reach * (1.05 + 0.16 * two ** 2) : reach * (0.3 + 0.66 * two), a = one * TAU + this.turned * 0.035 * (outer ? 0.7 : 1.15), light = (outer ? 0.6 : 0.3) * there * (0.35 + three);
      out.set([Math.cos(a) * r, (three - 0.5) * reach * (outer ? 0.035 : 0.05), Math.sin(a) * r, (1.1 + 2.6 * three ** 5) * size, light * 0.86, light * 0.9, light], i * 7);
    }
    const way = (this.time / 17) % 1, which = Math.floor(this.time / 17), side = hash(`comet ${which}`) * TAU;
    // It comes from outside, passes the sun and leaves again; the tail points away from the sun.
    if (way < 0.5) for (let k = 0; k < tail; k++) {
      const t = (way / 0.5) * 2 - 1, x = t * reach * 1.5, y = (0.25 + 0.5 * hash(`~comet ${which}`)) * reach * (0.55 + 0.6 * t * t), far = Math.hypot(x, y) || 1, back = 1 + (k / tail) * 0.3 * (reach / far) ** 0.4, light = there * Math.sin(way * TAU) * (1 - k / tail) ** 2 * (k ? 0.7 : 1.4);
      const X = x * back * Math.cos(side) - y * back * Math.sin(side), Z = x * back * Math.sin(side) + y * back * Math.cos(side);
      out.set([X, reach * 0.12 * t * back, Z, (k ? 5 + k * 0.16 : 9) * size, light * 0.62, light * 0.86, light], (rocks + k) * 7);
    }
    return out;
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
      // A short tail behind each of them. On a planet they fly from town to town in a bow, and the tail is longer.
      const round = GROUND.includes(ball.shape) && this.ballOf[a] === this.ballOf[b], tail = round ? 16 : 4, big = this.balls.length > 1 ? ball.grow : 1, f = from.map((v, k) => v - ball.at[k]), g = to.map((v, k) => v - ball.at[k]);
      const apart = round ? Math.hypot(...f.map((v, k) => v - g[k])) / Math.max(0.01, ball.grow) : 0;
      for (let k = 0; k < tail; k++) {
        const t = Math.max(0, s.at - k * (round ? 0.012 : 0.018)), l = light * (1 - k / (tail + 0.1)) * (round ? 0.8 : 1), p = f.map((v, n) => v + (g[n] - v) * t);
        if (round) {
          const flat = Math.hypot(...p) || 1, up = (ball.grow * (1.01 + 0.16 * apart * Math.sin(t * Math.PI))) / flat;
          for (let n = 0; n < 3; n++) p[n] *= up;
          if (k === 0 && this.behind(p.map((v, n) => v + ball.at[n]), ball)) break;
        }
        out.push(p[0] + ball.at[0], p[1] + ball.at[1], p[2] + ball.at[2], (k ? (round ? 7 : 9 - k) : 15) * big, (rgb[0] * 0.6 + 0.4) * l, (rgb[1] * 0.6 + 0.4) * l, (rgb[2] * 0.6 + 0.4) * l);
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
    const d = this.draw, there = this.wide_, area = this.frameAt, { spots } = this.space;
    if (there < 0.02) return;
    // Each leaves a trail of light behind it on its way.
    spots.forEach(({ parent, ring, lean, angle, speed, role }, i) => {
      if (parent < 0 || !this.balls[i]) return;
      const o = this.balls[parent].at, from = angle + this.turned * speed - Math.asin(Math.min(0.9, (spots[i].radius * 1.02) / ring)), rgb = this.balls[i].look.rgb, steps = role === 'moon' ? 40 : 90, long = role === 'moon' ? 3.6 : 2.6, wide = role === 'moon' ? 1.4 : 2.4;
      let last: [number, number, number, number] | null = null;
      for (let k = 0; k <= steps; k++) {
        const t = k / steps, a = from - t * long, s = this.project([o[0] + Math.cos(a) * ring, o[1] + Math.sin(a) * ring * lean, o[2] + Math.sin(a) * ring]);
        if (s && last) {
          d.globalAlpha = there * (0.62 * (1 - t) ** 2.4 + 0.05 * (1 - t));
          d.strokeStyle = mixed(rgb);
          d.lineWidth = Math.max(0.6, wide * (1 - t));
          d.beginPath(); d.moveTo(last[0], last[1]); d.lineTo(s[0], s[1]); d.stroke();
        }
        last = s;
      }
    });
    d.lineWidth = 1;
    if (area.quiet) return;
    const taken: [number, number][] = [], data = this.data!, suns = spots.findIndex((s) => s.role === 'sun');
    this.balls.map((b, i) => ({ b, i, s: this.project(b.at) })).sort((x, y) => (x.s?.[2] ?? 0) - (y.s?.[2] ?? 0)).forEach(({ b, i, s }) => {
      if (!s || i === this.focus) return;
      const count = b.groups.reduce((sum, g) => sum + (this.now.per[g] ?? data.groups[g].count), 0), x = s[0];
      // Below it, or above it when another name is already there.
      const free = (at: number) => !taken.some(([a, c]) => Math.abs(a - x) < 100 && Math.abs(c - at) < 40), half = this.wide(b, s[2]), below = Math.min(area.bottom - 26, s[1] + half * 0.72 + 30);
      let y = [below, s[1] - half * 0.8 - 26, below + 24, below + 46].find(free) ?? below + 68;
      if (!inside(x, y)) return;
      taken.push([x, y]);
      d.globalAlpha = there * (this.overBall < 0 || this.overBall === i ? 1 : 0.5) * (1 - 0.5 * this.searchNow);
      d.textAlign = 'center';
      d.font = `600 ${this.width < 760 ? 15 : i === suns ? 20 : 17}px ${FONT}`;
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
      const points = open.layout.hubs.map((hub, n) => ({ g: open.groups[n], s: hub && this.now.per[open.groups[n]] && !this.behind(this.place(open, hub), open) ? this.project(this.place(open, hub)) : null }));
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
            d.strokeStyle = 'rgba(255,255,255,.34)';
            d.beginPath();
            d.moveTo(x + side * 4, y + (ly - y) * 0.1);
            d.lineTo(x + (end - x) * 0.6, ly);
            d.lineTo(end + side * (w + 4), ly);
            d.stroke();
          }
          d.fillStyle = '#fff';
          d.beginPath(); d.arc(x, y, 2.2, 0, TAU); d.fill();
        });
      }
    }
    if (this.flare > 0.01) this.usedNotes(open ? settled : 1, inside);
    const at = this.picked >= 0 ? this.picked : this.hover;
    if (at >= 0 && at < this.notes) {
      const s = this.project(this.at(at)), node = data.nodes[at];
      if (s) {
        const wide = Math.max(9, Math.min(this.height * 0.3, (this.atomSize() * 1.1 * FOCAL * this.height) / 2 / s[2])), out = wide * 0.707;
        d.globalAlpha = wide > 40 ? 0.35 : 1; d.strokeStyle = '#fff';
        d.beginPath(); d.arc(s[0], s[1], wide, 0, TAU); d.stroke();
        const side = s[0] > this.width - 260 ? -1 : 1;
        d.globalAlpha = 1;
        d.beginPath(); d.moveTo(s[0] + side * out, s[1] - out); d.lineTo(s[0] + side * (out + 17), s[1] - out - 17); d.stroke();
        const group = data.groups[this.dotList[at].group];
        const links = this.links.get(at)?.length ?? 0;
        d.strokeStyle = '#fff';
        this.tag(s[0] + side * (out + 21), s[1] - out - 17, node.title, links ? `${group.name}, ${links} ${links === 1 ? 'link' : 'links'}` : group.name, mixed(this.looks[this.dotList[at].group].rgb), 1, side);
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
    const near: [number, number, [number, number, number, number]][] = [], atom = this.atomSize(), own = this.ball!;
    for (let i = 0; i < this.notes; i++) {
      if (this.ballOf[i] !== this.focus || !this.on[this.dotList[i].group] || this.timeline!.born[i] > this.age || i === this.hover || this.flare > 0.1 && this.used.includes(i) || this.wantSeek && this.found && !this.hot[i]) continue;
      const at = this.at(i), s = this.project(at);
      if (s && inside(s[0], s[1] - (small ? 44 : 20)) && inside(s[0] + this.length(i), s[1]) && Math.abs(s[2] - this.cam.dist) < this.cam.dist * 0.5 && !this.behind(at, own)) {
        near.push([Math.abs(s[2] - this.cam.dist) * 300 + Math.hypot(s[0] - midX, s[1] - midY) * 0.5 - Math.min(160, (this.links.get(i)?.length ?? 0) * 8), i, s]);
      }
    }
    near.sort((a, b) => a[0] - b[0]);
    const taken = [...(this.flare > 0.1 ? this.used : []), ...(this.hover >= 0 ? [this.hover] : [])].map((i) => this.project(this.at(i))).filter((s) => s !== null), d = this.draw;
    // On the phone "Show all of it" stands in the corner.
    if (small) taken.push([this.width - 90, 116, 0, 0]);
    const had = taken.length;
    for (const [, i, s] of near.slice(0, 60)) {
      if (taken.length - had > (small ? 5 : 9)) break;
      if (taken.some((b) => Math.abs(b[0] - s[0]) < 230 && Math.abs(b[1] - s[1]) < 46)) continue;
      taken.push(s);
      const alpha = 0.9 * settled * Math.min(1, ((this.nearFrom() - this.cam.dist) / this.base()) * 8);
      d.globalAlpha = Math.max(0, alpha); d.strokeStyle = 'rgba(255,255,255,.4)';
      const wide = Math.min(170, (atom * 0.8 * FOCAL * this.height) / 2 / s[2]), x = s[0] + wide * 0.7, y = s[1] - wide * 0.7;
      d.beginPath(); d.moveTo(x + 4, y - 4); d.lineTo(x + 14, y - 13); d.stroke();
      const parts = this.data!.nodes[i].parts.reduce((sum, p) => sum + p[1], 0), links = this.links.get(i)?.length ?? 0;
      this.tag(x + 16, y - 6, this.data!.nodes[i].title, wide > 60 ? `${parts} ${parts === 1 ? 'paragraph' : 'paragraphs'}, ${links} ${links === 1 ? 'link' : 'links'}` : '', mixed(this.looks[this.dotList[i].group].rgb), Math.max(0, alpha), 1);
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
