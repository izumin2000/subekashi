from django.db import migrations, models


# 種類を保存する前の依頼は非公開フラグでしか見分けられないため、削除する前に引き継ぐ
def copy_private_to_category(apps, schema_editor):
    Contact = apps.get_model('subekashi', 'Contact')
    Contact.objects.filter(is_private=True).update(category='依頼')


class Migration(migrations.Migration):

    dependencies = [
        ('subekashi', '0060_contact_is_private_contact_reply_to'),
    ]

    operations = [
        migrations.AddField(
            model_name='contact',
            name='category',
            field=models.CharField(blank=True, default='', max_length=20),
        ),
        migrations.RunPython(copy_private_to_category, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='contact',
            name='is_private',
        ),
    ]
