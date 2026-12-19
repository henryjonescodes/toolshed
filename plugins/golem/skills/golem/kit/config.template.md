# golem machine config

Read by every golem skill. `setup.sh` writes it once and never overwrites it.

- Home: `@HOME_DIR@` (venv, helpers, this file)
- Python: `@HOME_DIR@/venv/bin/python`
- Models: `<a folder or git repo holding models/, exports/ and README.md>`
- Projects: `<folder of print projects, each with its own tools and deliverables>`
- Blender: `@BLENDER@`
- Bambu Studio: `@STUDIO@`
- OpenSCAD: `/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD` (2025 or later, for gridfinity bins)
- Studio template project for exports: `<a .3mf saved for the printer, with its filaments>`
- Folders never written by a rebuild or test: `<deliverable folders, such as prints, build, out>`
- Viewer port: `3940`
- Printer: `<printer model, for print checks and slicing>`
- Nozzles: `0.4` (diameters in mm, space separated; the print check runs one overlay per nozzle)
- Layer: `0.2` (the usual layer height in mm, for the print check)
- Extruders: `1` (nozzles that print at once: 2 on a dual-nozzle printer; the swap count uses it)
