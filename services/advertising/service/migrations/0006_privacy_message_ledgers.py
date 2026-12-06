from django.db import migrations


def create_test_ledgers(apps, schema_editor):
    if schema_editor.connection.vendor != "sqlite":
        return
    schema_editor.execute(
        "CREATE TABLE IF NOT EXISTS event_outbox (id char(36) PRIMARY KEY, event_type text NOT NULL, "
        "payload text NOT NULL, created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "published_at datetime, attempts integer NOT NULL DEFAULT 0)"
    )
    schema_editor.execute(
        "CREATE TABLE IF NOT EXISTS event_inbox (id char(36) PRIMARY KEY, event_type text NOT NULL, "
        "received_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    )


class Migration(migrations.Migration):
    dependencies = [("service", "0005_creativeappeal_creativeappealdecision_and_more")]
    operations = [migrations.RunPython(create_test_ledgers, migrations.RunPython.noop)]
