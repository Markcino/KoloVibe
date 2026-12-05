from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("service", "0021_event_replay_recovery_and_evidence"),
    ]

    operations = [
        migrations.AddField(
            model_name="account",
            name="privacy_deactivation_request_id",
            field=models.UUIDField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="privacyrequest",
            name="lifecycle_policy_id",
            field=models.CharField(blank=True, db_default="", editable=False, max_length=64),
        ),
        migrations.AddField(
            model_name="privacyrequest",
            name="lifecycle_started_at",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="privacyrequest",
            name="recovered_at",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddConstraint(
            model_name="privacyrequest",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(("lifecycle_policy_id", ""), ("lifecycle_started_at__isnull", True))
                    | (
                        ~models.Q(("lifecycle_policy_id", ""))
                        & models.Q(("kind", "deletion"), ("lifecycle_started_at__isnull", False))
                    )
                ),
                name="privacy_request_lifecycle_is_complete",
            ),
        ),
        migrations.AddConstraint(
            model_name="privacyrequest",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(("recovered_at__isnull", True))
                    | models.Q(
                        ("decline_code", "WITHDRAWN"),
                        ("lifecycle_policy_id__gt", ""),
                        ("recovered_at__isnull", False),
                        ("status", "declined"),
                    )
                ),
                name="privacy_request_recovery_is_withdrawn",
            ),
        ),
    ]
