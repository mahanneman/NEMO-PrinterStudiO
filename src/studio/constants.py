"""Central constants. Nothing else in the code base may hard-code these values."""

MM_PER_INCH = 25.4  # exact by international definition (1959)

# Numerical tolerances (documented, never used to hide errors by rounding results).
LINEAR_TOL_MM = 1e-9          # equality of two positions that should be identical
ROUNDTRIP_TOL_MM = 1e-9       # Cartesian -> cylindrical -> Cartesian round trip
ANGLE_TOL_RAD = 1e-12         # angle round-trip tolerance
ARC_CHORD_TOL_MM = 0.01       # default max chord deviation when tessellating arcs

LINEAR_AXES = ("X", "Y", "Z")
ALL_AXES = ("X", "Y", "Z", "E")

DEFAULT_MIN_EXTRUDE_TEMP_C = 170.0   # Marlin default EXTRUDE_MINTEMP
