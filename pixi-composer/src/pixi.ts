import {
  Application,
  BlurFilter,
  ColorMatrixFilter,
  Container,
  defaultFilterVert,
  Filter,
  GlProgram,
  Rectangle,
  Sprite,
  Texture,
} from "pixi.js";
import { stage, type Setup } from "./output";
import type { Effects, Layer } from "./effects";
import type { Camera, Pose } from "./camera";
import type { Track } from "./world";
import {
  evaluator,
  focusBlur,
  verifySample,
  type Sample,
  type Evaluation,
} from "./evaluation";
import { emitter } from "./emitter";
import { surface } from "./drawing";
import { lighting } from "./pixiPbr";
import { load } from "./pixiModel";
import { volume } from "./pixi3d";
import { artwork } from "./pixiArt";

function bloom(fx: Effects) {
  return new Filter({
    glProgram: GlProgram.from({
      vertex: defaultFilterVert,
      fragment: `
 in vec2 vTextureCoord;
 out vec4 finalColor;
 uniform sampler2D uTexture;
 uniform highp vec4 uInputSize;
 uniform vec4 uInputClamp;
 uniform vec3 glow;
 void main(){
   vec4 base=texture(uTexture,vTextureCoord);
   vec3 light=vec3(0.);
   for(int i=0;i<24;i++){
     float a=float(i)*2.399963;
     vec2 offset=vec2(cos(a),sin(a))*glow.y*sqrt((float(i)+.5)/24.)*uInputSize.zw;
     vec4 sampleColor=texture(uTexture,clamp(vTextureCoord+offset,uInputClamp.xy,uInputClamp.zw));
     float luma=dot(sampleColor.rgb,vec3(.2126,.7152,.0722));
     light+=sampleColor.rgb*smoothstep(glow.z-.09,glow.z+.09,luma);
   }
   vec3 halo=1.-exp(-glow.x*light/24.);
   finalColor=base+(1.-base)*vec4(halo,max(max(halo.r,halo.g),halo.b));
 }`,
    }),
    resources: {
      params: {
        glow: {
          value: new Float32Array([
            fx.bloom!,
            fx.radius ?? 12,
            fx.threshold ?? 0.7,
          ]),
          type: "vec3<f32>",
        },
      },
    },
    resolution: "inherit",
  });
}

function layer(parent: Container, name: Layer, setup: Setup) {
  const node = parent.addChild(new Container());
  node.sortableChildren = true;
  const fx = setup.effects?.[name] ?? {};
  const filters: Filter[] = [];
  if (fx.brightness != null || fx.contrast != null || fx.saturate != null) {
    const color = new ColorMatrixFilter();
    color.brightness(fx.brightness ?? 1, false);
    color.contrast((fx.contrast ?? 1) - 1, true);
    color.saturate((fx.saturate ?? 1) - 1, true);
    color.resolution = "inherit";
    filters.push(color);
  }
  const blur = new BlurFilter({
    strength: 0,
    quality: 3,
    resolution: "inherit",
  });
  const spec = setup.timeline;
  if (
    fx.blur ||
    spec?.shot?.focus_blur?.[name] ||
    spec?.previous?.focus_blur?.[name]
  )
    filters.push(blur);
  if (fx.bloom) filters.push(bloom(fx));
  if (filters.length) {
    node.filterArea = new Rectangle(0, 0, ...setup.canvas);
    node.filters = filters;
  }
  return {
    node,
    sync(at: number) {
      const strength = spec
        ? focusBlur(spec, at, name, fx.blur ?? 0)
        : (fx.blur ?? 0);
      blur.enabled = strength > 0;
      if (blur.enabled) blur.strength = strength;
    },
  };
}

export type VolumePass = {
  canvas: HTMLCanvasElement;
  sync: (frame: Evaluation, at: number, only?: string, omit?: string) => void;
  inspect: (id: string, frame: Evaluation, at: number) => unknown;
  dispose: () => void;
};

async function compose(
  setup: Setup,
  raster: CanvasRenderingContext2D,
  external?: VolumePass,
) {
  const [width, height] = setup.canvas,
    resolution = setup.supersample ?? 1;

  const spec = setup.timeline;
  const evaluate = spec && evaluator(spec, setup.canvas, false);
  let at = 0,
    frame: Evaluation,
    legacy: Camera | undefined;
  function seek(t: number) {
    at = t;
    frame = evaluate!(at, legacy);
    return frame.poses;
  }
  const clock = {
    async update(sample: Sample) {
      if (!spec) return sample.poses;
      legacy = sample.camera ? [...sample.camera, 0, 1600, 0, 0] : undefined;
      const poses = seek(sample.at!);
      verifySample(sample, frame);
      return poses;
    },
    seek: evaluate ? seek : undefined,
    current: evaluate ? () => frame : undefined,
  };
  // Pure Three.js shots can go straight to the common output stage. For flat
  // overlays and layer filters, composite the rendered volume in the middle plane.
  if (
    external &&
    spec &&
    spec.tracks.every(
      (t) => t.worldDepth != null && !t.moves.some((m) => m.emitter),
    ) &&
    !Object.keys(setup.effects ?? {}).length &&
    !Object.keys(spec.shot?.focus_blur ?? {}).length &&
    !Object.keys(spec.previous?.focus_blur ?? {}).length
  ) {
    return {
      ...clock,
      inspect3d: (id: string) => external.inspect(id, frame, at),
      async draw(_poses: Record<string, Pose>, only?: string, omit?: string) {
        external.sync(frame, at, only, omit);
        raster.clearRect(0, 0, raster.canvas.width, raster.canvas.height);
        raster.drawImage(external.canvas, 0, 0);
      },
      dispose: external.dispose,
    };
  }
  const app = new Application();
  await app.init({
    width,
    height,
    resolution,
    autoStart: false,
    preference: "webgl",
    antialias: true,
    backgroundAlpha: 0,
    preserveDrawingBuffer: true,
  });
  const planes = new Map(
    (["far", "middle", "near"] as const).map((name) => [
      name,
      layer(app.stage, name, setup),
    ]),
  );
  const parent = (id: string) =>
    planes.get(setup.objects[id].layer ?? "middle")!.node;
  const images = new Map<string, ReturnType<typeof artwork>>();
  const tracks =
    spec?.tracks ??
    Object.entries(setup.objects).map(
      ([id, art]) =>
        ({ id, size: art.size, moves: [] as Track["moves"] }) as Track,
    );
  const masks = new Set(tracks.map((t) => t.matte).filter(Boolean));
  const volumes: ReturnType<typeof volume>[] = [];
  const sprays: ((solo: boolean) => void)[] = [];
  const spatial = tracks.filter((t) => t.worldDepth != null);
  // Only depth_range scenes merge all objects into one Z buffer. Existing
  // fixed-depth stages allow flat artwork between independently stacked solids.
  const studio = external ? undefined : await lighting(setup);
  const sources = external ? new Map() : await load(setup);
  const plate =
    external &&
    planes
      .get("middle")!
      .node.addChild(new Sprite(Texture.from(external.canvas, true)));
  plate?.scale.set(1 / resolution);
  if (plate) plate.zIndex = spatial[0].z;
  const groups = setup.volume ? [spatial] : spatial.map((t) => [t]);
  for (const group of external ? [] : groups) {
    if (!group.length) continue;
    const space = volume(setup.canvas, group, studio, sources, spec!);
    space.view.zIndex = group[0].z;
    parent(group[0].id).addChild(space.view);
    volumes.push(space);
  }
  for (const track of tracks) {
    const { id } = track;
    if (track.worldDepth == null) {
      const picture = artwork(
        setup.objects[id].parts,
        track,
        spec,
        () => at,
        resolution,
      );
      images.set(id, picture);
      parent(id).addChild(picture.sprite);
    }
    for (const m of track.moves)
      if (m.emitter) {
        const c = surface(width * resolution, height * resolution);
        const sprite = parent(id).addChild(
          new Sprite(Texture.from(c.canvas, true)),
        );
        sprite.scale.set(1 / resolution);
        sprite.zIndex = track.z + 0.1;
        const paint = emitter(
          spec!,
          track,
          m,
          setup.canvas,
          () => at,
          () => frame.camera,
          () => !sprite.visible,
        );
        sprays.push((solo) => {
          sprite.visible = !solo;
          if (solo) return;
          c.clearRect(0, 0, c.canvas.width, c.canvas.height);
          c.save();
          c.scale(resolution, resolution);
          c.translate(width / 2, height / 2);
          paint(c);
          c.restore();
          sprite.texture.source.update();
        });
      }
  }
  for (const t of tracks)
    if (t.matte)
      images.get(t.id)!.sprite.setMask({
        mask: images.get(t.matte)!.sprite,
        channel: "alpha",
        inverse: !!t.invert_matte,
      });
  return {
    ...clock,
    inspect3d(id: string) {
      if (!frame) return;
      if (external) return external.inspect(id, frame, at);
      for (const space of volumes) {
        const report = space.inspect(id, frame, at);
        if (report) return report;
      }
    },
    async draw(poses: Record<string, Pose>, only?: string, omit?: string) {
      for (const plane of planes.values()) plane.sync(at);
      for (const [id, picture] of images) {
        picture.sprite.visible =
          masks.has(id) || ((!only || only === id) && id !== omit);
        picture.sync(poses[id]);
      }
      external?.sync(frame, at, only, omit);
      plate?.texture.source.update();
      for (const space of volumes) space.sync(frame, at, only, omit);
      for (const spray of sprays) spray(!!only);
      app.render();
      if (!("gl" in app.renderer) || app.renderer.gl.isContextLost())
        throw Error("PixiJS lost the WebGL context");
      raster.clearRect(0, 0, raster.canvas.width, raster.canvas.height);
      raster.drawImage(app.canvas, 0, 0);
    },
    dispose() {
      for (const space of volumes) space.dispose();
      studio?.dispose();
      external?.dispose();
      app.destroy(
        { removeView: true },
        { children: true, texture: true, textureSource: true, context: true },
      );
      for (const source of sources.values()) source.destroy();
    },
  };
}
export function register(three?: (setup: Setup) => Promise<VolumePass>) {
  const factory = async (setup: Setup, raster: CanvasRenderingContext2D) => {
    const name =
      setup.timeline?.shot?.renderer ?? (three ? "threejs" : "pixijs");
    if (name === "pixijs") return compose(setup, raster);
    if (name !== "threejs" || !three)
      throw Error("Unsupported renderer " + name);
    return compose(setup, raster, await three(setup));
  };
  Object.assign(globalThis, { stage: (setup: Setup) => stage(factory, setup) });
}
