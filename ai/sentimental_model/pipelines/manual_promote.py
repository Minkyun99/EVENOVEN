import sqlite3
from pathlib import Path

DB_PATH = Path("registry/registry.db")

conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

# 가장 최근 모델 가져오기
cursor.execute("""
SELECT model_version FROM models
ORDER BY created_at DESC
LIMIT 1
""")

row = cursor.fetchone()

if not row:
    raise RuntimeError("등록된 모델이 없습니다.")

model_version = row[0]

# production으로 설정
cursor.execute("UPDATE models SET stage='production' WHERE model_version=?", (model_version,))
conn.commit()
conn.close()

print(f"✅ production 모델 설정 완료: {model_version}")