import { Suspense } from "react";
import { Studio } from "@/components/studio/studio";

export const metadata = { title: "Processing Studio — ProDoc" };

export default function StudioPage() {
  return (
    <Suspense fallback={null}>
      <Studio />
    </Suspense>
  );
}
