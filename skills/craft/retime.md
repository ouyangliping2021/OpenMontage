# Map a change of playback speed

For each range divide source duration by positive speed and accumulate destination time. Carry gaps explicitly. Translate captions, overlays and audio cues through this map. Preserve voice pitch where appropriate.

Each segment carries `source_start`, `source_end`, `speed`, `target_start` and
`target_end` in seconds except for the dimensionless speed. The target starts at
zero. Each next segment begins at the previous target end. Close gaps with an
explicit retained segment or cut. Use the last target end for the planned
duration_seconds. Compare this value with the separately probed file duration.
For cuts inside a word, listen across the seam before accepting the retimed cue.
