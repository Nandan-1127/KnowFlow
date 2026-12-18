from app.models import EvaluationDataset, EvaluationRun
from app.repositories.base import ScopedRepository


class DatasetRepository(ScopedRepository[EvaluationDataset]):
    model = EvaluationDataset


class RunRepository(ScopedRepository[EvaluationRun]):
    model = EvaluationRun
