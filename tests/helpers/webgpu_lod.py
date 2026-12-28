"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_lod.py``."""


SIZE = (48, 48)


def centre(image):
    return image[SIZE[1] // 2, SIZE[0] // 2].astype(int)


def is_red(pixel):
    return pixel[0] > pixel[1] + 60 and pixel[0] > pixel[2] + 60


def is_green(pixel):
    return pixel[1] > pixel[0] + 40 and pixel[1] > pixel[2] + 40
