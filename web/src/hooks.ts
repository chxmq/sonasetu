import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, type Me } from "./api";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => get<Me>("/api/me"), retry: false, staleTime: 60_000 });
}

/** GET a path; null waits until the screen knows what to ask for. */
export function useData<T>(path: string | null) {
  return useQuery({ queryKey: [path], queryFn: () => get<T>(path!), enabled: path !== null });
}

/** A write to the ledger. Afterwards every screen's data is fetched again, so nothing shows a stale balance. */
export function useSave<A, T>(fn: (arg: A) => Promise<T>, onDone?: (result: T, arg: A) => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: async (result, arg) => {
      await qc.invalidateQueries();
      onDone?.(result, arg);
    },
  });
}
