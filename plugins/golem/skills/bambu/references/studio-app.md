# Bambu Studio plate batch

Bambu Lab ships no Claude skill or MCP server. Community MCP servers exist, but they
rely on extracted printer certificates. This procedure drives the installed Bambu Studio
app with computer use instead, plus the shell for the files it downloads.

The person presses Print themselves. Stop at a sliced, saved project.

Studio is often in use by the person, or showing a print in progress. Ask before driving it,
and again after a pause. Work that needs no clicking (slicing a file, comparing settings,
reading the G-code, packing parts into a project) goes through `references/slicing.md`
instead, which leaves the app alone. Never save the person's open project for them; leave
Cmd+S to them unless they ask.

## Before starting, ask or read

- **Which models.** A MakerWorld collection name (Home > Online Models > the
  account's Collections tab) or a folder of `.3mf`/`.stl` files.
- **Copies.** Any model wanted more than once ("8 clips", "two more of the covers").
- **Filament.** One material and color for everything, or per part.
- **Plates.** Whether some parts can wait for a second plate. A useful default is a
  short plate of small flat parts and a longer plate for large or supported parts.

The connected printer shows in the Printer section and in the "Sync Printer
Information" dialog. Read it there rather than asking.

## Where files live

Print files go in a print library folder, not `~/Downloads`. Its path is the Projects
line of golem's machine config, `~/.golem/config.md`. If it is still a placeholder, ask for
the library path once and write it in. The library has two subfolders:

- `downloads/`: every 3MF or STL fetched from MakerWorld or elsewhere. Point Studio's
  Preferences > General > Download path here, so **Download and Open** lands in it.
- `projects/<name>/`: one folder per print job or ongoing build, holding the saved
  Studio project and any meshes made for it.

When a session finds print files in `~/Downloads`, move them into the library and say
so. Move a project folder only while Studio does not have it open, or reopen it from
the new path afterwards, because Studio keeps saving to the old path.

## Procedure

1. **Access.** `request_access` for `BambuStudio`. Grants can lapse mid-session
   (the next call says "No applications are granted"); request again and carry on.
2. **Download each model.** Open the collection, click a model, pick the print
   profile, click **Download and Open**. Studio saves the 3MF to its download path
   (the library's `downloads/`) and names the path in a toast at the bottom right.
   - Filter the profile list to the connected printer (the printer dropdown above
     the list) and prefer a profile named for it ("For X2D", "X2D (3 Sets)").
   - Prefer the single-item profile over a "pack of N". Copies are made later.
   - Never click Add to Cart or Buy Now. Some pages put a filament pack beside the
     profiles.
   - Opening a model replaces the open project. Answer **No** to "save changes".
   - "Sync Printer Information" appears when the file was made for another printer.
     Cancel is fine here, because these projects are thrown away.
3. **Collect the files.** Copy the new 3MFs into one project folder,
   `projects/<collection name>/` in the library, so the import dialog can select them
   all.
4. **Inspect the files** before importing, so variants and multi-part models are
   known in advance:

   ```bash
   unzip -p "<file>.3mf" Metadata/model_settings.config | grep -E '<(object|plate)|key="name"|key="plater_name"'
   ```

   Several plates in one file often means variants (logo or blank, thin or normal).
   Several objects with the same name and size are usually copies, not halves.
5. **New project, then import.** `cmd+n`, check the Printer section shows the
   connected printer and Process shows its stock preset with no `*`, then `cmd+i`,
   `cmd+shift+g`, type the folder path, Return.
   - **Import an STL first.** A 3MF imported into an empty project becomes the
     project: its printer (often another model) and its process apply to every
     object imported after it. With an STL already on the plate, each 3MF asks
     "Open as project" or "Import geometry only". Choose **Import geometry only**;
     Studio asks once for the batch. When every file is a 3MF, import one as a
     project, cancel "Sync Printer Information", then `cmd+n` again: the new
     project keeps that printer, so pick the connected one from the Printer dropdown
     and start over with an STL first.
   - Geometry only keeps meshes, parts and painted colors, and drops every print
     setting the designer chose. Step 11 puts them back.
   - Cmd-click several STLs in the open dialog to import them together. Two or more
     ask whether to load them "as a single object with multiple parts": **Yes** for the
     pieces of one multicolor model, **No** for separate parts.
6. **Prune and copy.** Switch Process to **Objects** to see the list. Delete unwanted
   variants (select, `Delete`). For copies, right-click the object > **Clone** and
   enter the number of extra copies. The dialog's OK often ignores clicks; press
   Return.
7. **Plates.** The toolbar's second icon adds a plate. Select the parts for it in the
   object list (cmd-click), then drag one of them in the 3D view onto the new plate.
   The whole selection moves. Anything under "Outside" in the list is off every
   plate: drag it on.
8. **Arrange.** Right-click empty bed on each plate > **Arrange**. Do this after the
   filament step too if a prime tower appeared or vanished.
   - Left-clicking the toolbar's Arrange icon opens its options. Auto spacing is
     generous and pushes parts off the plate; 3 mm with "Auto rotate for
     arrangement" ticked packs far more. Auto rotate only spins parts about Z, so
     the designer's orientation is kept. This button arranges every plate.
   - Arrange packs bounding boxes, so it never uses the empty floor inside an open
     frame. Drag small parts in there by hand, from the top view (the view cube at
     bottom left), keeping about 5 mm off the walls where supports may sit. Click
     a part, pause, then drag it; a drag on an unselected part often does nothing.
   - To drop a printed plate from a reused project, **Delete Plate** moves its
     parts to "Outside" rather than deleting them. Select those in the list
     (click the first, shift-click the last) and press Delete. Save under a new
     name first so the printed layout stays on record.
9. **One filament.** Press the "−" beside Filament repeatedly. Each removal asks to
   reset objects on that filament to the first one: **Continue deleting**. Then set
   filament 1 from the dropdown, preferring an AMS slot entry (`A1`, `A2`) so the
   color comes from the loaded spool. With one filament the prime tower goes away.
    For several colors, follow "Multicolor plates" below instead.
10. **Supports.** The warning "Support enforcers are used but support is not enabled"
    names the object. Select it, Objects view, tick **Enable support** for that
    object only, so flat parts stay support-free. When the project's global support
    is on, untick it per object for parts whose designer printed them without.
    - **Breakaway interface.** PLA and PETG barely bond, so one as the interface
      under the other peels off cleanly. In the object's Support tab set
      **Support/raft interface** to the other material and leave the base on the
      part's own filament. Set **Style** to **Tree Hybrid**: the Default tree
      style ignores the interface filament, so the slice prints no PETG and gives
      no warning. Check the Slicing Result lists the interface filament. A light
      color stains a light part less.
    - **The cost is the top gap.** With the stock 0.2 mm top Z distance, one small
      elephant's PETG interface on a shared AMS nozzle cost about 6 swaps and 31 min
      on a 7 h plate. Studio's recommended set for the pairing (top Z distance 0)
      cost about 34 swaps and over 2 h. Decline it unless the underside finish
      needs the zero gap, and compare `golem slice` times before keeping either.
    - **"Support critical regions only"** (Support tab) supports just the islands
      Studio calls floating. For a print-in-place part whose designer used no
      supports, it clears the floating warning without reaching into hinges; check
      where the support lands before keeping it.
11. **Designer settings.** `cmd+shift+s` into the batch folder, then carry each
    download's own settings onto its objects:

    ```bash
    ~/.golem/bin/golem designer show <download.3mf> [...]
    ~/.golem/bin/golem designer apply <plate.3mf> <out.3mf> <download.3mf> [...]
    ```

    `show` lists what each designer changed from the stock process (infill,
    brim, supports, speeds). `apply` writes the part settings (infill, walls,
    shells, supports, brim, seams) onto the plate objects of the same name, clones
    included, so they stay on that model; speeds tuned for another printer need
    `--all`, and layer height, prime tower and filaments are listed, never
    applied. Objects renamed in Studio need `--map OBJECT=SOURCE`. Write to a new
    file, copy it over the project only while Studio is not about to save, then
    reopen it in Studio (answer **No** to saving the open copy). The orange marks in
    the object list show which objects carry their own settings.
12. **Slice.** Click a plate, then **Slice plate**. Read total length, grams and
    time from the Slicing Result panel, per plate, and check them against
    `golem slice`. `cmd+s` again after slicing.
13. **Validate.** Read the warnings at the bottom right of the preview. A
    "floating cantilever" warning is worth checking against the designer's own
    file (`enable_support` in `Metadata/project_settings.config`): when the
    designer prints it the same way without supports, leave it. Then drag the
    layer slider to the bottom: every part's first layer should be its own island.
    "Conflicts of gcode paths have been found at layer 1" names two objects whose
    brims or support bases overlap. Arrange packs the part, not its support base,
    so re-arrange with more spacing (8 mm clears tree supports) and slice again.
    - **Light dots in the preview are often seam markers**, not plastic: a column of
      them runs up every cone and post when the seam is aligned, and they look like
      white filament. Untick **Seams** in the legend's display options, or check the
      sliced G-code, before changing the model over them.

## Multicolor plates

1. **Base project.** Start from a new project on the connected printer, as in step 5
   of the procedure, never from a downloaded 3MF opened as the project: its process
   would apply to every other model. Painted colors survive "Import geometry only";
   designer settings come back through `golem designer apply`.
2. **Colors per object.** Read what each file expects first:

   ```bash
   unzip -p "<file>.3mf" Metadata/project_settings.config | grep -A3 -E '"(filament_colour|filament_type)"'
   ```

   Painted parts (eyes on a figure) keep their filament indexes, so give the other
   objects those same indexes rather than renumbering the painted one. In the
   object list, the Filament cell opens its dropdown on a click followed by a
   double-click once the row is selected. Remove a filament left unused with its
   "⊙" menu > Delete.
3. **Match the spools.** The sync icon beside Project Filaments opens Nozzle and
   Filament Sync. **Mapping** matches the project's filaments to loaded spools of
   the same type and color. **Direct Override** replaces the list with every loaded
   spool, which suits a plate that should use them all. On a two-nozzle printer
   the Slicing Result shows which filaments each nozzle gets.
4. **Prime tower.** It rises to the last layer that changes filament, so a tall
   part sharing layers with another color, or a swapped support interface, makes it
   tall. Global > Others > Prime tower: untick **Rib wall** to unlock **Width**,
   then set it smaller (30 mm instead of 60 works). Put the tower near the purge
   chute and wiper, which on Bambu's enclosed printers sit at the back; keep it
   clear of any one-nozzle-only strip so both nozzles reach it. One layer height
   for every object on the plate, or the tower is refused.
5. **Too long?** A part with no color change in its own layers (a one-color shell
   beside a two-color insert) is cheaper on its own plate, where it needs no
   tower. Re-slice after removing it and compare.

## Filament swatches

One swatch per loaded spool, as a record of each color. Use the blank Bambu Lab
filament swatch from MakerWorld.

1. Read the loaded spools in the Device tab (AMS slots and the external spool),
   and skip any color that already has a swatch.
2. Import the swatch, then **Direct Override** sync so each loaded spool is a
   project filament.
3. Clone it once per missing color and set each copy's filament in the object
   list. Arrange (`a` with the 3D view focused).
4. Swatches can ride along on a multicolor plate already printing those colors;
   their swaps are nearly free there. Alone they make a plate of under an hour.
   Studio warns when PLA and PETG share a plate; small flat swatches usually cope.

## UI gotchas

- The first click after another app had focus only focuses Studio. When a click
  seems ignored, take a screenshot and click again.
- `Escape` does not always close a MakerWorld model page. Clicking the dark area
  outside the page does.
- Keystrokes fail with "Claude's own window still has keyboard focus" until a click
  lands in Studio.
- A narrow window crushes the object list. Double-click the title bar to maximize,
  and collapse the Printer section by clicking its header.
- Window positions change if the person moves the window. Re-screenshot before
  clicking by coordinate.
- The view cube's Top face often needs two clicks. The toolbar icon right of
  Arrange is Variable Layer Height, easy to open by mistake; click it again to
  close.
- An open save sheet refuses `cmd+shift+g`. Type the name and save to the folder
  it shows, or click through the sidebar.
- In the object list, a second click on an already selected row opens a rename box.
  Escape does not always close it; Return with the name unchanged keeps it.
- The narrow checkbox column near the left of each object row is **printable**. A stray
  click there greys the object out and drops it from the slice without warning. Check
  the row before slicing if a part is missing from the result.
- With objects or parts selected, a number key sets their filament to that slot.
- Prepare and Preview are tabs at the top left; Slice plate is at the top right.
  Right-clicking empty bed gives Arrange for that plate alone.
- An object listed under **Outside** is on no plate and is not sliced. Someone may have
  moved it there deliberately; ask before putting it back.

## Report back

Per plate: what is on it, time, grams. Then the open questions, such as a copy count
read two ways or a variant choice made by default.
