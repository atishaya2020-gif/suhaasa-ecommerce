from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0003_webhookevent"),
    ]

    operations = [
        migrations.AddField(
            model_name="refund",
            name="attempt_token",
            field=models.CharField(blank=True, max_length=64, null=True),
        ),
    ]
