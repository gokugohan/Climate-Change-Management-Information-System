# Field GPS position for offline-captured progress updates.

import django.contrib.gis.db.models.fields
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('projects', '0004_historicalprojectupdate_client_id_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='historicalprojectupdate',
            name='location',
            field=django.contrib.gis.db.models.fields.PointField(blank=True, help_text='GPS position captured in the field with this update.', null=True, srid=4326, verbose_name='field location'),
        ),
        migrations.AddField(
            model_name='projectupdate',
            name='location',
            field=django.contrib.gis.db.models.fields.PointField(blank=True, help_text='GPS position captured in the field with this update.', null=True, srid=4326, verbose_name='field location'),
        ),
    ]
