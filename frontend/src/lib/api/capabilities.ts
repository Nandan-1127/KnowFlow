import { call } from "./typed";

/** GET /capabilities: importability checks only on the server; no model is loaded or downloaded by this call. */
export const getCapabilities = () => call("get", "/capabilities", {});
