import json
import psycopg2
import os
from dotenv import load_dotenv

load_dotenv()

PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = os.getenv("PG_PORT", "5433") # Local SSH tunnel port
PG_DB = os.getenv("PG_DB")
PG_USER = os.getenv("PG_USER")
PG_PASS = os.getenv("PG_PASSWORD")

print("Connecting to PostgreSQL at", PG_HOST, PG_PORT)
conn = psycopg2.connect(host=PG_HOST, port=PG_PORT, dbname=PG_DB, user=PG_USER, password=PG_PASS)

with open('보충자료.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

import sys
import argparse

parser = argparse.ArgumentParser()
parser.add_argument('--dry-run', action='store_true', help='Test the update without committing to DB')
args = parser.parse_args()

updated = 0
with conn.cursor() as cur:
    for b in data:
        name = b.get('name')
        if not name: continue
        
        text_rate = b.get('rating')
        if text_rate is not None:
            try:
                text_rate = float(text_rate)
            except:
                text_rate = None
                
        raw_patch = {
            "keywords": b.get("keywords", []),
            "keyword_details": b.get("keyword_details", {}),
            "waiting_prediction": b.get("waiting_prediction", {})
        }
        raw_data_str = json.dumps(raw_patch, ensure_ascii=False)
        
        sql = """
            UPDATE bakeries 
            SET text_rate = %s, 
                raw_data = (COALESCE(NULLIF(raw_data, ''), '{}')::jsonb || %s::jsonb)::text
            WHERE name = %s AND road_address = %s
        """
        cur.execute(sql, (text_rate, raw_data_str, name, b.get('road_address')))
        updated += cur.rowcount

if args.dry_run:
    print(f"[DRY-RUN] Would have updated {updated} bakeries with AI results.")
    print("[DRY-RUN] Rolling back changes...")
    conn.rollback()
else:
    conn.commit()
    print(f"Successfully updated {updated} bakeries with AI results (keywords, text_rate) in PostgreSQL.")

conn.close()
