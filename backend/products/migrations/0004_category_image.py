from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("products", "0003_reconcile_inventory_indexes"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="image",
            field=models.ImageField(blank=True, upload_to="categories/"),
        ),
    ]
