import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const getContextMesh = vi.hoisted(() => vi.fn());
vi.mock("../api/contextMeshApi", () => ({ getContextMesh }));

import { useContextMesh } from "./useContextMesh";

type Deferred<T> = { promise: Promise<T>; resolve: (value: T) => void; reject: (reason: unknown) => void };
function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}
const mesh = (id: string) => ({ session_id: id }) as never;

describe("useContextMesh request ownership", () => {
  beforeEach(() => getContextMesh.mockReset());

  it("ignores a superseded response that settles after the session changed", async () => {
    const first = deferred<unknown>();
    const second = deferred<unknown>();
    getContextMesh.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    const { result, rerender } = renderHook(({ id }) => useContextMesh(id, true), { initialProps: { id: "a" as string | null } });
    await waitFor(() => expect(getContextMesh).toHaveBeenCalledTimes(1));
    rerender({ id: "b" });
    await waitFor(() => expect(getContextMesh).toHaveBeenCalledTimes(2));

    await act(async () => { second.resolve(mesh("b")); });
    await act(async () => { first.resolve(mesh("a")); });
    expect(result.current.data).toEqual(mesh("b"));
    expect(result.current.loading).toBe(false);
  });

  it("ignores a superseded failure", async () => {
    const first = deferred<unknown>();
    const second = deferred<unknown>();
    getContextMesh.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    const { result, rerender } = renderHook(({ id }) => useContextMesh(id, true), { initialProps: { id: "a" as string | null } });
    await waitFor(() => expect(getContextMesh).toHaveBeenCalledTimes(1));
    rerender({ id: "b" });
    await waitFor(() => expect(getContextMesh).toHaveBeenCalledTimes(2));
    await act(async () => { second.resolve(mesh("b")); });
    await act(async () => { first.reject(new Error("old failure")); });
    expect(result.current.error).toBeNull();
    expect(result.current.data).toEqual(mesh("b"));
  });

  it("does not repopulate cleared state when a late response arrives after the session is cleared", async () => {
    const pending = deferred<unknown>();
    getContextMesh.mockReturnValueOnce(pending.promise);
    const { result, rerender } = renderHook(({ id }) => useContextMesh(id, true), { initialProps: { id: "a" as string | null } });
    await waitFor(() => expect(getContextMesh).toHaveBeenCalledTimes(1));
    rerender({ id: null });
    await act(async () => { pending.resolve(mesh("a")); });
    expect(result.current.data).toBeNull();
    expect(result.current.loading).toBe(false);
  });

  it("ignores a late response after the overlay closes", async () => {
    const pending = deferred<unknown>();
    getContextMesh.mockReturnValueOnce(pending.promise);
    const { result, rerender } = renderHook(({ open }) => useContextMesh("a", open), { initialProps: { open: true } });
    await waitFor(() => expect(getContextMesh).toHaveBeenCalledTimes(1));
    rerender({ open: false });
    await act(async () => { pending.resolve(mesh("a")); });
    expect(result.current.data).toBeNull();
  });
});
