from alembic.config import Config

from alembic import command
from tests.conftest import BACKEND


def test_models_match_and_downgrade_round_trips(database_url):
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.check(config)  # raises if the models and the migration differ
    command.downgrade(config, "base")
    command.upgrade(config, "head")
