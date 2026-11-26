from django.core.management.base import BaseCommand, CommandError

from hubconnect.roster import pull_roster


class Command(BaseCommand):
    help = "Pull the roster from the BRFD Hub into the local read-only people table. Reads only."

    def handle(self, *args, **options):
        sync = pull_roster()
        if not sync.ok:
            raise CommandError(f"Roster pull failed: {sync.note}")
        self.stdout.write(f"Roster pulled. Added {sync.added}, changed {sync.updated}, removed {sync.removed}. {sync.note}")
