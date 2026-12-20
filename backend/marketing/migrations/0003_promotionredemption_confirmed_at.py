from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("marketing", "0002_rename_marketing_p_code_active_idx_marketing_p_code_502d0e_idx"),
    ]

    operations = [
        migrations.AddField(
            model_name="promotionredemption",
            name="confirmed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
