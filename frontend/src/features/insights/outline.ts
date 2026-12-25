import type { MindMapNode } from "@/types/api";

export function toOutline(node: MindMapNode, depth = 0): string {
  const line = `${"  ".repeat(depth)}- ${node.title}`;
  return [line, ...node.children.map((c) => toOutline(c, depth + 1))].join("\n");
}
