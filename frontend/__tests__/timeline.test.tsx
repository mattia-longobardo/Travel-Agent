import { render, screen } from "@testing-library/react";
import { AgentTimeline, PHASES } from "@/components/AgentTimeline";

test("renders latest status per agent", () => {
  render(<AgentTimeline steps={[
    { type: "agent_step", agent: "flight", status: "running", label: "Cerco i voli" },
    { type: "agent_step", agent: "flight", status: "done", label: "Cerco i voli" },
  ]} />);
  expect(screen.getByText("Cerco i voli")).toBeInTheDocument();
  expect(screen.getByTestId("step-flight")).toHaveAttribute("data-status", "done");
});

test("highlights the current phase with a phrase and marks earlier phases done", () => {
  render(<AgentTimeline steps={[
    { type: "agent_step", agent: "understand", status: "done", label: "Analizzo la tua richiesta" },
    { type: "agent_step", agent: "plan", status: "done", label: "Cerco le destinazioni migliori" },
    { type: "agent_step", agent: "flight", status: "running", label: "Cerco i voli" },
  ]} />);
  expect(screen.getByTestId("phase-understand")).toHaveAttribute("data-state", "done");
  expect(screen.getByTestId("phase-plan")).toHaveAttribute("data-state", "done");
  expect(screen.getByTestId("phase-search")).toHaveAttribute("data-state", "current");
  expect(screen.getByTestId("phase-rank")).toHaveAttribute("data-state", "todo");
  expect(PHASES[2].phrases).toContain(screen.getByTestId("phase-phrase").textContent);
});

test("starts on the understand phase before any step arrives", () => {
  render(<AgentTimeline steps={[]} />);
  expect(screen.getByTestId("phase-understand")).toHaveAttribute("aria-current", "step");
});
