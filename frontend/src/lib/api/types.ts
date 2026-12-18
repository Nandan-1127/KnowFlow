// Short names for generated schema types. Nothing is re-declared by hand: every type is looked up in schema.d.ts.
import type { components } from "./schema";

export type Schemas = components["schemas"];
export type KnowledgeBase = Schemas["KnowledgeBaseOut"];
export type DocumentRow = Schemas["DocumentOut"];
export type Chunk = Schemas["ChunkOut"];
export type Conversation = Schemas["ConversationOut"];
export type Message = Schemas["MessageOut"];
export type Experiment = Schemas["ExperimentOut"];
export type Dataset = Schemas["DatasetOut"];
export type Run = Schemas["RunOut"];
export type Trace = Schemas["TraceOut"];
