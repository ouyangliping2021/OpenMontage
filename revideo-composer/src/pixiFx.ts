import {
  ParticleContainer3D,
  type ShaderBit,
  type View3D,
  type BaseMaterial3D,
} from "@pixi/3d";
import { DepthOfFieldEffect, SsaoEffect } from "@pixi/3d/extras";
import { Texture } from "pixi.js";
import { lens, shotProgress } from "./camera";
import {
  clamp,
  smooth,
  worldAt,
  type Track,
  type Timeline,
  type Vertex,
  type Move,
} from "./world";
import type { Evaluation } from "./evaluation";

export type Dof = {
  quality: "auto" | "low" | "high";
  focus: string | number;
  end_focus?: string | number;
  range: number;
  falloff: number;
  blur: number;
};
export type Occlusion = {
  radius: number;
  intensity: number;
  bias: number;
  resolution: number;
  samples: number;
};
export type Program = {
  color: string;
  displacement: string;
  start: number;
  end: number;
};
export type Spray = {
  count: number;
  seed: number;
  lifetime: number;
  duration: number;
  continuous: boolean;
  offset: Vertex;
  extent: Vertex;
  velocity: Vertex;
  spread: Vertex;
  gravity: Vertex;
  turbulence: number;
  size: number;
  alpha: number;
  colors: string[];
  blend: "normal" | "add";
  space: "local" | "world";
};

export function shader(program: Program): ShaderBit {
  return {
    name: "openmontage:" + program.color + ":" + program.displacement,
    bindings: { material: { omTime: "f32", omProgress: "f32" } },
    interStage: { vOmLocal: "vec3<f32>" },
    gl: {
      vertex: {
        beforeTransform: `{
        vec3 p=position.xyz;
        float u=material.omProgress, t=material.omTime;
        vOmLocal=p;
        position.xyz += p/max(length(p),0.0001)*(${program.displacement});
      }`,
      },
      fragment: {
        end: `{
        vec3 p=vOmLocal, rgb=finalColor;
        float u=material.omProgress, t=material.omTime;
        finalColor=max(vec3(0.0),${program.color});
      }`,
      },
    },
  };
}
export function animateShader(
  material: BaseMaterial3D,
  program: Program,
  at: number,
  spec: Timeline,
) {
  const data = material.data as Record<string, unknown>;
  data.omTime = at - spec.start;
  data.omProgress =
    program.start +
    (program.end - program.start) *
      clamp((at - spec.start) / (spec.end - spec.start));
}

export function optics(view: View3D, spec: Timeline) {
  const shot = spec.shot;
  if (!shot) return () => {};
  const { ssao, dof } = shot;
  const passes = [];
  if (ssao)
    passes.push(new SsaoEffect({ ...ssao, maxDistance: ssao.radius * 2 }));
  const depth =
    dof &&
    new DepthOfFieldEffect({
      focusRange: dof.range,
      focusFalloff: dof.falloff,
      maxBlur: dof.blur,
      quality: dof.quality,
    });
  if (depth) passes.push(depth);
  if (passes.length) view.passes = passes;
  return (
    frame: Evaluation,
    at: number,
    point: (name: string) => Vertex | undefined,
  ) => {
    if (!depth || !dof) return;
    const project = lens(frame.camera, [view.width, view.height]);
    function distance(value: number | string) {
      if (typeof value === "number") return value;
      const pose = point(value);
      if (pose) return frame.camera[5] - project(...pose)[2];
      const s = frame.world.get(value)?.state;
      if (!s) throw Error("Missing focus target " + value);
      return frame.camera[5] - project(s.x, s.y, s.depth)[2];
    }
    const a = distance(dof.focus),
      b = distance(dof.end_focus ?? dof.focus);
    depth.focusDistance = a + (b - a) * smooth(shotProgress(shot, at));
    return depth.focusDistance;
  };
}

// Birth time, position and velocity are immutable. The GPU computes all trajectories
// from the requested time, even after a backward seek or a shutter sub-sample.
const motion = {
  name: "openmontageParticles",
  attributes: { aFlight: "float32x4" },
  bindings: {
    material: {
      omClock: "f32",
      omLife: "f32",
      omGravity: "vec3<f32>",
      omFlow: "f32",
      omRepeat: "f32",
    },
  },
  gl: {
    vertex: {
      beforeTransform: `
    float elapsed=material.omClock-aFlight.w;
    float life=material.omLife;
    float age=material.omRepeat>0.5 ? mod(elapsed,life):clamp(elapsed,0.0,life);
    float fraction=age/life;
    if (material.omClock<0.0 || (material.omRepeat<0.5 && (elapsed<0.0 || elapsed>=life))) particleSize=0.0;
    position.xyz+=aFlight.xyz*age+0.5*material.omGravity*age*age;
    position.xyz+=material.omFlow*fraction*sin(vec3(3.,4.,5.)*age+position.zxy*0.04);
    particleColor.a*=smoothstep(0.0,0.12,fraction)*(1.0-smoothstep(0.55,1.0,fraction));
  `,
    },
  },
} as const satisfies ShaderBit;

export function spray(view: View3D, spec: Timeline, track: Track, move: Move) {
  const fx = move.gpu_particles!;
  const start = move.from + (move.window?.[0] ?? 0) * (move.to - move.from);
  const end = move.from + (move.window?.[1] ?? 1) * (move.to - move.from);
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 32;
  const ctx = canvas.getContext("2d")!;
  const halo = ctx.createRadialGradient(16, 16, 0, 16, 16, 16);
  halo.addColorStop(0, "white");
  halo.addColorStop(0.32, "#ffffffbb");
  halo.addColorStop(1, "#ffffff00");
  ctx.fillStyle = halo;
  ctx.fillRect(0, 0, 32, 32);
  const texture = Texture.from(canvas, true);
  const swarm = new ParticleContainer3D({
    texture,
    capacity: fx.count,
    space: fx.space,
    blendMode: fx.blend,
    extraBits: [motion] as const,
  });
  view.root.addChild(swarm);
  let seed = fx.seed;
  const rand = () =>
    (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
  const jitter = (i: number) => fx.offset[i] + (2 * rand() - 1) * fx.extent[i];
  const velocity = (i: number) =>
    fx.velocity[i] + (2 * rand() - 1) * fx.spread[i];
  let last = -1,
    origin = [0, 0, 0];
  for (let i = 0; i < fx.count; i++) {
    const birth = ((fx.continuous ? fx.lifetime : fx.duration) * i) / fx.count;
    if (fx.space === "world") {
      const sample = Math.round(birth * 120) / 120;
      if (sample !== last) {
        const s = worldAt(spec, Math.min(spec.end, start + sample)).get(
          track.id,
        )!.state;
        origin = [s.x, s.y, s.depth];
        last = sample;
      }
    }
    const color = fx.colors[Math.floor(rand() * fx.colors.length)];
    swarm.setParticleAt(
      i,
      origin[0] + jitter(0),
      -origin[1] - jitter(1),
      origin[2] + jitter(2),
      fx.size * (0.4 + 0.9 * rand()),
      0,
      parseInt(color.slice(1, 7), 16),
      fx.alpha,
    );
    swarm.setParticle(i, {
      aFlight: { x: velocity(0), y: -velocity(1), z: velocity(2), w: birth },
    });
  }
  swarm.uniforms.omGravity = [fx.gravity[0], -fx.gravity[1], fx.gravity[2]];
  swarm.uniforms.omRepeat = Number(fx.continuous);
  swarm.uniforms.omLife = fx.lifetime;
  swarm.uniforms.omFlow = fx.turbulence;
  swarm.upload();
  return {
    sync(frame: Evaluation, at: number, solo: boolean) {
      swarm.visible =
        !solo &&
        at >= start &&
        at < (fx.continuous ? end : start + fx.duration + fx.lifetime);
      swarm.uniforms.omClock = at - start;
      if (fx.space === "local") {
        const s = frame.world.get(track.id)!.state;
        swarm.position.set(s.x, -s.y, s.depth);
      }
    },
    dispose() {
      texture.destroy(true);
    },
  };
}
