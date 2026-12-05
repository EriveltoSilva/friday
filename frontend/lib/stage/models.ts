/**
 * 3D holograms: GLB/glTF models rendered into a transparent canvas.
 *
 * three.js is imported on the first model only, so the stage boots without it.
 * Render modes: "holo" (models in a holo/ folder) = translucent fresnel
 * "ghost glass" with a scanning beam; "solid" = real PBR materials.
 * Both can bloom through a small hand-written, alpha-correct bloom pass
 * (three's UnrealBloomPass destroys canvas transparency).
 */

import type * as T from "three";
import type { GLTF } from "three/addons/loaders/GLTFLoader.js";
import type { ModelMode } from "./types";

export const MODEL_SIZE = 480; // CSS px; the canvas is square

type Three = typeof import("three");

interface Quad {
  scene: T.Scene;
  geometry: T.PlaneGeometry;
  material: T.ShaderMaterial;
  camera: T.OrthographicCamera;
}

interface BloomOptions {
  k: number; // glow strength
  sat: number; // glow saturation
  spread: number; // blur radius
}

interface Bloom {
  sceneTarget: T.WebGLRenderTarget;
  a: T.WebGLRenderTarget;
  b: T.WebGLRenderTarget;
  opts: BloomOptions;
  px: number;
  blur: Quad;
  composite: Quad;
}

interface ExplodePart {
  node: T.Object3D;
  home: T.Vector3;
  dir: T.Vector3;
  size: number;
  lag: number; // big parts leave first, small ones trail
}

export interface ModelScene {
  THREE: Three;
  renderer: T.WebGLRenderer;
  scene: T.Scene;
  camera: T.PerspectiveCamera;
  group: T.Group;
  mixer: T.AnimationMixer | null;
  bloom: Bloom | null;
  ghost: T.ShaderMaterial | null;
  beamSpan: number;
  parts: ExplodePart[];
  explodeSpread: number;
  explodeNow: number;
  bufferSize: number;
  lastT: number;
}

export interface ModelPose {
  rx: number;
  ry: number;
  rz: number;
  explode: number;
  scale: number;
  held: boolean;
}

export const isModelSrc = (src: string) => /\.(glb|gltf)(\?|$)/i.test(src);

/** The folder decides: holo/ renders as the hologram, everything else solid. */
export function modelModeFor(src: string, wanted?: string): ModelMode {
  if (wanted === "solid" || wanted === "holo") return wanted;
  return /\/holo\//i.test(src) ? "holo" : "solid";
}

let libs: Promise<{
  THREE: Three;
  GLTFLoader: typeof import("three/addons/loaders/GLTFLoader.js").GLTFLoader;
  RoomEnvironment: typeof import("three/addons/environments/RoomEnvironment.js").RoomEnvironment;
}> | null = null;

function loadThree() {
  libs ??= Promise.all([
    import("three"),
    import("three/addons/loaders/GLTFLoader.js"),
    import("three/addons/environments/RoomEnvironment.js"),
  ]).then(([THREE, loader, env]) => ({
    THREE,
    GLTFLoader: loader.GLTFLoader,
    RoomEnvironment: env.RoomEnvironment,
  }));
  return libs;
}

const asMesh = (n: T.Object3D) => ((n as T.Mesh).isMesh ? (n as T.Mesh) : null);
const asSkinned = (n: T.Object3D) =>
  (n as T.SkinnedMesh).isSkinnedMesh ? (n as T.SkinnedMesh) : null;
const materialsOf = (m: T.Mesh): T.Material[] =>
  (Array.isArray(m.material) ? m.material : [m.material]).filter(Boolean);

// ---------------------------------------------------------------- bloom

function quad(THREE: Three, fragmentShader: string, uniforms: Record<string, T.IUniform>): Quad {
  const scene = new THREE.Scene();
  const geometry = new THREE.PlaneGeometry(2, 2);
  const material = new THREE.ShaderMaterial({
    uniforms,
    depthTest: false,
    depthWrite: false,
    vertexShader:
      "varying vec2 vUv; void main(){ vUv=uv; gl_Position=vec4(position.xy,0.,1.); }",
    fragmentShader,
  });
  scene.add(new THREE.Mesh(geometry, material));
  return { scene, geometry, material, camera: new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1) };
}

const BLUR_FRAG = `varying vec2 vUv; uniform sampler2D tex; uniform vec2 dir;
void main(){ vec4 s = texture2D(tex,vUv)*0.227027;
s+=texture2D(tex,vUv+dir*1.3846)*0.3162162; s+=texture2D(tex,vUv-dir*1.3846)*0.3162162;
s+=texture2D(tex,vUv+dir*3.2308)*0.0702703; s+=texture2D(tex,vUv-dir*3.2308)*0.0702703;
gl_FragColor = s; }`;

const COMPOSITE_FRAG = `varying vec2 vUv; uniform sampler2D base;
uniform sampler2D glow; uniform float k; uniform float sat;
vec3 aces(vec3 c){ return clamp(c*(2.51*c+0.03)/(c*(2.43*c+0.59)+0.14), 0., 1.); }
void main(){ vec4 b = texture2D(base,vUv); vec4 g = texture2D(glow,vUv);
float l = dot(g.rgb, vec3(0.299,0.587,0.114));
vec3 gs = clamp(mix(vec3(l), g.rgb, sat), 0., 8.);
vec3 col = b.rgb + gs*k; float a = clamp(b.a + g.a*k*0.9, 0., 1.);
col = aces(col); col = pow(col, vec3(1./2.2));
gl_FragColor = vec4(col, a); }`;

function buildBloom(THREE: Three, renderer: T.WebGLRenderer, opts: BloomOptions): Bloom {
  const size = new THREE.Vector2();
  renderer.getDrawingBufferSize(size);
  const target = (w: number, h: number, samples = 0) =>
    new THREE.WebGLRenderTarget(w, h, {
      samples,
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
    });
  return {
    sceneTarget: target(size.x, size.y, 4),
    a: target(size.x / 2, size.y / 2),
    b: target(size.x / 2, size.y / 2),
    opts,
    px: opts.spread / (size.x / 2),
    blur: quad(THREE, BLUR_FRAG, { tex: { value: null }, dir: { value: new THREE.Vector2() } }),
    composite: quad(THREE, COMPOSITE_FRAG, {
      base: { value: null },
      glow: { value: null },
      k: { value: opts.k },
      sat: { value: opts.sat },
    }),
  };
}

function disposeBloom(b: Bloom): void {
  [b.sceneTarget, b.a, b.b].forEach((rt) => rt.dispose());
  [b.blur, b.composite].forEach((q) => {
    q.geometry.dispose();
    q.material.dispose();
  });
}

// ---------------------------------------------------------------- materials

/**
 * Translucent "veil" art is authored for opaque backdrops and vanishes over
 * live video. When most materials are faint veils, lift their opacity and
 * make them self-lit. lift: 0 = never, 1 = always, undefined = auto.
 */
function liftTranslucentArt(THREE: Three, obj: T.Object3D, lift?: number): number {
  if (lift === 0) return 0;
  const unique = new Set<T.Material>();
  obj.traverse((n) => {
    const m = asMesh(n);
    if (m) materialsOf(m).forEach((mat) => unique.add(mat));
  });
  if (lift !== 1) {
    const veils = [...unique].filter((m) => m.transparent && m.opacity > 0.02 && m.opacity < 0.5);
    if (unique.size === 0 || veils.length / unique.size < 0.5) return 0;
  }
  let lifted = 0;
  for (const m of unique) {
    if (!m.transparent || m.opacity <= 0.02) continue;
    if (lift !== 1 && m.opacity >= 0.5) continue;
    m.opacity = Math.min(1, m.opacity * 3);
    const std = m as T.MeshPhysicalMaterial;
    if (std.map) {
      // no mipmaps: deep mips of colourful thin-fibre art average to grey
      std.map.minFilter = THREE.LinearFilter;
      std.map.needsUpdate = true;
    }
    if ("emissive" in std) {
      if (std.map) {
        std.emissiveMap = std.map;
        std.emissive = new THREE.Color(0xffffff);
      } else std.emissive.copy(std.color);
      std.emissiveIntensity = 1;
    }
    if ("clearcoat" in std) std.clearcoat = 0;
    if ("specularIntensity" in std) std.specularIntensity = 0;
    if ("envMapIntensity" in std) std.envMapIntensity = 0;
    if ("metalness" in std) std.metalness = 0;
    m.needsUpdate = true;
    lifted++;
  }
  return lifted;
}

function ghostMaterial(THREE: Three, span: number): T.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: {
      cBase: { value: new THREE.Color(0.4, 0.75, 0.71) },
      cRim: { value: new THREE.Color(0.75, 1.0, 0.96) },
      rimPow: { value: 3.2 },
      baseA: { value: 0.12 },
      rimA: { value: 0.8 },
      boost: { value: 1.4 },
      uBeam: { value: 0 },
      uBeamW: { value: 0.0375 },
      uSpan: { value: span },
    },
    vertexShader: `
      #include <common>
      #include <skinning_pars_vertex>
      varying vec3 vN; varying vec3 vV; varying float vWy;
      void main() {
        #include <skinbase_vertex>
        #include <beginnormal_vertex>
        #include <skinnormal_vertex>
        #include <begin_vertex>
        #include <skinning_vertex>
        vec4 mv = modelViewMatrix * vec4(transformed, 1.0);
        vN = normalize(normalMatrix * objectNormal);
        vV = normalize(-mv.xyz);
        vWy = mv.y;
        gl_Position = projectionMatrix * mv;
      }`,
    fragmentShader: `
      uniform vec3 cBase; uniform vec3 cRim;
      uniform float rimPow; uniform float baseA; uniform float rimA; uniform float boost;
      uniform float uBeam; uniform float uBeamW; uniform float uSpan;
      varying vec3 vN; varying vec3 vV; varying float vWy;
      void main() {
        float f = pow(1.0 - abs(dot(normalize(vN), normalize(vV))), rimPow);
        vec3 col = mix(cBase, cRim, f) * (0.5 + f * boost);
        float a = clamp(baseA + f * rimA, 0.0, 1.0);
        // a scan beam that wraps around the model's height
        float y = vWy + uSpan * 0.5;
        float d = mod(y - uBeam, uSpan);
        d = min(d, uSpan - d);
        float b = exp(-pow(d / uBeamW, 2.0));
        col += cRim * b * (0.3 + f * 0.7);
        a = clamp(a + b * 0.16, 0.0, 1.0);
        gl_FragColor = vec4(col, a);
      }`,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
  });
}

// ---------------------------------------------------------------- bounds

/**
 * The box the model occupies through its whole animation (skinned meshes
 * only show their real shape once posed). Cached per file: measuring plays
 * every clip invisibly, which is slow.
 */
function measureBounds(THREE: Three, gltf: GLTF, src: string): T.Box3 {
  const obj = gltf.scene;
  const box = new THREE.Box3();
  const cacheKey = "stage-box:" + src;
  try {
    const cached = JSON.parse(localStorage.getItem(cacheKey) ?? "null");
    if (cached?.min && cached?.max) {
      box.min.fromArray(cached.min);
      box.max.fromArray(cached.max);
      return box;
    }
  } catch {
    // no cache
  }

  const addSkinned = () =>
    obj.traverse((n) => {
      const s = asSkinned(n);
      if (!s) return;
      s.skeleton.update();
      s.computeBoundingBox();
      if (s.boundingBox) box.union(s.boundingBox.clone().applyMatrix4(s.matrixWorld));
    });

  try {
    obj.traverse((n) => {
      if (asMesh(n) && !asSkinned(n)) box.expandByObject(n);
    });
    addSkinned();
    box.union(new THREE.Box3().setFromObject(obj));
    if (gltf.animations.length) {
      const probe = new THREE.AnimationMixer(obj);
      for (const clip of gltf.animations) {
        const action = probe.clipAction(clip);
        action.play();
        for (let i = 0; i <= 12; i++) {
          probe.setTime((clip.duration * i) / 12 || 0);
          obj.updateMatrixWorld(true);
          addSkinned();
        }
        action.stop();
      }
      probe.stopAllAction();
    }
  } catch {
    // keep whatever was measured
  }

  if (box.isEmpty()) box.setFromObject(obj);
  try {
    localStorage.setItem(cacheKey, JSON.stringify({ min: box.min.toArray(), max: box.max.toArray() }));
  } catch {
    // not cached, measured again next time
  }
  return box;
}

// ---------------------------------------------------------------- build

export async function buildModelScene(
  canvas: HTMLCanvasElement,
  url: string,
  mode: ModelMode,
  lift?: number,
): Promise<{ scene: ModelScene; lifted: number }> {
  const { THREE, GLTFLoader, RoomEnvironment } = await loadThree();
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
  renderer.setPixelRatio(pixelRatio);
  renderer.setSize(MODEL_SIZE, MODEL_SIZE, false);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, 1, 0.01, 100);
  camera.position.set(0, 0, 3.2);

  const gltf = await new GLTFLoader().loadAsync(url);
  const obj = gltf.scene;
  obj.updateMatrixWorld(true);
  obj.traverse((n) => {
    if (asSkinned(n)) n.frustumCulled = false; // bind-pose bounds lie
  });

  const box = measureBounds(THREE, gltf, url);
  obj.position.sub(box.getCenter(new THREE.Vector3()));
  const size = box.getSize(new THREE.Vector3());

  // Explode rig: with the model centred, each part's centre is its
  // outward direction. Works on any model made of several meshes.
  const parts: ExplodePart[] = [];
  obj.updateMatrixWorld(true);
  obj.traverse((n) => {
    if (!asMesh(n) || asSkinned(n)) return;
    const partBox = new THREE.Box3().setFromObject(n);
    if (partBox.isEmpty()) return;
    const dir = partBox.getCenter(new THREE.Vector3());
    if (dir.length() < 1e-4) dir.set(0, 1, 0);
    parts.push({
      node: n,
      home: n.position.clone(),
      dir: dir.normalize(),
      size: partBox.getSize(new THREE.Vector3()).length(),
      lag: 0,
    });
  });
  parts.sort((a, b) => b.size - a.size);
  parts.forEach((p, i) => (p.lag = parts.length > 1 ? (0.35 * i) / (parts.length - 1) : 0));

  const fit = 1.3 / (size.length() || 1); // breathing room inside the square
  const group = new THREE.Group();
  group.scale.setScalar(fit);
  group.add(obj);
  scene.add(group);

  let mixer: T.AnimationMixer | null = null;
  if (gltf.animations.length) {
    mixer = new THREE.AnimationMixer(obj);
    gltf.animations.forEach((clip) => mixer!.clipAction(clip).play());
  }

  let ghost: T.ShaderMaterial | null = null;
  let lifted = 0;
  const beamSpan = Math.max(size.y * fit, 0.2);
  if (mode === "holo") {
    ghost = ghostMaterial(THREE, beamSpan);
    obj.traverse((n) => {
      const m = asMesh(n);
      if (m) m.material = ghost!;
    });
  } else {
    renderer.toneMappingExposure = 0.82;
    scene.environment = new THREE.PMREMGenerator(renderer).fromScene(
      new RoomEnvironment(),
      0.04,
    ).texture;
    scene.add(new THREE.AmbientLight(0xffffff, 0.28));
    const key = new THREE.DirectionalLight(0xffffff, 1.1);
    key.position.set(2, 3, 4);
    scene.add(key);
    obj.traverse((n) => {
      const m = asMesh(n);
      if (!m) return;
      materialsOf(m).forEach((mat) => {
        if ("envMapIntensity" in mat) (mat as T.MeshStandardMaterial).envMapIntensity = 0.65;
      });
    });
    lifted = liftTranslucentArt(THREE, obj, lift);
  }

  const bloom =
    mode === "holo"
      ? buildBloom(THREE, renderer, { k: 0.85, sat: 1.0, spread: 2.2 })
      : lifted
        ? buildBloom(THREE, renderer, { k: 2.2, sat: 2.6, spread: 2.6 })
        : null;

  return {
    lifted,
    scene: {
      THREE,
      renderer,
      scene,
      camera,
      group,
      mixer,
      bloom,
      ghost,
      beamSpan,
      parts,
      explodeSpread: (size.length() || 1) * 0.55,
      explodeNow: 0,
      bufferSize: Math.round(MODEL_SIZE * pixelRatio),
      lastT: performance.now(),
    },
  };
}

// ---------------------------------------------------------------- frame

/** Re-render at the displayed size (on settle only) so stretched models stay sharp. */
function ensureResolution(ms: ModelScene, scale: number, held: boolean): void {
  if (held) return;
  const want = Math.round(
    Math.min(2048, Math.max(MODEL_SIZE, MODEL_SIZE * (window.devicePixelRatio || 1) * scale)),
  );
  if (Math.abs(want - ms.bufferSize) / ms.bufferSize < 0.25) return;
  ms.bufferSize = want;
  ms.renderer.setPixelRatio(1);
  ms.renderer.setSize(want, want, false);
  if (ms.bloom) {
    const opts = ms.bloom.opts;
    disposeBloom(ms.bloom);
    ms.bloom = buildBloom(ms.THREE, ms.renderer, opts);
  }
}

function applyExplode(ms: ModelScene, target: number): void {
  if (!ms.parts.length) return;
  const cur = ms.explodeNow;
  if (Math.abs(target - cur) < 0.001 && cur === 0) return;
  ms.explodeNow = Math.abs(target - cur) < 0.001 ? target : cur + (target - cur) * 0.022;
  for (const p of ms.parts) {
    let f = (ms.explodeNow - p.lag) / (1 - p.lag || 1);
    f = Math.max(0, Math.min(1, f));
    f = f * f * (3 - 2 * f); // smoothstep
    p.node.position.copy(p.home).addScaledVector(p.dir, f * ms.explodeSpread);
  }
}

export function renderModel(ms: ModelScene, pose: ModelPose): void {
  ms.group.rotation.set(pose.rx, pose.ry, pose.rz);
  applyExplode(ms, pose.explode);
  const now = performance.now();
  ms.mixer?.update(Math.min((now - ms.lastT) / 1000, 0.05));
  ms.lastT = now;
  ensureResolution(ms, pose.scale, pose.held);

  if (ms.ghost) ms.ghost.uniforms.uBeam.value = ((Date.now() % 6000) / 6000) * ms.beamSpan;

  const r = ms.renderer;
  const b = ms.bloom;
  if (!b) {
    r.render(ms.scene, ms.camera);
    return;
  }
  r.setRenderTarget(b.sceneTarget);
  r.render(ms.scene, ms.camera);
  const u = b.blur.material.uniforms;
  let src = b.sceneTarget;
  // three rounds of separable gaussian blur, widening each round
  for (const [step, out1, out2] of [
    [1, b.a, b.b],
    [2, b.a, b.b],
    [3, b.a, b.b],
  ] as const) {
    u.tex.value = src.texture;
    u.dir.value.set(b.px * step, 0);
    r.setRenderTarget(out1);
    r.render(b.blur.scene, b.blur.camera);
    u.tex.value = out1.texture;
    u.dir.value.set(0, b.px * step);
    r.setRenderTarget(out2);
    r.render(b.blur.scene, b.blur.camera);
    src = out2;
  }
  b.composite.material.uniforms.base.value = b.sceneTarget.texture;
  b.composite.material.uniforms.glow.value = b.b.texture;
  r.setRenderTarget(null);
  r.render(b.composite.scene, b.composite.camera);
}

export function disposeModel(ms: ModelScene): void {
  try {
    ms.mixer?.stopAllAction();
    if (ms.bloom) disposeBloom(ms.bloom);
    ms.scene.traverse((n) => {
      const m = asMesh(n);
      if (!m) return;
      m.geometry?.dispose();
      materialsOf(m).forEach((mat) => {
        (mat as T.MeshStandardMaterial).map?.dispose();
        mat.dispose();
      });
    });
    ms.renderer.dispose();
  } catch {
    // best effort
  }
}
