"""What more than one test module takes from ``tests/unit/scenegraph/test_mirrored_geometry.py``."""

from OpenGLContext.scenegraph import basenodes


def x3d_patch(cls=basenodes.NurbsPatchSurface, **named):
    """An X3D NURBS patch: a bump on a 4 by 4 net, cubic each way"""
    return cls(uDimension=4, vDimension=4, uOrder=4, vOrder=4, controlPoint=basenodes.Coordinate(
        point=[(u / 3.0 - 0.3, v / 3.0 - 0.5, 0.4 * (0 < u < 3 and 0 < v < 3))
               for v in range(4) for u in range(4)]), **named)


def x3d_trimmed():
    from OpenGLContext.scenegraph.nurbsx3d import Contour2D  # noqa: PLC0415 kept with its use
    notch = Contour2D(children=[basenodes.ContourPolyline2D(
        controlPoint=[(0, 0), (1, 0), (0.6, 0.5), (1, 1), (0, 1), (0, 0)])])
    return x3d_patch(basenodes.NurbsTrimmedSurface, trimmingContour=[notch])


def x3d_sweep(cls, first, second):
    from OpenGLContext.scenegraph.nurbsx3d import NurbsCurve, NurbsCurve2D  # noqa: PLC0415 kept with its use
    section = NurbsCurve2D(order=2, controlPoint=[(-0.3, -0.2), (0.3, -0.2), (0.0, 0.4),
                                                  (-0.3, -0.2)])
    if cls is basenodes.NurbsSweptSurface:
        path = NurbsCurve(order=3, controlPoint=basenodes.Coordinate(
            point=[(-0.8, -0.6, 0), (0.6, -0.2, 0), (0.2, 0.8, 0)]))
    else:
        path = NurbsCurve2D(order=3, controlPoint=[(-0.8, 0.2), (0.0, 0.9), (0.8, 0.2)])
    return cls(**{first: section, second: path})
