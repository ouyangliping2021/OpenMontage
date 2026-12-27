// Offline, fixed-step solver. The browser consumes only the sealed tracks.
import { readFileSync } from "node:fs";
const { bodies, settings, steps, impulses, start, dimension } = JSON.parse(
  readFileSync(0, "utf8"),
);
const spatial = dimension === 3;
const { default: R } = spatial
  ? await import("@dimforge/rapier3d-compat")
  : await import("@dimforge/rapier2d-compat");
await R.init();

const rad = Math.PI / 180;
const vector = ([x, y, z]) => (spatial ? { x, y, z } : { x, y });
const angle = (a) =>
  spatial
    ? { x: 0, y: 0, z: Math.sin((a * rad) / 2), w: Math.cos((a * rad) / 2) }
    : a * rad;
const world = new R.World(vector(settings.gravity));
world.lengthUnit = settings.pixels_per_meter;
world.timestep = 1 / settings.hz;
world.numSolverIterations = settings.iterations;
world.maxCcdSubsteps = 4;
const queue = new R.EventQueue(true);
const handles = new Map(),
  actors = new Map(),
  tracks = Object.create(null);

function collider(c) {
  const [w, h] = c.size;
  switch (c.shape) {
    case "box":
      return R.ColliderDesc.cuboid(...c.size.map((x) => x / 2));
    case "ball":
      return R.ColliderDesc.ball(w / 2);
    case "cylinder":
      return R.ColliderDesc.cylinder(h / 2, w / 2);
    case "capsule":
      return R.ColliderDesc.capsule((h - w) / 2, w / 2);
    case "hull":
      return R.ColliderDesc.convexHull(new Float32Array(c.points.flat()));
    default:
      throw Error("Unsupported collider");
  }
}
for (const b of bodies) {
  const dynamic = b.mode === "dynamic";
  const desc = dynamic
    ? R.RigidBodyDesc.dynamic()
    : b.mode === "fixed"
      ? R.RigidBodyDesc.fixed()
      : R.RigidBodyDesc.kinematicPositionBased();
  desc.setTranslation(...b.position).setRotation(angle(b.angle));
  if (dynamic) {
    desc
      .setLinvel(...b.velocity)
      .setAngvel(spatial ? vector(b.spin.map((x) => x * rad)) : b.spin * rad)
      .setGravityScale(b.gravity_scale)
      .setCcdEnabled(b.ccd)
      .setAngularDamping(b.angular_damping)
      .setLinearDamping(b.linear_damping);
    if (b.planar)
      desc
        .enabledTranslations(true, true, false)
        .enabledRotations(false, false, true);
    if (b.lock_rotation) desc.lockRotations();
    tracks[b.name] = [];
  }
  const body = world.createRigidBody(desc);
  for (const c of b.colliders) {
    const shape = collider(c);
    if (!shape) throw Error(b.name + ": degenerate convex hull");
    shape
      .setTranslation(...c.offset)
      .setRotation(angle(c.angle))
      .setFriction(b.friction)
      .setRestitution(b.restitution)
      .setMass(b.mass * c.share)
      .setActiveEvents(R.ActiveEvents.COLLISION_EVENTS);
    const handle = world.createCollider(shape, body).handle;
    handles.set(handle, b.name);
  }
  actors.set(b.name, { body, b, heading: b.angle });
}
// Anchors are body-local. Preserve the initial relative orientation on welds.
function joint(j, a, b) {
  const p = vector(j.anchor_a),
    q = vector(j.anchor_b);
  const axis = j.axis && vector(j.axis.map((v) => v / Math.hypot(...j.axis)));
  switch (j.kind) {
    case "revolute":
      return R.JointData.revolute(p, q, axis);
    case "prismatic":
      return R.JointData.prismatic(p, q, axis);
    case "spherical":
      return R.JointData.spherical(p, q);
    case "fixed":
      return R.JointData.fixed(p, angle(-a.b.angle), q, angle(-b.b.angle));
    case "rope":
      return R.JointData.rope(j.length, p, q);
    case "spring":
      return R.JointData.spring(j.length, j.stiffness, j.damping, p, q);
  }
}
for (const j of settings.joints) {
  const a = actors.get(j.a),
    b = actors.get(j.b);
  const link = world.createImpulseJoint(joint(j, a, b), a.body, b.body, true);
  link.setContactsEnabled(j.collide);
  if (j.limits) {
    const factor = j.kind === "revolute" ? rad : 1;
    link.setLimits(j.limits[0] * factor, j.limits[1] * factor);
  }
}
const contacts = [],
  overlaps = new Map();
function record(step) {
  for (const [name, actor] of actors) {
    const { body, b } = actor;
    if (b.mode !== "dynamic") continue;
    const p = body.translation(),
      q = body.rotation();
    const r = spatial
      ? Math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
      : q;
    const change = r - actor.heading * rad;
    actor.heading += Math.atan2(Math.sin(change), Math.cos(change)) / rad;
    const row = [p.x, p.y, p.z ?? 0, actor.heading];
    if (spatial) row.push(q.x, q.y, q.z, q.w);
    if (!row.every(Number.isFinite))
      throw Error(name + ": non-finite pose at step " + step);
    tracks[name].push(row);
  }
}
record(0);
for (let index = 0; index < steps; index++) {
  for (const { body, b } of actors.values()) {
    if (!b.path) continue;
    const pose = b.path[index + 1];
    body.setNextKinematicTranslation(vector(pose));
    body.setNextKinematicRotation(angle(pose[dimension]));
  }
  for (const hit of impulses[index] ?? []) {
    const body = actors.get(hit.name).body;
    const j = vector(hit.vector);
    if (hit.offset) {
      const p = body.translation(),
        [x, y, z] = hit.offset;
      body.applyImpulseAtPoint(
        j,
        vector([p.x + x, p.y + y, (p.z ?? 0) + (z ?? 0)]),
        true,
      );
    } else body.applyImpulse(j, true);
  }
  world.step(queue);
  queue.drainCollisionEvents((a, b, began) => {
    const pair = [handles.get(a), handles.get(b)].sort();
    const key = pair.join("/");
    const count = (overlaps.get(key) ?? 0) + (began ? 1 : -1);
    overlaps.set(key, count);
    if (began && count === 1)
      contacts.push({ at: start + (index + 1) / settings.hz, bodies: pair });
  });
  record(index + 1);
}
process.stdout.write(
  JSON.stringify({ tracks, contacts, solver: "Rapier " + R.version() }),
);
queue.free();
world.free();
