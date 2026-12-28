import * as T from "three";
import type { Setup } from "./output";
import {
  bytes,
  lightTrack,
  radiance,
  type Lighting,
  type Surface,
} from "./pixiPbr";

function lamp(scene: T.Scene, spec: Lighting["lights"][number], span: number) {
  const light =
    spec.kind === "directional"
      ? new T.DirectionalLight()
      : spec.kind === "spot"
        ? new T.SpotLight(
            0xffffff,
            1,
            spec.range,
            T.MathUtils.degToRad(spec.cone_angle),
            spec.penumbra,
          )
        : new T.PointLight(0xffffff, 1, spec.range);
  scene.add(light);
  if ("target" in light) scene.add(light.target);
  light.castShadow = spec.shadows;
  if (spec.shadows) {
    const camera = light.shadow.camera;
    if (camera instanceof T.OrthographicCamera) {
      camera.left = camera.bottom = -span;
      camera.right = camera.top = span;
    }
    camera.far = span * 5;
    camera.updateProjectionMatrix();
    light.shadow.mapSize.set(1024, 1024);
    light.shadow.normalBias = span / 1500;
  }
  const sample = lightTrack(spec);
  return (at: number) => {
    const { position, target, color, intensity } = sample(at);
    light.intensity = intensity;
    if (typeof color === "string") light.color.set(color.slice(0, 7));
    else light.color.setRGB(...color, T.SRGBColorSpace);
    light.position.set(position[0], -position[1], position[2]);
    if ("target" in light) {
      light.target.position.set(target[0], -target[1], target[2]);
      // Directional lamps often have unit-length directions. Move the shadow
      // camera back along that direction so the whole set lies in front of it.
      if (light instanceof T.DirectionalLight && spec.shadows) {
        light.position
          .sub(light.target.position)
          .setLength(span * 2)
          .add(light.target.position);
      }
    }
  };
}

export async function lighting(
  setup: Setup,
  scene: T.Scene,
  renderer: T.WebGLRenderer,
) {
  const spec = setup.lighting;
  const lights: ((at: number) => void)[] = [];
  const images = new Map<string, ImageBitmap>();
  const textures = new Map<string, T.Texture>();
  if (spec) {
    renderer.toneMapping =
      spec.tone_mapping === "aces"
        ? T.ACESFilmicToneMapping
        : spec.tone_mapping === "reinhard"
          ? T.ReinhardToneMapping
          : T.NoToneMapping;
    renderer.toneMappingExposure = spec.exposure;
    renderer.shadowMap.enabled = spec.lights.some((l) => l.shadows);
    const span = Math.max(
      ...setup.canvas,
      ...(setup.timeline?.depthRange ?? []).map(Math.abs),
    );
    for (const l of spec.lights) lights.push(lamp(scene, l, span));
    if (spec.environment !== "none" && spec.environment_strength) {
      const { data, width, height } = radiance(setup);
      const rgba = new Float32Array(width * height * 4);
      for (let i = 0; i < width * height; i++) {
        rgba[i * 4] = data[i * 3];
        rgba[i * 4 + 1] = data[i * 3 + 1];
        rgba[i * 4 + 2] = data[i * 3 + 2];
        rgba[i * 4 + 3] = 1;
      }
      const env = new T.DataTexture(
        rgba,
        width,
        height,
        T.RGBAFormat,
        T.FloatType,
      );
      env.mapping = T.EquirectangularReflectionMapping;
      env.flipY = true;
      env.needsUpdate = true;
      scene.environment = env;
      scene.environmentIntensity = spec.environment_strength;
    }
    for (const [path, data] of Object.entries(setup.textures ?? {})) {
      if (path !== spec.environment)
        images.set(
          path,
          await createImageBitmap(new Blob([bytes(data)]), {
            colorSpaceConversion: "none",
          }),
        );
    }
  }

  function map(path?: string, srgb = false) {
    if (!path) return null;
    const key = path + (srgb ? ":color" : ":data");
    const image = images.get(path);
    if (!image) throw Error("Missing approved texture " + path);
    if (!textures.has(key)) {
      const texture = new T.Texture(image);
      texture.flipY = false;
      if (srgb) texture.colorSpace = T.SRGBColorSpace;
      texture.needsUpdate = true;
      textures.set(key, texture);
    }
    return textures.get(key)!;
  }

  return {
    sync: (at: number) => lights.forEach((move) => move(at)),
    material(color: number, s?: Surface) {
      if (!s) return new T.MeshBasicMaterial({ color, toneMapped: false });
      return new T.MeshPhysicalMaterial({
        color,
        map: map(s.base_color_map, true),
        side: s.double_sided ? T.DoubleSide : T.FrontSide,
        metalness: s.metallic,
        roughness: s.roughness,
        metalnessMap: map(s.metallic_roughness_map),
        roughnessMap: map(s.metallic_roughness_map),
        normalMap: map(s.normal_map),
        normalScale: new T.Vector2(s.normal_scale, s.normal_scale),
        aoMap: map(s.occlusion_map),
        aoMapIntensity: s.occlusion_strength,
        emissive: s.emissive?.slice(0, 7) ?? (s.emissive_map ? 0xffffff : 0),
        emissiveMap: map(s.emissive_map, true),
        emissiveIntensity: s.emission_strength,
        ior: s.ior,
        specularIntensity: s.specular,
        clearcoat: s.clearcoat,
        clearcoatRoughness: s.coat_roughness,
        transmission: s.transmission,
        thickness: s.thickness,
        sheen: s.sheen ? 1 : 0,
        sheenColor: s.sheen?.slice(0, 7) ?? 0,
        sheenRoughness: s.sheen_roughness,
        iridescence: s.iridescence,
        anisotropy: s.anisotropy,
      });
    },
    dispose() {
      scene.environment?.dispose();
      for (const texture of textures.values()) texture.dispose();
      for (const image of images.values()) image.close();
    },
  };
}
export type Studio = Awaited<ReturnType<typeof lighting>>;
