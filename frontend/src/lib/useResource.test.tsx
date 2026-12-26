import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useResource } from "./useResource";

describe("useResource", () => {
  it("keeps the shown data when a change fails, and says why", async () => {
    const { result } = renderHook(() => useResource(async () => "saved"));
    await waitFor(() => expect(result.current.data).toBe("saved"));
    let worked = true;
    await act(async () => { worked = await result.current.run(async () => { throw new Error("That note already exists."); }); });
    expect(worked).toBe(false);
    expect(result.current).toMatchObject({ data: "saved", error: "That note already exists.", busy: false });
    await act(async () => { await result.current.run(async () => "changed"); });
    expect(result.current).toMatchObject({ data: "changed", error: null, busy: false });
  });

  it("ignores an older answer that arrives after a newer one", async () => {
    const { result } = renderHook(() => useResource(async () => "first"));
    await waitFor(() => expect(result.current.data).toBe("first"));
    let finishOld!: (value: string) => void;
    await act(async () => {
      const old = result.current.run(() => new Promise<string>((resolve) => { finishOld = resolve; }));
      await result.current.run(async () => "new");
      finishOld("old");
      await old;
    });
    expect(result.current.data).toBe("new");
  });

  it("loads only once it is active", async () => {
    const load = vi.fn().mockResolvedValue("x");
    const { rerender } = renderHook(({ active }) => useResource(load, active), { initialProps: { active: false } });
    expect(load).not.toHaveBeenCalled();
    rerender({ active: true });
    await waitFor(() => expect(load).toHaveBeenCalledOnce());
  });
});
