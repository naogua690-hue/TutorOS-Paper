/**
 * Pure immutable undo/redo history manager for PaperDocument 1.0.
 */

import type { HistoryState, PaperDocument } from "./types.ts";

export const DEFAULT_HISTORY_DEPTH = 50;

export function createHistory<T = PaperDocument>(
  initial: T,
  maxDepth = DEFAULT_HISTORY_DEPTH
): HistoryState<T> {
  return {
    past: [],
    present: initial,
    future: [],
    maxDepth: Math.max(1, maxDepth),
  };
}

export function pushHistory<T = PaperDocument>(
  state: HistoryState<T>,
  nextPresent: T
): HistoryState<T> {
  if (Object.is(state.present, nextPresent)) {
    return state;
  }
  const past = [...state.past, state.present];
  if (past.length > state.maxDepth) {
    past.splice(0, past.length - state.maxDepth);
  }
  return {
    past,
    present: nextPresent,
    future: [],
    maxDepth: state.maxDepth,
  };
}

export function canUndo<T = PaperDocument>(state: HistoryState<T>): boolean {
  return state.past.length > 0;
}

export function canRedo<T = PaperDocument>(state: HistoryState<T>): boolean {
  return state.future.length > 0;
}

export function undoHistory<T = PaperDocument>(
  state: HistoryState<T>
): HistoryState<T> {
  if (state.past.length === 0) return state;
  const previous = state.past[state.past.length - 1];
  return {
    past: state.past.slice(0, -1),
    present: previous,
    future: [state.present, ...state.future],
    maxDepth: state.maxDepth,
  };
}

export function redoHistory<T = PaperDocument>(
  state: HistoryState<T>
): HistoryState<T> {
  if (state.future.length === 0) return state;
  const [next, ...rest] = state.future;
  return {
    past: [...state.past, state.present],
    present: next,
    future: rest,
    maxDepth: state.maxDepth,
  };
}

export function resetHistory<T = PaperDocument>(
  state: HistoryState<T>,
  nextPresent: T
): HistoryState<T> {
  return {
    past: [],
    present: nextPresent,
    future: [],
    maxDepth: state.maxDepth,
  };
}
