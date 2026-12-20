import os
from pathlib import Path
import psycopg
from psycopg.rows import dict_row

def load_env():
    p=Path(__file__).with_name('.env')
    if p.exists():
        for line in p.read_text().splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k,v=line.split('=',1); os.environ.setdefault(k,v)
load_env()
def connect(): return psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row)
