"""Migrations, then the web server, in one process: starting Python twice
takes long on a tenth of a CPU."""

import os

import uvicorn
from alembic import command
from alembic.config import Config

command.upgrade(Config("alembic.ini"), "head")
# Importing the app loads the sample data. Only then does it start to listen.
uvicorn.run("app.site:site", host="0.0.0.0", port=int(os.environ["PORT"]), access_log=False)
