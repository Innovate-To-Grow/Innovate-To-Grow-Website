"""Semester values shared by the project catalog and public event archives."""

from django.db import models


class SemesterSeason(models.IntegerChoices):
    SPRING = 1, "Spring"
    FALL = 2, "Fall"
