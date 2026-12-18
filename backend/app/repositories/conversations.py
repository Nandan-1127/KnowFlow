from app.models import Conversation, Message
from app.repositories.base import ScopedRepository


class ConversationRepository(ScopedRepository[Conversation]):
    model = Conversation


class MessageRepository(ScopedRepository[Message]):
    model = Message
