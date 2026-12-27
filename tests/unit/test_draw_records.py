"""The matrices of a frame's draws, worked out together, and the shader program that reads them.

The layout and the arithmetic need no GL.  The program cases call ``set_matrices`` the way a geometry node
does, against recording setters, and check that a draw with a record uploads what the per-draw path uploads and
makes none of the per-draw arithmetic.
"""
import numpy as np
import pytest

from OpenGLContext.passes import drawrecords, shaderpass
from OpenGLContext.passes.drawrecords import DrawRecords
from OpenGLContext.passes.shaderpass import SceneShaderProgram, normal_matrix


def matrices(count=7, seed=3, dtype=np.float64):
    """Modelview matrices with rotation, non-uniform scale, a mirror and a translation."""
    rng = np.random.default_rng(seed)
    out = []
    for index in range(count):
        angle = rng.uniform(0, 6.28)
        c, s = np.cos(angle), np.sin(angle)
        matrix = np.eye(4)
        matrix[:3, :3] = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) @ np.diag(rng.uniform(0.3, 3.0, 3))
        if index % 3 == 2:
            matrix[0] *= -1.0
        matrix[3, :3] = rng.uniform(-5, 5, 3)
        out.append(matrix.astype(dtype))
    return out


class TestTheLayout:
    def test_the_modelviews_are_one_contiguous_float32_array(self):
        records = DrawRecords(matrices(5))
        assert records.modelview.shape == (5, 4, 4)
        assert records.modelview.dtype == np.float32 and records.modelview.flags.c_contiguous

    def test_the_normals_are_one_float32_array_of_3_by_3(self):
        records = DrawRecords(matrices(5))
        assert records.normal.shape == (5, 3, 3)
        assert records.normal.dtype == np.float32 and records.normal.flags.c_contiguous

    def test_a_row_is_found_by_the_matrix_object_it_was_made_from(self):
        held = matrices(4)
        records = DrawRecords(held)
        assert [records.row_of(matrix) for matrix in held] == [0, 1, 2, 3]
        assert records.row_of(held[0].copy()) is None

    def test_no_matrices_make_empty_arrays(self):
        records = DrawRecords([])
        assert records.modelview.shape == (0, 4, 4) and records.normal.shape == (0, 3, 3)

    def test_a_float32_matrix_is_taken_as_it_is(self):
        held = matrices(3, dtype=np.float32)
        assert np.array_equal(DrawRecords(held).modelview, np.asarray(held))


class TestTheArithmetic:
    @pytest.mark.parametrize('dtype', [np.float64, np.float32])
    def test_every_normal_is_the_per_draw_normal_matrix(self, dtype):
        held = matrices(12, dtype=dtype)
        records = DrawRecords(held)
        for row, matrix in enumerate(held):
            expected = normal_matrix(np.ascontiguousarray(matrix, dtype='f'))
            assert np.allclose(records.normal[row], expected, rtol=1e-4, atol=1e-5)

    def test_a_singular_matrix_gives_its_upper_3_by_3_as_the_per_draw_one_does(self):
        flat = np.eye(4)
        flat[2, 2] = 0.0
        records = DrawRecords([flat])
        assert np.array_equal(records.normal[0], normal_matrix(flat.astype('f')))

    def test_the_normal_matrix_is_the_inverse_transpose_of_the_upper_3_by_3(self):
        matrix = np.diag([1.0, 4.0, 0.5, 1.0])
        normal = DrawRecords([matrix]).normal[0]
        assert np.allclose(normal @ matrix[:3, :3].T, np.eye(3), atol=1e-5)

    def test_the_projection_is_converted_once_for_the_draws_that_share_it(self):
        records = DrawRecords(matrices(2))
        projection = np.eye(4)
        first = records.projection_bytes(projection)
        assert records.projection_bytes(projection) is first
        assert first == np.ascontiguousarray(projection, dtype='f').tobytes()
        assert records.projection_bytes(np.eye(4) * 2.0) != first


class Recorded:
    """A shader program whose uniform setters record what they are given."""

    def __init__(self, monkeypatch, records=None):
        self.uploads = []
        program = SceneShaderProgram()
        program.program = program.vertex_color_program = 11
        program._active_program = 11  # noqa: SLF001 a program made without a context
        program._mat4 = lambda location, value: self.uploads.append(('mat4', location, np.array(value)))  # noqa: SLF001 the setters a frame installs
        program._mat3 = lambda location, value: self.uploads.append(('mat3', location, np.array(value)))  # noqa: SLF001 the setters a frame installs
        # The projection goes through the module's GL setters, which need a context and a bound program.
        monkeypatch.setattr(shaderpass, '_mat4_bytes', lambda location, raw: None)
        monkeypatch.setattr(program, '_get_location', lambda name, prog=None: {
            'modelViewMatrix': 1, 'projectionMatrix': 2, 'normalMatrix': 3}.get(name, -1))
        self.program = program
        if records is not None:
            program.set_draw_records(records)


class TestTheProgramReadsThem:
    def test_a_draw_with_a_record_uploads_what_the_per_draw_path_does(self, monkeypatch):
        held = matrices(6)
        projection = np.eye(4) * 0.5
        per_draw = Recorded(monkeypatch)
        recorded = Recorded(monkeypatch, held)
        for matrix in held:
            per_draw.program.set_matrices(matrix, projection)
            recorded.program.set_matrices(matrix, projection)
        assert len(per_draw.uploads) == len(recorded.uploads)
        for (kind_a, loc_a, value_a), (kind_b, loc_b, value_b) in zip(per_draw.uploads, recorded.uploads):
            assert (kind_a, loc_a) == (kind_b, loc_b)
            assert np.allclose(value_a, value_b, rtol=1e-4, atol=1e-5)

    def test_a_draw_with_a_record_makes_no_normal_matrix_solve(self, monkeypatch):
        held = matrices(4)
        recorded = Recorded(monkeypatch, held)

        solved = []
        monkeypatch.setattr(shaderpass, 'normal_matrix', lambda matrix: solved.append(1))
        for matrix in held:
            recorded.program.set_matrices(matrix, np.eye(4))
        assert solved == []
        assert [kind for kind, _loc, _value in recorded.uploads].count('mat3') == 4

    def test_a_matrix_with_no_record_is_made_as_before(self, monkeypatch):
        recorded = Recorded(monkeypatch, matrices(2))
        stranger = matrices(1, seed=9)[0]
        recorded.program.set_matrices(stranger, np.eye(4))
        kinds = [kind for kind, _loc, _value in recorded.uploads]
        assert kinds == ['mat4', 'mat3']

    def test_the_same_matrix_twice_uploads_once(self, monkeypatch):
        held = matrices(1)
        recorded = Recorded(monkeypatch, held)
        recorded.program.set_matrices(held[0], np.eye(4))
        count = len(recorded.uploads)
        recorded.program.set_matrices(held[0], np.eye(4))
        assert len(recorded.uploads) == count

    def test_clearing_the_records_returns_to_the_per_draw_path(self, monkeypatch):
        held = matrices(2)
        recorded = Recorded(monkeypatch, held)
        recorded.program.clear_draw_records()
        solved = []
        real = shaderpass.normal_matrix
        monkeypatch.setattr(shaderpass, 'normal_matrix', lambda matrix: solved.append(1) or real(matrix))
        recorded.program.set_matrices(held[0], np.eye(4))
        assert solved == [1]

    def test_a_pass_gives_the_records_of_the_draws_it_is_about_to_make(self, monkeypatch):
        held = matrices(3)
        recorded = Recorded(monkeypatch)
        recorded.program.set_draw_records(held)
        assert recorded.program._draw_records is not None  # noqa: SLF001 what installing records is for
        recorded.program.set_draw_records([])
        assert recorded.program._draw_records is None  # noqa: SLF001 no draws, no records


def test_a_frame_of_single_shapes_reads_the_row_of_every_shape_and_clears_the_records(monkeypatch):
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.testing.scenes import drawn_image, scene_context
    seen = []
    real = DrawRecords.row_of
    monkeypatch.setattr(DrawRecords, 'row_of', lambda self, matrix: seen.append(real(self, matrix)) or seen[-1])
    scene = [basenodes.DirectionalLight(direction=(-1, -1, -1))]
    for index in range(6):
        scene.append(basenodes.Transform(translation=(index * 0.5 - 1.5, 0, -4), children=[basenodes.Shape(
            appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(1, index / 6, 0))),
            geometry=basenodes.Box(size=(0.3 + index * 0.05, 0.4, 0.4)))]))
    environment = {'OPENGLCONTEXT_INSTANCE_MIN': '9999', 'OPENGLCONTEXT_SHADOWS': '0'}
    with scene_context(scene, size=(32, 32), environment=environment, bloom=False, drawing={'shapeRecords': False}) as context:
        drawn_image(context)
        seen.clear()
        drawn_image(context)
        shader = context.drawingPass().shader_program
    assert sorted(seen) == [0, 1, 2, 3, 4, 5]
    assert shader._draw_records is None  # noqa: SLF001 the pass clears them after its loop


def test_the_module_names_what_it_holds():
    assert drawrecords.DrawRecords is DrawRecords
