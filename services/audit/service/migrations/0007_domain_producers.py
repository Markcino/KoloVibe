# Events and Advertising producers (Phases 6 and 7): additive; only widens the producer allowlist.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("service", "0006_business_producer"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="auditreadgrant",
            name="audit_read_grant_producer",
        ),
        migrations.AlterField(
            model_name="auditreadgrant",
            name="producer",
            field=models.CharField(
                choices=[
                    ("identity", "identity"),
                    ("moderation", "moderation"),
                    ("creators", "creators"),
                    ("content", "content"),
                    ("points", "points"),
                    ("audit", "audit"),
                    ("business", "business"),
                    ("events", "events"),
                    ("advertising", "advertising"),
                ],
                max_length=32,
            ),
        ),
        migrations.AddConstraint(
            model_name="auditreadgrant",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "producer__in",
                        [
                            "identity",
                            "moderation",
                            "creators",
                            "content",
                            "points",
                            "audit",
                            "business",
                            "events",
                            "advertising",
                        ],
                    )
                ),
                name="audit_read_grant_producer",
            ),
        ),
    ]
