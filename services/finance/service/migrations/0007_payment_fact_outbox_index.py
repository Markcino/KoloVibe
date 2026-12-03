"""Issue 383: a partial index over unpublished payment facts, the rows service/fact_publisher.py scans in order."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("service", "0006_revenue_records_and_allocation"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="paymentfact",
            index=models.Index(condition=models.Q(("published_at__isnull", True)),
                               fields=["occurred_at", "aggregate_version"], name="fin_payment_fact_unpublished"),
        ),
    ]
