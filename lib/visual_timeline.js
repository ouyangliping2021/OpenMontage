// The generated script supplies scenes. Seek in absolute film seconds, including in GSAP onUpdate.
function createOMTimeline(scenes) {
  function sample(id, seconds) {
    const {board, tracks} = scenes[id]
    const times = board.beats.map(b => b.at)
    const i = Math.max(0, times.filter(t => t <= seconds).length - 1)
    const j = Math.min(i + 1, times.length - 1)
    const t = i === j ? 0 : Math.max(0, (seconds - times[i]) / (times[j] - times[i]))
    const result = Object.create(null)
    for (const [name, obj] of Object.entries(board.objects)) {
      const track = Object.hasOwn(tracks, name) && tracks[name]
      if (!track) {
        result[name] = {box: obj.box, pivot: [.5, .5], angle: 0, opacity: 1, z: obj.z}
        continue
      }
      const a = track.poses[i], b = track.poses[j]
      const u = {linear:t, in:t*t, out:1-(1-t)**2, smooth:t*t*(3-2*t), hold:0}[a.ease]
      const mix = (x, y) => x + u*(y-x)
      result[name] = {
        box: a.box.map((value, k) => mix(value, b.box[k])),
        angle: mix(a.angle, b.angle), opacity: mix(a.opacity, b.opacity), pivot: track.pivot, z: obj.z
      }
    }
    return result
  }
  // SVG group artwork uses local coordinates from (0,0) to (width,height).
  function place(group, pose, width, height) {
    const [x,y,w,h] = pose.box, [u,v] = pose.pivot
    group.setAttribute('transform', 'translate('+x+' '+y+') rotate('+pose.angle+' '+u*w+' '+v*h+') scale('+w/width+' '+h/height+')')
    group.setAttribute('opacity', pose.opacity)
  }
  return {sample, place}
}
