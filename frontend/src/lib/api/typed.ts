// Typed call helper over client.ts. The method and path are checked against the generated `paths` type
// (schema.d.ts, made from openapi.json), and the body, path params, query and response come from the same place.
// A method that the path does not have, or a path that is not in the schema, is a compile error.
import { request, type RequestOptions } from "./client";
import type { paths } from "./schema";

type Method = "get" | "post" | "patch" | "delete";
type MethodsOf<P extends keyof paths> = { [K in Method]: [NonNullable<paths[P][K]>] extends [never] ? never : K }[Method];
type OkStatus = 200 | 201 | 202;

type Op<P extends keyof paths, M extends Method> = NonNullable<paths[P][M]>;
type Ok<R> = Extract<keyof R, OkStatus>;
export type ResponseOf<O> = O extends { responses: infer R }
  ? [Ok<R>] extends [never]
    ? void
    : { [S in Ok<R>]: R[S] extends { content: { "application/json": infer J } } ? J : void }[Ok<R>]
  : never;
type BodyOf<O> = O extends { requestBody: { content: { "application/json": infer B } } } ? B : never;
type PathOf<O> = O extends { parameters: { path: infer P } } ? P : never;
type QueryOf<O> = O extends { parameters: { query?: infer Q } } ? NonNullable<Q> : never;

export type CallOptions<O> = { path?: PathOf<O>; query?: QueryOf<O>; body?: BodyOf<O>; signal?: AbortSignal };

function fillPath(template: string, params: object | undefined): string {
  return template.replace(/\{(\w+)\}/g, (_match, key: string) => {
    const value = (params as Record<string, unknown> | undefined)?.[key];
    if (value === undefined || value === null || value === "") throw new Error(`Missing path parameter "${key}" for ${template}`);
    return encodeURIComponent(String(value));
  });
}

function queryString(query: object | undefined): string {
  if (!query) return "";
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export function call<P extends keyof paths, M extends MethodsOf<P>>(
  method: M,
  template: P,
  options: CallOptions<Op<P, M>> = {},
): Promise<ResponseOf<Op<P, M>>> {
  const url = fillPath(template as string, options.path) + queryString(options.query);
  return request<ResponseOf<Op<P, M>>>(url, {
    method: method.toUpperCase() as NonNullable<RequestOptions["method"]>,
    body: options.body,
    signal: options.signal,
  });
}
