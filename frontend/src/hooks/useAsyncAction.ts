"use client";

import * as React from "react";
import { normalizeNetworkOrTimeoutError } from "@/lib/api/error-normalizer";
import { ApiClientError } from "@/types/api";

export interface AsyncState<T> {
  data: T | null;
  error: ApiClientError | null;
  isLoading: boolean;
  isRefreshing: boolean;
}

/**
 * Reusable async query state hook supporting initial loading, refreshing,
 * normalized ApiClientError handling, and retry for Phase 14 screens.
 */
export function useAsyncQuery<T>(
  fetcher: () => Promise<T>,
  options?: { immediate?: boolean },
) {
  const immediate = options?.immediate ?? true;
  const [state, setState] = React.useState<AsyncState<T>>({
    data: null,
    error: null,
    isLoading: immediate,
    isRefreshing: false,
  });

  const fetcherRef = React.useRef(fetcher);
  fetcherRef.current = fetcher;

  const execute = React.useCallback(async (isRefresh = false) => {
    setState((prev) => ({
      ...prev,
      error: null,
      isLoading: !isRefresh && prev.data === null,
      isRefreshing: isRefresh || prev.data !== null,
    }));

    try {
      const result = await fetcherRef.current();
      setState({
        data: result,
        error: null,
        isLoading: false,
        isRefreshing: false,
      });
      return result;
    } catch (err) {
      const normalized =
        err instanceof ApiClientError ? err : normalizeNetworkOrTimeoutError(err);
      setState((prev) => ({
        ...prev,
        error: normalized,
        isLoading: false,
        isRefreshing: false,
      }));
      return null;
    }
  }, []);

  React.useEffect(() => {
    if (immediate) {
      void execute(false);
    }
  }, [immediate, execute]);

  return {
    ...state,
    reload: () => execute(true),
    retry: () => execute(false),
  };
}
