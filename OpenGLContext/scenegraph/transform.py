"""VRML97-style Transform node"""
from typing import Any, Optional

import numpy as np
from OpenGLContext.render import compat as render_compat
from OpenGLContext.scenegraph import grouping, boundingvolume
from vrml import cache
from vrml.vrml97 import basenodes, transformmatrix
from vrml.x3d import nodes as x3d

from OpenGLContext.arrays import array, allclose, any
from math import pi
RADTODEG = 180/pi
NULLSCALE = (1.0,1.0,1.0)

class Transforming(grouping.Grouping):
    """A group drawn in the coordinates its translation, rotation and scale make

    Translation, rotation, scale, scaleOrientation and center set up the
    local coordinates, restored after the children are drawn. The Transform
    node and X3D's CADPart, which has the same fields, are drawn by it.
    """

    translation: Any
    rotation: Any
    scale: Any
    scaleOrientation: Any
    center: Any

    def transform( self, mode: Any = None, translate: int = 1, scale: int = 1,
                   rotate: int = 1 ) -> None:
        ''' Perform the actual alteration of the current matrix '''
        verbs = render_compat.of_mode(mode)
        if translate and any(self.translation):
            verbs.translate(*self.translation)
        if (scale or rotate) and any(self.center):
            verbs.translate(*self.center)
            centered = 1
        else:
            centered = 0
        rx,ry,rz,ra = self.rotation
        if rotate and ra:
            verbs.rotate( ra * RADTODEG, rx,ry,rz)
        if 'scale' in self.__dict__:
            tupScale = tuple(self.scale)
            if tupScale == NULLSCALE:
                del self.scale
                scale = 0
        else:
            scale = 0
        if scale:
            sx,sy,sz,sa = self.scaleOrientation
            if sa:
                verbs.rotate( sa * RADTODEG, sx,sy,sz)
            verbs.scale( *tupScale )
            if sa:
                # XXX this is wrong, x,y,z should be dotted by
                # the inverse of the scale to get the proper
                # axis of orientation.  It's a minor error,
                # and very rare (scaleOrientation is not used
                # very commonly), but it is definitely an error.
                verbs.rotate( -sa * RADTODEG, sx,sy,sz)
        if centered:
            verbs.translate( *(-self.center))
    def boundingVolume( self, mode: Any ) -> Any:
        """Calculate the bounding volume for this node

        The bounding volume for a grouping node is
        the union of it's children's nodes, and is
        dependent on the children of the node's
        bounding nodes, as well as the children field
        of the node.
        """
        current = boundingvolume.getCachedVolume( self )
        if current is not None:
            return current
        # need to create a new volume and make it depend
        # on the appropriate fields...
        volumes: list[Any] = []
        dependencies: list[tuple[Any, Optional[str]]] = [
            (self,'children'),
            (self,'translation'),
            (self,'rotation'),
            (self,'scale'),
            (self,'scaleOrientation'),
            (self,'center'),
        ]
        unbounded = 0
        for child in self.children:
            try:
                if hasattr(child, 'boundingVolume'):
                    volume = child.boundingVolume(mode)
                    volumes.append( volume )
                    dependencies.append( (volume, None) )
            except boundingvolume.UnboundedObject:
                unbounded = 1
        try:
            volume = boundingvolume.BoundingBox.union(
                volumes,
                self.localMatrix(mode)
            )
        except boundingvolume.UnboundedObject:
            unbounded = 1
        if unbounded:
            volume = boundingvolume.UnboundedVolume()
        return boundingvolume.cacheVolume( self, volume, dependencies )
    
    def localMatrix( self, mode: Any = None ) -> Any:
        """Calculate the transform's matrix manually"""
        data = mode.cache.getData( self, 'localMatrix' )
        if data is not None:
            return data
        d = self.__dict__
        data = transformmatrix.transformMatrix (
            translation = d.get( "translation"),
            rotation = d.get( "rotation"),
            scale = d.get( "scale"),
            scaleOrientation = d.get( "scaleOrientation"),
            center = d.get( "center"),
        )
        holder = mode.cache.holder( self, data, 'localMatrix' )
        for attr in ('translation','rotation','scale','scaleOrientation','center'):
            holder.depend( self, attr )
        return data


class Transform(Transforming, basenodes.Transform):
    """VRML97's and X3D's Transform

    Reference:
        http://www.web3d.org/x3d/specifications/vrml/ISO-IEC-14772-IS-VRML97WithAmendment1/part1/nodesRef.html#Transform
    """


class CADPart(Transforming, x3d.CADPart):
    """X3D's CADPart: a part of a CAD model, placed as a Transform is

    Reference:
        https://www.web3d.org/specifications/X3Dv4Draft/ISO-IEC19775-1v4.1-CD/Part01/components/CADGeometry.html#CADPart
    """


class EspduTransform(Transforming, x3d.EspduTransform):
    """X3D's DIS EspduTransform: an entity placed as a Transform is

    In `networkMode` standAlone, X3D's default, its fields are set from the
    scene and it places its children as a Transform does. The DIS network,
    which networkReader and networkWriter name, is neither read nor written.

    Reference:
        https://www.web3d.org/specifications/X3Dv4Draft/ISO-IEC19775-1v4.1-CD/Part01/components/dis.html#EspduTransform
    """


class MatrixTransform( Transform ):
    """Transform driven by an explicit local matrix rather than TRS fields.

    glTF nodes may carry a raw 4x4 ``matrix`` that does not cleanly decompose
    into translation/rotation/scale: a 180-degree rotation has an ambiguous
    axis, and a mirror (negative-determinant) basis is not a rotation at all.
    Decomposing those misplaces the node, which is why a *subset* of parts in
    CAD assemblies (Buggy, GearboxAssy, ReciprocatingSaw, 2CylinderEngine) come
    out wrong. This subclass applies the exact matrix instead.

    The stored matrix is row-vector (``p' = p @ M``), matching VRML convention
    and the row-vector forward matrix already used for bounds.
    """
    _BAKED_KEY = 'baked_local_matrices'

    def __init__( self, localMatrix: Any = None, **named: Any ) -> None:
        super(MatrixTransform, self).__init__(**named)
        self._forward: Any = None
        self._inverse: Any = None
        if localMatrix is not None:
            self.setLocalMatrix( localMatrix )

    def setLocalMatrix( self, matrix: Any ) -> None:
        m = np.ascontiguousarray( matrix, dtype='d' ).reshape(4, 4)
        self._forward = m
        try:
            self._inverse = np.linalg.inv( m )
        except np.linalg.LinAlgError:
            self._inverse = np.identity(4, dtype='d')
        holder = cache.CACHE.getHolder( self, key=self._BAKED_KEY )
        if holder is not None:
            # Cleared first, so the paths whose matrices were built on the
            # old value are worked out again.
            holder.clear()
            holder.data = (self._forward, self._inverse)

    def localMatrices( self, translate: bool = True, scale: bool = True,
                       rotate: bool = True ) -> Any:
        # Only the all-components matrix is baked; partial requests (e.g. a
        # background's rotate-only) fall back to the TRS fields, which glTF mesh
        # nodes never exercise.
        if self._forward is None or not (translate and scale and rotate):
            return super(MatrixTransform, self).localMatrices(
                translate=translate, scale=scale, rotate=rotate)
        holder = cache.CACHE.getHolder( self, key=self._BAKED_KEY )
        if holder is None:
            holder = cache.CACHE.holder(
                self, (self._forward, self._inverse), key=self._BAKED_KEY )
        return holder

    def localMatrix( self, mode: Any = None ) -> Any:
        if self._forward is None:
            return super(MatrixTransform, self).localMatrix( mode )
        return self._forward

    def transform( self, mode: Any = None, translate: int = 1, scale: int = 1,
                   rotate: int = 1 ) -> None:
        # Legacy fixed-function path: multiply the exact matrix in (row-vector
        # storage transposes to the column-major matrix OpenGL multiplies).
        if self._forward is None:
            return super(MatrixTransform, self).transform(
                mode=mode, translate=translate, scale=scale, rotate=rotate)
        render_compat.of_mode(mode).mult_matrix(np.ascontiguousarray(self._forward, dtype=np.float64))

    
    
