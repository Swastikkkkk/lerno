import { i } from "@instantdb/react";

const _schema = i.schema({
  entities: {
    $users: i.entity({
      email: i.string().unique().indexed().optional(),
      name: i.string().optional(),
    }),
    $files: i.entity({
      path: i.string().unique().indexed(),
      url: i.string(),
    }),
    lessons: i.entity({
      prompt: i.string(),
      title: i.string(),
      scenes: i.json(),
      notes: i.string(),
      lang: i.string(),
      createdAt: i.number().indexed(),
      updatedAt: i.number(),
    }),
  },
  links: {
    lessonOwner: {
      forward: { on: "lessons", has: "one", label: "owner", onDelete: "cascade" },
      reverse: { on: "$users", has: "many", label: "lessons" },
    },
  },
});

type _AppSchema = typeof _schema;
interface AppSchema extends _AppSchema {}
const schema: AppSchema = _schema;
export type { AppSchema };
export default schema;
