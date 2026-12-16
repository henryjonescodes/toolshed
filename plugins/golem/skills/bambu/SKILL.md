---
name: bambu
description: "Anything done with Bambu Studio and the printer: slice a 3MF and read time, grams and color swap cost, compare slicer settings, check in the G-code what really prints, and drive the Studio app to batch MakerWorld downloads or folders of 3MF files onto plates, set filaments and place the prime tower. Never presses Print. Triggers on: '/bambu', 'slice it', 'how long will this take', 'why is this print so slow', 'too many color changes', 'cut the print time', 'compare slicer settings', 'is that white dot real', 'analyze the gcode', 'small text prints as dots', 'put these on a plate', 'batch these prints', 'combine these models in bambu studio', 'put my collection on one plate', 'print swatches of my filaments', 'make the prime tower smaller'."
---

# Bambu

Work on the files from the shell whenever that can answer the question; it leaves alone the app the person may be using. Drive the app only for what needs it, and ask first.

| The job | Read |
|---|---|
| Time, grams, swaps, a settings variant, what the G-code does | `references/slicing.md` |
| Gathering downloads onto plates, filaments, supports, the prime tower: anything in the app | `references/studio-app.md` |

```bash
~/.golem/bin/golem slice <project.3mf>
```

`~/.golem/bin/golem` alone lists every command. To look at a project's parts in 3D and take notes on them, `~/.golem/bin/golem show <project.3mf>`. The person presses Print.
