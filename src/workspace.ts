import { createContext, useContext } from "react";
import type { Artifact, Snapshot } from "./types";
export type ModalName = "project" | "run" | "search" | "upload" | null;
export type Workspace = {
  snapshot: Snapshot;
  projectId: string;
  refresh: () => void;
  notify: (message: string) => void;
  openModal: (name: ModalName) => void;
  translate: (passage: string) => void;
  inspectClaim: (claim: Artifact) => void;
};
export const WorkspaceContext = createContext<Workspace | null>(null);
export function useWorkspace() {
  const context = useContext(WorkspaceContext);
  if (!context) throw new Error("Workspace unavailable");
  return context;
}
