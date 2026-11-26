from django.core.management.base import BaseCommand, CommandError

from hubconnect.models import Person, Role


class Command(BaseCommand):
    help = "Give one person the Administrator role in this module (by employee ID). The person must be in the local roster copy."

    def add_arguments(self, parser):
        parser.add_argument("employee_id")
        parser.add_argument("--remove", action="store_true", help="Take the Administrator role away.")

    def handle(self, *args, **options):
        eid = options["employee_id"].strip()
        person = Person.objects.filter(employee_id=eid).first()
        if person is None:
            raise CommandError("No one with that employee ID is in the local roster copy. Run pull_roster first.")
        if options["remove"]:
            Role.objects.filter(employee_id=eid, role=Role.ADMINISTRATOR).delete()
            self.stdout.write(f"{person.full_name} is no longer an administrator.")
            return
        Role.objects.get_or_create(employee_id=eid, role=Role.ADMINISTRATOR, defaults={"note": "Set by make_admin"})
        self.stdout.write(f"{person.full_name} is now an administrator.")
