"""SolidWorks rechnet intern in Metern/Radiant; alle Tools hier arbeiten in mm/Grad."""
import math


def mm(v: float) -> float:
    return float(v) / 1000.0


def to_mm(v: float) -> float:
    return float(v) * 1000.0


def rad(deg: float) -> float:
    return math.radians(float(deg))
