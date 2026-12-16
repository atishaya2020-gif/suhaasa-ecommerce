from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0003_refund_idempotency_key"),
    ]

    operations = [
        migrations.CreateModel(
            name="WebhookEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("event_id", models.CharField(max_length=128, unique=True)),
                ("event", models.CharField(max_length=80)),
                ("state", models.CharField(default="received", max_length=20)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("processed_at", models.DateTimeField(blank=True, null=True)),
                ("lease_expires_at", models.DateTimeField(blank=True, null=True)),
                ("claim_token", models.CharField(blank=True, max_length=64, null=True)),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
