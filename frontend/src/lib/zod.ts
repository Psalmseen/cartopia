import { z } from "zod";

// The content security policy forbids building code from strings. Without this, the library
// probes whether it may, which the browser reports as a policy violation. Import `z` from here.
z.config({ jitless: true });

export { z };
