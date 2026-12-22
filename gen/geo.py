"""Map grid constants and projections for the Shlisselburg map.

Conventions (matching the Arma/DayZ WRP):
  X metres east from the west edge, Z metres south from the north edge.
  Map is SIZE x SIZE metres, origin (0,0) = NW corner for Z-down maths.
"""
import math

SIZE = 15360                 # metres, map edge
TERRAIN_N = 2048             # heightmap cells per side (Chernarus grid)
CELL = SIZE / TERRAIN_N      # 7.5 m terrain cell
LAND_N = TERRAIN_N // 8      # 256 land cells (60 m)
TILE_M = 480                 # metres per satellite/mask tile
TILES = SIZE // TILE_M       # 32 tiles per side
TILE_PX = 512                # pixels in one tile file
OVERLAP_PX = 16              # overlap per side, px
PX = 1.0                     # metres per pixel of the source images

CENTRE_LAT = 59.9375
CENTRE_LON = 31.03
KY = 111400.0                                # metres per degree latitude
KX = 111320.0 * math.cos(math.radians(CENTRE_LAT))  # metres per degree longitude

# window of the OSM / DEM extract (15.36 km + 150 m margin)
MARGIN = 150.0
W_LAT = CENTRE_LAT - (SIZE / 2 + MARGIN) / KY
N_LAT = CENTRE_LAT + (SIZE / 2 + MARGIN) / KY
W_LON = CENTRE_LON - (SIZE / 2 + MARGIN) / KX
E_LON = CENTRE_LON + (SIZE / 2 + MARGIN) / KX

# the playable map window itself (no margin)
MAP_W_LAT = CENTRE_LAT - (SIZE / 2) / KY
MAP_N_LAT = CENTRE_LAT + (SIZE / 2) / KY
MAP_W_LON = CENTRE_LON - (SIZE / 2) / KX
MAP_E_LON = CENTRE_LON + (SIZE / 2) / KX


def latlon_to_xz(lat, lon):
    """WGS84 -> map metres (X east, Z south, origin at NW corner)."""
    x = (lon - MAP_W_LON) * KX
    z = (MAP_N_LAT - lat) * KY
    return x, z


def xz_to_latlon(x, z):
    lon = MAP_W_LON + x / KX
    lat = MAP_N_LAT - z / KY
    return lat, lon


def deglen(lat):
    """Length in metres of one degree at a given latitude."""
    return (111400.0, 111320.0 * math.cos(math.radians(lat)))
