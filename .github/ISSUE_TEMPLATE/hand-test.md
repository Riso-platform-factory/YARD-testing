---
name: Hand test of a feature
about: The cases of one YARD feature to run by hand on one system
title: "<System>: <slug> (#<n>)"
labels: []
---

Hand tests of YARD's `<slug>` (#<n>) on <System>. See the README for how to run each case and how to record a run.

Write down the system's version, and on Linux the desktop and the session type (Wayland or X11).

**Commit**, where the test extension is under review: `<commit>`

**Run:**
- Linux: `<VARIABLE>=<case> cargo run dev`
- Windows (PowerShell): `$env:<VARIABLE> = "<case>"; cargo run dev`

**Cases**, one per case of the test extension's README (`examples/<tour>/README.md` at that commit), with what this system should show where it differs from macOS:

- [ ] `<case>`: <what to do>. <what this system should show>.

**Logging:**
- [ ] Trace: the `<group>{…}` group, with its levels as the contract gives them.
- [ ] `yard.log` holds no data the contract keeps out of it.
