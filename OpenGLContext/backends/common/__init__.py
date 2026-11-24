"""Pure Python the backends share.

Nothing here imports a graphics API.  A backend may import its own API binding
and this package, and never another backend, so the GL and GLES backends share
logic through these modules and stay independent of each other.
"""
