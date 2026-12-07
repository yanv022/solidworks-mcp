import pytest
from shapely.geometry import Polygon

from sw_mcp import duct_profiles as dp


def poly(pts):
    return Polygon(pts)


@pytest.mark.parametrize("w,h,wall", [(40, 60, 2.0), (60, 80, 1.5), (100, 80, 2.0)])
def test_base_valid_and_wall(w, h, wall):
    p = poly(dp.base_profile(w, h, wall))
    assert p.is_valid and p.area > 0
    # Bounding Box
    x0, y0, x1, y1 = p.bounds
    assert (x1 - x0, y1 - y0) == pytest.approx((w, h))


@pytest.mark.parametrize("w,h,wall", [(40, 60, 2.0), (60, 80, 1.5), (100, 80, 2.0)])
def test_lid_fits_without_collision(w, h, wall):
    base = poly(dp.base_profile(w, h, wall))
    lid = poly(dp.lid_profile(w, h, wall, 2.0))
    assert lid.is_valid
    assert base.intersection(lid).area == pytest.approx(0, abs=1e-9)
    # Deckel sitzt auf dem Unterteil: Oberkante = Höhe + Deckelstärke
    assert lid.bounds[3] == pytest.approx(h + 2.0)
    # Schenkel tauchen in den Kanal ein
    assert lid.bounds[1] < h


def test_rib_adds_material():
    a = poly(dp.base_profile(60, 80, 2.0, rib=False)).area
    b = poly(dp.base_profile(60, 80, 2.0, rib=True)).area
    assert b > a
    assert poly(dp.base_profile(60, 80, 2.0, rib=True)).is_valid


def test_too_small_rejected():
    with pytest.raises(ValueError):
        dp.base_profile(10, 60, 2.0)


def test_slots_symmetric_and_inside():
    rects = dp.slot_rects(500, 1.5, 80, slot_w=4, tooth_w=5)
    assert len(rects) > 10
    assert rects[0][0] == pytest.approx(-rects[-1][2])
    assert all(-250 < r[0] < r[2] < 250 for r in rects)


def test_scale_about_center_grows_bounds():
    pts = dp.base_profile(40, 60, 2.0)
    big = dp.scale_about_center(pts, 1.02)
    x0, y0, x1, y1 = dp.bounds(big)
    assert (x1 - x0) == pytest.approx(40 * 1.02)
