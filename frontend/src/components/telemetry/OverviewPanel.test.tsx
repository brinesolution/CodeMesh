import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ system: vi.fn() }));
vi.mock("../../api/client", () => ({ api }));

import { OverviewPanel } from "./OverviewPanel";

const GB = 1024 ** 3;

describe("OverviewPanel", () => {
  beforeEach(() => {
    api.system.mockResolvedValue({ cpu_percent: 12, ram_used_bytes: 8 * GB, ram_total_bytes: 16 * GB, gpu_name: "Test GPU", gpu_utilization_percent: 40, vram_used_bytes: 2 * GB, vram_total_bytes: 8 * GB, backend_uptime_seconds: 1, active_model: "qwen3:1.7b", ollama_reachable: true, telemetry_available: true });
  });

  it("shows who wrote the last answer, how long it took, and the state of the computer", async () => {
    render(<OverviewPanel lastAnswer={{ id: 1, role: "assistant", content: "x", route: "coding", model: "qwen2.5-coder:3b", route_confidence: 0.9, route_latency_ms: 640, generation_latency_ms: 2400 }} />);
    expect(screen.getByText("Coding Expert")).toBeInTheDocument();
    expect(screen.getByText("Chosen by Auto, 90% sure")).toBeInTheDocument();
    expect(screen.getByText("640 ms")).toBeInTheDocument();
    expect(screen.getByText("2.4 s")).toBeInTheDocument();
    expect(await screen.findByText("Test GPU")).toBeInTheDocument();
    expect(screen.getByText("8.0 GB / 16 GB")).toBeInTheDocument();
    expect(screen.getByText("Qwen3 1.7B")).toBeInTheDocument();
    expect(screen.getByText("Running")).toBeInTheDocument();
  });

  it("claims nothing when there is no answer and the backend is silent", async () => {
    api.system.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<OverviewPanel />);
    expect(screen.getByText(/Ask something/)).toBeInTheDocument();
    expect(screen.getByText("Checking…")).toBeInTheDocument();
    expect(await screen.findByText("Unknown, the backend is offline")).toBeInTheDocument();
    expect(screen.queryByText("Checking…")).not.toBeInTheDocument();
    expect(screen.queryByText("Running")).not.toBeInTheDocument();
  });
});
