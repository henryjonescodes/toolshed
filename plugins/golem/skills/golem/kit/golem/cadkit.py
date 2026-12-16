"""Small build123d helpers shared by model scripts: sections, stepped lofts, and finishing.

finish() is for scripts without params (golem.part.emit is the call for new ones): it exports STEP,
STL and the viewer's GLB, prints validity, volume and bounding box.
"""

from pathlib import Path

from build123d import Plane, RectangleRounded, Unit, export_step, export_stl, loft


def rounded_section(z, width, depth, radius):
    """A rounded rectangle face centred on the Z axis at height z."""
    return Plane.XY.offset(z) * RectangleRounded(width, depth, radius)


def stepped_loft(profile):
    """profile: list of (z, width, depth, radius), bottom to top.

    Lofts each consecutive pair and adds the pieces, so a straight step (two sections of the
    same size) stays a straight wall.
    """
    sections = [rounded_section(*p) for p in profile]
    solid = loft([sections[0], sections[1]])
    for lower, upper in zip(sections[1:], sections[2:]):
        solid += loft([lower, upper])
    return solid


def report(part):
    bb = part.bounding_box()
    print(f"valid={part.is_valid}")
    print(f"volume_mm3={part.volume:.3f}")
    print(f"bbox_min=({bb.min.X:.3f}, {bb.min.Y:.3f}, {bb.min.Z:.3f})")
    print(f"bbox_max=({bb.max.X:.3f}, {bb.max.Y:.3f}, {bb.max.Z:.3f})")


def show_safely(part, name):
    try:
        from ocp_viewer import show

        show(part, names=[name])
    except Exception as exc:  # a missing viewer must not block exports
        print(f"viewer: skipped ({exc})")


def finish(part, name, out_dir, step=True, stl=True, show=True):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if step:
        path = out_dir / f"{name}.step"
        export_step(part, path, unit=Unit.MM)
        print(f"wrote {path}")
    if stl:
        path = out_dir / f"{name}.stl"
        export_stl(part, path)
        print(f"wrote {path}")
        from golem.part import review_glb
        print(f"wrote {review_glb(str(path), name)}")
    report(part)
    if show:
        show_safely(part, name)
    return part
