"""Fictional test people (and optionally sample SOGs) for local development. Never run on a server."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from hubconnect.models import Person, Role

# All fictional. Employee IDs start with 9 so they cannot be mistaken for real MUNIS numbers.
PEOPLE = [
    ("900001", "Alex", "Adminson", "Fire Captain", "01", "A", "Training"),
    ("900002", "Riley", "Testman", "Firefighter", "01", "A", "Fire Suppression"),
    ("900003", "Sam", "Sampleton", "Fire Captain", "02", "B", "Fire Suppression"),
    ("900004", "Jordan", "Demo", "Firefighter", "02", "B", "Fire Suppression"),
    ("900005", "Casey", "Fakename", "Engineer", "03", "C", "Fire Suppression"),
    ("900006", "Morgan", "Placeholder", "Firefighter", "03", "C", "Fire Suppression"),
    ("900007", "Taylor", "Exampleson", "Firefighter", "04", "A", "Fire Suppression"),
    ("900008", "Drew", "Mockford", "Engineer", "04", "B", "Fire Suppression"),
    ("900009", "Jamie", "Testwell", "Firefighter", "01", "C", "Fire Suppression"),
    ("900010", "Avery", "Notreal", "Firefighter", "02", "A", "Fire Suppression"),
]

SAMPLE_SOPS = [
    (4, "Sample Rapid Intervention Crew", "4.2.10",
     "<h2>Purpose</h2><p>Sample text for layout only. This is not department policy.</p>"
     "<h2>Scope</h2><p>Sample scope paragraph. Applies to all personnel on the fireground.</p>"
     "<h2>Procedure</h2><ol><li>Sample step one.</li><li>Sample step two.</li><li>Sample step three.</li></ol>"),
    (4, "Sample Hose Operations", "",
     "<h2>Purpose</h2><p>Sample text for layout only.</p><h2>Procedure</h2><ul><li>Sample bullet one.</li><li>Sample bullet two.</li></ul>"),
    (5, "Sample Ventilation", "",
     "<h2>Purpose</h2><p>Sample text for layout only.</p><table><tbody><tr><th>Item</th><th>Note</th></tr><tr><td>One</td><td>Sample</td></tr></tbody></table>"),
]


class Command(BaseCommand):
    help = "Create fictional test people for local development. Add --with-sops for three sample SOGs."

    def add_arguments(self, parser):
        parser.add_argument("--with-sops", action="store_true", help="Also create and publish three sample SOGs and a package.")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo only runs with DJANGO_DEBUG=true (local development).")
        for eid, first, last, rank, station, shift, division in PEOPLE:
            Person.objects.update_or_create(employee_id=eid, defaults=dict(
                first_name=first, last_name=last, rank=rank, station=station, shift=shift, division=division,
                status="active", may_use_app=True, sign_in_locked=False))
        Role.objects.get_or_create(employee_id="900001", role=Role.ADMINISTRATOR, defaults={"note": "Fictional test administrator"})
        self.stdout.write(f"{len(PEOPLE)} fictional people ready. Sign in as Alex Adminson (administrator).")
        if options["with_sops"]:
            self._sops()

    def _sops(self):
        from sop import services
        from sop.models import Package, Section, Sop

        admin = Person.objects.get(employee_id="900001")
        made = []
        for section_number, title, old, body in SAMPLE_SOPS:
            if Sop.objects.filter(title=title).exists():
                continue
            # Phase 1 keeps current numbers, so the sample's number is the SOG number.
            sop = services.create_sop(admin, Section.objects.get(number=section_number), title, number=old or None)
            draft = sop.draft_version
            services.save_draft(admin, draft, title=title, body=body, requires_signoff=True)
            services.publish(admin, draft)
            made.append(sop)
        if made:
            package, _ = Package.objects.get_or_create(name="Sample package", defaults={"description": "Sample only."})
            services.set_package_items(admin, package, [s.pk for s in Sop.objects.filter(status="published")])
        self.stdout.write(f"{len(made)} sample SOGs created.")
