"""Adapt DH Lib HA timezone to the existing App/Journal null-fallback contract."""

def timezone_value(zone):
    if zone is None:
        return None
    name, fallback = zone.snapshot()
    return None if fallback else name
