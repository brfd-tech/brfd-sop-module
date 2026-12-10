"""SOG data. Rules enforced here: a published version never changes, a sign-off never changes,
and a number is never reused (retired SOGs keep their number)."""
import re

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

SOG_NUMBER_RE = re.compile(r"^\d{1,3}(?:\.\d{1,4}){0,8}$")


def number_sort_key(number):
    """'4.2.10' -> '00004.00002.00010', so 4.2.9 sorts before 4.2.10 and 4.2 before 4.2.1."""
    parts = (number or "").split(".")
    if not all(p.isdigit() for p in parts):
        return "99999." + (number or "")
    return ".".join(f"{int(p):05d}" for p in parts)


class Section(models.Model):
    number = models.PositiveSmallIntegerField(unique=True)
    name = models.CharField(max_length=120, blank=True, help_text="Real section name, set by the administrator.")

    class Meta:
        ordering = ["number"]

    def __str__(self):
        return self.label

    @property
    def label(self):
        return self.name or f"Section {self.number}"


class Sop(models.Model):
    DRAFT, PUBLISHED, RETIRED = "draft", "published", "retired"
    STATUS = [(DRAFT, "Draft"), (PUBLISHED, "Published"), (RETIRED, "Retired")]

    section = models.ForeignKey(Section, on_delete=models.PROTECT, related_name="sops")
    # sequence only keeps section/sequence pairs unique; the number is what people see and is ordered by sort_key.
    sequence = models.PositiveIntegerField()
    # The SOG number members know (for example 4.2.10). Phase 1 keeps the department's current numbers
    # (decision 2026-12-10). When no number is given, Section.Sequence is used.
    number = models.CharField(max_length=40, unique=True)
    sort_key = models.CharField(max_length=120, db_index=True, editable=False, default="")
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=12, choices=STATUS, default=DRAFT)
    # Review cycle. These describe the SOG, not a version, so they can change without a new version.
    owner = models.CharField(max_length=120, blank=True, help_text="Who answers for this SOG's review, "
                             "for example a division or position.")
    review_due = models.DateField(null=True, blank=True, help_text="When this SOG is next due for review.")
    last_reviewed = models.DateField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["section__number", "sort_key"]
        constraints = [models.UniqueConstraint(fields=["section", "sequence"], name="one_sop_per_section_sequence")]

    def __str__(self):
        return f"SOG {self.number} {self.title}"

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = f"{self.section.number}.{self.sequence}"
        self.sort_key = number_sort_key(self.number)
        super().save(*args, **kwargs)

    @property
    def published_version(self):
        return self.versions.filter(status=Version.PUBLISHED).first()

    @property
    def draft_version(self):
        return self.versions.filter(status=Version.DRAFT).first()

    @property
    def is_viewable(self):
        return self.status in (self.PUBLISHED, self.RETIRED)


class OldNumber(models.Model):
    """A "Formerly" number. Search finds the SOG by it. Each old number points to exactly one SOG."""

    sop = models.ForeignKey(Sop, on_delete=models.CASCADE, related_name="old_numbers")
    number = models.CharField(max_length=40, unique=True)

    class Meta:
        ordering = ["number"]

    def __str__(self):
        return self.number


class RelatedMemo(models.Model):
    """A department memo that changed or explains this SOG between revisions (for example memo 2026-50).
    Readers see it on the SOG page. The memo itself stays where it is published; this is a link."""

    sop = models.ForeignKey(Sop, on_delete=models.CASCADE, related_name="memos")
    memo_number = models.CharField(max_length=40)
    title = models.CharField(max_length=200, blank=True)
    memo_date = models.DateField(null=True, blank=True)
    url = models.URLField(max_length=500, blank=True)
    added_by = models.CharField(max_length=20, blank=True)
    added = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-memo_date", "-memo_number"]
        constraints = [models.UniqueConstraint(fields=["sop", "memo_number"], name="one_link_per_memo_per_sop")]

    def __str__(self):
        return f"Memo {self.memo_number}"


class Version(models.Model):
    DRAFT, PUBLISHED, SUPERSEDED = "draft", "published", "superseded"
    STATUS = [(DRAFT, "Draft"), (PUBLISHED, "Published"), (SUPERSEDED, "Superseded")]

    sop = models.ForeignKey(Sop, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True, help_text="Cleaned HTML.")
    search_text = models.TextField(blank=True, editable=False)
    effective_date = models.DateField(null=True, blank=True)
    change_note = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=12, choices=STATUS, default=DRAFT)
    requires_signoff = models.BooleanField(default=False)
    audience = models.JSONField(default=dict, blank=True, help_text="Empty means all personnel.")
    due_date = models.DateField(null=True, blank=True)
    created_by = models.CharField(max_length=20, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    published_by = models.CharField(max_length=20, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["sop", "number"], name="one_version_number_per_sop"),
            models.UniqueConstraint(fields=["sop"], condition=models.Q(status="published"),
                                    name="one_published_version_per_sop"),
            models.UniqueConstraint(fields=["sop"], condition=models.Q(status="draft"),
                                    name="one_draft_version_per_sop"),
        ]

    def __str__(self):
        return f"{self.sop.number} v{self.number}"

    def save(self, *args, **kwargs):
        if self.pk:
            old = Version.objects.filter(pk=self.pk).values("status").first()
            if old and old["status"] != self.DRAFT:
                # Only one change is allowed after publishing: published -> superseded.
                if not (old["status"] == self.PUBLISHED and self.status == self.SUPERSEDED):
                    raise ValidationError("A published version cannot be changed. Start a new version.")
                kwargs["update_fields"] = ["status"]
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.status != self.DRAFT:
            raise ValidationError("A published version cannot be deleted.")
        return super().delete(*args, **kwargs)

    @property
    def is_locked(self):
        return self.status != self.DRAFT


class Part(models.Model):
    """One titled part of a published version. Stored separately so search and the later AI feature can cite it."""

    version = models.ForeignKey(Version, on_delete=models.CASCADE, related_name="parts")
    order = models.PositiveIntegerField()
    heading = models.CharField(max_length=200, blank=True)
    body = models.TextField(blank=True)
    text = models.TextField(blank=True, editable=False)

    class Meta:
        ordering = ["order"]

    def save(self, *args, **kwargs):
        if self.version.status != Version.DRAFT:
            raise ValidationError("Parts of a published version cannot be changed.")
        super().save(*args, **kwargs)


class SignOffAssignment(models.Model):
    """Someone who has been asked to sign a version."""

    version = models.ForeignKey(Version, on_delete=models.PROTECT, related_name="assignments")
    employee_id = models.CharField(max_length=20, db_index=True)
    due_date = models.DateField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True, help_text="Set when a newer version replaced this one.")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["version", "employee_id"], name="one_assignment_per_person")]


class Package(models.Model):
    """A named set of SOGs signed once together (for example the starting package)."""

    name = models.CharField(max_length=120)
    description = models.CharField(max_length=300, blank=True)
    due_date = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class PackageItem(models.Model):
    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name="items")
    sop = models.ForeignKey(Sop, on_delete=models.PROTECT, related_name="package_items")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "sop__section__number", "sop__sort_key"]
        constraints = [models.UniqueConstraint(fields=["package", "sop"], name="one_item_per_package_sop")]


class PackageSignOff(models.Model):
    package = models.ForeignKey(Package, on_delete=models.PROTECT, related_name="signoffs")
    employee_id = models.CharField(max_length=20, db_index=True)
    signed_at = models.DateTimeField(default=timezone.now)
    versions = models.JSONField(default=list, help_text="Version IDs covered by this confirmation.")


class SignOff(models.Model):
    """"I have read and understand this SOG." Never edited or deleted."""

    version = models.ForeignKey(Version, on_delete=models.PROTECT, related_name="signoffs")
    employee_id = models.CharField(max_length=20, db_index=True)
    name = models.CharField(max_length=130, blank=True, help_text="Name at the time of signing.")
    signed_at = models.DateTimeField(default=timezone.now)
    package = models.ForeignKey(PackageSignOff, null=True, blank=True, on_delete=models.PROTECT, related_name="signoffs")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["version", "employee_id"], name="one_signoff_per_person")]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("A sign-off cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("A sign-off cannot be deleted.")


class ReadMark(models.Model):
    """A person opened a version. The starting package needs every SOG opened before one confirmation."""

    employee_id = models.CharField(max_length=20, db_index=True)
    version = models.ForeignKey(Version, on_delete=models.CASCADE, related_name="read_marks")
    opened_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["employee_id", "version"], name="one_read_mark")]


class Synonym(models.Model):
    """Search helper: a term and words that mean the same thing (for example RIC and rapid intervention)."""

    term = models.CharField(max_length=60, unique=True)
    equivalents = models.CharField(max_length=300, help_text="Comma separated.")

    def words(self):
        return [w.strip() for w in self.equivalents.split(",") if w.strip()]


class ActivityLog(models.Model):
    when = models.DateTimeField(default=timezone.now, db_index=True)
    actor_employee_id = models.CharField(max_length=20, blank=True)
    actor_name = models.CharField(max_length=130, blank=True)
    action = models.CharField(max_length=40)
    target = models.CharField(max_length=80, blank=True)
    detail = models.TextField(blank=True)

    class Meta:
        ordering = ["-when", "-id"]
