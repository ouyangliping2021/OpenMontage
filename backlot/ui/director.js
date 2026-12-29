// Keep editorial notes separate from signed proof decisions.
import { el, mediaURL } from "/ui/lib.js";

let tab = "Brief",
  selected,
  note = "",
  at = 0,
  message = "";
const times = new Map();
const tabs = [
  "Brief",
  "Research",
  "Causality",
  "Look",
  "Boards",
  "Animatic",
  "Camera",
  "Scene",
  "Compare",
  "Quality",
  "Delivery",
];
const text = (...children) => el("p", {}, ...children);
const heading = (label) => el("h3", {}, label);
const group = (...children) => el("div", { class: "desk-group" }, ...children);
const seconds = (n) => Number(n).toFixed(2) + "s";
const line = (label, value) =>
  value == null
    ? null
    : el(
        "div",
        { class: "desk-line" },
        el("b", {}, label),
        text(Array.isArray(value) ? value.join(" · ") : value),
      );
const button = (label, onclick, attrs = {}) => el("button", { type: "button", onclick, ...attrs }, label);

export function directorDesk(state) {
  const d = state.director;
  const scene = d.scenes.find((s) => s.id === selected) || d.scenes[0];
  selected = scene.id;
  const root = "scenes/" + selected + "/";
  const frames = "art_direction/style_frames/" + selected + "/";
  const url = (path) => mediaURL(state.project_id, "artifacts/" + path) + "?v=" + d.assets[path];
  const link = (path, label) =>
    d.assets[path] ? el("a", { href: url(path), target: "_blank", rel: "noopener" }, label) : null;
  const image = (path, label) =>
    d.assets[path]
      ? el(
          "a",
          { href: url(path), target: "_blank", rel: "noopener" },
          el("img", { alt: label, src: url(path), loading: "lazy" }),
        )
      : null;
  const empty = (what) => text("Waiting for " + what + ".");
  const view = el("section", { class: "director-desk", "aria-label": "Director workbench" });
  const redraw = () => view.replaceWith(directorDesk(state));
  const select = (id) => {
    if (id !== selected) {
      note = "";
      at = 0;
      message = "";
    }
    selected = id;
    redraw();
  };
  const header = el(
    "header",
    {},
    el("div", {}, el("span", {}, "DIRECTOR"), el("h2", {}, d.direction)),
    el(
      "select",
      { "aria-label": "Inspect scene", onchange: (e) => select(e.target.value) },
      d.scenes.map((s) =>
        el(
          "option",
          { value: s.id, selected: s.id === selected ? "" : null },
          s.id + " · " + seconds(s.duration),
        ),
      ),
    ),
  );
  const nav = el(
    "nav",
    { "aria-label": "Director views" },
    tabs.map((t) =>
      button(
        t,
        () => {
          tab = t;
          redraw();
        },
        { "aria-pressed": String(tab === t) },
      ),
    ),
  );
  const pane = el("div", { class: "desk-pane" });
  view.append(header, nav, pane);
  let player;
  const video = (path, local = false) => {
    if (!d.assets[path]) return null;
    const src = url(path);
    const v = el("video", {
      controls: "",
      playsinline: "",
      preload: "metadata",
      src,
      onloadedmetadata: () => {
        if (times.has(src)) v.currentTime = times.get(src);
      },
      ontimeupdate: () => times.set(src, v.currentTime),
    });
    if (local) player = v;
    return v;
  };
  const jump = (t) => {
    at = Math.min(t, scene.duration - 1 / d.fps);
    if (player) {
      player.pause();
      player.currentTime = at;
    }
    const field = pane.querySelector('input[type="number"]');
    if (field) field.value = at.toFixed(3);
  };
  function comments() {
    const input = el(
      "textarea",
      {
        maxlength: 1600,
        rows: 3,
        placeholder: "What should change at this moment?",
        "aria-label": "Creative note",
        oninput: (e) => (note = e.target.value),
      },
      note,
    );
    const clock = el("input", {
      type: "number",
      min: 0,
      max: scene.duration,
      step: "any",
      value: at.toFixed(3),
      "aria-label": "Local seconds",
      oninput: (e) => (at = Number(e.target.value)),
    });
    const status = el("span", { role: "status" }, message);
    const submit = button(
      "Save note",
      async () => {
        if (!note.trim() || !Number.isFinite(at) || at < 0 || at >= scene.duration) {
          status.textContent = "Enter a note and a time inside this scene.";
          return;
        }
        submit.disabled = true;
        try {
          const response = await fetch(
            "/api/project/" + encodeURIComponent(state.project_id) + "/director/notes",
            {
              method: "POST",
              headers: { "Content-Type": "application/json", "X-Backlot": "director-note" },
              body: JSON.stringify({ scene: scene.id, revision: scene.revision, at, text: note }),
            },
          );
          if (!response.ok) throw new Error("Check the scene version and time.");
          if (selected === scene.id) {
            note = "";
            input.value = "";
            message = "Note saved";
          }
          status.textContent = "Note saved";
        } catch (error) {
          status.textContent = error.message;
        } finally {
          submit.disabled = false;
        }
      },
      { class: "desk-save" },
    );
    return group(
      heading("Creative notes"),
      el(
        "div",
        { class: "desk-actions" },
        clock,
        player ? button("Use playhead", () => jump(player.currentTime)) : null,
      ),
      input,
      el("div", { class: "desk-actions" }, submit, status),
      d.notes
        .filter((n) => n.scene === selected)
        .reverse()
        .map((n) =>
          text(
            button(seconds(n.at), () => jump(n.at)),
            n.text,
            n.revision !== scene.revision ? " (prior design)" : "",
          ),
        ),
    );
  }
  const body = () => {
    switch (tab) {
      case "Brief":
        return [
          group(
            heading("Creative brief"),
            line("Viewer change", d.brief.viewer_change),
            line("Premise", d.brief.premise),
            line("Concept", d.brief.story?.concept),
            line("Opening promise", d.brief.story?.opening_promise),
            line("Payoff", d.brief.story?.payoff),
            link("direction/narrative_arc.json", "Narrative arc"),
            link("direction/emotional_curve.json", "Emotional curve"),
            link("direction/visual_motifs.json", "Recurring motifs"),
            link("direction/scene_connections.json", "Scene connections"),
            line("Strategy", d.brief.visual_strategy),
            line("Success test", d.brief.success_test),
            line("Rejected", d.brief.alternatives_rejected),
            line("Avoid", d.brief.avoid),
          ),
          group(
            heading("Sequence"),
            d.scenes.map((s) =>
              el(
                "div",
                { class: "desk-line" },
                button(seconds(s.offset), () => {
                  tab = "Scene";
                  select(s.id);
                }),
                text(s.script),
              ),
            ),
          ),
        ];
      case "Research":
        return [
          group(
            image("research/reference_board.png", "Reference board") || empty("research"),
            link("research/reference_analysis.json", "Source coverage and assumptions"),
            link("research/landmark_features.json", "Distinguishing features"),
            link("research/visual_identity.json", "Visual identity by scene"),
            link("research/architecture_study.json", "Architecture"),
            link("research/geography.json", "Terrain"),
            ...d.sources.map((s) => {
              const p = "reference/" + s.id + "/";
              return group(
                heading(s.id),
                text(s.attribution, " · ", s.rights),
                image(p + "contact_sheet.png", "Sampled frames"),
                image(p + "reference_timeline.svg", "Cut timeline"),
                image(p + "motion_paths.svg", "Image motion"),
                text(
                  ["shot", "composition", "color", "motion"].map((k) => link(p + k + "_analysis.json", k)),
                ),
              );
            }),
          ),
          group(
            heading("Observations"),
            d.observations.map((o) =>
              group(
                line(o.source ? seconds(o.at) : "Study", o.evidence),
                line("Retain", o.retain),
                line("Change", o.change),
              ),
            ),
          ),
        ];
      case "Causality":
        return [
          group(image("direction/causal_graph.svg", "Causes and consequences") || empty("causal graph")),
        ];
      case "Look":
        return [
          group(
            image("art_direction/color_script.png", "Color script") || empty("color script"),
            image(frames + "sheet.png", "Rendered style frames"),
            d.colors.map((c) =>
              line(c.scene, c.ratio + " : 1" + (c.check_contrast ? " · Check contrast" : "")),
            ),
          ),
          group(
            heading("Style bible"),
            Object.entries(d.style).map(([k, v]) => line(k.replaceAll("_", " "), v)),
          ),
        ];
      case "Boards":
        return [
          group(
            image(root + "storyboard.png", "Scene beats") || empty("storyboard"),
            link(root + "storyboard.svg", "Vector panels"),
            link("storyboard/storyboard.pdf", "Film PDF"),
          ),
          group(heading("Film overview"), image("storyboard/storyboard.png", "Film storyboard")),
        ];
      case "Animatic":
        return [
          group(video("animatic/full_film.mp4") || empty("film animatic")),
          group(
            heading(selected),
            video(root + "animatic.mp4", true),
            text(scene.shot),
            scene.revision ? comments() : null,
          ),
        ];
      case "Camera":
        return [
          group(
            image(root + "camera_paths.svg", "Screen path") || empty("camera proof"),
            link(root + "camera_paths.json", "Lens and projection samples"),
            link(root + "camera_plan.json", "Shot data"),
            link(root + "audit.json", "Scene geometry and camera checks"),
            link("storyboard/camera_audit.json", "Movement across the film"),
            link("storyboard/edit_list.json", "Edit list"),
            link("storyboard/checks.json", "Animatic checks"),
          ),
          group(
            heading("Shot list"),
            scene.shots.map((s) =>
              group(
                line(seconds(s.at), s.framing + " · " + s.renderer),
                text(s.purpose),
                text("Pitch ", s.pitch, "° · Zoom ", Number(s.zoom).toFixed(2), "×"),
              ),
            ),
            scene.framing.map((w) => text(w)),
          ),
        ];
      case "Scene":
        return [
          group(
            video(root + d.movie, true) || video(root + "animatic.mp4", true) || empty("scene media"),
            text(scene.script),
            text(scene.shot),
            image(root + "sheet.png", "Decoded frame sheet"),
          ),
          group(
            scene.revision ? comments() : empty("design"),
            heading("Focus masks"),
            scene.frames.map((f, i) =>
              text(
                button(seconds(f.at), () => jump(f.at)),
                link(frames + i + ".png", f.focus),
                link(frames + i + ".mask.png", "mask"),
                f.renderer,
                f.fraction != null ? " · " + Math.round(100 * f.fraction) + "% visible" : "",
              ),
            ),
          ),
        ];
      case "Compare":
        return [
          group(
            image(root + "comparison.png", "Before, after and difference") ||
              empty("two rendered designs and compare"),
            d.assets[root + "comparison.png"]
              ? line("Pixels changed", (100 * scene.comparison.changed_fraction).toFixed(1) + "%")
              : null,
          ),
        ];
      case "Quality":
        return [
          group(
            video(root + d.movie, true),
            image("cuts.png", "Adjacent boundary frames"),
            link(root + "quality.json", "Decoded metrics"),
            link("quality_report.json", "Film report"),
            link("continuity_report.json", "Cut metrics"),
          ),
          group(
            heading("Review cues"),
            scene.warnings.map((w) =>
              text(
                button(seconds(w.at), () => jump(w.at)),
                w.issue,
              ),
            ),
            d.cuts.map((c) =>
              line(seconds(c.at), c.outgoing + " → " + c.incoming + (c.check ? " · Check cut" : "")),
            ),
            line("Observation", scene.review.observation),
            (scene.review.findings || []).map((f) => line(seconds(f.at), f.symptom + " · " + f.correction)),
          ),
        ];
      case "Delivery": {
        const cut = video("review/" + d.movie);
        return [
          group(
            cut || empty("complete cut"),
            link("review/" + d.movie, "Review file"),
            link("delivery.json", "Delivery report"),
            d.assets["delivery.json"]
              ? el(
                  "a",
                  { href: mediaURL(state.project_id, "renders/final." + d.movie.split(".").pop()) },
                  "Final master",
                )
              : null,
          ),
          cut && d.assets["review/checks.json"]
            ? group(
                heading("Film checks"),
                link("review/checks.json", "All review questions"),
                (d.checks || []).map((q) =>
                  text(
                    button(seconds(q.at), () => {
                      cut.pause();
                      cut.currentTime = Math.max(0, q.at - 0.5);
                    }),
                    q.id + " · " + (q.issue || q.reasons.join(" · ")),
                  ),
                ),
              )
            : null,
        ];
      }
    }
  };
  try {
    pane.append(...body());
  } catch {
    pane.replaceChildren(empty("complete proof data"));
  }
  return view;
}
