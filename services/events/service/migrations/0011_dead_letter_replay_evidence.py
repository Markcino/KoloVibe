from django.db import migrations


CREATE = """
CREATE TABLE event_dead_letter_evidence (
    record_digest varchar(64) PRIMARY KEY,
    consumer varchar(16) NOT NULL,
    route varchar(100) NOT NULL,
    event_id char(36) NOT NULL,
    event_type varchar(100) NOT NULL,
    producer varchar(16) NOT NULL,
    event_version integer NOT NULL,
    envelope_digest varchar(64) NOT NULL,
    dead_lettered_at varchar(64) NOT NULL,
    confirmed_at timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("service", "0010_tickets_and_checkin"),
    ]

    operations = [
        migrations.RunSQL(CREATE, "DROP TABLE event_dead_letter_evidence;"),
        migrations.RunSQL(
            "CREATE INDEX events_dead_letter_event_lookup "
            "ON event_dead_letter_evidence (consumer, event_id, envelope_digest);",
            "DROP INDEX events_dead_letter_event_lookup;",
        ),
    ]
