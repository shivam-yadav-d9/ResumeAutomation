import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from database.connection import init_db
init_db()
print("Database initialised (tables, skills dictionary, default scoring config, admin user).")
