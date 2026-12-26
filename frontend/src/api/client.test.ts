import { afterEach, describe, expect, it, vi } from "vitest";

import { api, streamChat } from "./client";

describe("session history pages", () => {
  afterEach(() => vi.restoreAllMocks());

  it("requests the bounded initial page", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ id: "session-1", messages: [], has_more: false, next_before_id: null }), { status: 200 }));
    await api.getSession("session-1");
    expect(fetchSpy.mock.calls[0]?.[0]).toBe("http://127.0.0.1:8000/api/v1/sessions/session-1?limit=100");
  });

  it("sends the composite timestamp and ID cursor together", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ id: "session-1", messages: [], has_more: true, next_before_created_at: "2026-10-25T12:00:00Z", next_before_id: 51 }), { status: 200 }));
    await api.getSession("session-1", { beforeCreatedAt: "2026-10-25T12:30:00Z", beforeId: 101 });
    expect(fetchSpy.mock.calls[0]?.[0]).toBe("http://127.0.0.1:8000/api/v1/sessions/session-1?limit=100&before_created_at=2026-10-25T12%3A30%3A00Z&before_id=101");
  });
});

describe("error text", () => {
  afterEach(() => vi.restoreAllMocks());

  const reply = (status: number, body: unknown) => vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(typeof body === "string" ? body : JSON.stringify(body), { status }));

  it("shows the backend's own explanation", async () => {
    reply(409, { detail: "This chat is being rebuilt." });
    await expect(api.listSessions()).rejects.toThrow("This chat is being rebuilt.");
  });

  it("joins field problems instead of printing [object Object]", async () => {
    reply(422, { detail: [{ loc: ["body", "message"], msg: "String should have at most 12000 characters" }] });
    await expect(streamChat({ message: "x", mode: "auto" }, new AbortController().signal, () => undefined)).rejects.toThrow("String should have at most 12000 characters");
  });

  it("falls back to the status code when the body is not JSON", async () => {
    reply(502, "<html>");
    await expect(api.listSessions()).rejects.toThrow("Request failed (502)");
  });

  it("reads the health report even when the database is down", async () => {
    reply(503, { status: "unavailable", backend: "up", ollama: "up", database: "down", models: [] });
    await expect(api.health()).resolves.toMatchObject({ database: "down" });
  });
});
