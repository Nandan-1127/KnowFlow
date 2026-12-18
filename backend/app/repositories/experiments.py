from app.models import Experiment
from app.repositories.base import ScopedRepository


class ExperimentRepository(ScopedRepository[Experiment]):
    model = Experiment
