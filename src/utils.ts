import type { Artifact, Run } from "./types";
import { text } from "./types";
export const artifactStatus = (artifact: Artifact) =>
  artifact.needs_revalidation
    ? "needs_revalidation"
    : artifact.decision === "approve"
      ? "approved"
      : artifact.decision === "reject"
        ? "rejected"
        : text(artifact.body.status, "candidate");
export const activeRun = (run: Run) =>
  ["queued", "running"].includes(run.status);
export const date = (timestamp: number) =>
  new Date(timestamp * 1000).toLocaleDateString("en", {
    month: "short",
    day: "numeric",
  });
export const errorMessage = (error: unknown) =>
  error instanceof Error
    ? error.message
    : "Something went wrong. Please try again.";
