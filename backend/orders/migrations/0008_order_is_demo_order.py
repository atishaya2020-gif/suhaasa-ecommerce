from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0007_alter_order_status"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="is_demo_order",
            field=models.BooleanField(default=False, db_index=True),
        ),
    ]
