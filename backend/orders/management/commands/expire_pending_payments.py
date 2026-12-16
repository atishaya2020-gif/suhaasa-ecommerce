import logging

from django.core.management.base import BaseCommand, CommandError

from orders.services import expire_pending_payment_orders


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Expire stale pending-payment orders and release their reserved inventory."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None)

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit is not None and limit < 0:
            raise CommandError("--limit must be zero or greater")

        results = expire_pending_payment_orders(limit=limit)
        logger.info(
            "Pending-payment expiry completed",
            extra={"event": "pending_payment_expiry", "count": results["processed"]},
        )
        if results["failed"] or results.get("uncertain"):
            logger.warning(
                "Pending-payment expiry requires operational review",
                extra={"event": "pending_payment_expiry_review", "count": results["failed"] + results.get("uncertain", 0)},
            )
        self.stdout.write(
            self.style.SUCCESS(
                "Pending-payment expiry: "
                f"expired={results['processed']} "
                f"skipped={results['skipped']} "
                f"uncertain={results.get('uncertain', 0)} "
                f"failed={results['failed']}"
            )
        )
