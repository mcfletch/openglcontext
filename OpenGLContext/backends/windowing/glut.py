"""GLUT: windows, input and bitmap fonts; the binding PyOpenGL ships, which finds freeglut."""
from __future__ import annotations

from OpenGL import GLUT
from OpenGL.GLUT import (
    GLUT_ACCUM, GLUT_ACTION_CONTINUE_EXECUTION, GLUT_ACTION_ON_WINDOW_CLOSE, GLUT_ACTIVE_ALT,
    GLUT_ACTIVE_CTRL, GLUT_ACTIVE_SHIFT, GLUT_COMPATIBILITY_PROFILE, GLUT_CORE_PROFILE,
    GLUT_CURSOR_INHERIT, GLUT_CURSOR_NONE, GLUT_DEBUG, GLUT_DEPTH, GLUT_DOUBLE,
    GLUT_FORWARD_COMPATIBLE, GLUT_INDEX, GLUT_KEY_DOWN, GLUT_KEY_END, GLUT_KEY_F1, GLUT_KEY_F10,
    GLUT_KEY_F11, GLUT_KEY_F12, GLUT_KEY_F2, GLUT_KEY_F3, GLUT_KEY_F4, GLUT_KEY_F5, GLUT_KEY_F6,
    GLUT_KEY_F7, GLUT_KEY_F8, GLUT_KEY_F9, GLUT_KEY_HOME, GLUT_KEY_INSERT, GLUT_KEY_LEFT,
    GLUT_KEY_PAGE_DOWN, GLUT_KEY_PAGE_UP, GLUT_KEY_RIGHT, GLUT_KEY_UP, GLUT_LEFT_BUTTON,
    GLUT_MIDDLE_BUTTON, GLUT_MULTISAMPLE, GLUT_RGB, GLUT_RIGHT_BUTTON, GLUT_SINGLE, GLUT_STENCIL,
    GLUT_STEREO, GLUT_UP, GLUT_WINDOW_HEIGHT, GLUT_WINDOW_WIDTH, glutAddMenuEntry, glutAddSubMenu,
    glutAttachMenu, glutCreateMenu, glutCreateWindow, glutDestroyWindow, glutDisplayFunc,
    glutEntryFunc, glutFullScreen, glutGet, glutGetModifiers, glutHideWindow, glutIdleFunc,
    glutInit, glutInitContextFlags, glutInitContextProfile, glutInitContextVersion,
    glutInitDisplayMode, glutInitWindowSize, glutKeyboardFunc, glutKeyboardUpFunc,
    glutLeaveMainLoop, glutMainLoop, glutMainLoopEvent, glutMotionFunc, glutMouseFunc,
    glutPassiveMotionFunc, glutPositionWindow, glutReshapeFunc, glutReshapeWindow, glutSetCursor,
    glutSetOption, glutSetWindow, glutSpecialFunc, glutSpecialUpFunc, glutSwapBuffers,
    glutWarpPointer,
)

__all__ = [
    'GLUT',
    'GLUT_ACCUM', 'GLUT_ACTION_CONTINUE_EXECUTION', 'GLUT_ACTION_ON_WINDOW_CLOSE',
    'GLUT_ACTIVE_ALT', 'GLUT_ACTIVE_CTRL', 'GLUT_ACTIVE_SHIFT', 'GLUT_COMPATIBILITY_PROFILE',
    'GLUT_CORE_PROFILE', 'GLUT_CURSOR_INHERIT', 'GLUT_CURSOR_NONE', 'GLUT_DEBUG', 'GLUT_DEPTH',
    'GLUT_DOUBLE', 'GLUT_FORWARD_COMPATIBLE', 'GLUT_INDEX', 'GLUT_KEY_DOWN', 'GLUT_KEY_END',
    'GLUT_KEY_F1', 'GLUT_KEY_F10', 'GLUT_KEY_F11', 'GLUT_KEY_F12', 'GLUT_KEY_F2', 'GLUT_KEY_F3',
    'GLUT_KEY_F4', 'GLUT_KEY_F5', 'GLUT_KEY_F6', 'GLUT_KEY_F7', 'GLUT_KEY_F8', 'GLUT_KEY_F9',
    'GLUT_KEY_HOME', 'GLUT_KEY_INSERT', 'GLUT_KEY_LEFT', 'GLUT_KEY_PAGE_DOWN', 'GLUT_KEY_PAGE_UP',
    'GLUT_KEY_RIGHT', 'GLUT_KEY_UP', 'GLUT_LEFT_BUTTON', 'GLUT_MIDDLE_BUTTON', 'GLUT_MULTISAMPLE',
    'GLUT_RGB', 'GLUT_RIGHT_BUTTON', 'GLUT_SINGLE', 'GLUT_STENCIL', 'GLUT_STEREO', 'GLUT_UP',
    'GLUT_WINDOW_HEIGHT', 'GLUT_WINDOW_WIDTH', 'glutAddMenuEntry', 'glutAddSubMenu',
    'glutAttachMenu', 'glutCreateMenu', 'glutCreateWindow', 'glutDestroyWindow', 'glutDisplayFunc',
    'glutEntryFunc', 'glutFullScreen', 'glutGet', 'glutGetModifiers', 'glutHideWindow',
    'glutIdleFunc', 'glutInit', 'glutInitContextFlags', 'glutInitContextProfile',
    'glutInitContextVersion', 'glutInitDisplayMode', 'glutInitWindowSize', 'glutKeyboardFunc',
    'glutKeyboardUpFunc', 'glutLeaveMainLoop', 'glutMainLoop', 'glutMainLoopEvent',
    'glutMotionFunc', 'glutMouseFunc', 'glutPassiveMotionFunc', 'glutPositionWindow',
    'glutReshapeFunc', 'glutReshapeWindow', 'glutSetCursor', 'glutSetOption', 'glutSetWindow',
    'glutSpecialFunc', 'glutSpecialUpFunc', 'glutSwapBuffers', 'glutWarpPointer',
]
