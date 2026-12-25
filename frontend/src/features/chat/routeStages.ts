import type { Route } from "@/types/api";

export const ROUTE_STAGE: Partial<Record<Route, string>> = {
  summary: "Reading every section…",
  compare: "Searching each document…",
  table: "Finding the table and computing…",
  multi_hop: "Answering each part of the question…",
};
