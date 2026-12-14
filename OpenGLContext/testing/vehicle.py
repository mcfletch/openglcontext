"""A car in a glTF, made in code: what a test of anything that loads or drives a vehicle needs.

:func:`car_document` is the JSON of a car facing +Z with its driver on the left: a body, four wheel mounts, a steering
wheel, a speed needle, a tail and a head lamp, and every vehicle extension
:mod:`OpenGLContext.loaders.gltf.vehicle` reads. It has no meshes, so it loads without a GL context. :func:`glb` packs a
document, edited as a test needs::

    car = load_vehicle(glb(car_document()))
"""
from __future__ import annotations

import json
import math
import struct
from typing import Any

__all__ = ['MASS', 'RADIUS', 'STIFFNESS', 'TRAVEL', 'car_document', 'glb']

MASS = 1600.0
STIFFNESS = 26000.0
TRAVEL = 0.18
RADIUS = 0.33


def car_document() -> dict[str, Any]:
    """A car facing +Z with its driver on the left: four wheel mounts, a steering wheel, one needle, a brake lamp and two paints."""
    nodes: list[dict[str, Any]] = [{'name': 'car', 'children': [1, 3, 5, 7, 9, 10, 11]}]
    for name, x, z in (('front.left', 0.8, 1.5), ('front.right', -0.8, 1.5), ('rear.left', 0.8, -1.4), ('rear.right', -0.8, -1.4)):
        wheel = 0 if name.startswith('front') else 1
        nodes.append({'name': 'car.wheel.%s.mount' % name, 'translation': [x, RADIUS, z], 'children': [len(nodes) + 1],
                      'extensions': {'OMI_vehicle_wheel': {'wheel': wheel}}})
        nodes.append({'name': 'car.wheel.%s' % name})
    nodes.append({'name': 'car.steering', 'translation': [0.4, 0.9, 0.5], 'rotation': list(_turn(1, 0, 0, -0.4))})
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


def _turn(x: float, y: float, z: float, angle: float) -> tuple[float, float, float, float]:
    half = math.sin(angle / 2.0)
    return (x * half, y * half, z * half, math.cos(angle / 2.0))


def glb(document: dict[str, Any]) -> bytes:
    body = json.dumps(document).encode()
    body += b' ' * (-len(body) % 4)
    return struct.pack('<4sII', b'glTF', 2, 20 + len(body)) + struct.pack('<I4s', len(body), b'JSON') + body
