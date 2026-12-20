from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("products", "0004_category_image")]

    operations = [
        migrations.AddField(
            model_name="productvariant",
            name="creation_fingerprint",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="productvariant",
            name="creation_idempotency_key",
            field=models.CharField(blank=True, max_length=128, null=True, unique=True),
        ),
    ]
