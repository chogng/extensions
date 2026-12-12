# Chronicle

`marketplace/chronicle` lets a compatible Codex host inspect recent screen recordings and history
when the user refers to work that is visible on screen but not fully described in the request.

The Skill requires Chronicle recording and memories support from the host. It performs an explicit
availability and process check before reading screen data, uses OCR only for locating relevant
frames, and switches to an authoritative application or filesystem source once the target is known.

## Package identity

- Package: `marketplace/chronicle`
- Version: `1.0.2`
- Skill: `chronicle`
- License: MIT
