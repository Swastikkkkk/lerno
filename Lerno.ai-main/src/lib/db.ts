import { init } from "@instantdb/react";
import schema from "../../instant.schema";

// Public app id (safe in the browser; permissions in instant.perms.ts protect the data).
const APP_ID = import.meta.env.VITE_INSTANT_APP_ID || "132602de-d8d3-4751-87c8-a6c86674454d";

export const db = init({ appId: APP_ID, schema });
