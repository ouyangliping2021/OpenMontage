import { Node } from "@revideo/2d";
import { emitter } from "./emitter";

export function particles(...params: Parameters<typeof emitter>) {
  const draw = emitter(...params);
  class Spray extends Node {
    protected override async draw(ctx: CanvasRenderingContext2D) {
      draw(ctx);
    }
  }
  return new Spray({ zIndex: params[1].z + 0.1 });
}
