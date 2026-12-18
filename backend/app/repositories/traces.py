from app.models import Trace
from app.repositories.base import ScopedRepository


class TraceRepository(ScopedRepository[Trace]):
    model = Trace
