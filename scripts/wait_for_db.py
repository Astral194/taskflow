import os
import time

from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

engine = create_engine(os.environ["TEST_DATABASE_URL"], connect_args={"connect_timeout": 3})
try:
    for attempt in range(30):
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            break
        except OperationalError:
            if attempt == 29:
                raise
            time.sleep(2)
finally:
    engine.dispose()
