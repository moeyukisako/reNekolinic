import { useCallback, useRef } from 'react';
import {
  useMutation as useReactQueryMutation,
  type DefaultError,
  type UseMutateAsyncFunction,
  type UseMutateFunction,
  type UseMutationOptions,
  type UseMutationResult,
} from '@tanstack/react-query';

/** Prevent one UI action from issuing concurrent mutation requests. */
export function useSingleFlightMutation<
  TData = unknown,
  TError = DefaultError,
  TVariables = void,
  TContext = unknown,
>(options: UseMutationOptions<TData, TError, TVariables, TContext>): UseMutationResult<TData, TError, TVariables, TContext> {
  const mutation = useReactQueryMutation(options);
  const inFlight = useRef<Promise<TData> | null>(null);

  const mutateAsync: UseMutateAsyncFunction<TData, TError, TVariables, TContext> = useCallback((variables, mutateOptions) => {
    if (inFlight.current) return inFlight.current;
    const request = mutation.mutateAsync(variables, mutateOptions).finally(() => {
      if (inFlight.current === request) inFlight.current = null;
    });
    inFlight.current = request;
    return request;
  }, [mutation.mutateAsync]);

  const mutate: UseMutateFunction<TData, TError, TVariables, TContext> = useCallback((variables, mutateOptions) => {
    if (inFlight.current) return;
    void mutateAsync(variables, mutateOptions).catch(() => undefined);
  }, [mutateAsync]);

  return { ...mutation, mutate, mutateAsync };
}
