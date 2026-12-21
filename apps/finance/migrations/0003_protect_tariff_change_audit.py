from django.db import migrations


FORWARD_SQL = """
CREATE FUNCTION finance_reject_tariff_audit_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Tariff audit records are immutable.'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER finance_tariff_audit_no_update_delete
BEFORE UPDATE OR DELETE ON finance_tariffchangeaudit
FOR EACH ROW
EXECUTE FUNCTION finance_reject_tariff_audit_mutation();

CREATE TRIGGER finance_tariff_audit_no_truncate
BEFORE TRUNCATE ON finance_tariffchangeaudit
FOR EACH STATEMENT
EXECUTE FUNCTION finance_reject_tariff_audit_mutation();
"""

REVERSE_SQL = """
DROP TRIGGER IF EXISTS finance_tariff_audit_no_truncate
    ON finance_tariffchangeaudit;

DROP TRIGGER IF EXISTS finance_tariff_audit_no_update_delete
    ON finance_tariffchangeaudit;

DROP FUNCTION IF EXISTS finance_reject_tariff_audit_mutation();
"""


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0002_billableservice_servicetariff_tariffchangeaudit_and_more"),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL,
        ),
    ]
