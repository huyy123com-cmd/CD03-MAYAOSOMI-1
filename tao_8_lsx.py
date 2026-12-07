from db import database as db
from db.database import query_df
from services.planning import create_work_order

db.reset_db()
df = query_df("SELECT ma_dh FROM don_hang ORDER BY ma_dh")
print("So don:", len(df))
for dh in df["ma_dh"]:
    print("Da tao:", create_work_order(dh, "2026-11-09 08:00:00"))
