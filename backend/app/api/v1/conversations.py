import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.scoping import not_found, scope_for, scope_for_workspace
from app.core.deps import get_current_user, get_db
from app.models import Conversation, Message, User
from app.repositories.conversations import ConversationRepository, MessageRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import NotInWorkspace
from app.schemas.assistant import ConversationCreate, ConversationDetail, ConversationOut, MessageCreate, MessageExchange
from app.schemas.rag import merge_config, rerank_mode
from app.services.assistant import answer_question
from app.services.rag.embeddings import ModelLoadError
from app.services.traces import write_trace

router = APIRouter(tags=["conversations"])
log = logging.getLogger("uvicorn.error")


@router.get("/workspaces/{workspace_id}/conversations", response_model=list[ConversationOut])
async def list_conversations(
    workspace_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for_workspace(db, user, workspace_id)
    return await ConversationRepository(db, scope).list(order_by=Conversation.updated_date.desc(), limit=50)


@router.post("/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: ConversationCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for_workspace(db, user, body.workspace_id)
    try:
        kb = await KnowledgeBaseRepository(db, scope).require(body.knowledge_base_id)
    except NotInWorkspace:
        raise not_found("KnowledgeBase not found") from None
    now = datetime.now(UTC)
    row = await ConversationRepository(db, scope).add(
        knowledge_base_id=kb.id, title=body.title or "New conversation", message_count=0,
        config={**merge_config(None, body.config), "embedding_model": kb.embedding_model},
        created_date=now, updated_date=now)
    await db.commit()
    return row


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for(db, user, Conversation, conversation_id)
    conversation = await ConversationRepository(db, scope).require(conversation_id)
    messages = await MessageRepository(db, scope).list(
        Message.conversation_id == conversation_id, order_by=Message.created_date.asc(), limit=100)
    kb = await KnowledgeBaseRepository(db, scope).get(conversation.knowledge_base_id)
    return {"conversation": conversation, "messages": messages, "kb": kb}


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for(db, user, Conversation, conversation_id)
    await ConversationRepository(db, scope).delete(conversation_id)  # messages go with it (FK cascade)
    await db.commit()
    return {"ok": True}


@router.post("/conversations/{conversation_id}/messages", response_model=MessageExchange,
             status_code=status.HTTP_201_CREATED)
async def ask(
    conversation_id: uuid.UUID, body: MessageCreate,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    scope = await scope_for(db, user, Conversation, conversation_id)
    conversations, messages = ConversationRepository(db, scope), MessageRepository(db, scope)
    conversation = await conversations.require(conversation_id)
    kb = await KnowledgeBaseRepository(db, scope).require(conversation.knowledge_base_id)
    kb_id, first, title = kb.id, not conversation.message_count, conversation.title
    config = {**merge_config(conversation.config, body.config), "embedding_model": kb.embedding_model}
    recent = await messages.list(Message.conversation_id == conversation_id, limit=8)  # newest first
    history = [{"role": m.role, "content": m.content} for m in reversed(recent)]

    # committed first, so the question survives a failure further down
    user_message = await messages.add(conversation_id=conversation_id, role="user", content=body.question,
                                      created_date=datetime.now(UTC))
    await db.commit()

    async def touch() -> None:
        now = datetime.now(UTC)
        await conversations.update(
            conversation_id, title=body.question[:70] if first else title, config=config, last_message_at=now,
            updated_date=now, message_count=await messages.count(Message.conversation_id == conversation_id))

    try:
        answered = await answer_question(db, scope, kb, body.question, history, config, conversation_id)
    except Exception as error:  # noqa: BLE001 - recorded as an error trace, then reported without details
        log.error("Answer pipeline failed (%s)", type(error).__name__)
        await db.rollback()
        hint = str(error) if isinstance(error, ModelLoadError) else None  # safe text with the install steps
        await write_trace(db, scope, kind="assistant", query=body.question, knowledge_base_id=kb_id,
                          conversation_id=conversation_id, config=config,
                          error=hint or f"Answer pipeline failed: {type(error).__name__}")
        await touch()
        await db.commit()
        if hint:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, hint) from None
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The answer pipeline failed. See Traces.") from None

    result, llm, state = answered.result, answered.llm, answered.result.state
    chunk_source = "indexed" if answered.chunk_count else "empty"
    trace = await write_trace(
        db, scope, kind="assistant", query=state.query, knowledge_base_id=kb_id, conversation_id=conversation_id,
        timings=result.timings, candidate_count=len(result.candidates), evidence_count=len(result.evidence),
        retries=state.retries, nodes=state.nodes, config=config, classification=state.classification,
        subqueries=state.subqueries, outcome=result.outcome, llm=llm,
        models={"embedding": config["embedding_model"], "retrieval": config["retrieval_method"],
                "rerank": rerank_mode(config),
                "generation": "llm" if llm and llm.used_llm else "extractive",
                "chunk_source": chunk_source, "chunk_count": answered.chunk_count})
    analysis = {
        "original_query": state.original_query, "query": state.query, "rewritten": state.rewritten,
        "classification": state.classification, "subqueries": state.subqueries, "retries": state.retries,
        "assessment": state.assessment, "nodes": state.nodes, "timings": result.timings, "outcome": result.outcome,
        "config": config, "chunk_source": chunk_source,
        "chunk_note": "Indexed chunks" if answered.chunk_count else "No indexed text available",
        "chunk_count": answered.chunk_count,
    }
    assistant_message = await messages.add(
        conversation_id=conversation_id, role="assistant", content=result.answer or "No answer could be generated.",
        citations=result.citations, evidence=answered.evidence, analysis=analysis, trace_id=trace.id,
        latency_ms=result.timings["total"], created_date=datetime.now(UTC))
    await touch()
    await db.commit()
    return {"user_message": user_message, "assistant_message": assistant_message, "trace_id": trace.id}
