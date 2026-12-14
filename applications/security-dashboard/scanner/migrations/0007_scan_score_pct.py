from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('scanner', '0006_clusterposture_configcontrol_imagevuln'),
    ]

    operations = [
        migrations.AddField(
            model_name='scan',
            name='score_pct',
            field=models.FloatField(blank=True, null=True),
        ),
    ]
