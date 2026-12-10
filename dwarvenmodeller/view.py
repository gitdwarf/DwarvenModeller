"""DwarvenModeller -- the view maths, defined once."""
from __future__ import annotations
import math
from .constants import *

__all__ = ['View']


class View:
    """DM's view maths, defined ONCE. The ANSI render, the native PNG, the POV cube shading, the vector
    SVG and the felt-position words in --feedback all use it, so what is described always agrees with
    what is drawn. (Before this each carried a private copy, and the copy in --feedback had the azimuth
    sign flipped: 8 of 20 'to your left / near side' descriptions disagreed with the renderers.)

    Conventions, the same as the renderers always used:
      right  > 0  is YOUR RIGHT      up    > 0  is UP      depth: LARGER = FURTHER from you
      yaw 0 views the scene from behind (its +Z points away); yaw 180 faces it, so +X is on your left."""
    def __init__(self, vp):
        az = math.radians(vp.az)
        # DM's pitch convention, stated once: PITCH_INVERSION negates elevation and roll for every consumer.
        self.el_deg = -vp.el if PITCH_INVERSION else vp.el
        self.roll_deg = -(vp.roll if PITCH_INVERSION else -vp.roll)
        el = math.radians(self.el_deg)
        self._ca, self._sa, self._ce, self._se = math.cos(az), math.sin(az), math.cos(el), math.sin(el)
        la = vp.look_at
        self.look = (la.x, la.y, la.z) if la else (0.0, 0.0, 0.0)      # the point at the centre of the view
        self._roll = vp.roll or 0.0
        if self._roll:
            rr = math.radians(self._roll)
            self._cr, self._sr = math.cos(rr), math.sin(rr)

    def rotate(self, x, y, z):
        """An offset or direction in world axes -> (right, up, depth)."""
        rx = x*self._ca + z*self._sa
        rz = -x*self._sa + z*self._ca
        return rx, y*self._ce - rz*self._se, y*self._se + rz*self._ce

    def camera_position(self, dist):
        """Where the camera sits, in world axes: `dist` BEHIND the view's centre, i.e. look - dist * forward (a test holds
        it to that). Written once here; the STL and glTF/OBJ camera sidecars used to carry a private copy each. The
        pitch (y) sign used to be the opposite of forward's, which put the camera BELOW a scene the view looks down on."""
        lx, ly, lz = self.look
        return (dist * self._ce * self._sa + lx,
                -dist * self._se + ly,
                -dist * self._ce * self._ca + lz)

    def axes(self):
        """The view's own axes written in world coordinates: (forward = away from you, right, up). The inverse of
        rotate(), so an object moved along `right` lands to your right in the picture however the scene is turned
        and tilted. Written once here; op_move and op_nudge each used to carry a private basis, both wrong."""
        ca, sa, ce, se = self._ca, self._sa, self._ce, self._se
        return (-sa*ce, se, ca*ce), (ca, 0.0, sa), (sa*se, ce, -ca*se)

    def camera_frame(self):
        """(right, up, forward) of the view in world axes, roll included. Found by asking direction() where each
        world axis lands and transposing, so there is one derivation and it cannot disagree with what is drawn.
        (axes() is the analytic, roll-free version of the same thing; a test holds the two together.)"""
        cols = [self.direction(*e) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
        return tuple(tuple(c[k] for c in cols) for k in range(3))

    def level(self):
        """The same view held LEVEL: yaw only, no pitch or roll. Which way a thing POINTS is described against this,
        so a rod standing upright is 'straight up' however far you tilt your head to look at it (looking down at a
        vertical rod from 25 degrees makes its top end nearer in view space, but it does not lean)."""
        v = View.__new__(View); v.__dict__.update(self.__dict__)
        v._ce, v._se, v._roll = 1.0, 0.0, 0.0
        return v

    def direction(self, x, y, z):
        """A DIRECTION in world axes -> (right, up, depth), roll included. A direction has no position, so the
        view's centre does not shift it."""
        rx, ry2, depth = self.rotate(x, y, z)
        if self._roll:
            sx, sy = rx, -ry2
            return sx*self._cr - sy*self._sr, -(sx*self._sr + sy*self._cr), depth
        return rx, ry2, depth

    def project(self, x, y, z, scale=1.0):
        """A world POINT -> (screen_x, screen_y_down, depth), measured from the view's centre."""
        lx, ly, lz = self.look
        rx, ry2, depth = self.rotate(x - lx, y - ly, z - lz)
        sx, sy = rx*scale, -ry2*scale
        if self._roll:
            return sx*self._cr - sy*self._sr, sx*self._sr + sy*self._cr, depth
        return sx, sy, depth
