"""A car in a glTF, ready to drive: what its vehicle extensions say, and its scene posed from a simulation.

A file carries ``OMI_physics_body``, ``OMI_vehicle_body`` and ``OMI_vehicle_wheel`` for the body and wheels, ``OGLC_vehicle``
for the size, performance, steering wheel, lamps and driver's eye, and ``OGLC_gauges`` for the dials. :func:`read_vehicle`
reads them into a :class:`VehicleDescription`, which states the car as the engine's
:class:`~OpenGLContext.physics.vehicles.CarTuning` and :class:`~OpenGLContext.physics.vehicles.CarWheel`; :func:`load_vehicle`
loads the file as a :class:`VehicleModel`, whose :attr:`~VehicleModel.root` follows the chassis's body and whose wheels,
steering wheel, needles and lamps are posed from the simulation::

    model = load_vehicle('wagon.glb')
    chassis = physics.add_dynamic(None, Proxy.box(model.car.chassis_box()), mass=model.car.mass)
    vehicle = physics.add_vehicle(chassis, model.car.settings())

Such a file faces +Z. Everything here is in the engine's vehicle axes: -Z is the car's nose, +X its right, +Y up, with the
origin at its centre of mass, :attr:`VehicleDescription.ride_height` above the ground. No GL is used.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from OpenGLContext.loaders.gltf.loader import load_gltf, parse_gltf
from OpenGLContext.physics.vehicles import CarTuning, CarWheel, VehicleSettings
from OpenGLContext.quaternion import fromXYZR
from OpenGLContext.scenegraph.transform import Transform

__all__ = ['Dial', 'Lamp', 'VehicleDescription', 'VehicleError', 'VehicleModel', 'VehicleWheel', 'load_vehicle', 'read_vehicle']

#: kg/m3, for the drag of a car's ``dragArea``.
AIR_DENSITY = 1.225
#: The most of a car's height its centre of mass stands above the ground.
MASS_HEIGHT = 0.38
#: The clearance under the box a chassis collides as, in metres.
CLEARANCE = 0.25
#: m/s2, for the sideways force a car's tyres can give.
GRAVITY = 9.81
#: How fast a driver turns the steering wheel, in radians a second.
WHEEL_RATE = 1.5 * math.pi
#: What full lock asks of the tyres at speed, as a multiple of what they give.
LOCK_GRIP = 1.2
#: A speed dial's units, as multiples of metres a second.
SPEED_UNITS = {'km/h': 3.6, 'mph': 2.2369363}


class VehicleError(ValueError):
    """A document that does not describe a car this module can drive."""


@dataclass(frozen=True)
class VehicleWheel:
    """One wheel: its mount node, the middle of its axle from the car's centre of mass, and its kind."""

    node: int
    wheel: int | None
    position: tuple[float, float, float]
    radius: float
    width: float
    max_steer: float
    driven: bool
    travel: float
    stiffness: float
    damping: float

    @property
    def front(self) -> bool:
        return self.position[2] < 0.0


@dataclass(frozen=True)
class Dial:
    """A gauge: its needle node, the axis it turns on, how far over its ``range`` (radians, signed) and the range's ``unit``."""

    kind: str
    needle: int
    axis: tuple[float, float, float]
    sweep: float
    range: tuple[float, float]
    unit: str


@dataclass(frozen=True)
class Lamp:
    """A lamp: the material that shows it, and the emissive colour and strength that light it."""

    material: str
    color: tuple[float, float, float]
    strength: float


@dataclass(frozen=True)
class VehicleDescription:
    """What a file says of its car. ``size`` is width, height and length; forces are newtons, speeds m/s, masses kg."""

    name: str
    size: tuple[float, float, float]
    mass: float
    driver_eye: tuple[float, float, float]
    wheels: tuple[VehicleWheel, ...]          # front left, front right, rear left, rear right
    power: float
    drive_force: float
    brake_force: float
    top_speed: float
    grip: float
    drag_area: float
    rolling_resistance: float
    ride_height: float
    steering_node: int
    steering_axis: tuple[float, float, float]
    steering_turns: float
    dials: tuple[Dial, ...]
    lamps: dict[str, Lamp]

    @property
    def wheelbase(self) -> float:
        """Front axle to rear axle, in metres."""
        return self.wheels[2].position[2] - self.wheels[0].position[2]

    def tuning(self, **changes: Any) -> CarTuning:
        """The car's pedals and wheel as a :class:`~OpenGLContext.physics.vehicles.CarTuning`; ``changes`` replace its fields.

        The steering wheel turns at :data:`WHEEL_RATE`, and the lock falls with
        speed until full lock asks :data:`LOCK_GRIP` times what the tyres give.
        """
        lock = max(wheel.max_steer for wheel in self.wheels)
        falloff = math.sqrt(LOCK_GRIP * self.grip * GRAVITY * self.wheelbase / lock) if lock > 0.0 else 0.0
        tuning = CarTuning(
            engine_force=self.drive_force, brake_force=self.brake_force, base_speed=self.power / self.drive_force,
            drag=0.5 * AIR_DENSITY * self.drag_area, rolling_resistance=self.rolling_resistance,
            maximum_steer=lock, steer_speed=WHEEL_RATE / (self.steering_turns * math.pi), steer_falloff_speed=falloff,
            holding=min(6000.0, self.brake_force))
        return replace(tuning, **changes)

    def car_wheels(self, gravity: float = 9.81, grip_scale: float = 1.0) -> list[CarWheel]:
        """The wheels as :class:`~OpenGLContext.physics.vehicles.CarWheel`, mounted so the car at rest stands as it was built.

        ``grip_scale`` multiplies the file's tyre grip, a real tyre's, for a game with livelier handling.
        """
        made = []
        for wheel in self.wheels:
            corner = self.mass / len(self.wheels)
            compression = self._at_rest(wheel, gravity)
            x, y, z = wheel.position
            made.append(CarWheel(
                position=(x, y + wheel.travel - compression, z), radius=wheel.radius, suspension_travel=wheel.travel,
                suspension_stiffness=wheel.stiffness / (self.mass * gravity),
                suspension_damping=wheel.damping / (2.0 * math.sqrt(wheel.stiffness * corner)),
                steering=wheel.max_steer > 0.0, driven=wheel.driven, grip=self.grip * grip_scale))
        return made

    def settings(self, gravity: float = 9.81, grip_scale: float = 1.0, tuning: CarTuning | None = None,
                 **changes: Any) -> VehicleSettings:
        """The car as :class:`~OpenGLContext.physics.vehicles.VehicleSettings`, its springs preloaded so that it rests as built
        with travel to spare. ``changes`` replace fields of the result."""
        made = VehicleSettings.from_tuning(tuning or self.tuning(), self.car_wheels(gravity, grip_scale), self.mass, gravity)
        wheels = tuple(replace(sprung, preload=self.preload(wheel, gravity))
                       for sprung, wheel in zip(made.wheels, self.wheels, strict=True))
        return replace(made, wheels=wheels, **changes)

    def _at_rest(self, wheel: VehicleWheel, gravity: float) -> float:
        """How far ``wheel``'s suspension is compressed from full droop as the car stands: half its travel at most."""
        return min(wheel.travel / 2.0, self.mass / len(self.wheels) * gravity / wheel.stiffness)

    def preload(self, wheel: VehicleWheel, gravity: float = 9.81) -> float:
        """What the spring of ``wheel`` is compressed by at full droop, in metres: the weight's deflection past :meth:`_at_rest`."""
        return self.mass / len(self.wheels) * gravity / wheel.stiffness - self._at_rest(wheel, gravity)

    def chassis_box(self) -> tuple[float, float, float]:
        """The width, height and length of the box the chassis collides as, centred on the centre of mass."""
        front = self.wheels[0]
        width = abs(self.wheels[1].position[0] - front.position[0]) + front.width
        return (width, max(0.3, 2.0 * (self.ride_height - CLEARANCE)), self.size[2])

    def needle_angle(self, dial: Dial, speed: float) -> float:
        """The angle a speed needle stands at for ``speed`` m/s, held to the dial's range."""
        low, high = dial.range
        value = abs(speed) * SPEED_UNITS.get(dial.unit, 3.6)
        return dial.sweep * min(1.0, max(0.0, (value - low) / (high - low)))


# -- reading ------------------------------------------------------------------------------------------------------------------

def _number(value: object, what: str, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or (positive and value <= 0):
        raise VehicleError('%s is %r, not a %snumber' % (what, value, 'positive ' if positive else ''))
    return float(value)


def _vector(value: object, what: str, length: int = 3) -> tuple[float, ...]:
    if not isinstance(value, (list, tuple)) or len(value) != length:
        raise VehicleError('%s is %r, not %d numbers' % (what, value, length))
    return tuple(_number(item, what) for item in value)


def _index(value: object, entries: Sequence[Any], what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < len(entries):
        raise VehicleError('%s is %r, not one of the %d in the document' % (what, value, len(entries)))
    return value


def _part(holder: object, key: str, what: str) -> Any:
    if not isinstance(holder, dict) or key not in holder:
        raise VehicleError('%s has no %s' % (what, key))
    return holder[key]


def _turned(vector: Sequence[float]) -> tuple[float, float, float]:
    """A position in the file's axes (nose +Z) in the engine's (nose -Z), or back: a half turn about +Y."""
    x, y, z = vector
    return (0.0 - x, float(y), 0.0 - z)


def _vehicle_root(gltf: Any) -> Any:
    for node in gltf.nodes or []:
        if 'OGLC_vehicle' in (node.extensions or {}):
            return node
    raise VehicleError('no node carries OGLC_vehicle: this is not a car')


def read_vehicle(gltf: Any) -> VehicleDescription:
    """The car a parsed glTF (``parse_gltf(path).gltf``) describes; :class:`VehicleError` where it describes none."""
    root = _vehicle_root(gltf)
    nodes = gltf.nodes
    materials = gltf.materials or []
    said = root.extensions
    car = said['OGLC_vehicle']
    mass = _number(_part(_part(_part(said, 'OMI_physics_body', 'the car'), 'motion', 'OMI_physics_body'), 'mass', 'motion'),
                   'mass', positive=True)
    figures = _part(car, 'performance', 'OGLC_vehicle')

    def figure(key: str) -> float:
        return _number(_part(figures, key, 'performance'), key, positive=True)

    size = _vector(_part(car, 'size', 'OGLC_vehicle'), 'size')
    kinds = _part((gltf.extensions or {}).get('OMI_vehicle_wheel'), 'wheels', 'the document')
    mounts = []
    for index, node in enumerate(nodes):
        tag = (node.extensions or {}).get('OMI_vehicle_wheel')
        if tag is None:
            continue
        kind = kinds[_index(_part(tag, 'wheel', 'a wheel mount'), kinds, 'a wheel kind')]
        mounts.append((index, _vector(node.translation or [0.0, 0.0, 0.0], 'a wheel mount'), kind))
    if len(mounts) != 4:
        raise VehicleError('the car has %d wheel mounts, not 4' % len(mounts))
    # front pair first, each pair left then right: the order car_wheels() states them in
    mounts.sort(key=lambda mount: (mount[1][2] < 0.0, mount[1][0] < 0.0))

    radius = _number(mounts[0][2].get('radius'), 'a wheel radius', positive=True)
    travel = _number(mounts[0][2].get('suspensionTravel'), 'suspensionTravel', positive=True)
    stiffness = _number(mounts[0][2].get('suspensionStiffness'), 'suspensionStiffness', positive=True)
    # the mass stands above the wheel mounts, which hang below it
    ride_height = max(MASS_HEIGHT * size[1], radius + travel - min(travel / 2.0, mass * 9.81 / 4 / stiffness) + 0.02)

    def chassis_frame(position: Sequence[float]) -> tuple[float, float, float]:
        x, y, z = _turned(position)
        return (x, y - ride_height, z)

    wheels = []
    for index, position, kind in mounts:
        children = nodes[index].children or []
        wheels.append(VehicleWheel(
            node=index, wheel=children[0] if children else None, position=chassis_frame(position),
            radius=_number(kind.get('radius'), 'a wheel radius', positive=True),
            width=_number(kind.get('width', 0.2), 'a wheel width', positive=True),
            max_steer=_number(kind.get('maxSteeringAngle', 0.0), 'maxSteeringAngle'),
            driven=_number(kind.get('maxPropulsionForce', 0.0), 'maxPropulsionForce') > 0.0,
            travel=_number(kind.get('suspensionTravel'), 'suspensionTravel', positive=True),
            stiffness=_number(kind.get('suspensionStiffness'), 'suspensionStiffness', positive=True),
            damping=(_number(kind.get('suspensionDampingCompression'), 'suspensionDampingCompression', positive=True)
                     + _number(kind.get('suspensionDampingRebound'), 'suspensionDampingRebound', positive=True)) / 2.0))

    steering = _part(car, 'steeringWheel', 'OGLC_vehicle')
    dials = []
    for dial in (said.get('OGLC_gauges') or {}).get('dials', []):
        low, high = _vector(_part(dial, 'range', 'a dial'), 'a dial range', 2)
        if high <= low:
            raise VehicleError('a dial range runs from %r to %r' % (low, high))
        x, y, z = _vector(_part(dial, 'axis', 'a dial'), 'a dial axis')
        dials.append(Dial(kind=str(dial.get('kind', '')), needle=_index(dial.get('needle'), nodes, 'a needle'), axis=(x, y, z),
                          sweep=math.radians(_number(dial.get('sweepDegrees'), 'sweepDegrees')), range=(low, high),
                          unit=str(dial.get('unit', ''))))
    lamps = {}
    for ident, lamp in (car.get('lamps') or {}).items():
        red, green, blue = _vector(_part(lamp, 'color', 'a lamp'), 'a lamp colour')
        material = materials[_index(lamp.get('material'), materials, 'a lamp material')]
        lamps[str(ident)] = Lamp(material=material.name or '', color=(red, green, blue),
                                 strength=_number(lamp.get('strength'), 'a lamp strength'))
    ax, ay, az = _vector(_part(steering, 'axis', 'steeringWheel'), 'the steering axis')
    width, height, length = size
    return VehicleDescription(
        name=str(car.get('name', '')), size=(width, height, length), mass=mass,
        driver_eye=chassis_frame(_vector(_part(car, 'driverEye', 'OGLC_vehicle'), 'driverEye')), wheels=tuple(wheels),
        power=figure('powerWatts'), drive_force=figure('driveForce'), brake_force=figure('brakeForce'), top_speed=figure('topSpeed'),
        grip=figure('tyreGrip'), drag_area=figure('dragArea'), rolling_resistance=figure('rollingResistance'),
        ride_height=ride_height, steering_node=_index(steering.get('node'), nodes, 'the steering wheel'), steering_axis=(ax, ay, az),
        steering_turns=_number(steering.get('turnsLockToLock'), 'turnsLockToLock', positive=True), dials=tuple(dials), lamps=lamps)


# -- the scene ----------------------------------------------------------------------------------------------------------------

class VehicleModel:
    """A loaded car. Mount :attr:`root` under a transform that follows the chassis's body."""

    def __init__(self, car: VehicleDescription, scene: Any, names: dict[str, int]) -> None:
        self.car = car
        #: The :class:`~OpenGLContext.loaders.gltf.scene.GLTFScene`, for its variants and materials.
        self.scene = scene
        self._names = names
        #: The model, its nose to -Z and the ground :attr:`VehicleDescription.ride_height` below its origin.
        self.root = Transform(translation=(0.0, -car.ride_height, 0.0), rotation=(0.0, 1.0, 0.0, math.pi), children=[scene.group])
        nodes = scene.node_transforms
        turned = [car.steering_node, *(dial.needle for dial in car.dials)]
        self._built: dict[int, tuple[float, float, float, float]] = {}
        for index in turned:
            x, y, z, angle = (float(v) for v in nodes[index].rotation)
            self._built[index] = (x, y, z, angle)

    def node(self, name: str) -> Any:
        """The transform of the node the file calls ``name``."""
        return self.scene.node_transforms[self._names[name]]

    def pose_wheel(self, number: int, centre: Sequence[float], steer: float, spin: float) -> None:
        """Put wheel ``number`` (the order of :attr:`VehicleDescription.wheels`) where the simulation has it: ``centre`` in
        the chassis's frame, ``steer`` radians to the left and ``spin`` radians rolled forward."""
        wheel = self.car.wheels[number]
        x, y, z = centre
        mount = self.scene.node_transforms[wheel.node]
        mount.translation = _turned((x, y + self.car.ride_height, z))
        mount.rotation = (0.0, 1.0, 0.0, steer)
        if wheel.wheel is not None:
            self.scene.node_transforms[wheel.wheel].rotation = (1.0, 0.0, 0.0, spin)

    def _turn(self, index: int, axis: tuple[float, float, float], angle: float) -> None:
        x, y, z = axis
        self.scene.node_transforms[index].rotation = (fromXYZR(*self._built[index]) * fromXYZR(x, y, z, angle)).XYZR()

    def pose_steering(self, lock: float) -> None:
        """Turn the steering wheel to ``lock``, the share of full lock, positive to the left."""
        index, axis = self.car.steering_node, self.car.steering_axis
        x, y, z, built = self._built[index]
        along = fromXYZR(x, y, z, -built) * [*axis, 0.0]      # as a Transform turns it: the other sense to the quaternion's
        # a turn to the left is anticlockwise to the driver, whichever way the file's column axis points
        towards_driver = 1.0 if along[2] <= 0.0 else -1.0
        self._turn(index, axis, towards_driver * max(-1.0, min(1.0, lock)) * self.car.steering_turns * math.pi)

    def pose_needles(self, speed: float) -> None:
        """Show ``speed``, m/s, on each speed dial."""
        for dial in self.car.dials:
            if dial.kind == 'speed':
                self._turn(dial.needle, dial.axis, self.car.needle_angle(dial, speed))

    def lamp_material(self, ident: str) -> Any:
        """The material the lamp ``ident`` shows through, or None where nothing drawn wears it."""
        return self.scene.materials.get(self.car.lamps[ident].material)

    def light(self, prefix: str, on: bool) -> None:
        """Switch every lamp whose name starts with ``prefix``, such as ``tail.`` or ``headlamp.``."""
        for ident, lamp in self.car.lamps.items():
            material = self.lamp_material(ident) if ident.startswith(prefix) else None
            if material is not None:
                material.emissiveColor = lamp.color if on else (0.0, 0.0, 0.0)
                material.emissiveStrength = lamp.strength if on else 1.0


def load_vehicle(source: bytes | str) -> VehicleModel:
    """Load the car in the glTF at ``source``, a path or a GLB's bytes; :class:`VehicleError` where it holds none."""
    document = parse_gltf(source)
    car = read_vehicle(document.gltf)
    names = {node.name: index for index, node in enumerate(document.gltf.nodes) if node.name}
    return VehicleModel(car, load_gltf(document=document), names)
