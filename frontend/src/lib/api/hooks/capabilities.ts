// GET /capabilities once per page load. The answer only changes when the server's Python packages change,
// so it is never refetched; reload the page after installing the ml extra. A failed call is not retried and the UI then
// makes no claim about availability (the backend still refuses a cross-encoder run with the install hint).
import { useQuery } from "@tanstack/react-query";
import { getCapabilities } from "../capabilities";
import { queryKeys } from "../queryKeys";

export const useCapabilities = () =>
  useQuery({
    queryKey: queryKeys.capabilities.all,
    queryFn: getCapabilities,
    staleTime: Infinity,
    gcTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
    meta: { silent: true },
  });
