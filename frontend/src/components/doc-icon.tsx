import { FileText, FileImage, BookOpen, FileType, FileAudio, FileVideo, FileArchive, File } from "lucide-react";
import { cn } from "@/lib/utils";

const icons = {
  pdf: FileText,
  image: FileImage,
  ebook: BookOpen,
  text: FileType,
  office: FileText,
  audio: FileAudio,
  video: FileVideo,
  archive: FileArchive,
} as const;

/** Plain document-kind glyph (no tinted tile). */
export function DocIcon({ kind, className }: { kind: string; className?: string }) {
  const Icon = icons[kind as keyof typeof icons] ?? File;
  return <Icon className={cn("h-4 w-4 shrink-0 text-faint", className)} strokeWidth={1.75} />;
}

export const isMediaKind = (kind: string | undefined | null) => kind === "audio" || kind === "video";
