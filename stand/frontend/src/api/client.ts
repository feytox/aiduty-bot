import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export type Link = components["schemas"]["Link"];
export type CreatedLink = components["schemas"]["CreateLinkOutputBody"];
type Problem = components["schemas"]["ErrorModel"];

export const api = createClient<paths>({ baseUrl: window.location.origin });

export class ApiError extends Error {
  readonly status: number;
  readonly problem: Problem | undefined;

  constructor(status: number, problem?: Problem) {
    super(problem?.detail ?? `HTTP ${status}`);
    this.status = status;
    this.problem = problem;
  }

  get field(): string | undefined {
    return this.problem?.errors?.[0]?.location;
  }

  get reason(): string | undefined {
    return this.problem?.errors?.[0]?.message;
  }
}

type Result<T> = { data?: T; error?: unknown; response: Response };

export async function unwrap<T>(request: Promise<Result<T>>): Promise<T> {
  const { data, error, response } = await request;
  if (!response.ok) {
    throw new ApiError(response.status, error as Problem | undefined);
  }
  return data as T;
}

export function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}
