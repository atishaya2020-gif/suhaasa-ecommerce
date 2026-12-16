from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0005_order_status_history"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="checkout_idempotency_key",
            field=models.CharField(blank=True, db_index=True, default="", max_length=128),
        ),
        migrations.AddConstraint(
            model_name="order",
            constraint=models.UniqueConstraint(
                condition=~models.Q(checkout_idempotency_key=""),
                fields=("user", "checkout_idempotency_key"),
                name="unique_user_checkout_idempotency_key",
            ),
        ),
    ]
