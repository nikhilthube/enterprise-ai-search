"""Synthetic data only. Never run against a production database."""
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from search import Store
if __name__=="__main__":
    path=root/".ui-test.db"
    db=Store(path)
    db.sync(root/"corpus")
    db.provision("employee-ui-test-token-123456789",["employee"])
