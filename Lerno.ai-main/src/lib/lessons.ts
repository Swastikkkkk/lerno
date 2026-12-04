import { id as newId, lookup } from "@instantdb/react";
import { db } from "./db";
import { mediaUrl, type Scene } from "./api";

export type Lesson = {
  id: string;
  prompt: string;
  title: string;
  scenes: Scene[];
  notes: string;
  lang: string;
  created_at: string;
  updated_at: string;
};
export type LessonSummary = Pick<Lesson, "id" | "title" | "prompt" | "created_at">;

export const LESSONS_EVENT = "lerno:lessons";
const changed = () => window.dispatchEvent(new Event(LESSONS_EVENT));

// Saved videos are stored as "instant:<path>" and turned into a fresh signed URL on load.
const PREFIX = "instant:";
const iso = (n?: number) => new Date(n ?? Date.now()).toISOString();

type Row = { id: string; prompt: string; title: string; scenes: unknown; notes: string; lang: string; createdAt: number; updatedAt: number };
const toLesson = (r: Row): Lesson => ({
  id: r.id, prompt: r.prompt, title: r.title, scenes: (r.scenes as Scene[]) ?? [], notes: r.notes ?? "",
  lang: r.lang, created_at: iso(r.createdAt), updated_at: iso(r.updatedAt),
});

async function resolveVideos(scenes: Scene[]): Promise<Scene[]> {
  const paths = scenes.map((s) => s.video_url).filter((u): u is string => !!u && u.startsWith(PREFIX)).map((u) => u.slice(PREFIX.length));
  if (!paths.length) return scenes;
  const { data } = await db.queryOnce({ $files: { $: { where: { path: { $in: paths } } } } });
  const urls = new Map(data.$files.map((f) => [f.path, f.url]));
  return scenes.map((s) => (s.video_url?.startsWith(PREFIX) ? { ...s, video_url: urls.get(s.video_url.slice(PREFIX.length)) ?? null } : s));
}

export async function listLessons(): Promise<LessonSummary[]> {
  const { data } = await db.queryOnce({ lessons: { $: { order: { createdAt: "desc" }, limit: 200 } } });
  return data.lessons.map((r) => ({ id: r.id, title: r.title, prompt: r.prompt, created_at: iso(r.createdAt) }));
}

async function getRaw(id: string) {
  const { data } = await db.queryOnce({ lessons: { $: { where: { id } } } });
  return (data.lessons[0] as Row | undefined) ?? null;
}

export async function getLesson(id: string): Promise<Lesson | null> {
  const r = await getRaw(id);
  if (!r) return null;
  const l = toLesson(r);
  return { ...l, scenes: await resolveVideos(l.scenes) };
}

export async function createLesson(prompt: string, title: string, scenes: Scene[], lang: string, userId: string): Promise<string> {
  const id = newId();
  const now = Date.now();
  await db.transact(
    db.tx.lessons[id].update({ prompt, title: title || prompt, scenes, lang, notes: "", createdAt: now, updatedAt: now }).link({ owner: userId }),
  );
  changed();
  return id;
}

export async function updateLesson(id: string, patch: Partial<Pick<Lesson, "title" | "notes" | "scenes">>) {
  await db.transact(db.tx.lessons[id].update({ ...patch, updatedAt: Date.now() }));
  if (patch.title) changed();
}

export async function deleteLesson(id: string) {
  const r = await getRaw(id);
  const paths = ((r?.scenes as Scene[]) ?? []).map((s) => s.video_url).filter((u): u is string => !!u && u.startsWith(PREFIX)).map((u) => u.slice(PREFIX.length));
  await db.transact([db.tx.lessons[id].delete(), ...paths.map((p) => db.tx.$files[lookup("path", p)].delete())]);
  changed();
}

/** Copy the rendered videos from the render server into the user's storage so old lessons keep playing. */
export async function persistVideos(id: string, userId: string, scenes: Scene[]): Promise<Scene[]> {
  const out: Scene[] = [];
  for (const s of scenes) {
    const src = mediaUrl(s.video_url);
    if (!src || s.video_url?.startsWith(PREFIX)) { out.push(s); continue; }
    try {
      const blob = await (await fetch(src)).blob();
      const path = `${userId}/${id}/Scene${s.scene_number}.mp4`;
      await db.storage.uploadFile(path, new File([blob], `Scene${s.scene_number}.mp4`, { type: "video/mp4" }), { contentType: "video/mp4" });
      out.push({ ...s, video_url: PREFIX + path });
    } catch {
      out.push(s);
    }
  }
  await updateLesson(id, { scenes: out });
  return out;
}
