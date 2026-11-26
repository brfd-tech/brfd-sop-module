"""People and roles. The Hub is the source of truth for people; this module keeps a read-only copy."""
from django.db import models


class Person(models.Model):
    """A read-only copy of one Hub roster member, keyed by employee ID (MUNIS number).

    Rows are written only by the roster pull (hubconnect.roster). Nothing in this module edits a
    person's name, rank, station, shift or status. Those belong to the Hub.
    """

    ACTIVE = "active"

    employee_id = models.CharField("Employee ID", max_length=20, unique=True)
    first_name = models.CharField(max_length=60, blank=True)
    last_name = models.CharField(max_length=60, blank=True)
    work_email = models.EmailField(blank=True)
    rank = models.CharField(max_length=60, blank=True)
    station = models.CharField(max_length=10, blank=True)
    unit = models.CharField(max_length=20, blank=True)
    shift = models.CharField(max_length=20, blank=True)
    division = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=12, default=ACTIVE)
    sign_in_locked = models.BooleanField(default=False)
    may_use_app = models.BooleanField(default=False, help_text="Hub outer limit for this app.")
    may_hold_elevated_role = models.BooleanField(default=False)
    refreshed = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name"]

    def __str__(self):
        return f"{self.full_name} ({self.employee_id})"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip() or self.employee_id

    @property
    def display_name(self):
        if self.first_name and self.last_name:
            return f"{self.first_name[0]}. {self.last_name}"
        return self.full_name

    @property
    def initials(self):
        return ((self.first_name[:1] + self.last_name[:1]).upper()) or "?"

    @property
    def is_active_member(self):
        """Active, not locked, and allowed into this app by the Hub (as of the last roster pull)."""
        return self.status == self.ACTIVE and not self.sign_in_locked and self.may_use_app


class Role(models.Model):
    """An extra role in this module. Everyone who may sign in is a Reader without a row here."""

    ADMINISTRATOR = "administrator"
    COMMAND = "command"
    CHOICES = [(ADMINISTRATOR, "Administrator"), (COMMAND, "Command")]

    employee_id = models.CharField(max_length=20, db_index=True)
    role = models.CharField(max_length=20, choices=CHOICES)
    note = models.CharField(max_length=200, blank=True)
    granted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["employee_id", "role"], name="one_role_row_per_person")]

    def __str__(self):
        return f"{self.employee_id}: {self.role}"


class RosterSync(models.Model):
    """One roster pull from the Hub (what happened and when)."""

    started = models.DateTimeField(auto_now_add=True)
    finished = models.DateTimeField(null=True, blank=True)
    ok = models.BooleanField(default=False)
    added = models.PositiveIntegerField(default=0)
    updated = models.PositiveIntegerField(default=0)
    removed = models.PositiveIntegerField(default=0)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-started"]
