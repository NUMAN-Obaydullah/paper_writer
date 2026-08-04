# generator_gui/migrations/0001_setup_pgvector.py
from django.db import migrations
from pgvector.django import VectorExtension

class Migration(migrations.Migration):
    dependencies = [] # This is the first migration for this app

    operations = [
        VectorExtension(),
    ]
