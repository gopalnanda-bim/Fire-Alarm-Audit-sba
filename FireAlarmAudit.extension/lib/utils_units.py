# -*- coding: utf-8 -*-
from pyrevit import DB


def to_meters(length_internal):
    return DB.UnitUtils.ConvertFromInternalUnits(float(length_internal), DB.UnitTypeId.Meters)


def to_square_meters(area_internal):
    return DB.UnitUtils.ConvertFromInternalUnits(float(area_internal), DB.UnitTypeId.SquareMeters)


def meters_to_internal(length_m):
    return DB.UnitUtils.ConvertToInternalUnits(float(length_m), DB.UnitTypeId.Meters)
