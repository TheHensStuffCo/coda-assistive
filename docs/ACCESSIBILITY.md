# Accessibility design notes

The strip UI is v0.2; these are the locked decisions so it is built right.

## Direction — "the speech strip"

The document is the interface. Two marks only: a dotted underline (a word still
open to change) and a one-line strip (what Coda Assistive heard / is about to do). No
main window, no menus, no modes. Coda Assistive lives like spellcheck.

## Tokens

| Token | Value | Use |
|---|---|---|
| ink | `#141A17` | text |
| bone | `#EEF0E8` | surface |
| slate | `#5B6660` | secondary text |
| bottle | `#0F3D2E` | identity / confirmed |
| cobalt | `#1F4FD8` | listening dot, provisional underline |
| amber | `#B45309` | action preview, confirm gate |

- Type: **Atkinson Hyperlegible Next** (SIL OFL) for everything; one mono for
  the action log. Nothing under 15 px; read-back 24/32; chips 20/28.
- Targets: word chips >= 72 px tall; never overlap the focused field
  (WCAG 2.4.11). Activate on release, never press-down (2.5.2); optional 600 ms
  dwell.
- Motion: the dotted underline closes into a solid line (~120 ms) on accept.
  Static cobalt listening dot. Reduced motion respected. No waveform, no glow.
- Copy: plain verbs, same word end-to-end ("Correct" -> "Corrected"); errors
  say what to do next ("Didn't catch that. Say it again.").

## Commitments

WCAG 2.2 AA: contrast, target size 2.5.8, dragging 2.5.7, focus not obscured
2.4.11, label in name 2.5.3, redundant entry 3.3.7. The strip exposes a UI
Automation / AT-SPI provider. A VPAT/ACR will be published at v1.0.
