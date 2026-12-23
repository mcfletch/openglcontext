"""Gear node for use in geometry attribute of Shapes"""
from vrml import cache
from OpenGLContext.arrays import *
from OpenGLContext.render import resources
from typing import Any
from vrml.vrml97 import nodetypes
from vrml import node, field, fieldtypes
from OpenGLContext import displaylist
from OpenGLContext.render import compat as render_compat
from OpenGLContext.scenegraph import meshdata
from OpenGLContext.render.compat import Primitive



class Gear( nodetypes.Geometry, node.Node ):
    """Simple Gear geometry (from gears.py)
    
    
    """
    PROTO = 'Gear'
    inner_radius = field.newField( 'inner_radius','SFFloat',1,.1 )
    outer_radius = field.newField( 'outer_radius','SFFloat',1,.5 )
    width = field.newField( 'width','SFFloat',1,.1 )
    teeth = field.newField( 'teeth','SFInt32',1,40 )
    tooth_depth = field.newField( 'tooth_depth', 'SFFloat', 1, .1 )
    
    def render (
            self,
            visible: int = 1, # can skip normals and textures if not
            lit: int = 1, # can skip normals if not
            textured: int = 1, # can skip textureCoordinates if not
            transparent: int = 0, # XXX should sort triangle geometry...
            mode: Any = None, # the renderpass object for which we compile
        ) -> Any:
        """Render the Gear"""
        # Check for shader mode
        if getattr(mode, 'shader_mode', False):
            return self._render_shader(mode)

        # Legacy rendering path
        quick = mode.cache.getData(self)
        if not quick:
            quick = self.compile( mode=mode )
        if quick():
            quick()

    def meshArrays(self) -> Any:
        """The gear's triangles as arrays; None for a gear with no teeth"""
        if self.teeth < 1:
            return None
        held = cache.CACHE.getData(self, 'mesh_arrays')
        if held is None:
            vertices, normals = self._generate_gear_triangles(
                self.inner_radius, self.outer_radius, self.width, self.teeth, self.tooth_depth)
            held = meshdata.arrays(array(vertices, 'f'), array(normals, 'f'))
            holder = cache.CACHE.holder(self, held, 'mesh_arrays')
            for name in ('inner_radius', 'outer_radius', 'width', 'teeth', 'tooth_depth'):
                holder.depend(self, name)
        return held

    def _render_shader(self, mode: Any) -> Any:
        """Render gear using shader pipeline."""
        from OpenGLContext.scenegraph.geometryarrays import (
            GeometryArrays, render_geometry,
        )

        # Get or compile shader geometry
        shader_data = mode.cache.getData(self, 'shader_gear')
        if shader_data is None:
            shader_data = self._compile_shader_geometry(mode)

        if shader_data is None:
            return 1

        vertices, normals, count = shader_data
        return render_geometry(mode, GeometryArrays.separate(
            count=count, positions=vertices, normals=normals,
        ), owner=self, where='Gear')

    def _compile_shader_geometry(self, mode: Any) -> Any:
        """Compile gear geometry to VBOs for shader rendering."""
        # Generate gear triangles
        vertices, normals = self._generate_gear_triangles(
            self.inner_radius,
            self.outer_radius,
            self.width,
            self.teeth,
            self.tooth_depth,
        )

        if len(vertices) == 0:
            return None

        # Create VBOs
        vertex_vbo = resources.array_buffer(array(vertices, 'f'))
        normal_vbo = resources.array_buffer(array(normals, 'f'))

        shader_data = (vertex_vbo, normal_vbo, len(vertices))
        holder = mode.cache.holder(self, shader_data, 'shader_gear')
        for name in ('inner_radius', 'outer_radius', 'width', 'teeth', 'tooth_depth'):
            holder.depend(self, name)
        return shader_data

    @classmethod
    def _generate_gear_triangles(cls, inner_radius: float, outer_radius: float,
                                 width: float, teeth: int,
                                 tooth_depth: float) -> Any:
        """Generate triangle vertices and normals for a gear.

        Returns (vertices, normals) as lists of 3-tuples.
        """
        vertices = []
        normals = []

        r0 = inner_radius
        r1 = outer_radius - tooth_depth/2.0
        r2 = outer_radius + tooth_depth/2.0
        da = 2.0*pi / teeth / 4.0

        # Front face (z = width*0.5)
        normal = (0.0, 0.0, 1.0)
        for i in range(teeth):
            angle = i * 2.0 * pi / teeth
            # First triangle of quad strip segment
            vertices.extend([
                (r0*cos(angle), r0*sin(angle), width*0.5),
                (r1*cos(angle), r1*sin(angle), width*0.5),
                (r0*cos(angle + 2*pi/teeth), r0*sin(angle + 2*pi/teeth), width*0.5),
            ])
            normals.extend([normal, normal, normal])
            # Second triangle
            vertices.extend([
                (r1*cos(angle), r1*sin(angle), width*0.5),
                (r1*cos(angle+3*da), r1*sin(angle+3*da), width*0.5),
                (r0*cos(angle + 2*pi/teeth), r0*sin(angle + 2*pi/teeth), width*0.5),
            ])
            normals.extend([normal, normal, normal])
            # Third triangle: the valley, from the end of this tooth's base to the next tooth
            vertices.extend([
                (r1*cos(angle+3*da), r1*sin(angle+3*da), width*0.5),
                (r1*cos(angle + 2*pi/teeth), r1*sin(angle + 2*pi/teeth), width*0.5),
                (r0*cos(angle + 2*pi/teeth), r0*sin(angle + 2*pi/teeth), width*0.5),
            ])
            normals.extend([normal, normal, normal])

            # Tooth front face
            vertices.extend([
                (r1*cos(angle), r1*sin(angle), width*0.5),
                (r2*cos(angle+da), r2*sin(angle+da), width*0.5),
                (r2*cos(angle+2*da), r2*sin(angle+2*da), width*0.5),
            ])
            normals.extend([normal, normal, normal])
            vertices.extend([
                (r1*cos(angle), r1*sin(angle), width*0.5),
                (r2*cos(angle+2*da), r2*sin(angle+2*da), width*0.5),
                (r1*cos(angle+3*da), r1*sin(angle+3*da), width*0.5),
            ])
            normals.extend([normal, normal, normal])

        # Back face (z = -width*0.5)
        normal = (0.0, 0.0, -1.0)
        for i in range(teeth):
            angle = i * 2.0 * pi / teeth
            # First triangle
            vertices.extend([
                (r0*cos(angle), r0*sin(angle), -width*0.5),
                (r0*cos(angle + 2*pi/teeth), r0*sin(angle + 2*pi/teeth), -width*0.5),
                (r1*cos(angle), r1*sin(angle), -width*0.5),
            ])
            normals.extend([normal, normal, normal])
            # Second triangle
            vertices.extend([
                (r1*cos(angle), r1*sin(angle), -width*0.5),
                (r0*cos(angle + 2*pi/teeth), r0*sin(angle + 2*pi/teeth), -width*0.5),
                (r1*cos(angle+3*da), r1*sin(angle+3*da), -width*0.5),
            ])
            normals.extend([normal, normal, normal])
            # Third triangle: the valley, from the end of this tooth's base to the next tooth
            vertices.extend([
                (r1*cos(angle+3*da), r1*sin(angle+3*da), -width*0.5),
                (r0*cos(angle + 2*pi/teeth), r0*sin(angle + 2*pi/teeth), -width*0.5),
                (r1*cos(angle + 2*pi/teeth), r1*sin(angle + 2*pi/teeth), -width*0.5),
            ])
            normals.extend([normal, normal, normal])

            # Tooth back face
            vertices.extend([
                (r1*cos(angle+3*da), r1*sin(angle+3*da), -width*0.5),
                (r2*cos(angle+2*da), r2*sin(angle+2*da), -width*0.5),
                (r2*cos(angle+da), r2*sin(angle+da), -width*0.5),
            ])
            normals.extend([normal, normal, normal])
            vertices.extend([
                (r1*cos(angle+3*da), r1*sin(angle+3*da), -width*0.5),
                (r2*cos(angle+da), r2*sin(angle+da), -width*0.5),
                (r1*cos(angle), r1*sin(angle), -width*0.5),
            ])
            normals.extend([normal, normal, normal])

        # Outward faces: the two flanks and the top of each tooth, and the valley
        # floor from this tooth to the next, each a quad between the front and back faces.
        for i in range(teeth):
            angle = i * 2.0 * pi / teeth
            profile = (
                (r1, angle), (r2, angle+da), (r2, angle+2*da), (r1, angle+3*da),
                (r1, angle + 2.0*pi/teeth),
            )
            for (radius, turn), (next_radius, next_turn) in zip(profile, profile[1:]):
                u = next_radius*cos(next_turn) - radius*cos(turn)
                v = next_radius*sin(next_turn) - radius*sin(turn)
                length = sqrt(u*u + v*v)
                normal = (v/length, -u/length, 0.0)
                near_back = (radius*cos(turn), radius*sin(turn), -width*0.5)
                near_front = (radius*cos(turn), radius*sin(turn), width*0.5)
                far_back = (next_radius*cos(next_turn), next_radius*sin(next_turn), -width*0.5)
                far_front = (next_radius*cos(next_turn), next_radius*sin(next_turn), width*0.5)
                vertices.extend([
                    near_back, far_back, far_front,
                    near_back, far_front, near_front,
                ])
                normals.extend([normal] * 6)

        # Inner cylinder (facing inward)
        for i in range(teeth):
            angle = i * 2.0 * pi / teeth
            next_angle = (i+1) * 2.0 * pi / teeth
            normal = (-cos(angle + pi/teeth), -sin(angle + pi/teeth), 0.0)

            vertices.extend([
                (r0*cos(angle), r0*sin(angle), -width*0.5),
                (r0*cos(angle), r0*sin(angle), width*0.5),
                (r0*cos(next_angle), r0*sin(next_angle), -width*0.5),
            ])
            normals.extend([normal, normal, normal])
            vertices.extend([
                (r0*cos(next_angle), r0*sin(next_angle), -width*0.5),
                (r0*cos(angle), r0*sin(angle), width*0.5),
                (r0*cos(next_angle), r0*sin(next_angle), width*0.5),
            ])
            normals.extend([normal, normal, normal])

        return vertices, normals

    def boundingVolume( self, mode: Any ) -> Any:
        """Create a bounding-volume object for this node"""
        from OpenGLContext.scenegraph import boundingvolume
        current = boundingvolume.getCachedVolume( self )
        if current:
            return current
        return boundingvolume.cacheVolume(
            self,
            boundingvolume.AABoundingBox(
                # This vastly overestimates the size!
                size = [self.outer_radius*2,self.outer_radius*2,self.width],
            ),
            ( 
                (self, 'outer_radius'), 
                (self, 'width'),
            ),
        )

    def compile( self, mode: Any ) -> Any:
        """Compile this geometry node to display-list
        
        Initial code is taken from the PyOpenGL-Demo gears.py
        which was in the Public Domain and converted multiple 
        times since then.
        """
        dl = displaylist.DisplayList()
        dl.start()
        try:
            self.gear(
                self.inner_radius,
                self.outer_radius,
                self.width,
                self.teeth,
                self.tooth_depth,
                mode,
            )
            holder = mode.cache.holder(self, dl)
            for name in ('inner_radius','outer_radius','width','teeth','tooth_depth'):
                holder.depend( self, name )
            return dl
        finally:
            dl.end()
    @classmethod
    def gear( cls, inner_radius: float, outer_radius: float, width: float,
              teeth: int, tooth_depth: float, mode: Any = None) -> None:
        """Generic renderer (not necessarily display-list based"""
        compat = render_compat.of_mode(mode)
        r0 = inner_radius
        r1 = outer_radius - tooth_depth/2.0
        r2 = outer_radius + tooth_depth/2.0    
        da = 2.0*pi / teeth / 4.0
        half = width*0.5
        flat = _Vertices()

        compat.set_shade_model(False)
        flat.normal = (0.0, 0.0, 1.0)

        # draw front face
        for i in range(teeth + 1):
            angle = i * 2.0 * pi / teeth
            flat.add(r0*cos(angle), r0*sin(angle), half)
            flat.add(r1*cos(angle), r1*sin(angle), half)
            flat.add(r0*cos(angle), r0*sin(angle), half)
            flat.add(r1*cos(angle+3*da), r1*sin(angle+3*da), half)
        flat.draw(compat, Primitive.QUAD_STRIP)

        # draw front sides of teeth
        for i in range(teeth):
            angle = i * 2.0*pi / teeth
            flat.add(r1*cos(angle),      r1*sin(angle),      half)
            flat.add(r2*cos(angle+da),   r2*sin(angle+da),   half)
            flat.add(r2*cos(angle+2*da), r2*sin(angle+2*da), half)
            flat.add(r1*cos(angle+3*da), r1*sin(angle+3*da), half)
        flat.draw(compat, Primitive.QUADS)

        flat.normal = (0.0, 0.0, -1.0)

        # draw back face
        for i in range(teeth + 1):
            angle = i * 2.0*pi / teeth
            flat.add(r1*cos(angle), r1*sin(angle), -half)
            flat.add(r0*cos(angle), r0*sin(angle), -half)
            flat.add(r1*cos(angle+3*da), r1*sin(angle+3*da),-half)
            flat.add(r0*cos(angle), r0*sin(angle), -half)
        flat.draw(compat, Primitive.QUAD_STRIP)

        # draw back sides of teeth
        for i in range(teeth):
            angle = i * 2.0*pi / teeth        
            flat.add(r1*cos(angle+3*da), r1*sin(angle+3*da),-half)
            flat.add(r2*cos(angle+2*da), r2*sin(angle+2*da),-half)
            flat.add(r2*cos(angle+da),   r2*sin(angle+da),  -half)
            flat.add(r1*cos(angle),      r1*sin(angle),     -half)
        flat.draw(compat, Primitive.QUADS)

        # draw outward faces of teeth
        for i in range(teeth):
            angle = i * 2.0*pi / teeth        
            flat.add(r1*cos(angle), r1*sin(angle),  half)
            flat.add(r1*cos(angle), r1*sin(angle), -half)
            u = r2*cos(angle+da) - r1*cos(angle)
            v = r2*sin(angle+da) - r1*sin(angle)
            len = sqrt(u*u + v*v)
            u = u / len
            v = v / len
            flat.normal = (v, -u, 0.0)
            flat.add(r2*cos(angle+da),   r2*sin(angle+da),   half)
            flat.add(r2*cos(angle+da),   r2*sin(angle+da),  -half)
            flat.normal = (cos(angle), sin(angle), 0.0)
            flat.add(r2*cos(angle+2*da), r2*sin(angle+2*da), half)
            flat.add(r2*cos(angle+2*da), r2*sin(angle+2*da),-half)
            u = r1*cos(angle+3*da) - r2*cos(angle+2*da)
            v = r1*sin(angle+3*da) - r2*sin(angle+2*da)
            flat.normal = (v, -u, 0.0)
            flat.add(r1*cos(angle+3*da), r1*sin(angle+3*da), half)
            flat.add(r1*cos(angle+3*da), r1*sin(angle+3*da),-half)
            flat.normal = (cos(angle), sin(angle), 0.0)

        flat.add(r1*cos(0), r1*sin(0), half)
        flat.add(r1*cos(0), r1*sin(0), -half)
        flat.draw(compat, Primitive.QUAD_STRIP)

        compat.set_shade_model(True)

        # draw inside radius cylinder
        for i in range(teeth + 1):
            angle = i * 2.0*pi / teeth
            flat.normal = (-cos(angle), -sin(angle), 0.0)
            flat.add(r0*cos(angle), r0*sin(angle), -half)
            flat.add(r0*cos(angle), r0*sin(angle), half)
        flat.draw(compat, Primitive.QUAD_STRIP)


class _Vertices:
    """Vertices gathered with the normal current when each was added, drawn as one primitive"""

    __slots__ = ('normal', 'normals', 'positions')

    def __init__(self) -> None:
        self.normal: tuple[float, float, float] = (0.0, 0.0, 1.0)
        self.positions: list[tuple[float, float, float]] = []
        self.normals: list[tuple[float, float, float]] = []

    def add(self, x: float, y: float, z: float) -> None:
        self.positions.append((x, y, z))
        self.normals.append(self.normal)

    def draw(self, compat: Any, primitive: Primitive) -> None:
        """Draw what was added as ``primitive`` and start again; the current normal stays"""
        compat.draw_immediate(primitive, self.positions, normals=self.normals)
        self.positions, self.normals = [], []
