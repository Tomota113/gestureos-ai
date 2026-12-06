"""Port of magic_wand rasterize_stroke.cpp (TFLM, Apache-2.0).

Turns a stroke of int8 (x, y) points into a 32x32x3 int8 image where the
colour encodes time (red -> green -> blue). The fixed-point arithmetic, C
integer division (truncation toward zero) and int8 storage are reproduced
exactly; tests compare it with the compiled reference.
"""
import numpy as np

FIXED_POINT = 4096
WIDTH = 32
HEIGHT = 32
CHANNELS = 3
X_RANGE = 0.6  # Values passed by magic_wand.ino and the training notebook.
Y_RANGE = 0.6


def _cdiv(a, b):
    """C/C++ integer division: truncates toward zero."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def _mul_fp(a, b):
    return _cdiv(a * b, FIXED_POINT)


def _div_fp(a, b):
    return _cdiv(a * FIXED_POINT, b if b != 0 else 1)


def _float_to_fp(a):
    return int(np.float32(a) * np.float32(FIXED_POINT))  # static_cast<int32_t>(float)


def _norm_to_coord_fp(a_fp, range_fp, half_size_fp):
    return _mul_fp(_div_fp(a_fp, range_fp), half_size_fp) + half_size_fp


def _round_fp_to_int(a):
    return _cdiv(a + FIXED_POINT // 2, FIXED_POINT)


def _gate(a, low, high):
    return max(low, min(high, a))


def rasterize_stroke(points, x_range=X_RANGE, y_range=Y_RANGE, width=WIDTH, height=HEIGHT):
    """points: sequence of (x, y) int8 values. Returns int8 array (height, width, 3)."""
    out = np.full((height, width, CHANNELS), -128, dtype=np.int8)
    count = len(points)
    if count == 0:
        return out
    half_width_fp = width * FIXED_POINT // 2
    half_height_fp = height * FIXED_POINT // 2
    x_range_fp = _float_to_fp(x_range)
    y_range_fp = _float_to_fp(y_range)
    t_inc_fp = FIXED_POINT // count
    one_half_fp = FIXED_POINT // 2

    for index in range(count - 1):
        sx, sy = (int(v) for v in points[index])
        ex, ey = (int(v) for v in points[index + 1])
        start_x = _norm_to_coord_fp(_cdiv(sx * FIXED_POINT, 128), x_range_fp, half_width_fp)
        start_y = _norm_to_coord_fp(-_cdiv(sy * FIXED_POINT, 128), y_range_fp, half_height_fp)
        end_x = _norm_to_coord_fp(_cdiv(ex * FIXED_POINT, 128), x_range_fp, half_width_fp)
        end_y = _norm_to_coord_fp(-_cdiv(ey * FIXED_POINT, 128), y_range_fp, half_height_fp)
        delta_x = end_x - start_x
        delta_y = end_y - start_y

        t_fp = index * t_inc_fp
        if t_fp < one_half_fp:
            local_t = _div_fp(t_fp, one_half_fp)
            red = _round_fp_to_int((FIXED_POINT - local_t) * 255) - 128
            green = _round_fp_to_int(local_t * 255) - 128
            blue = -128
        else:
            local_t = _div_fp(t_fp - one_half_fp, one_half_fp)
            red = -128
            green = _round_fp_to_int((FIXED_POINT - local_t) * 255) - 128
            blue = _round_fp_to_int(local_t * 255) - 128
        colour = (_gate(red, -128, 127), _gate(green, -128, 127), _gate(blue, -128, 127))

        if abs(delta_x) > abs(delta_y):
            length = abs(_round_fp_to_int(delta_x))
            if delta_x > 0:
                x_inc, y_inc = FIXED_POINT, _div_fp(delta_y, delta_x)
            else:
                x_inc, y_inc = -FIXED_POINT, -_div_fp(delta_y, delta_x)
        else:
            length = abs(_round_fp_to_int(delta_y))
            if delta_y > 0:
                y_inc, x_inc = FIXED_POINT, _div_fp(delta_x, delta_y)
            else:
                y_inc, x_inc = -FIXED_POINT, -_div_fp(delta_x, delta_y)
        for i in range(length + 1):
            x = _round_fp_to_int(start_x + i * x_inc)
            y = _round_fp_to_int(start_y + i * y_inc)
            if 0 <= x < width and 0 <= y < height:
                out[y, x] = colour
    return out


def to_uint8_image(raster):
    """int8 raster -> uint8 RGB image (display, PNG); the model takes int8."""
    return (raster.astype(np.int16) + 128).astype(np.uint8)
