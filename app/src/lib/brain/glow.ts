/** The last step of every picture: bright things shine a little into the dark around them, as they do through a lens. */

const COVERING = `
attribute vec2 corner;
varying vec2 at;
void main() { at = corner; gl_Position = vec4(corner * 2. - 1., 0., 1.); }`;

const TOP = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec2 at;
uniform sampler2D from, over;
uniform vec2 step_;
uniform float first, seed, strong;`;

/** Half the size each time, with a soft filter. The first step only lets bright light through. */
const SMALLER = `${TOP}
vec3 take(vec2 p) {
  vec3 c = texture2D(from, p).rgb;
  float high = max(c.r, max(c.g, c.b));
  return mix(c, c * smoothstep(.12, .75, high), first);
}
void main() {
  vec3 c = take(at) * 4. + take(at + step_) + take(at - step_) + take(at + vec2(step_.x, -step_.y)) + take(at - vec2(step_.x, -step_.y));
  gl_FragColor = vec4(c / 8., 1.);
}`;

const LARGER = `${TOP}
void main() {
  vec3 c = texture2D(from, at + vec2(-step_.x * 2., 0.)).rgb + texture2D(from, at + vec2(step_.x * 2., 0.)).rgb + texture2D(from, at + vec2(0., -step_.y * 2.)).rgb + texture2D(from, at + vec2(0., step_.y * 2.)).rgb;
  c += 2. * (texture2D(from, at + step_).rgb + texture2D(from, at - step_).rgb + texture2D(from, at + vec2(step_.x, -step_.y)).rgb + texture2D(from, at - vec2(step_.x, -step_.y)).rgb);
  gl_FragColor = vec4(c / 12. * strong, 1.);
}`;

const TOGETHER = `${TOP}
void main() {
  vec3 c = texture2D(from, at).rgb + texture2D(over, at).rgb * strong;
  // Very bright light keeps its colour and turns white only at the very end.
  float high = max(c.r, max(c.g, c.b)), soft = high * (1. + high * .06) / (1. + high * .72);
  c = mix(c * soft / max(high, .0001), vec3(soft), smoothstep(1.2, 5., high) * .55) * 1.22;
  vec2 m = at - .5;
  c *= 1. - dot(m, m) * .34;
  // A grain nobody sees keeps the dark gradients from showing steps.
  float g = fract(sin(dot(gl_FragCoord.xy + seed, vec2(12.9898, 78.233))) * 43758.5453);
  gl_FragColor = vec4(c + (g - .5) / 255., 1.);
}`;

type Sheet = { texture: WebGLTexture; frame: WebGLFramebuffer; width: number; height: number };
type Step = { program: WebGLProgram; corner: number; where: Record<string, WebGLUniformLocation | null> };
const LEVELS = 5;

export class Glow {
  private sheets: Sheet[] = [];
  private readonly steps: Step[];
  private readonly kind: number;

  constructor(private readonly gl: WebGLRenderingContext, make: (vertex: string, fragment: string) => WebGLProgram, private readonly square: WebGLBuffer | null) {
    const half = gl.getExtension('OES_texture_half_float'), draw = gl.getExtension('EXT_color_buffer_half_float'), soft = gl.getExtension('OES_texture_half_float_linear');
    this.kind = half && draw && soft ? half.HALF_FLOAT_OES : gl.UNSIGNED_BYTE;
    this.steps = [SMALLER, LARGER, TOGETHER].map((source) => {
      const program = make(COVERING, source);
      return { program, corner: gl.getAttribLocation(program, 'corner'), where: Object.fromEntries(['from', 'over', 'step_', 'first', 'seed', 'strong'].map((n) => [n, gl.getUniformLocation(program, n)])) };
    });
  }

  resize(width: number, height: number): void {
    const gl = this.gl;
    for (const s of this.sheets) { gl.deleteTexture(s.texture); gl.deleteFramebuffer(s.frame); }
    this.sheets = [];
    for (let i = 0; i <= LEVELS; i++) {
      const w = Math.max(2, Math.round(width / 2 ** i)), h = Math.max(2, Math.round(height / 2 ** i)), texture = gl.createTexture(), frame = gl.createFramebuffer();
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, this.kind, null);
      for (const [name, value] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, name, value);
      gl.bindFramebuffer(gl.FRAMEBUFFER, frame);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
      this.sheets.push({ texture, frame, width: w, height: h });
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  }

  /** From here on everything is drawn on a sheet of its own. */
  begin(): void {
    this.gl.bindFramebuffer(this.gl.FRAMEBUFFER, this.sheets[0].frame);
    this.gl.viewport(0, 0, this.sheets[0].width, this.sheets[0].height);
  }

  end(time: number, strong: number): void {
    const { gl, sheets, steps } = this;
    for (let i = 0; i < 10; i++) gl.disableVertexAttribArray(i);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.square);
    const run = (step: Step, from: Sheet, to: Sheet | null, set: Record<string, number>, over?: Sheet) => {
      gl.useProgram(step.program);
      gl.enableVertexAttribArray(step.corner);
      gl.vertexAttribPointer(step.corner, 2, gl.FLOAT, false, 0, 0);
      gl.bindFramebuffer(gl.FRAMEBUFFER, to?.frame ?? null);
      gl.viewport(0, 0, to?.width ?? sheets[0].width, to?.height ?? sheets[0].height);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, (over ?? from).texture); gl.uniform1i(step.where.over, 1);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, from.texture); gl.uniform1i(step.where.from, 0);
      gl.uniform2f(step.where.step_, 0.5 / (to ?? from).width, 0.5 / (to ?? from).height);
      for (const [name, value] of Object.entries(set)) gl.uniform1f(step.where[name], value);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.disableVertexAttribArray(step.corner);
    };
    gl.disable(gl.BLEND);
    for (let i = 0; i < LEVELS; i++) run(steps[0], sheets[i], sheets[i + 1], { first: i ? 0 : 1 });
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    for (let i = LEVELS; i > 1; i--) run(steps[1], sheets[i], sheets[i - 1], { strong: 0.85 });
    gl.disable(gl.BLEND);
    run(steps[2], sheets[0], null, { strong, seed: (time * 60) % 97 }, sheets[1]);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }
}
