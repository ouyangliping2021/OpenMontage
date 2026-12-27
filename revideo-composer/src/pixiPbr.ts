import {
  DirectionalLight,
  PointLight,
  SpotLight,
  Material3D,
  equirectToCube,
  parseRadianceHdr,
  type View3D,
} from "@pixi/3d";
import { Texture } from "pixi.js";
import type { Vertex } from "./world";
import type { Setup } from "./output";

export type Surface = {
  metallic: number;
  roughness: number;
  ior: number;
  specular: number;
  base_color_map?: string;
  metallic_roughness_map?: string;
  normal_map?: string;
  normal_scale: number;
  occlusion_map?: string;
  occlusion_strength: number;
  emissive_map?: string;
  emissive?: string;
  emission_strength: number;
  clearcoat: number;
  coat_roughness: number;
  transmission: number;
  thickness: number;
  sheen?: string;
  sheen_roughness: number;
  iridescence: number;
  anisotropy: number;
  double_sided: boolean;
  cast_shadow: boolean;
  receive_shadow: boolean;
};
export type Lighting = {
  exposure: number;
  tone_mapping: "none" | "aces" | "reinhard" | "uncharted2";
  environment: string;
  environment_strength: number;
  lights: {
    kind: "directional" | "point" | "spot";
    color: string;
    intensity: number;
    position: Vertex;
    target: Vertex;
    shadows: boolean;
    range: number;
    cone_angle: number;
    penumbra: number;
  }[];
};

// Linear radiance in a simple photographic studio with strip lights and a cool rim.
function studio() {
  const width = 512,
    height = 256;
  const data = new Float32Array(width * height * 3);
  for (let i = 0; i < width * height; i++) {
    const x = (i % width) / width,
      y = Math.floor(i / width) / height;
    const key = x > 0.185 && x < 0.32 && y > 0.2 && y < 0.48;
    const rim = x > 0.63 && x < 0.675 && y > 0.16 && y < 0.6;
    const fill = x > 0.85 && x < 0.94 && y > 0.32 && y < 0.53;
    const diffuse = y < 0.5 ? 0.5 - 0.75 * y : 0.045 + 0.3 * (y - 0.5);
    data.set(
      key
        ? [7, 6.5, 5.7]
        : rim
          ? [2, 4, 8]
          : fill
            ? [4, 4, 4]
            : [diffuse, diffuse, diffuse * 1.2],
      i * 3,
    );
  }
  return { width, height, data };
}

function bytes(encoded: string) {
  return Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0));
}

export async function lighting(setup: Setup) {
  const config = setup.lighting;
  if (!config) return;
  const textures = new Map<string, Texture>();
  for (const [path, raw] of Object.entries(setup.textures ?? {})) {
    if (path === config.environment) continue;
    const image = await createImageBitmap(new Blob([bytes(raw)]), {
      colorSpaceConversion: "none",
    });
    textures.set(path, Texture.from(image, true));
  }
  function map(path?: string) {
    if (!path) return;
    const t = textures.get(path);
    if (!t) throw Error("Missing PBR map " + path);
    return t;
  }
  function environment() {
    if (config!.environment === "none" || !config!.environment_strength)
      return null;
    const image =
      config!.environment === "studio"
        ? studio()
        : parseRadianceHdr(bytes(setup.textures![config!.environment]).buffer);
    for (let i = 0; i < image.data.length; i++)
      image.data[i] *= config!.environment_strength;
    return equirectToCube(image, 128, "OpenMontage IBL");
  }
  const cube = environment();
  return {
    configure(view: View3D) {
      view.environment = cube;
      view.exposure = config.exposure;
      view.toneMapping = config.tone_mapping;
      for (const lamp of config.lights) {
        const options = {
          color: lamp.color,
          intensity: lamp.intensity,
          castShadow: lamp.shadows,
        };
        const light =
          lamp.kind === "directional"
            ? new DirectionalLight(options)
            : lamp.kind === "point"
              ? new PointLight({ ...options, range: lamp.range })
              : new SpotLight({
                  ...options,
                  range: lamp.range,
                  coneAngle: lamp.cone_angle,
                  penumbra: lamp.penumbra,
                });
        view.root.addChild(light);
        const [x, y, z] = lamp.position,
          [tx, ty, tz] = lamp.target;
        light.position.set(x, -y, z);
        if (lamp.kind !== "point") light.lookAt({ x: tx, y: -ty, z: tz });
      }
    },
    material(baseColor: number, s: Surface) {
      return new Material3D({
        baseColor,
        baseColorTexture: map(s.base_color_map),
        doubleSided: s.double_sided,
        metallic: s.metallic,
        roughness: s.roughness,
        ior: s.ior,
        normalTexture: map(s.normal_map),
        normalScale: s.normal_scale,
        metallicRoughnessTexture: map(s.metallic_roughness_map),
        occlusionTexture: map(s.occlusion_map),
        occlusionStrength: s.occlusion_strength,
        ...(s.emissive || s.emissive_map
          ? {
              emissive: {
                color: s.emissive ?? "#ffffff",
                strength: s.emission_strength,
                texture: map(s.emissive_map),
              },
            }
          : {}),
        ...(s.specular !== 1 && { specular: { factor: s.specular } }),
        ...(s.clearcoat && {
          clearcoat: { factor: s.clearcoat, roughness: s.coat_roughness },
        }),
        ...(s.transmission && {
          transmission: { factor: s.transmission, thickness: s.thickness },
        }),
        ...(s.sheen && {
          sheen: { color: s.sheen, roughness: s.sheen_roughness },
        }),
        ...(s.iridescence && { iridescence: { factor: s.iridescence } }),
        ...(s.anisotropy && { anisotropy: { strength: s.anisotropy } }),
      });
    },
    dispose() {
      for (const t of textures.values()) t.destroy(true);
      cube?.destroy(true);
    },
  };
}
export type Studio = Awaited<ReturnType<typeof lighting>>;
