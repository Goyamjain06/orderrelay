"""Database engine shared by the API, worker and scripts."""

import os
import re

from sqlalchemy import create_engine

# Hosting services give postgres:// or postgresql://. Name the driver we use.
url = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", os.environ["DATABASE_URL"])
engine = create_engine(url, pool_pre_ping=True)
