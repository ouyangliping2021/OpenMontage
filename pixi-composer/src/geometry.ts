import * as T from "three";
import type { Track } from "./world";

export function geometry(shape: NonNullable<Track["geometry3d"]>) {
  if (shape.kind === "lathe") {
    const points = shape.profile.map(
      ([radius, y]) => new T.Vector2(radius, -y),
    );
    return new T.LatheGeometry(points, 64);
  }
  const curve = new T.CatmullRomCurve3(
    shape.points.map(([x, y, z]) => new T.Vector3(x, -y, z)),
    shape.closed,
  );
  return new T.TubeGeometry(
    curve,
    Math.max(64, shape.points.length * 4),
    shape.radius,
    12,
    shape.closed,
  );
}
