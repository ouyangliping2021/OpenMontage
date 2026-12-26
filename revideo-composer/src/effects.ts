import { Node, blur, brightness, contrast, saturate } from "@revideo/2d";
import { BBox } from "@revideo/core";
import type { Pair } from "./world";

export type Layer = "far" | "middle" | "near";
export type Effects = {
  blur?: number;
  brightness?: number;
  contrast?: number;
  saturate?: number;
  bloom?: number;
  radius?: number;
  threshold?: number;
};

// A single full-frame pass per enabled layer. The lower mip levels supplied by
// Revideo approximate a broad highlight lobe without a large convolution kernel.
export const bloomShader = `#version 300 es
precision highp float;
in vec2 sourceUV;
out vec4 outColor;
uniform sampler2D sourceTexture;
uniform float strength;
uniform float radius;
uniform float threshold;

vec3 highlight(vec2 uv, float lod) {
    vec4 pixel = textureLod(sourceTexture, uv, lod);
    float luma = dot(pixel.rgb, vec3(0.2126, 0.7152, 0.0722));
    return pixel.rgb * pixel.a * smoothstep(threshold - 0.09, threshold + 0.09, luma);
}

void main() {
    vec4 base = textureLod(sourceTexture, sourceUV, 0.0);
    vec2 stepUV = radius / vec2(textureSize(sourceTexture, 0));
    float level = max(0.0, log2(radius) - 1.5);
    vec3 light = highlight(sourceUV, level) * 0.2;
    for (int i = 0; i < 8; ++i) {
        float a = float(i) * 0.78539816;
        vec2 offset = vec2(cos(a), sin(a)) * stepUV;
        light += highlight(sourceUV + offset * 0.42, level) * 0.065;
        light += highlight(sourceUV + offset, level + 1.0) * 0.035;
    }
    vec3 halo = 1.0 - exp(-strength * light);
    float alpha = base.a + (1.0 - base.a) * max(halo.r, max(halo.g, halo.b));
    vec3 color = base.rgb * base.a;
    outColor = vec4((color + (1.0 - color) * halo) / max(alpha, 0.00001), alpha);
}`;

// A fixed cache rectangle prevents cropped halos and camera-relative shifts
// when the bounds of a moving subject change or the mask pass hides it.
class FilmLayer extends Node {
  constructor(
    private readonly canvas: Pair,
    zIndex: number,
    private readonly readPass: () => number,
  ) {
    super({ zIndex });
  }
  protected override async draw(context: CanvasRenderingContext2D) {
    // Revideo collects cache dependencies only until the first await. Each
    // composite, omission and silhouette pass must see all projected faces.
    this.readPass();
    await super.draw(context);
  }
  protected override getCacheBBox() {
    const [w, h] = this.canvas;
    return new BBox(-w / 2, -h / 2, w, h);
  }
}

export function effectLayer(
  canvas: Pair,
  index: number,
  readPass: () => number,
  fx: Effects,
  defocus: () => number,
) {
  const layer = new FilmLayer(canvas, index, readPass);
  layer.filters([
    brightness(fx.brightness ?? 1),
    contrast(fx.contrast ?? 1),
    saturate(fx.saturate ?? 1),
    blur(defocus),
  ]);
  if (fx.bloom) {
    layer.shaders([
      {
        fragment: bloomShader,
        setup(gl) {
          // WebGL defaults to nearest texels inside each mip level.
          const active = gl.getParameter(gl.ACTIVE_TEXTURE);
          gl.activeTexture(gl.TEXTURE0);
          gl.texParameteri(
            gl.TEXTURE_2D,
            gl.TEXTURE_MIN_FILTER,
            gl.LINEAR_MIPMAP_LINEAR,
          );
          gl.activeTexture(active);
        },
        uniforms: {
          strength: fx.bloom,
          radius: fx.radius ?? 12,
          threshold: fx.threshold ?? 0.7,
        },
      },
    ]);
  }
  return layer;
}
