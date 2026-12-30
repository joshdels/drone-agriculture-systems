from django.core.management.base import BaseCommand

from apps.products.services import find_orphaned_originals, remove_files


class Command(BaseCommand):
    help = "List (or delete) original files that no record points to."

    def add_arguments(self, parser):
        parser.add_argument(
            "--delete",
            action="store_true",
            help="Delete the files. Without this, they are only listed.",
        )
        parser.add_argument("--min-age-hours", type=int, default=24)

    def handle(self, *args, **options):
        orphans = find_orphaned_originals(options["min_age_hours"])
        for path in orphans:
            self.stdout.write(f"  {path}")
        if options["delete"]:
            remove_files(orphans)
        verb = "Deleted" if options["delete"] else "Found"
        self.stdout.write(f"{verb} {len(orphans)} orphaned file(s).")
