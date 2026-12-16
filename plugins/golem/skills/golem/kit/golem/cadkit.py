"""Small build123d helpers shared by model scripts: sections, stepped lofts, and finishing.

finish() is golem.part.emit for scripts that name their own output folder.
"""

from build123d import Plane, RectangleRounded, loft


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


def finish(part, name, out_dir, step=True):
    """golem.part.emit for scripts that name their own output folder."""
    from golem.part import emit
    emit(part, name, out=str(out_dir), step=step)
    report(part)
    return part
