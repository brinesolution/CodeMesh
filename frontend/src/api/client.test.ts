import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "./client";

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
