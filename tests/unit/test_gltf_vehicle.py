"""A glTF car's vehicle extensions, read and posed (``OpenGLContext.loaders.gltf.vehicle``)."""
import json
import math
import struct

import numpy as np
import pytest

from OpenGLContext.loaders.gltf import vehicle
from OpenGLContext.loaders.gltf.scene import _local_matrix_rv
from OpenGLContext.scenegraph.transform import Transform

GRAVITY = 9.81
MASS = 1600.0
STIFFNESS = 26000.0
TRAVEL = 0.18
RADIUS = 0.33


def _document():
    """A car facing +Z with its driver on the left: four wheel mounts, a steering wheel, one needle, a brake lamp and two paints."""
    nodes = [{'name': 'car', 'children': [1, 3, 5, 7, 9, 10, 11]}]
    for name, x, z in (('front.left', 0.8, 1.5), ('front.right', -0.8, 1.5), ('rear.left', 0.8, -1.4), ('rear.right', -0.8, -1.4)):
        wheel = 0 if name.startswith('front') else 1
        nodes.append({'name': 'car.wheel.%s.mount' % name, 'translation': [x, RADIUS, z], 'children': [len(nodes) + 1],
                      'extensions': {'OMI_vehicle_wheel': {'wheel': wheel}}})
        nodes.append({'name': 'car.wheel.%s' % name})
    nodes.append({'name': 'car.steering', 'translation': [0.4, 0.9, 0.5], 'rotation': list(_gltf_turn(1, 0, 0, -0.4))})
    nodes.append({'name': 'car.needle'})
    nodes.append({'name': 'car.seat.driver', 'translation': [0.4, 0.5, 0.0]})
    car = nodes[0]
    car['extensions'] = {
        'OMI_physics_body': {'motion': {'type': 'dynamic', 'mass': MASS}},
        'OMI_vehicle_body': {'pilotSeat': 11, 'maxSpeed': 50.0},
        'OGLC_vehicle': {
            'name': 'test77', 'size': [1.9, 1.45, 5.0], 'wheelbase': 2.9, 'track': 1.6, 'driverEye': [0.4, 1.15, -0.1],
            'performance': {'powerWatts': 120000.0, 'torqueNm': 300.0, 'driveForce': 8000.0, 'brakeForce': 12000.0, 'topSpeed': 50.0,
                            'drive': 'rear', 'tyreGrip': 0.9, 'dragArea': 0.8, 'rollingResistance': 0.014},
            'steeringWheel': {'node': 9, 'axis': [0.0, 1.0, 0.0], 'turnsLockToLock': 3.0},
            'doors': [], 'seats': [],
            'lamps': {'tail.left': {'material': 0, 'color': [1.0, 0.0, 0.0], 'strength': 4.0},
                      'headlamp.left': {'material': 1, 'color': [1.0, 1.0, 1.0], 'strength': 8.0}},
        },
        'OGLC_gauges': {'material': 2, 'image': 0, 'size': [512, 256], 'dials': [
            {'kind': 'speed', 'rect': [0, 0, 256, 256], 'needle': 10, 'axis': [0.0, 1.0, 0.0], 'sweepDegrees': -270.0,
             'range': [0.0, 200.0], 'unit': 'km/h'}]},
    }
    kind = {'radius': RADIUS, 'width': 0.22, 'brakingForce': 3000.0, 'suspensionTravel': TRAVEL, 'suspensionStiffness': STIFFNESS,
            'suspensionDampingCompression': 2000.0, 'suspensionDampingRebound': 2600.0}
    return {
        'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': nodes,
        'materials': [{'name': 'car.tail'}, {'name': 'car.headlamp'}, {'name': 'car.instruments'}],
        'extensions': {'OMI_vehicle_wheel': {'wheels': [
            {**kind, 'maxSteeringAngle': 0.6, 'maxPropulsionForce': 0.0},
            {**kind, 'maxSteeringAngle': 0.0, 'maxPropulsionForce': 4000.0}]}},
        'extensionsUsed': ['OMI_physics_body', 'OMI_vehicle_body', 'OMI_vehicle_wheel', 'OGLC_vehicle', 'OGLC_gauges'],
    }


def _gltf_turn(x, y, z, angle):
    half = math.sin(angle / 2.0)
    return (x * half, y * half, z * half, math.cos(angle / 2.0))


def _glb(document):
    body = json.dumps(document).encode()
    body += b' ' * (-len(body) % 4)
    return struct.pack('<4sII', b'glTF', 2, 20 + len(body)) + struct.pack('<I4s', len(body), b'JSON') + body


def _described(change=None):
    from OpenGLContext.loaders.gltf.loader import parse_gltf
    document = _document()
    if change:
        change(document)
    return vehicle.read_vehicle(parse_gltf(_glb(document)).gltf)


def _turned(node, vector):
    """``vector`` as ``node``'s rotation turns it when drawn."""
    return (np.array([*vector, 0.0]) @ _local_matrix_rv(Transform(rotation=node.rotation)))[:3]


class TestReading:
    def test_the_car_is_read_in_the_engine_s_axes_nose_toward_minus_z(self):
        car = _described()
        assert car.name == 'test77' and car.mass == MASS
        front_left, front_right, rear_left, rear_right = car.wheels
        assert front_left.position[2] < 0 < rear_left.position[2]           # ahead is -Z
        assert front_left.position[0] < 0 < front_right.position[0]         # its right is +X
        assert [w.front for w in car.wheels] == [True, True, False, False]
        assert [w.driven for w in car.wheels] == [False, False, True, True]
        assert car.driver_eye[0] < 0                                        # driven from the left

    def test_a_document_that_is_no_vehicle_is_refused(self):
        with pytest.raises(vehicle.VehicleError, match='OGLC_vehicle'):
            _described(lambda d: d['nodes'][0]['extensions'].pop('OGLC_vehicle'))

    @pytest.mark.parametrize('spoil', [
        lambda d: d['nodes'][0]['extensions']['OGLC_vehicle'].update(size='big'),
        lambda d: d['nodes'][0]['extensions']['OGLC_vehicle']['steeringWheel'].update(node=99),
        lambda d: d['extensions']['OMI_vehicle_wheel']['wheels'][0].update(radius=0),
        lambda d: d['nodes'][1]['extensions']['OMI_vehicle_wheel'].update(wheel=7),
        lambda d: d['nodes'][0]['extensions']['OMI_physics_body']['motion'].update(mass=float('1e400')),
    ])
    def test_a_value_no_car_can_have_is_refused(self, spoil):
        with pytest.raises(vehicle.VehicleError):
            _described(spoil)


class TestDriving:
    def test_the_tuning_is_the_car_s_own(self):
        tuning = _described().tuning()
        assert tuning.engine_force == 8000.0 and tuning.brake_force == 12000.0
        assert tuning.base_speed == pytest.approx(120000.0 / 8000.0)
        assert tuning.drag == pytest.approx(0.5 * 1.225 * 0.8)
        assert tuning.maximum_steer == pytest.approx(0.6)

    def test_the_wheels_hang_so_the_car_rests_at_its_built_height(self):
        car = _described()
        for wheel, made in zip(car.wheels, car.car_wheels(GRAVITY)):
            stiffness = made.suspension_stiffness * MASS * GRAVITY
            assert stiffness == pytest.approx(STIFFNESS)
            compression = min(TRAVEL / 2, MASS * GRAVITY / 4 / STIFFNESS)
            centre = made.position[1] - (made.suspension_travel - compression)
            assert centre + car.ride_height == pytest.approx(wheel.radius)      # the tyre on the ground
            assert made.position[1] < 0                                         # hung below the mass
            assert (made.steering, made.driven) == (wheel.front, wheel.driven)

    def test_the_speed_needle_sweeps_its_range_and_stops_at_its_ends(self):
        car = _described()
        dial = car.dials[0]
        assert car.needle_angle(dial, 0.0) == 0.0
        assert car.needle_angle(dial, 100.0 / 3.6) == pytest.approx(math.radians(-135.0))
        assert car.needle_angle(dial, 500.0) == pytest.approx(math.radians(-270.0))


class TestSimulated:
    """The description driven by the engine's own vehicle physics."""

    @pytest.fixture
    def driven(self):
        from OpenGLContext.physics import Physics, PhysicsDefinition, Proxy
        car = _described()
        physics = Physics(PhysicsDefinition(mode='inline', tickHz=120.0, maxCatchUp=0.25))
        physics.gravity = (0.0, -GRAVITY, 0.0)
        physics.add_static(None, Proxy.box((400.0, 1.0, 400.0)), translation=(0.0, -0.5, 0.0))
        chassis = physics.add_dynamic(None, Proxy.box(car.chassis_box()), mass=car.mass, translation=(0.0, car.ride_height, 0.0))
        yield car, physics, chassis, physics.add_vehicle(chassis, car.settings(GRAVITY))
        physics.close()

    def _run(self, physics, seconds):
        for _ in range(int(seconds * 60)):
            physics.frame(1.0 / 60.0)

    def test_it_rests_standing_as_it_was_built_with_travel_to_spare(self, driven):
        car, physics, chassis, simulated = driven
        self._run(physics, 3.0)
        assert chassis.position[1] == pytest.approx(car.ride_height, abs=0.02)
        for state, made in zip(simulated.wheels, simulated.settings.wheels):
            droop = made.suspension_max - state.compression
            assert state.compression < 0.75 * made.suspension_max
            assert chassis.position[1] + made.position[1] - droop == pytest.approx(RADIUS, abs=0.02)

    def test_the_throttle_drives_it_nose_first(self, driven):
        _car, physics, chassis, simulated = driven
        self._run(physics, 1.0)
        simulated.set_input(throttle=1.0)
        self._run(physics, 3.0)
        assert chassis.position[2] < -10.0 and abs(chassis.position[0]) < 0.5


class TestModel:
    def _model(self):
        return vehicle.load_vehicle(_glb(_document()))

    def test_it_is_drawn_nose_toward_minus_z_about_the_car_s_mass(self):
        model = self._model()
        x, y, z = model.root.translation
        assert (x, z) == (0.0, 0.0) and y == pytest.approx(-model.car.ride_height)
        assert _turned(model.root, (0.0, 0.0, 1.0)) == pytest.approx((0.0, 0.0, -1.0), abs=1e-6)

    def test_a_wheel_is_put_where_the_simulation_has_it_steered_and_rolled(self):
        model = self._model()
        centre = (-0.8, -0.3, -1.5)                                            # front left, in the chassis's frame
        model.pose_wheel(0, centre, steer=0.3, spin=1.2)
        mount = model.node('car.wheel.front.left.mount')
        assert np.asarray(mount.translation) == pytest.approx((0.8, -0.3 + model.car.ride_height, 1.5))
        assert _turned(mount, (0.0, 0.0, 1.0)) == pytest.approx((math.sin(0.3), 0.0, math.cos(0.3)), abs=1e-6)   # to its left
        assert _turned(model.node('car.wheel.front.left'), (0.0, 1.0, 0.0)) == pytest.approx((0.0, math.cos(1.2), math.sin(1.2)), abs=1e-6)

    def test_the_steering_wheel_turns_on_its_column_and_keeps_its_rake(self):
        model = self._model()
        rim = model.node('car.steering')
        column = _turned(rim, (0.0, 1.0, 0.0))
        model.pose_steering(1.0 / 6.0)                                          # a quarter turn of the three, to the left
        assert _turned(rim, (0.0, 1.0, 0.0)) == pytest.approx(column, abs=1e-6)
        # the spoke on the driver's left, at +X, goes down
        assert _turned(rim, (1.0, 0.0, 0.0)) == pytest.approx((0.0, -math.sin(0.4), -math.cos(0.4)), abs=1e-6)

    def test_the_needle_shows_the_speed(self):
        model = self._model()
        model.pose_needles(100.0 / 3.6)
        assert _turned(model.node('car.needle'), (1.0, 0.0, 0.0)) == pytest.approx(
            (math.cos(math.radians(-135)), 0.0, -math.sin(math.radians(-135))), abs=1e-6)

    def test_a_lamp_glows_while_it_is_on(self):
        from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
        model = self._model()
        model.light('tail.', True)                                              # nothing drawn wears it: nothing to light
        tail, head = PhysicalMaterial(), PhysicalMaterial()
        model.scene.materials.update({'car.tail': tail, 'car.headlamp': head})
        model.light('tail.', True)
        assert tuple(tail.emissiveColor) == (1.0, 0.0, 0.0) and tail.emissiveStrength == 4.0
        assert not any(head.emissiveColor)
        model.light('tail.', False)
        assert not any(tail.emissiveColor)
