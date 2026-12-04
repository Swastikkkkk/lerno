import type { InstantRules } from "@instantdb/react";

// Every lesson belongs to one user. Videos live under <userId>/... in storage.
const rules = {
  $users: {
    allow: { view: "auth.id == data.id", create: "true", update: "auth.id == data.id", delete: "false" },
  },
  lessons: {
    bind: ["isOwner", "auth.id != null && auth.id in data.ref('owner.id')"],
    allow: {
      view: "isOwner",
      create: "isOwner",
      update: "isOwner",
      delete: "isOwner",
    },
  },
  $files: {
    allow: {
      view: "true",
      create: "auth.id != null && data.path.startsWith(auth.id + '/')",
      update: "auth.id != null && data.path.startsWith(auth.id + '/')",
      delete: "auth.id != null && data.path.startsWith(auth.id + '/')",
    },
  },
  attrs: { allow: { create: "false" } },
} satisfies InstantRules;

export default rules;
