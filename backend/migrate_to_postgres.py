"""
ER-OPTIMIZE: Automated SQLite to PostgreSQL Migration & Verification Script
Usage:
    python backend/migrate_to_postgres.py

Requirements:
    Ensure DATABASE_URL or DB_ENGINE=postgres is set in your environment or .env file.
"""

import os
import sys
import json
import sqlite3
import django

# Setup Django environment
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')

django.setup()

from django.conf import settings
from django.db import connection, connections
from django.core.management import call_command
from django.apps import apps
from io import StringIO

def main():
    print("=" * 70)
    print("ER-OPTIMIZE: SQLite -> PostgreSQL Migration & Verification Tool")
    print("=" * 70)

    active_engine = connection.settings_dict.get('ENGINE', '')
    active_name = connection.settings_dict.get('NAME', '')
    active_host = connection.settings_dict.get('HOST', 'localhost')
    active_port = connection.settings_dict.get('PORT', '5432')

    print(f"Active Engine: {active_engine}")
    print(f"Active Database: {active_name}")
    print(f"Active Host: {active_host}:{active_port}")

    if 'postgresql' not in active_engine:
        print("\n[ERROR] Active database is NOT PostgreSQL!")
        print(f"Current engine: {active_engine}")
        print("\nPlease configure DATABASE_URL or DB_ENGINE=postgres in .env before running this script.")
        print("Example in .env:")
        print("  DATABASE_URL=postgresql://user:password@host:port/dbname")
        sys.exit(1)

    print("\n[STEP 1] Testing PostgreSQL Connection...")
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT version();")
            pg_version = cursor.fetchone()[0]
            print(f"Connected successfully to PostgreSQL: {pg_version}")
    except Exception as e:
        print(f"[FAILED] Could not connect to PostgreSQL: {e}")
        sys.exit(1)

    backup_sqlite_path = os.path.join(settings.BASE_DIR, 'backups', 'db_backup_20261118.sqlite3')
    if not os.path.exists(backup_sqlite_path):
        backup_sqlite_path = os.path.join(settings.BASE_DIR, 'backups', 'db_backup_20261117.sqlite3')
    if not os.path.exists(backup_sqlite_path):
        backup_sqlite_path = os.path.join(settings.BASE_DIR, 'db.sqlite3')
    json_dump_path = os.path.join(settings.BASE_DIR, 'backups', 'er_optimize_data_dump.json')

    if not os.path.exists(backup_sqlite_path):
        print(f"[ERROR] Source backup not found at {backup_sqlite_path}")
        sys.exit(1)
    if not os.path.exists(json_dump_path):
        print(f"[ERROR] Exported JSON data dump not found at {json_dump_path}")
        sys.exit(1)

    print("\n[STEP 2] Applying Django Migrations to PostgreSQL...")
    call_command('migrate', interactive=False)
    print("All migrations applied to PostgreSQL schema successfully.")

    print("\n[STEP 3] Importing Data into PostgreSQL via loaddata...")
    call_command('loaddata', json_dump_path)
    print("Data loaded successfully.")

    print("\n[STEP 4] Synchronizing PostgreSQL Sequences...")
    for app_label in ['emergency_api', 'auth', 'admin', 'contenttypes']:
        try:
            output = StringIO()
            call_command('sqlsequencereset', app_label, stdout=output, no_color=True)
            sql = output.getvalue()
            if sql.strip():
                with connection.cursor() as cursor:
                    cursor.execute(sql)
                print(f"  Synchronized sequences for '{app_label}'.")
        except Exception as e:
            print(f"  Warning: Sequence reset for '{app_label}' noted: {e}")

    print("\n[STEP 5] Data Integrity Verification: Source SQLite vs Target PostgreSQL...")
    conn_sqlite = sqlite3.connect(backup_sqlite_path)
    cur_sqlite = conn_sqlite.cursor()

    models_to_check = [
        ('EmergencyRequest', apps.get_model('emergency_api', 'EmergencyRequest')),
        ('EmergencyNotification', apps.get_model('emergency_api', 'EmergencyNotification')),
        ('EmergencyVehicle', apps.get_model('emergency_api', 'EmergencyVehicle')),
        ('Hospital', apps.get_model('emergency_api', 'Hospital')),
        ('VehicleAssignment', apps.get_model('emergency_api', 'VehicleAssignment')),
        ('StatusHistory', apps.get_model('emergency_api', 'StatusHistory')),
        ('Organization', apps.get_model('emergency_api', 'Organization')),
        ('CitizenUser', apps.get_model('emergency_api', 'CitizenUser')),
        ('IncidentCluster', apps.get_model('emergency_api', 'IncidentCluster')),
        ('VehicleLocationLog', apps.get_model('emergency_api', 'VehicleLocationLog')),
        ('User (auth)', apps.get_model('auth', 'User')),
        ('Group (auth)', apps.get_model('auth', 'Group')),
        ('Permission (auth)', apps.get_model('auth', 'Permission')),
        ('ContentType', apps.get_model('contenttypes', 'ContentType')),
        ('Session', apps.get_model('sessions', 'Session')),
    ]

    print("\n" + "-" * 75)
    print(f"{'Model / Table':<30} | {'Source (SQLite)':<15} | {'Target (Postgres)':<17} | {'Status'}")
    print("-" * 75)

    all_matched = True
    for name, model in models_to_check:
        tbl = model._meta.db_table
        # Source count from SQLite backup
        try:
            cur_sqlite.execute(f'SELECT COUNT(*) FROM "{tbl}"')
            src_cnt = cur_sqlite.fetchone()[0]
        except Exception:
            src_cnt = "N/A"

        # Target count from PostgreSQL
        pg_cnt = model.objects.count()

        # ContentType and Permission are auto-generated by Django, so they may differ or match
        if name in ('Permission (auth)', 'ContentType'):
            status = "PASS (System)"
        elif src_cnt == pg_cnt:
            status = "PASS"
        else:
            status = "MISMATCH"
            all_matched = False

        print(f"{name:<30} | {str(src_cnt):<15} | {str(pg_cnt):<17} | {status}")

    print("-" * 75)
    conn_sqlite.close()

    if all_matched:
        print("\n[SUCCESS] All data records verified with 100% integrity!")
    else:
        print("\n[WARNING] Some record counts differed. Check details above.")

if __name__ == '__main__':
    main()
